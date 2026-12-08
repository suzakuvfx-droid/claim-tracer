"""Token, cost and time accounting, reported in run_details.json (a required Writeup item)."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

# USD per million tokens (Anthropic first-party API, December 2026). cache_write = 5-minute cache writes.
PRICES = {
    "claude-fable-5-2": {"input": 8.00, "output": 40.00, "cache_write": 10.00, "cache_read": 0.20},
    "claude-opus-5-5": {"input": 4.00, "output": 20.00, "cache_write": 5.00, "cache_read": 0.20},
    "claude-opus-5": {"input": 5.00, "output": 25.00, "cache_write": 6.25, "cache_read": 0.50},
    "claude-opus-4-8": {"input": 5.00, "output": 25.00, "cache_write": 6.25, "cache_read": 0.50},
    "claude-sonnet-5-5": {"input": 2.00, "output": 10.00, "cache_write": 2.50, "cache_read": 0.10},
    "claude-haiku-5-5": {"input": 0.10, "output": 0.50, "cache_write": 0.125, "cache_read": 0.01},
}


def price_for(model: str) -> dict:
    for key, p in PRICES.items():
        if model and model.startswith(key):
            return p
    if model and model.startswith("claude"):  # e.g. a server-side fallback model: never report it as free
        return max(PRICES.values(), key=lambda p: p["output"])
    return {"input": 0.0, "output": 0.0, "cache_write": 0.0, "cache_read": 0.0}  # local models: free


@dataclass
class Usage:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
    cost_usd: float = 0.0
    models: dict = field(default_factory=dict)
    started: float = field(default_factory=time.time)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def add(self, model: str, usage) -> float:
        """Add one API response's usage object. Returns that call's cost."""
        get = (lambda k: getattr(usage, k, 0) or 0) if not isinstance(usage, dict) else (lambda k: usage.get(k, 0) or 0)
        inp, out = get("input_tokens"), get("output_tokens")
        cw, cr = get("cache_creation_input_tokens"), get("cache_read_input_tokens")
        p = price_for(model)
        cost = (inp * p["input"] + out * p["output"] + cw * p["cache_write"] + cr * p["cache_read"]) / 1e6
        with self._lock:
            self.calls += 1
            self.input_tokens += inp
            self.output_tokens += out
            self.cache_write_tokens += cw
            self.cache_read_tokens += cr
            self.cost_usd += cost
            self.models[model] = self.models.get(model, 0) + 1
        return cost

    def merge(self, other: "Usage"):
        with self._lock:
            for k in ("calls", "input_tokens", "output_tokens", "cache_write_tokens", "cache_read_tokens", "cost_usd"):
                setattr(self, k, getattr(self, k) + getattr(other, k))
            for m, n in other.models.items():
                self.models[m] = self.models.get(m, 0) + n

    @classmethod
    def from_dict(cls, d: dict) -> "Usage":
        """Rebuild the counters saved by to_dict (used when an earlier run's dossier is reused)."""
        return cls(calls=d.get("api_calls", 0), input_tokens=d.get("input_tokens", 0),
                   output_tokens=d.get("output_tokens", 0), cache_write_tokens=d.get("cache_write_tokens", 0),
                   cache_read_tokens=d.get("cache_read_tokens", 0), cost_usd=d.get("cost_usd", 0.0),
                   models=dict(d.get("models", {})))

    def to_dict(self) -> dict:
        return {"api_calls": self.calls, "input_tokens": self.input_tokens, "output_tokens": self.output_tokens,
                "cache_write_tokens": self.cache_write_tokens, "cache_read_tokens": self.cache_read_tokens,
                "cost_usd": round(self.cost_usd, 4), "models": dict(self.models),
                "seconds": round(time.time() - self.started, 1)}
