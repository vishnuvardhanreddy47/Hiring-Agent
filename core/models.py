"""Typed data structures shared by all agents (the schema of the shared candidate pool)."""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import Optional, Any


@dataclass
class Requirement:
    id: str
    text: str
    kind: str                      # "skill" | "experience" | "education"
    mandatory: bool
    weight: float
    keywords: list[str] = field(default_factory=list)
    min_years: Optional[float] = None
    min_degree_level: Optional[int] = None


@dataclass
class Profile:
    """Structured profile produced by the Parser Agent. Contains NO protected attributes."""
    candidate_id: str
    name: str
    email: str
    skills: list[str]
    declared_skills: list[str]
    demonstrated_skills: list[str]
    experience: list[dict]
    total_years: float
    education: list[dict]
    highest_degree_level: int
    highest_degree: str
    redacted_fields: list[str] = field(default_factory=list)


@dataclass
class ReqResult:
    requirement_id: str
    requirement: str
    weight: float
    score: float                   # 0..1
    met: bool
    evidence: str
    justification: str


@dataclass
class Candidate:
    """One entry of the shared candidate pool - enriched by every stage."""
    candidate_id: str
    source_file: str
    stage: str = "ingested"
    profile: Optional[Profile] = None
    total_score: float = 0.0
    req_results: list[ReqResult] = field(default_factory=list)
    features_used: list[str] = field(default_factory=list)
    rank: Optional[int] = None
    rationale: str = ""
    slot: Optional[dict] = None
    schedule_note: str = ""
    review_flags: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Message:
    """Message passed from the Pipeline Coordinator to an agent."""
    sender: str
    recipient: str
    stage: str
    instruction: str
    payload: dict = field(default_factory=dict)
