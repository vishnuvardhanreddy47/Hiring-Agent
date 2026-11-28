"""Retrieval tool: grounded search over a candidate's (redacted) resume chunks."""
from __future__ import annotations
import json
from typing import Annotated
from core.sk_compat import kernel_function


class RetrievalPlugin:
    def __init__(self, memory):
        self.memory = memory

    @kernel_function(name="search", description="Search one candidate's resume for evidence matching a query.")
    def search(self,
               candidate_id: Annotated[str, "Candidate id, e.g. C001"],
               query: Annotated[str, "Skill or topic to look for"],
               k: Annotated[int, "Number of passages to return"] = 3) -> str:
        return json.dumps(self.memory.search(candidate_id, query, int(k)))
