"""The reviewing agents. All three share the same tools (agent_tools.Toolbox) and return a raw dossier dict.

ClaudeAgent  - Claude (Fable 5.2 by default, cfg.claude_model) through the Anthropic SDK: native tool use, adaptive thinking, streamed responses,
               prompt caching, server-side fallback on declined requests, structured JSON for the final dossier.
LocalAgent   - any local/OpenAI-compatible model (default Qwen2.5-7B-Instruct on a Kaggle GPU) through a simple
               JSON text protocol. Free, no API key, lower quality.
MockAgent    - scripted, for tests.
"""
from __future__ import annotations

import base64
import json
import time

from .collection import PaperBundle
from .config import Config
from .llm import extract_json
from .prompts import (
    DOSSIER_SCHEMA,
    LOCAL_PROTOCOL,
    final_instruction,
    local_final_instruction,
    system_prompt,
    task_message,
)
from .usage import Usage

PRIORITY = {"abstract": 0, "results": 1, "conclusion": 2, "discussion": 3, "methods": 4, "body": 5}

NO_KEY = ("ANTHROPIC_API_KEY is not set in this terminal/notebook. Set it first, e.g. in PowerShell: "
          '$env:ANTHROPIC_API_KEY = "<your key>"  (Kaggle: Add-ons -> Secrets).')

# Errors that a later attempt can succeed on (anthropic SDK / httpx class names, matched over the whole MRO)
TRANSIENT_ERRORS = {"APIConnectionError", "InternalServerError", "RateLimitError", "RetryableError",
                    "RequestTimeoutError", "TransportError"}
TRANSIENT_WAITS = (10, 30, 60)  # seconds before attempts 2, 3 and 4


def _transient(e: Exception) -> bool:
    names = {c.__name__ for c in type(e).__mro__}
    text = str(e).lower()
    return bool(names & TRANSIENT_ERRORS) or "overloaded" in text or "'api_error'" in text


class ReviewDeclined(RuntimeError):
    """The model (and its fallback) declined the request."""


def paper_text_for(bundle: PaperBundle, max_chars: int) -> str:
    """Paper text with [p.N] page markers; if too long, keep the most informative passages."""
    if not bundle.paper_file:
        return ""
    rel = bundle.paper_file.name
    pages = bundle.page_text.get(rel, [])
    full = "\n\n".join(f"[{rel} p.{i}]\n{t}" for i, t in enumerate(pages, 1))
    if len(full) <= max_chars:
        return full
    chunks = [c for c in bundle.chunks if c.doc_id == rel]
    ranked = sorted(chunks, key=lambda c: (0 if c.kind == "caption" else PRIORITY.get(c.section, 5), c.page or 0))
    keep, total = set(), 0
    for c in ranked:
        if total + len(c.text) > max_chars:
            continue
        keep.add(c.chunk_id)
        total += len(c.text) + 20
    out, last_page = [], None
    for c in chunks:
        if c.chunk_id in keep:
            if c.page != last_page:
                out.append(f"\n[{rel} p.{c.page}]")
                last_page = c.page
            out.append(c.text)
    return "\n".join(out) + "\n\n[Text shortened to fit the model; use read_file(path='paper.pdf', page=N) for more.]"


# ============================================================================ Claude
def _fold_system_notes(messages: list[dict]) -> None:
    """Move each mid-conversation system note into the user turn before it (as a text block), in place.

    Used when the model does not accept {"role": "system"} inside `messages`, and before appending a user
    turn after a pending note (a system note must be last or followed by an assistant turn)."""
    i = 1
    while i < len(messages):
        m, prev = messages[i], messages[i - 1]
        if m["role"] == "system" and prev["role"] == "user":
            content = prev["content"] if isinstance(prev["content"], list) else [{"type": "text", "text": prev["content"]}]
            prev["content"] = [*content, {"type": "text", "text": f"[Note from the review harness] {m['content']}"}]
            del messages[i]
        else:
            i += 1


