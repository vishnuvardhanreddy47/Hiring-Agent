"""MATCHER AGENT - scores every profile against the job-description requirements.

Every score is justified against a NAMED requirement, with evidence retrieved from
the candidate's own resume (grounded retrieval - nothing is invented).
"""
from __future__ import annotations
import re

from core.config import (WEIGHT_REQUIRED_SKILL, WEIGHT_PREFERRED_SKILL, WEIGHT_EXPERIENCE,
                         WEIGHT_EDUCATION, DEGREE_NAMES)
from core.models import Requirement, ReqResult, Profile, Message
from tools.skills import find_skills, keyword_regex
from .base import BaseAgent


# ---------------------------------------------------------------------------
# JD understanding
# ---------------------------------------------------------------------------
def extract_requirements(jd_text: str) -> tuple[str, list[Requirement]]:
    title_m = re.search(r"job title\s*:\s*(.+)", jd_text, re.I)
    title = title_m.group(1).strip() if title_m else "Untitled role"
    reqs: list[Requirement] = []
    block = None
    n = 0

    def add_skill(line: str, mandatory: bool):
        nonlocal n
        canon = sorted(find_skills(line)) or [line.strip().lower()]
        for kw in canon:
            n += 1
            reqs.append(Requirement(id=f"R{n}", text=f"{kw} ({'required' if mandatory else 'preferred'})",
                                    kind="skill", mandatory=mandatory,
                                    weight=WEIGHT_REQUIRED_SKILL if mandatory else WEIGHT_PREFERRED_SKILL,
                                    keywords=[kw]))

    for raw in jd_text.splitlines():
        line = raw.strip()
        if not line:
            continue
        low = line.lower()
        if low.startswith("required skills"):
            block = "required"; continue
        if low.startswith("preferred skills") or low.startswith("nice to have"):
            block = "preferred"; continue
        if low.startswith("experience"):
            block = None
            m = re.search(r"(\d+(?:\.\d+)?)\s*\+?\s*years?", line)
            if m:
                n += 1
                yrs = float(m.group(1))
                reqs.append(Requirement(id=f"R{n}", text=f"{yrs:g}+ years of experience", kind="experience",
                                        mandatory=True, weight=WEIGHT_EXPERIENCE, min_years=yrs))
            continue
        if low.startswith("education"):
            block = None
            lvl = 4 if re.search(r"ph\.?d|doctor", low) else 3 if "master" in low else \
                  2 if re.search(r"bachelor|degree", low) else 1
            n += 1
            reqs.append(Requirement(id=f"R{n}", text=f"{DEGREE_NAMES[lvl]} degree or higher", kind="education",
                                    mandatory=True, weight=WEIGHT_EDUCATION, min_degree_level=lvl))
            continue
        if line[0] in "-*\u2022" and block:
            add_skill(line.lstrip("-*\u2022 "), block == "required")
        elif re.match(r"^[A-Za-z ]+:", line):
            block = None
    return title, reqs


# ---------------------------------------------------------------------------
# Pure scoring (no side effects -> re-usable by the BiasGuard's counterfactual test)
# ---------------------------------------------------------------------------
def score_requirement(profile: Profile, req: Requirement, chunks: list[dict]) -> tuple[float, str]:
    if req.kind == "skill":
        kw = req.keywords[0]
        if kw in profile.demonstrated_skills:
            return 1.0, "used in work experience/projects"
        if kw in profile.declared_skills:
            return 0.7, "listed in skills but not shown in experience"
        rx = keyword_regex(kw)
        if any(rx.search(c["text"].lower()) for c in chunks):
            return 0.7, "mentioned in resume text"
        return 0.0, "not found in resume"
    if req.kind == "experience":
        s = min(1.0, profile.total_years / req.min_years) if req.min_years else 1.0
        return round(s, 3), f"{profile.total_years:.1f} yrs vs {req.min_years:g} required"
    if req.kind == "education":
        lvl, need = profile.highest_degree_level, req.min_degree_level or 0
        if lvl >= need:
            return 1.0, f"{profile.highest_degree} meets {DEGREE_NAMES[need]} requirement"
        if lvl == need - 1 and lvl > 0:
            return 0.5, f"{profile.highest_degree} is one level below {DEGREE_NAMES[need]}"
        return 0.0, f"{profile.highest_degree} below {DEGREE_NAMES[need]}"
    return 0.0, "unknown requirement type"


def pure_total(profile: Profile, reqs: list[Requirement], chunks: list[dict]) -> float:
    tw = sum(r.weight for r in reqs) or 1.0
    return round(100 * sum(r.weight * score_requirement(profile, r, chunks)[0] for r in reqs) / tw, 1)


class MatcherAgent(BaseAgent):
    name = "MatcherAgent"
    role = "Score each candidate profile against the job-description requirements."

    def run(self, msg: Message) -> dict:
        jd_text = msg.payload["jd_text"]
        title, reqs = extract_requirements(jd_text)
        self.memory.job_title, self.memory.jd_text, self.memory.requirements = title, jd_text, reqs
        self.log("jd_understood", f"'{title}' -> {len(reqs)} named requirements: " +
                 "; ".join(f"{r.id}={r.text}" for r in reqs))
        if not reqs:
            raise ValueError("No requirements could be extracted from the job description.")

        total_w = sum(r.weight for r in reqs)
        for cand in self.memory.active():
            p, results = cand.profile, []
            chunks = self.memory.chunks.get(cand.candidate_id, [])
            for r in reqs:
                s, why = score_requirement(p, r, chunks)
                evidence = self._evidence(cand.candidate_id, r, p)
                results.append(ReqResult(r.id, r.text, r.weight, s, s >= (0.7 if r.kind == "skill" else 1.0),
                                         evidence, why))
            cand.req_results = results
            cand.features_used = ["skills", "experience_years", "education_level"]
            cand.total_score = round(100 * sum(x.weight * x.score for x in results) / total_w, 1)
            cand.stage = "matched"
            missing = [x.requirement for x, rq in zip(results, reqs) if rq.mandatory and x.score == 0]
            self.log("scored", f"{cand.candidate_id} {p.name}: {cand.total_score}/100"
                               + (f" | missing mandatory: {', '.join(missing)}" if missing else ""))
        return {"scored": len(self.memory.active()), "requirements": len(reqs)}

    def _evidence(self, cid: str, r: Requirement, p: Profile) -> str:
        """Grounded evidence: quote the resume passage that supports (or fails to support) the score."""
        if r.kind == "skill":
            hits = self.tools.call("retrieval", "search", candidate_id=cid,
                                   query=" ".join(r.keywords), k=3)
            rx = keyword_regex(r.keywords[0])
            for h in hits:
                if rx.search(h["text"].lower()):
                    return f"[{h['section']}] {h['text'][:160]}"
            return "no supporting passage found"
        if r.kind == "experience":
            roles = "; ".join(f"{e['title']} @ {e['company']} ({e['start']}-{e['end']})" for e in p.experience[:4])
            return roles or "no dated experience found"
        if r.kind == "education":
            return "; ".join(e["detail"] for e in p.education) or "no education found"
        return ""
