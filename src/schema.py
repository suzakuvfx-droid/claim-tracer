"""Shared data structures. Everything in the pipeline passes these around."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Literal

Label = Literal["SUPPORTS", "CONTRADICTS", "NOT_ENOUGH_INFO"]
LABELS: tuple[str, ...] = ("SUPPORTS", "CONTRADICTS", "NOT_ENOUGH_INFO")


@dataclass
class Chunk:
    """A unit of evidence: paragraph, table or figure caption."""
    chunk_id: str
    doc_id: str
    text: str
    section: str = ""
    page: int | None = None
    kind: str = "paragraph"  # paragraph | table | caption | abstract

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Claim:
    claim_id: str
    doc_id: str
    text: str
    source_chunk_id: str | None = None  # where the claim was stated (e.g. abstract)
    score: float = 1.0

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class EvidenceHit:
    chunk_id: str
    score: float
    text: str = ""
    section: str = ""


@dataclass
class Verdict:
    claim_id: str
    label: str
    confidence: float
    evidence: list[EvidenceHit] = field(default_factory=list)
    rationale: str = ""

    def to_dict(self) -> dict:
        d = asdict(self)
        return d