class ClaudeAgent:
    name = "claude"

    def __init__(self, cfg: Config):
        import os

        import anthropic  # official SDK

        key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
        if not key:  # never fall back to another credential in the environment (e.g. an app's ANTHROPIC_AUTH_TOKEN)
            raise SystemExit(NO_KEY)
        self.cfg = cfg
        self.anthropic = anthropic
        # explicit api_key: the SDK then reads no other credential (ANTHROPIC_AUTH_TOKEN, profiles), so the run is
        # billed only to the key that was set for it
        self.client = anthropic.Anthropic(api_key=key, max_retries=5)
        self.eager = True       # eager_input_streaming on tool definitions
        self.fallbacks = cfg.claude_fallbacks
        self.system_role = True  # mid-conversation {"role": "system"} notes (model-gated; folded into user text if not)
        self.json_format = True  # output_config.format accepted; off after a "grammar too large" 400
        self._sleep = time.sleep  # waits between attempts after a transient API error (tests replace it)

    def describe(self) -> str:
        return f"{self.cfg.claude_model} (Anthropic API, effort={self.cfg.claude_effort}, adaptive thinking)"

    def _request(self, messages, system, tools, usage: Usage, schema=None, max_tokens: int | None = None):
        cfg = self.cfg
        output_config = {"effort": cfg.claude_effort}
        if schema and self.json_format:
            output_config["format"] = {"type": "json_schema", "schema": schema}
        kw = {"model": cfg.claude_model, "max_tokens": max_tokens or cfg.claude_max_tokens, "system": system,
              "messages": messages, "thinking": {"type": "adaptive"}, "output_config": output_config,
              "cache_control": {"type": "ephemeral"}}
        if tools:
            kw["tools"] = tools if self.eager else [{k: v for k, v in t.items() if k != "eager_input_streaming"}
                                                    for t in tools]
        api = self.client.messages
        if self.fallbacks:  # re-run a declined request on Anthropic's recommended fallback model
            kw.update(betas=["server-side-fallback-2026-07-01"], fallbacks="default")
            api = self.client.beta.messages
        try:
            msg = self._stream_with_retries(api, kw)
        except ValueError as e:  # streamed tool input that is not valid JSON; API errors are not ValueError
            return None, str(e)
        except self.anthropic.BadRequestError as e:
            # Optional features this account/endpoint may not accept: drop them once and retry, loudly.
            text = str(e)
            if self.eager and "eager_input_streaming" in text:
                print("[claude] eager_input_streaming not accepted; retrying without it")
                self.eager = False
                return self._request(messages, system, tools, usage, schema, max_tokens)
            if self.fallbacks and ("fallback" in text.lower() or "beta" in text.lower()):
                print("[claude] server-side fallbacks not accepted; retrying without them")
                self.fallbacks = False
                return self._request(messages, system, tools, usage, schema, max_tokens)
            if schema and self.json_format and "grammar" in text.lower():
                # 400s are not billed, and the work done so far is kept: ask for the same JSON in the message
                print("[claude] output schema too large for the API's grammar compiler; asking for the JSON in text")
                self.json_format = False
                fmt = ("Reply with ONE JSON object only (no Markdown fences, no text before or after it) that "
                       f"follows this JSON schema:\n{json.dumps(schema, separators=(',', ':'))}")
                if messages[-1]["role"] == "system":  # the unanswered last note: extend it (a 400 left no reply)
                    messages[-1]["content"] += "\n\n" + fmt
                else:
                    messages.append({"role": "system", "content": fmt})
                if not self.system_role:
                    _fold_system_notes(messages)
                return self._request(messages, system, tools, usage, schema, max_tokens)
            if "role" in text.lower() and "system" in text.lower() and any(m["role"] == "system" for m in messages):
                print("[claude] mid-conversation system messages not accepted; sending notes as user text")
                self.system_role = False
                _fold_system_notes(messages)
                return self._request(messages, system, tools, usage, schema, max_tokens)
            raise
        usage.add(getattr(msg, "model", None) or cfg.claude_model, msg.usage)
        return msg, None

    def _stream_with_retries(self, api, kw: dict):
        """One streamed request. The SDK retries a request that fails before streaming starts; an error in the
        middle of a stream (overloaded, internal error, dropped connection) reaches us instead, and would cost the
        paper everything paid so far: the same request is sent again after a short wait."""
        for attempt, wait in enumerate((*TRANSIENT_WAITS, None)):
            try:
                with api.stream(**kw) as stream:
                    return stream.get_final_message()
            except Exception as e:
                if wait is None or not _transient(e):
                    raise
                print(f"[claude] {type(e).__name__} from the API ({str(e)[:150]}); attempt {attempt + 2} of "
                      f"{len(TRANSIENT_WAITS) + 1} in {wait}s", flush=True)
                self._sleep(wait)
        raise AssertionError("unreachable")

    def _attaches_pdf(self, bundle: PaperBundle) -> bool:
        cfg, pdf = self.cfg, bundle.paper_file
        return bool(cfg.claude_send_pdf and pdf is not None and pdf.suffix.lower() == ".pdf"
                    and pdf.stat().st_size <= cfg.max_pdf_mb * 1e6 and bundle.n_pages <= cfg.max_pdf_pages)

    def _first_content(self, bundle: PaperBundle, listing: str, attach: bool) -> list:
        content = []
        pdf = bundle.paper_file
        if attach:
            data = base64.standard_b64encode(pdf.read_bytes()).decode("ascii")
            content.append({"type": "document",
                            "source": {"type": "base64", "media_type": "application/pdf", "data": data}})
        content.append({"type": "text", "text": task_message(bundle, listing, None if attach else
                                                             paper_text_for(bundle, 400_000))})
        return content

    def review(self, bundle: PaperBundle, toolbox, usage: Usage) -> dict:
        from .agent_tools import tool_specs

        cfg = self.cfg
        system = system_prompt(cfg.agent_max_turns)
        tools = tool_specs(eager=True)  # streamed requests: tool inputs stream as generated, validated in Toolbox
        listing = toolbox.call("list_files", {})[0]
        attached = self._attaches_pdf(bundle)
        messages: list[dict] = [{"role": "user", "content": self._first_content(bundle, listing, attached)}]

        def note(text: str):
            if messages[-1]["role"] == "system":  # a system note must follow a user turn: keep only one
                return
            messages.append({"role": "system", "content": text})
            if not self.system_role:
                _fold_system_notes(messages)

        def user(content):
            if messages[-1]["role"] == "system":  # a system note may not be followed by a user turn
                _fold_system_notes(messages)
            messages.append({"role": "user", "content": content})

        turns, retries, warned = 0, 0, False
        while turns < cfg.agent_max_turns and retries <= 3:
            try:
                msg, _err = self._request(messages, system, tools, usage)
            except self.anthropic.BadRequestError as e:
                # a PDF the API cannot read (damaged, encrypted, too many pages) must not cost the paper its review:
                # the 400 is not billed, and the same request goes again with the text extracted from the PDF
                if not (attached and turns == 0 and "pdf" in str(e).lower()):
                    raise
                print(f"[{bundle.paper_id}] the API could not read paper.pdf ({str(e)[:160]}); sending its "
                      "extracted text instead", flush=True)
                attached = False
                messages[0]["content"] = self._first_content(bundle, listing, attach=False)
                continue
            if msg is None:
                retries += 1
                note("Your last tool call arrived with malformed JSON input. Send it again with valid JSON "
                     "(escape quotes and newlines inside the code string).")
                continue
            if msg.stop_reason == "refusal":
                raise ReviewDeclined(str(getattr(msg, "stop_details", "") or "refusal"))
            tool_uses = [b for b in msg.content if b.type == "tool_use"]
            if msg.stop_reason == "max_tokens" and tool_uses:  # truncated tool input: never run it
                retries += 1
                note("Your previous reply hit the output limit before the tool call was complete. "
                     "Use a shorter script and send the call again.")
                continue
            messages.append({"role": "assistant", "content": msg.content})
            turns += 1
            if msg.stop_reason == "pause_turn":
                continue
            if not tool_uses:
                break  # DONE: investigation finished
            results = []
            for tu in tool_uses:
                text, is_err = toolbox.call(tu.name, tu.input if isinstance(tu.input, dict) else {})
                r = {"type": "tool_result", "tool_use_id": tu.id, "content": text}
                if is_err:
                    r["is_error"] = True
                results.append(r)
            user(results)
            if usage.cost_usd >= cfg.max_cost_per_paper:  # hard stop: write the dossier with what we have
                print(f"[{bundle.paper_id}] cost cap ${cfg.max_cost_per_paper} reached; writing the dossier", flush=True)
                break
            left = cfg.agent_max_turns - turns
            if not warned and (left <= 3 or usage.cost_usd >= 0.8 * cfg.max_cost_per_paper):
                note(f"Budget almost used ({left} tool rounds left, ${usage.cost_usd:.2f} spent). "
                     "Finish only essential checks now, then reply DONE.")
                warned = True

        structured = cfg.claude_structured_final and self.json_format
        user(final_instruction(cfg.dossier_language, schema_in_text=not structured))
        for _ in range(4):
            msg, _err = self._request(messages, system, tools, usage, schema=DOSSIER_SCHEMA if structured else None)
            if msg is None:
                note("Your last reply had a tool call with malformed JSON input. Output the final dossier JSON now.")
                continue
            if msg.stop_reason == "refusal":
                raise ReviewDeclined(str(getattr(msg, "stop_details", "") or "refusal"))
            tool_uses = [b for b in msg.content if b.type == "tool_use"]
            if tool_uses and msg.stop_reason != "max_tokens":  # one more look before writing: allow it
                messages.append({"role": "assistant", "content": msg.content})
                results = []
                for tu in tool_uses:
                    text, is_err = toolbox.call(tu.name, tu.input if isinstance(tu.input, dict) else {})
                    results.append({"type": "tool_result", "tool_use_id": tu.id, "content": text,
                                    **({"is_error": True} if is_err else {})})
                results.append({"type": "text", "text": "Now output the final dossier JSON."})
                user(results)
                continue
            text = "".join(b.text for b in msg.content if b.type == "text")
            data = extract_json(text)
            if isinstance(data, dict):
                return data
            cut = " It was cut off at the output limit: keep explanations shorter." if msg.stop_reason == "max_tokens" else ""
            note(f"The previous answer was not a complete JSON dossier.{cut} Output the dossier JSON again.")
        raise RuntimeError("Claude did not return a valid dossier JSON")

    def complete_json(self, system: str, user: str, schema: dict, usage: Usage,
                      max_tokens: int | None = None) -> dict:
        """Single structured-output request without tools (rubric decision, collection summary)."""
        for _ in range(2):
            msg, _err = self._request([{"role": "user", "content": user}], system, None, usage, schema=schema,
                                         max_tokens=max_tokens)
            if msg is None:
                continue
            if msg.stop_reason == "refusal":
                raise ReviewDeclined("request declined")
            data = extract_json("".join(b.text for b in msg.content if b.type == "text"))
            if isinstance(data, dict):
                return data
        raise RuntimeError("Claude did not return a valid JSON object")


