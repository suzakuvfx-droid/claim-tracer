"""Thin LLM wrapper: local HuggingFace model on Kaggle GPU, or any OpenAI-compatible endpoint for local dev."""
from __future__ import annotations

import json
import re
from functools import lru_cache

from .config import Config


class LLM:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self._pipe = None
        self._client = None

    # -- backends -------------------------------------------------------
    def _load_hf(self):
        import importlib.util

        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        kwargs = {"device_map": "auto", "torch_dtype": torch.float16}
        four_bit = self.cfg.llm_load_in_4bit and importlib.util.find_spec("bitsandbytes") is not None
        if self.cfg.llm_load_in_4bit and not four_bit:  # e.g. Kaggle images without it: fp16 still fits 2x T4
            print("bitsandbytes is not installed: loading the local model in fp16 instead of 4-bit.", flush=True)
        if four_bit:
            from transformers import BitsAndBytesConfig

            kwargs["quantization_config"] = BitsAndBytesConfig(
                load_in_4bit=True, bnb_4bit_compute_dtype=torch.float16, bnb_4bit_quant_type="nf4"
            )
        else:  # fp16 weights (~14 GiB for 7B): at most 60% of each GPU, so long prompts still fit (rest on CPU)
            kwargs["max_memory"] = {i: f"{int(torch.cuda.get_device_properties(i).total_memory * 0.6 / 2**30)}GiB"
                                    for i in range(torch.cuda.device_count())}
            kwargs["max_memory"]["cpu"] = "24GiB"
        from .models import resolve

        path = resolve(self.cfg.llm_model)
        tok = AutoTokenizer.from_pretrained(path)
        model = AutoModelForCausalLM.from_pretrained(path, **kwargs)
        model.eval()
        self._pipe = (tok, model)

    def _generate_hf(self, msgs: list[dict], max_new_tokens: int) -> str:
        import torch
        from transformers import GenerationConfig

        if self._pipe is None:
            self._load_hf()
        tok, model = self._pipe
        prompt = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
        inputs = tok(prompt, return_tensors="pt").to(model.device)
        # On a T4 the attention over a whole prompt at once needs heads x tokens^2 floats (8k tokens: +6.7 GiB, out
        # of memory); read in 1024-token chunks, 16k tokens peaked at 8.7 GiB per GPU (Kaggle T4 x2, fp16).
        chunks = {"prefill_chunk_size": 1024} if hasattr(GenerationConfig(), "prefill_chunk_size") else {}
        with torch.no_grad():
            out = model.generate(**inputs, max_new_tokens=max_new_tokens, do_sample=False,
                                 pad_token_id=tok.eos_token_id, **chunks)
        return tok.decode(out[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True)

    def _chat_hf(self, system: str, user: str) -> str:
        msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        return self._generate_hf(msgs, self.cfg.llm_max_new_tokens)

    def _chat_openai(self, system: str, user: str) -> str:
        import urllib.request

        body = json.dumps({
            "model": self.cfg.llm_model,
            "temperature": 0,
            "max_tokens": self.cfg.llm_max_new_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }).encode()
        req = urllib.request.Request(
            self.cfg.llm_base_url.rstrip("/") + "/chat/completions", data=body,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.cfg.llm_api_key}"},
        )
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read())["choices"][0]["message"]["content"]

    # -- multi-turn (used by the local reviewing agent) --------------------
    def chat_messages(self, system: str, messages: list[dict], max_new_tokens: int | None = None) -> str:
        """Chat with a full message history [{'role': 'user'|'assistant', 'content': str}, ...]."""
        n = max_new_tokens or self.cfg.llm_max_new_tokens
        msgs = [{"role": "system", "content": system}] + messages
        if self.cfg.llm_backend == "openai":
            import urllib.request

            body = json.dumps({"model": self.cfg.llm_model, "temperature": 0, "max_tokens": n,
                               "messages": msgs}).encode()
            req = urllib.request.Request(
                self.cfg.llm_base_url.rstrip("/") + "/chat/completions", data=body,
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.cfg.llm_api_key}"},
            )
            with urllib.request.urlopen(req, timeout=600) as r:
                return json.loads(r.read())["choices"][0]["message"]["content"]
        if self._pipe is None:
            self._load_hf()
        tok = self._pipe[0]
        system_msg = msgs[0]

        def count(history: list[dict]) -> int:  # tokenized like _generate_hf (tokenize=True returns a dict in v5)
            text = tok.apply_chat_template([system_msg] + history, tokenize=False, add_generation_prompt=True)
            return len(tok(text)["input_ids"])

        # the history grows every tool step: an uncapped prompt ran the GPUs out of memory (Kaggle T4 x2, fp16)
        return self._generate_hf([system_msg] + fit_history(messages, count, self.cfg.local_max_input_tokens), n)

    # -- public -----------------------------------------------------------
    def chat(self, system: str, user: str) -> str:
        if self.cfg.llm_backend == "openai":
            return self._chat_openai(system, user)
        return self._chat_hf(system, user)

    def chat_json(self, system: str, user: str, retries: int = 1):
        """Ask for JSON; tolerate code fences / extra prose. Returns None if unparseable."""
        for _ in range(retries + 1):
            text = self.chat(system, user)
            parsed = extract_json(text)
            if parsed is not None:
                return parsed
            user = user + "\n\nReturn ONLY valid JSON. No prose."
        return None


def fit_history(messages: list[dict], count_tokens, limit: int) -> list[dict]:
    """Keep the first message (the task) and the newest steps that fit in `limit` tokens; older steps are
    dropped whole, starting at an assistant turn, and the task says how many were removed. Never modifies
    `messages`."""
    if len(messages) <= 2 or count_tokens(messages) <= limit:
        return messages
    first, rest = messages[0], messages[1:]

    def with_note(dropped: int) -> dict:
        return {**first, "content": f"{first['content']}\n\n[{dropped} older messages were removed to fit in memory.]"}

    for start in range(1, len(rest)):
        if rest[start]["role"] == "assistant":
            kept = [with_note(start)] + rest[start:]
            if count_tokens(kept) <= limit:
                return kept
    return [with_note(len(rest) - 1), rest[-1]]  # only the task and the latest message are left


def extract_json(text: str):
    """Parse the outermost JSON value. Whichever bracket appears FIRST wins, so an object that
    contains a list (e.g. {"evidence_ids": [...]}) is returned whole, not just its inner list."""
    text = re.sub(r"```(?:json)?", "", text).strip()
    pairs = [(text.find(o), o, c) for o, c in (("[", "]"), ("{", "}")) if text.find(o) != -1]
    for start, opener, closer in sorted(pairs):
        end = text.rfind(closer)
        if end > start:
            try:
                return json.loads(text[start:end + 1])
            except json.JSONDecodeError:
                pass
        # fallback: decode the first complete value starting at `start`, ignoring trailing prose
        try:
            return json.JSONDecoder().raw_decode(text[start:])[0]
        except json.JSONDecodeError:
            continue
    return None


@lru_cache(maxsize=2)
def get_llm(cfg_json: str) -> LLM:
    """Cache one model instance per config so it is loaded only once."""
    cfg = Config()
    cfg.update(json.loads(cfg_json))
    return LLM(cfg)
