"""PARSER AGENT - extracts skills, experience and education from each resume into a structured profile.

Privacy-by-design: protected attributes (gender, DOB, marital status, ...) are stripped
HERE, so no downstream agent ever sees them.
"""
from __future__ import annotations
import re
from datetime import date
from pathlib import Path

from core.config import PROTECTED_LABEL_RE, INGEST_REDACTION, DEGREE_NAMES
from core.models import Candidate, Profile, Message
from tools.skills import find_skills
from .base import BaseAgent

SECTION_RE = re.compile(
    r"^\s*(summary|profile|skills|technical skills|experience|work experience|education|"
    r"certifications|projects)\s*:?\s*(.*)$", re.I)
EXP_RE = re.compile(
    r"^[-*\u2022]\s*(?P<title>.+?),\s*(?P<company>.+?)\s*\((?P<start>[^-\u2013\u2014)]+?)\s*[-\u2013\u2014]\s*"
    r"(?P<end>[^)]+?)\)\s*[:\-\u2013\u2014]?\s*(?P<desc>.*)$")
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
DEGREE_PATTERNS = [
    (4, re.compile(r"\b(ph\.?d|doctorate|doctor of)\b", re.I), "PhD"),
    (3, re.compile(r"\b(m\.?sc|m\.?tech|m\.?e\b|mba|master'?s?|m\.?s\b|mca)", re.I), "Master's"),
    (2, re.compile(r"\b(b\.?sc|b\.?tech|b\.?e\b|b\.?com|bca|bachelor'?s?|b\.?s\b|b\.?a\b)", re.I), "Bachelor's"),
    (1, re.compile(r"\b(diploma|associate)", re.I), "Diploma"),
]


def _month_index(text: str) -> int | None:
    t = text.strip().lower()
    if t in ("present", "current", "now", "till date"):
        d = date.today()
        return d.year * 12 + d.month
    m = re.match(r"([a-z]{3})[a-z]*\.?\s+(\d{4})$", t)
    if m and m.group(1) in MONTHS:
        return int(m.group(2)) * 12 + MONTHS[m.group(1)]
    m = re.match(r"(\d{4})$", t)
    if m:
        return int(m.group(1)) * 12 + 1
    return None


def _merge_years(intervals: list[tuple[int, int]]) -> float:
    """Total months across intervals (overlaps counted once) -> years."""
    total, cur_s, cur_e = 0, None, None
    for s, e in sorted(intervals):
        if cur_e is None or s > cur_e:
            if cur_e is not None:
                total += cur_e - cur_s
            cur_s, cur_e = s, e
        else:
            cur_e = max(cur_e, e)
    if cur_e is not None:
        total += cur_e - cur_s
    return round(total / 12, 1)


