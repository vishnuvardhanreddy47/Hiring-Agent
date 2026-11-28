"""Shared memory: candidate pool + event log + grounded retrieval index.

Short-term memory  -> `pool` (carried through every stage of the pipeline)
Episodic memory    -> `events` (full trace of what every agent did)
Semantic memory    -> chunk index used for grounded (evidence-based) retrieval (TF-IDF)
Persistence        -> JSON snapshot written after every stage
"""
from __future__ import annotations
import json, math, re, time
from collections import Counter
from pathlib import Path
from typing import Optional

from .models import Candidate, Requirement

_TOKEN = re.compile(r"[a-z0-9+#.]+")


def _tokens(text: str) -> list[str]:
    return [t.strip(".") for t in _TOKEN.findall(text.lower()) if t.strip(".")]


class SharedMemory:
    def __init__(self, persist_path: Optional[Path] = None):
        self.persist_path = persist_path
        self._t0 = time.time()
        self.job_title: str = ""
        self.jd_text: str = ""
        self.requirements: list[Requirement] = []
        self.pool: dict[str, Candidate] = {}
        self.chunks: dict[str, list[dict]] = {}      # candidate_id -> [{text, section}]
        self.events: list[dict] = []
        self.review_history: list[dict] = []
        self.tool_calls: list[dict] = []

    # ---- candidate pool ----------------------------------------------------
    def add_candidate(self, cand: Candidate) -> None:
        self.pool[cand.candidate_id] = cand

    def active(self) -> list[Candidate]:
        """Candidates that survived parsing."""
        return [c for c in self.pool.values() if c.profile is not None and not c.errors]

    def ranked(self) -> list[Candidate]:
        return sorted([c for c in self.pool.values() if c.rank is not None], key=lambda c: c.rank)

    # ---- episodic memory ---------------------------------------------------
    def log(self, agent: str, action: str, detail: str = "") -> None:
        self.events.append({"t": round(time.time() - self._t0, 3), "agent": agent,
                            "action": action, "detail": detail})

    # ---- semantic memory / retrieval ----------------------------------------
    def index_candidate(self, cid: str, chunks: list[dict]) -> None:
        self.chunks[cid] = chunks

    def _idf(self) -> dict[str, float]:
        df: Counter = Counter()
        n = 0
        for chs in self.chunks.values():
            for ch in chs:
                n += 1
                df.update(set(_tokens(ch["text"])))
        return {t: math.log((1 + n) / (1 + d)) + 1.0 for t, d in df.items()}

    def search(self, cid: str, query: str, k: int = 2) -> list[dict]:
        """Return the k chunks of ONE candidate's resume most similar to the query."""
        idf = self._idf()
        q = Counter(_tokens(query))
        scored = []
        for ch in self.chunks.get(cid, []):
            tf = Counter(_tokens(ch["text"]))
            s = sum(q[t] * tf[t] * idf.get(t, 1.0) for t in q if t in tf)
            s /= (1 + math.log(1 + sum(tf.values())))
            if s > 0:
                scored.append({"text": ch["text"], "section": ch["section"], "score": round(s, 3)})
        scored.sort(key=lambda x: -x["score"])
        return scored[:k]

    # ---- persistence ---------------------------------------------------------
    def to_dict(self) -> dict:
        return {
            "job_title": self.job_title,
            "requirements": [r.__dict__ for r in self.requirements],
            "candidate_pool": {cid: c.to_dict() for cid, c in self.pool.items()},
            "bias_review_history": self.review_history,
            "events": self.events,
            "tool_calls": self.tool_calls,
        }

    def persist(self) -> None:
        if self.persist_path:
            Path(self.persist_path).write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