# ============================================================================ local model (Qwen)
class LocalAgent:
    name = "local"

    def __init__(self, cfg: Config):
        from .llm import LLM

        self.cfg = cfg
        self.llm = LLM(cfg)

    def describe(self) -> str:
        return f"{self.cfg.llm_model} ({self.cfg.llm_backend}, local)"

    def review(self, bundle: PaperBundle, toolbox, usage: Usage) -> dict:
        cfg = self.cfg
        listing = toolbox.call("list_files", {})[0]
        system = system_prompt(cfg.local_max_steps) + "\n\n" + LOCAL_PROTOCOL
        msgs = [{"role": "user", "content": task_message(bundle, listing,
                                                         paper_text_for(bundle, cfg.local_context_chars))}]
        for _ in range(cfg.local_max_steps):
            reply = self.llm.chat_messages(system, msgs, cfg.local_max_new_tokens)
            usage.add(cfg.llm_model, {})
            msgs.append({"role": "assistant", "content": reply})
            action = extract_json(reply)
            if not isinstance(action, dict) or "tool" not in action:
                msgs.append({"role": "user", "content": "Reply with ONE JSON tool call, e.g. "
                                                        '{"tool": "list_files", "args": {}}'})
                continue
            if action["tool"] == "done":
                break
            text, _ = toolbox.call(str(action["tool"]), action.get("args") or {})
            msgs.append({"role": "user", "content": f"Result of {action['tool']}:\n{text[:4000]}"})
        msgs.append({"role": "user", "content": local_final_instruction(cfg.dossier_language)})
        reply = self.llm.chat_messages(system, msgs, max(3000, cfg.local_max_new_tokens))
        usage.add(cfg.llm_model, {})
        data = extract_json(reply)
        if not isinstance(data, dict):
            raise TypeError("local model did not return a dossier JSON")
        return data

    def complete_json(self, system: str, user: str, schema: dict, usage: Usage,
                      max_tokens: int | None = None) -> dict:
        reply = self.llm.chat_messages(system, [{"role": "user", "content": user + "\n\nReturn ONLY one JSON "
                                                 "object with keys: " + ", ".join(schema["required"])}], 2000)
        usage.add(self.cfg.llm_model, {})
        data = extract_json(reply)
        if not isinstance(data, dict):
            raise TypeError("local model did not return a JSON object")
        return data


