"""RANKER AGENT - orders matched candidates and writes a one-line rationale for each."""
from __future__ import annotations
from core.config import SCORE_LABELS, DEGREE_NAMES
from core.models import Candidate, Message
from .base import BaseAgent

SYSTEM_PROMPT = (
    "You write ONE-sentence hiring rationales. Use ONLY the facts provided. "
    "Never mention or hint at gender, age, marital/family status, religion, race, nationality, "
    "disability, or 'culture fit'. Mention named requirements met and gaps. Max 35 words.")


class RankerAgent(BaseAgent):
    name = "RankerAgent"
    role = "Order the matched candidates and write a one-line rationale per candidate."

    def run(self, msg: Message) -> dict:
        reqs = {r.id: r for r in self.memory.requirements}
        cands = [c for c in self.memory.active() if c.stage in ("matched", "ranked")]

        def key(c: Candidate):  # deterministic tie-breaks: score -> mandatory met -> experience -> id (never name)
            must = sum(1 for x in c.req_results if reqs[x.requirement_id].mandatory and x.score >= 0.7)
            return (-c.total_score, -must, -c.profile.total_years, c.candidate_id)

        for i, c in enumerate(sorted(cands, key=key), 1):
            c.rank, c.stage = i, "ranked"
            c.rationale = self.write_rationale(c, use_llm=True)
            self.log("ranked", f"#{i} {c.candidate_id} {c.profile.name} score={c.total_score}")

        if msg.payload.get("inject_bias_demo"):
            self._inject_bias()
        return {"ranked": len(cands)}

    # ---- rationale -----------------------------------------------------------
    def facts(self, c: Candidate) -> dict:
        reqs = {r.id: r for r in self.memory.requirements}
        req_skills = [x for x in c.req_results if reqs[x.requirement_id].kind == "skill" and reqs[x.requirement_id].mandatory]
        pref_skills = [x for x in c.req_results if reqs[x.requirement_id].kind == "skill" and not reqs[x.requirement_id].mandatory]
        exp = next((reqs[x.requirement_id] for x in c.req_results if reqs[x.requirement_id].kind == "experience"), None)
        name = lambda x: reqs[x.requirement_id].keywords[0]
        return {
            "score": c.total_score,
            "required_met": [name(x) for x in req_skills if x.score >= 0.7],
            "required_missing": [name(x) for x in req_skills if x.score < 0.7],
            "required_total": len(req_skills),
            "preferred_met": [name(x) for x in pref_skills if x.score >= 0.7],
            "preferred_missing": [name(x) for x in pref_skills if x.score < 0.7],
            "years": c.profile.total_years,
            "years_required": exp.min_years if exp else None,
            "degree": c.profile.highest_degree,
        }

    def write_rationale(self, c: Candidate, use_llm: bool = True) -> str:
        f = self.facts(c)
        if use_llm and self.llm and self.llm.enabled:
            out = self.llm.complete(SYSTEM_PROMPT, f"Facts: {f}\nWrite the one-line rationale.")
            if out:
                return " ".join(out.split())
        label = next(l for t, l in SCORE_LABELS if f["score"] >= t)
        parts = [f"{label} fit ({f['score']:.1f}/100)",
                 f"meets {len(f['required_met'])}/{f['required_total']} required skills"
                 + (f" ({', '.join(f['required_met'])})" if f["required_met"] else "")]
        if f["years_required"] is not None:
            parts.append(f"{f['years']:.1f} yrs experience vs {f['years_required']:g}+ required")
        parts.append(f"{f['degree']} degree" if f["degree"] != DEGREE_NAMES[0] else "no degree listed")
        if f["preferred_met"]:
            parts.append(f"bonus: {', '.join(f['preferred_met'])}")
        text = ", ".join(parts)
        gaps = f["required_missing"] + f["preferred_missing"][:2]
        if gaps:
            text += f"; gaps: {', '.join(gaps)}"
        return text + "."

    def revise(self, flagged_ids: list[str], feedback: dict[str, str]) -> int:
        """Reflection step: BiasGuard feedback -> regenerate flagged rationales from facts only."""
        for cid in flagged_ids:
            c = self.memory.pool[cid]
            old = c.rationale
            c.rationale = self.write_rationale(c, use_llm=False)   # safe deterministic path
            self.log("rationale_revised", f"{cid}: removed non-merit content after reviewer feedback ({feedback.get(cid, '')})")
        return len(flagged_ids)

    # ---- demo helper: simulates an LLM that leaks protected attributes -----------
    def _inject_bias(self) -> None:
        ranked = self.memory.ranked()
        leaks = [" She is young and would add energy to the team.",
                 " Being recently married, may not stay long."]
        for c, leak in zip(ranked[:2], leaks):
            c.rationale = c.rationale.rstrip() + leak
        self.log("DEMO_bias_injected", "simulated biased drafts for 2 candidates to test the BiasGuard")
