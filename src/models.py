"""Offline support: map a HuggingFace model name to a local copy if one is attached.

Models saved by notebooks/kaggle_save_models.ipynb live in folders named "<org>__<name>"
(e.g. "MoritzLaurer__DeBERTa-v3-large-mnli-fever-anli-ling-wanli"). When the competition
notebook has no internet, attach that notebook's output and every model is found here.
"""
from __future__ import annotations

import glob
import os
from functools import lru_cache

DEFAULT_ROOTS = ("/kaggle/input", "/kaggle/working/models", "models")


def local_dir_name(model_name: str) -> str:
    return model_name.replace("/", "__")


@lru_cache(maxsize=32)
def resolve(model_name: str, roots: tuple[str, ...] | None = None) -> str:
    """Return a local folder for `model_name` if found, else the name itself (downloads from the Hub)."""
    if os.path.isdir(model_name):
        return model_name
    roots = roots or tuple(os.environ.get("CLAIM_TRACER_MODEL_DIRS", os.pathsep.join(DEFAULT_ROOTS)).split(os.pathsep))
    target = local_dir_name(model_name)
    for root in roots:
        if not root or not os.path.isdir(root):
            continue
        direct = os.path.join(root, target)
        if os.path.isfile(os.path.join(direct, "config.json")):
            return direct
        for cfg in glob.iglob(os.path.join(root, "**", target, "config.json"), recursive=True):
            return os.path.dirname(cfg)
    return model_name
