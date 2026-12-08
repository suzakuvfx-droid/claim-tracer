"""Metrics. Swap/extend once the official metric is published."""
from __future__ import annotations

from .schema import LABELS


def recall_at_k(pred_ids: list[list[str]], gold_ids: list[list[str]], k: int) -> float:
    """Fraction of claims where at least one gold evidence chunk is in the top-k predictions."""
    valid = [(p, g) for p, g in zip(pred_ids, gold_ids) if g]
    if not valid:
        return 0.0
    return sum(1 for p, g in valid if set(p[:k]) & set(g)) / len(valid)


def mrr(pred_ids: list[list[str]], gold_ids: list[list[str]]) -> float:
    valid = [(p, g) for p, g in zip(pred_ids, gold_ids) if g]
    if not valid:
        return 0.0
    total = 0.0
    for p, g in valid:
        for rank, pid in enumerate(p, start=1):
            if pid in g:
                total += 1 / rank
                break
    return total / len(valid)


def label_metrics(pred: list[str], gold: list[str]) -> dict:
    out, f1s = {}, []
    for lab in LABELS:
        tp = sum(1 for p, g in zip(pred, gold) if p == lab and g == lab)
        fp = sum(1 for p, g in zip(pred, gold) if p == lab and g != lab)
        fn = sum(1 for p, g in zip(pred, gold) if p != lab and g == lab)
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        out[lab] = {"precision": round(prec, 3), "recall": round(rec, 3), "f1": round(f1, 3), "support": tp + fn}
        if tp + fn:
            f1s.append(f1)
    out["accuracy"] = round(sum(p == g for p, g in zip(pred, gold)) / max(1, len(gold)), 3)
    out["macro_f1"] = round(sum(f1s) / max(1, len(f1s)), 3)
    return out


def evaluate(verdicts: list[dict], gold: list[dict]) -> dict:
    """verdicts/gold aligned by claim_id. gold items: {claim_id, label, evidence_ids}."""
    by_id = {v["claim_id"]: v for v in verdicts}
    pred_ids, gold_ids, pred_lab, gold_lab = [], [], [], []
    for g in gold:
        v = by_id.get(g["claim_id"])
        if v is None:
            continue
        pred_ids.append([e["chunk_id"] for e in v["evidence"]])
        gold_ids.append(list(g.get("evidence_ids", [])))
        pred_lab.append(v["label"])
        gold_lab.append(g["label"])
    return {
        "n": len(gold_lab),
        "recall@1": round(recall_at_k(pred_ids, gold_ids, 1), 3),
        "recall@3": round(recall_at_k(pred_ids, gold_ids, 3), 3),
        "mrr": round(mrr(pred_ids, gold_ids), 3),
        "labels": label_metrics(pred_lab, gold_lab),
    }