class ParserAgent(BaseAgent):
    name = "ParserAgent"
    role = "Extract skills, experience and education from each resume into a structured profile."

    def run(self, msg: Message) -> dict:
        resume_dir = Path(msg.payload["resume_dir"])
        files = sorted(p for p in resume_dir.iterdir() if p.suffix.lower() in (".txt", ".md", ".pdf"))
        self.log("start", f"{len(files)} resume files found in {resume_dir}")
        ok = failed = 0
        for i, path in enumerate(files, 1):
            cid = f"C{i:03d}"
            cand = Candidate(candidate_id=cid, source_file=path.name)
            self.memory.add_candidate(cand)
            try:
                text = self._read(path)
                profile, chunks = self.parse(cid, text)
                if not profile.skills and not profile.experience:
                    raise ValueError("no skills or experience could be extracted (unreadable/empty resume)")
                cand.profile, cand.stage = profile, "parsed"
                self.memory.index_candidate(cid, chunks)
                ok += 1
                self.log("parsed", f"{cid} {path.name}: {len(profile.skills)} skills, "
                                   f"{profile.total_years} yrs, degree={profile.highest_degree}, "
                                   f"redacted={profile.redacted_fields or 'nothing'}")
            except Exception as exc:                       # fault tolerance: one bad file never stops the pipeline
                cand.errors.append(f"parse_error: {exc}")
                cand.stage = "rejected_parse"
                failed += 1
                self.log("parse_failed", f"{cid} {path.name}: {exc}")
        return {"parsed": ok, "failed": failed}

    # -------------------------------------------------------------------------
    @staticmethod
    def _read(path: Path) -> str:
        if path.suffix.lower() == ".pdf":
            try:
                from pypdf import PdfReader  # optional dependency
            except ImportError as exc:
                raise RuntimeError("PDF support needs `pip install pypdf`") from exc
            return "\n".join(pg.extract_text() or "" for pg in PdfReader(str(path)).pages)
        return path.read_text(encoding="utf-8", errors="ignore")

    def parse(self, cid: str, text: str) -> tuple[Profile, list[dict]]:
        name_m = re.search(r"^\s*name\s*:\s*(.+)$", text, re.I | re.M)
        email_m = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text)
        first_line = next((l.strip() for l in text.splitlines() if l.strip()), "Unknown")
        name = name_m.group(1).strip() if name_m else first_line[:60]
        email = email_m.group(0).lower() if email_m else ""

        redacted: set[str] = set()
        sections: dict[str, list[str]] = {}
        current = "header"
        for raw in text.splitlines():
            line = raw.rstrip()
            if not line.strip():
                continue
            if PROTECTED_LABEL_RE.match(line):                     # whole-line protected attribute
                redacted.add(PROTECTED_LABEL_RE.match(line).group(1).lower())
                continue
            hit = SECTION_RE.match(line)
            if hit:
                current = hit.group(1).lower()
                rest = hit.group(2).strip()
                if rest:
                    line = rest
                else:
                    continue
            bad = [cat for cat, rx in INGEST_REDACTION.items() if rx.search(line)]
            if bad:                                                # sentence-level protected content
                redacted.update(bad)
                continue
            sections.setdefault(current, []).append(line.strip())

        skills_text = " ".join(sections.get("skills", []) + sections.get("technical skills", []))
        exp_lines = sections.get("experience", []) + sections.get("work experience", [])
        proj_lines = sections.get("projects", [])
        declared = find_skills(skills_text)

        experience, intervals = [], []
        for line in exp_lines:
            m = EXP_RE.match(line)
            if not m:
                continue
            s, e = _month_index(m["start"]), _month_index(m["end"])
            if s is not None and e is not None and e >= s:
                intervals.append((s, e))
            experience.append({"title": m["title"].strip(), "company": m["company"].strip(),
                               "start": m["start"].strip(), "end": m["end"].strip(),
                               "description": m["desc"].strip()})
        total_years = _merge_years(intervals)
        demonstrated = find_skills(" ".join(exp_lines + proj_lines))

        education, level, label = [], 0, DEGREE_NAMES[0]
        for line in sections.get("education", []):
            lv = 0
            for lvl, rx, nm in DEGREE_PATTERNS:
                if rx.search(line):
                    lv = lvl
                    education.append({"degree": nm, "detail": line.lstrip("-*\u2022 ").strip()})
                    break
            if lv > level:
                level, label = lv, DEGREE_NAMES[lv]

        chunks = []
        for sec, lines in sections.items():
            if sec == "header":
                continue
            for ln in lines:
                chunks.append({"text": ln.lstrip("-*\u2022 ").strip(), "section": sec})

        profile = Profile(
            candidate_id=cid, name=name, email=email,
            skills=sorted(declared | demonstrated), declared_skills=sorted(declared),
            demonstrated_skills=sorted(demonstrated), experience=experience,
            total_years=total_years, education=education,
            highest_degree_level=level, highest_degree=label, redacted_fields=sorted(redacted))
        return profile, chunks