# ============================================================================ mock (tests)
class MockAgent:
    name = "mock"

    def __init__(self, cfg: Config, script: list[tuple[str, dict]] | None = None, final: dict | None = None):
        self.cfg, self.script, self.final = cfg, script or [], final

    def describe(self) -> str:
        return "mock agent (tests)"

    def review(self, bundle: PaperBundle, toolbox, usage: Usage) -> dict:
        toolbox.call("list_files", {})
        for tool, args in self.script:
            toolbox.call(tool, dict(args))
        if self.final is not None:
            return json.loads(json.dumps(self.final))
        return {"title": bundle.title, "summary": "Mock review.", "main_claims": [], "evidence_check": [],
                "data_code_check": {"verified": [], "failed": [], "could_not_run": []},
                "reporting_gaps": {"documented_problems": [], "missing_information": []},
                "questions_for_authors": [], "recommendation": {"decision": "Major revision", "confidence": "Low",
                                                                "justification": "Mock."}}


def _local_model_problem(cfg: Config) -> str | None:
    """Why the local model cannot run on this machine, or None. The hf backend loads the model here (torch,
    transformers, a GPU); the openai backend only talks to a server."""
    if cfg.llm_backend != "hf":
        return None
    import importlib.util

    missing = [m for m in ("torch", "transformers") if importlib.util.find_spec(m) is None]
    if missing:
        return f"{' and '.join(missing)} not installed"
    import torch

    return None if torch.cuda.is_available() else "no GPU found"


def make_agent(cfg: Config):
    import os

    choice = cfg.review_llm
    if choice in ("auto", "local"):  # stop before any paper: otherwise every paper would fail the same way
        key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
        problem = None if choice == "auto" and key else _local_model_problem(cfg)
        if choice == "auto":
            if problem:
                raise SystemExit(f"{NO_KEY} Without a key the free local model is used, but it cannot run here: "
                                 f"{problem} (it needs a GPU with torch and transformers).")
            choice = "claude" if key else "local"
        elif problem:
            raise SystemExit(f"--llm local cannot run here: {problem}. The local model needs a GPU with torch and "
                             "transformers (e.g. a Kaggle notebook with a GPU); with ANTHROPIC_API_KEY set, "
                             "--llm claude runs anywhere.")
    if choice == "claude":
        return ClaudeAgent(cfg)
    if choice == "local":
        return LocalAgent(cfg)
    if choice == "mock":
        return MockAgent(cfg)
    raise ValueError(f"review_llm must be auto|claude|local|mock, got {cfg.review_llm!r}")
