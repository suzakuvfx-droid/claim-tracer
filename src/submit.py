"""Write outputs. ADAPT `to_submission_rows` to the official format on Dec 7 — it's the only place to change."""
from __future__ import annotations

import csv
import json
from pathlib import Path


def to_submission_rows(verdicts: list[dict], claims_by_id: dict[str, dict]) -> list[dict]:
    """One row per claim. Rename/add columns here to match sample_submission.csv."""
    rows = []
    for v in verdicts:
        c = claims_by_id.get(v["claim_id"], {})
        rows.append({
            "claim_id": v["claim_id"],
            "doc_id": c.get("doc_id", v["claim_id"].split("::")[0]),
            "claim": c.get("text", ""),
            "label": v["label"],
            "confidence": v["confidence"],
            "evidence_ids": " ".join(e["chunk_id"] for e in v["evidence"]),
        })
    return rows


def write_csv(rows: list[dict], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return path
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return path


def write_report(doc_results: list[dict], path: str | Path) -> Path:
    """Human-readable trace: every finding -> its evidence. Great for demos / judges."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    icon = {"SUPPORTS": "✅", "CONTRADICTS": "❌", "NOT_ENOUGH_INFO": "⚠️"}
    lines = ["# Claim → Evidence trace\n"]
    for doc in doc_results:
        lines.append(f"## {doc['doc_id']}\n")
        claims = {c["claim_id"]: c for c in doc["claims"]}
        for v in doc["verdicts"]:
            c = claims.get(v["claim_id"], {})
            lines.append(f"### {icon.get(v['label'], '')} {v['label']} ({v['confidence']:.2f}) — {c.get('text', '')}\n")
            for e in v["evidence"]:
                snippet = e["text"][:300] + ("…" if len(e["text"]) > 300 else "")
                lines.append(f"- `{e['chunk_id']}` *({e['section']})*: {snippet}")
            if v.get("rationale"):
                lines.append(f"\n> {v['rationale']}")
            lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def write_json(obj, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")
    return path
