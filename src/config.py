"""Central configuration. Change these values (or pass --set key=value) instead of editing code."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields


@dataclass
class Config:
    # --- Claim extraction ---
    claim_extractor: str = "heuristic"  # heuristic | llm
    max_claims_per_doc: int = 30
    claim_sections: tuple[str, ...] = ("abstract", "results", "discussion", "conclusion", "conclusions")

    # --- Retrieval ---
    use_dense: bool = False            # sentence-transformers embeddings
    dense_model: str = "BAAI/bge-small-en-v1.5"
    use_reranker: bool = False         # cross-encoder rerank
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    top_k: int = 3                     # evidence chunks CITED per claim (output)
    verify_k: int = 6                  # chunks the judge reads; it reorders them, then top_k are cited
    candidate_k: int = 20              # candidates before rerank
    exclude_source_chunk: bool = True  # do not cite the chunk the claim came from

    # --- Verification ---
    verifier: str = "heuristic"        # heuristic | nli | llm
    nli_model: str = "MoritzLaurer/DeBERTa-v3-base-mnli-fever-anli"
    nli_threshold: float = 0.65        # best on SciFact dev sample (macro-F1 0.61); retune on official data
    nli_joint: bool = True             # also judge all retrieved passages concatenated

    verbose: bool = True               # print one line per document

    # --- LLM (used by claim_extractor=llm and verifier=llm) ---
    llm_backend: str = "hf"            # hf (local transformers, Kaggle) | openai (any OpenAI-compatible URL)
    llm_model: str = "Qwen/Qwen2.5-7B-Instruct"
    llm_base_url: str = "http://127.0.0.1:8082/v1"
    llm_api_key: str = "not-needed"
    llm_load_in_4bit: bool = True
    llm_max_new_tokens: int = 200

    # --- Review agent (python -m src.review) ---
    review_llm: str = "auto"           # auto (claude if a key is set, else local where torch is installed, else
                                       # stop with the key message) | claude | local | mock
    claude_model: str = "claude-fable-5-2"  # most capable model open to all; claude-opus-5-5 = half the price
    claude_effort: str = "high"        # low | medium | high | xhigh | max
    claude_max_tokens: int = 64000     # per response (streamed)
    claude_fallbacks: bool = True      # server-side fallback model if a request is declined
    claude_send_pdf: bool = True       # attach paper.pdf so the model also sees figures and tables
    # Final dossier: False = schema in the message + JSON parsed and validated in code. Keeps the request identical
    # in shape to the investigation turns, so the whole history is read from the prompt cache; True = API-enforced
    # output_config.format (a format change mid-conversation re-bills the history, and a big schema next to the
    # tools can exceed the API's grammar size limit; that 400 then falls back to the schema-in-text mode).
    claude_structured_final: bool = False
    # Recommendation from a fixed rubric (prompts.DECISION_CRITERIA): one short request without tools reads the
    # finished dossier, names the central claims and the first criterion that holds; the code derives the decision
    # and caps the confidence by how many central claims were recomputed. Also applied to reused dossiers that
    # predate it (decision only, the investigation is not repeated).
    decision_step: bool = True
    decision_max_tokens: int = 16000  # cap per decision request (thinking + JSON): at most ~$0.65
    max_pdf_mb: float = 30.0
    max_pdf_pages: int = 100
    agent_max_turns: int = 30          # tool-use rounds per paper
    max_cost_per_paper: float = 5.0    # USD; warned at 80%, investigation stops at 100% and the dossier is written
    max_cost_total: float = -1.0       # USD per invocation: no new paper is started once this much was spent.
                                       # -1 = auto: max_cost_per_paper x papers in the collection + $1 (summary),
                                       # so a collection of any size is reviewed whole
    budget_usd: float = -1.0           # USD across ALL runs (ledger <out>/spend_ledger.jsonl): a paper starts only
                                       # if its max_cost_per_paper still fits in what is left. -1 = no cross-run
                                       # budget (only the caps above); set it to protect your own credit
    stop_after_failed_paper: bool = False  # True: a paper that ends in error stops the run (debugging: no paying for
                                           # the same bug 5x). Off by default: a paper with no review scores zero,
                                           # so one failure must not skip the rest. A bad key or no credit always stops
    resume: bool = True                # reuse a paper's dossier from an earlier run (same model, no error): no double pay
    run_timeout: int = 180             # seconds per run_python call
    sandbox_guard: bool = True         # run_python: block network, other programs and files in the user's home
    parallel_papers: int = 1
    dossier_language: str = "English"  # English | Spanish
    local_max_steps: int = 10          # tool rounds for the local (Qwen) agent
    local_context_chars: int = 24000   # paper text shown to the local model
    local_max_new_tokens: int = 1500
    local_max_input_tokens: int = 16000  # prompt cap, oldest tool steps dropped (16k: 8.7 GiB per T4, measured)

    seed: int = 42

    @classmethod
    def preset(cls, name: str) -> Config:
        if name not in PRESETS:
            raise KeyError(f"Unknown preset {name!r}. Options: {sorted(PRESETS)}")
        return cls().update(PRESETS[name])

    def update(self, overrides: dict) -> Config:
        valid = {f.name: f for f in fields(self)}
        for key, raw in overrides.items():
            if key not in valid:
                raise KeyError(f"Unknown config key: {key}. Valid: {sorted(valid)}")
            current = getattr(self, key)
            setattr(self, key, _coerce(raw, current))
        return self

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2, ensure_ascii=False)


# SciFact dev benchmark (Kaggle T4, 2026-12-03), macro-F1 / sec per claim:
#   all 340 claims: fast 0.66 / 0.29 | best 0.78 / 0.35 (threshold 0.5-0.8 all within 0.004)
#   same 81 claims: cpu 0.22 | fast 0.68 | best 0.77 | llm 0.74 / 7.0
# verify_k: large NLI gains from reading 6 candidates; the LLM got WORSE with 6 (0.66), so it keeps 3.
# Config() defaults stay CPU-safe so local runs/tests never download big models.
NLI_LARGE = "MoritzLaurer/DeBERTa-v3-large-mnli-fever-anli-ling-wanli"
PRESETS: dict[str, dict] = {
    "cpu": {"verifier": "heuristic", "use_dense": False, "use_reranker": False},
    "fast": {"verifier": "nli", "use_dense": True, "use_reranker": True, "nli_joint": True,
             "nli_threshold": 0.65, "verify_k": 3},
    "best": {"verifier": "nli", "use_dense": True, "use_reranker": True, "nli_joint": True,
             "nli_threshold": 0.65, "verify_k": 6, "nli_model": NLI_LARGE},
    "llm": {"verifier": "llm", "use_dense": True, "use_reranker": True, "verify_k": 3,
            "llm_model": "Qwen/Qwen2.5-7B-Instruct", "llm_max_new_tokens": 200},
}


def _coerce(raw, current):
    if not isinstance(raw, str):
        return raw
    if isinstance(current, bool):
        return raw.strip().lower() in {"1", "true", "yes", "y", "si", "sí"}
    if isinstance(current, int):
        return int(raw)
    if isinstance(current, float):
        return float(raw)
    if isinstance(current, tuple):
        return tuple(s.strip() for s in raw.split(",") if s.strip())
    return raw


def parse_overrides(pairs: list[str] | None) -> dict:
    out = {}
    for p in pairs or []:
        if "=" not in p:
            raise ValueError(f"Override must be key=value, got: {p}")
        k, v = p.split("=", 1)
        out[k.strip()] = v.strip()
    return out
