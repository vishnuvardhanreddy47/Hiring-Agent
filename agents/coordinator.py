"""PIPELINE COORDINATOR - runs the stages in order (sequential pipeline architecture)
and passes each stage's output (the shared candidate pool in memory) to the next.

Responsibilities
  * planning      : builds the stage plan and validates inputs
  * orchestration : Parser -> Matcher -> Ranker -> BiasGuard (reflection loop) -> Scheduler
  * stage gates   : verifies each stage produced usable output before continuing
  * reflection    : if the reviewer flags a rationale, sends it back to the Ranker (max N rounds)
  * persistence   : snapshots shared memory after each stage; writes final reports
"""
from __future__ import annotations
import json, time
from pathlib import Path

from core.memory import SharedMemory
from core.models import Message
from core.runtime import ToolRuntime
from core.llm import LLMClient
from tools.retrieval_plugin import RetrievalPlugin
from tools.calendar_plugin import CalendarPlugin
from .parser_agent import ParserAgent
from .matcher_agent import MatcherAgent
from .ranker_agent import RankerAgent
from .bias_guard_agent import BiasGuardAgent
from .scheduler_agent import SchedulerAgent

NAME = "PipelineCoordinator"
MAX_REVIEW_ROUNDS = 3


class PipelineCoordinator:
    def __init__(self, jd_path: Path, resume_dir: Path, availability_path: Path, out_dir: Path,
                 top_k: int = 5, interviews: int = 5, use_llm: bool = False,
                 use_sk: bool = False, demo_bias: bool = False):
        self.jd_path, self.resume_dir, self.availability_path = Path(jd_path), Path(resume_dir), Path(availability_path)
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.top_k, self.interviews, self.demo_bias = top_k, interviews, demo_bias
        self.stage_results: dict = {}

        self.memory = SharedMemory(persist_path=self.out_dir / "memory_snapshot.json")
        plugins = {"retrieval": RetrievalPlugin(self.memory), "calendar": CalendarPlugin(self.availability_path)}
        self.tools = ToolRuntime(plugins, memory=self.memory, use_sk=use_sk)
        self.llm = LLMClient(enabled=use_llm)
        a = (self.memory, self.tools, self.llm)
        self.parser, self.matcher = ParserAgent(*a), MatcherAgent(*a)
        self.ranker, self.guard, self.scheduler = RankerAgent(*a), BiasGuardAgent(*a), SchedulerAgent(*a)

    # -------------------------------------------------------------------------
    def log(self, action, detail=""):
        self.memory.log(NAME, action, detail)

    def _dispatch(self, agent, stage: str, instruction: str, **payload) -> dict:
        msg = Message(NAME, agent.name, stage, instruction, payload)
        self.log("dispatch", f"-> {agent.name}: {instruction}")
        t = time.time()
        result = agent.run(msg)
        self.stage_results[stage] = result
        self.log("stage_done", f"{stage} finished in {time.time() - t:.2f}s -> {result}")
        self.memory.persist()
        return result

    # -------------------------------------------------------------------------
    def run(self) -> dict:
        # ---- plan + input validation ------------------------------------------
        for p in (self.jd_path, self.resume_dir, self.availability_path):
            if not p.exists():
                raise FileNotFoundError(f"Required input not found: {p}")
        plan = ["1.Parse resumes", "2.Match against JD", "3.Rank + rationale",
                "4.Bias-guard review (loop)", "5.Schedule interviews", "6.Write outputs"]
        self.log("plan", " | ".join(plan) + f" | tools={self.tools.mode} | llm={self.llm.name}")

        # ---- stage 1: parser ------------------------------------------------------
        res = self._dispatch(self.parser, "parse", "Parse every resume into a structured profile",
                             resume_dir=str(self.resume_dir))
        if res["parsed"] == 0:                                           # stage gate
            raise RuntimeError("Parser produced no usable profiles; aborting.")

        # ---- stage 2: matcher -------------------------------------------------------
        self._dispatch(self.matcher, "match", "Score each profile against the JD requirements",
                       jd_text=self.jd_path.read_text(encoding="utf-8"))

        # ---- stage 3: ranker --------------------------------------------------------
        self._dispatch(self.ranker, "rank", "Rank candidates and write one-line rationales",
                       inject_bias_demo=self.demo_bias)

        # ---- stage 4: bias guard with reflection loop --------------------------------
        approved = False
        for rnd in range(1, MAX_REVIEW_ROUNDS + 1):
            report = self.guard.run(Message(NAME, self.guard.name, "review", "Audit ranking for protected attributes",
                                            {"round": rnd}))
            self.memory.persist()
            if report["approved"]:
                approved = True
                break
            flagged = sorted({f["candidate_id"] for f in report["flags"] if f["candidate_id"] != "*"})
            self.log("feedback_loop", f"round {rnd}: returning {flagged} to RankerAgent for revision")
            feedback = {cid: "; ".join(f["message"] for f in report["flags"] if f["candidate_id"] == cid)
                        for cid in flagged}
            self.ranker.revise(flagged, feedback)
        if not approved:                                                  # last-resort containment
            for c in self.memory.ranked():
                if c.review_flags:
                    c.rationale = "Ranked by merit score only; rationale withheld pending human review."
            self.log("escalation", "reviewer still not satisfied -> rationales withheld, human review required")

        # ---- stage 5: scheduler -------------------------------------------------------
        self._dispatch(self.scheduler, "schedule", "Assign interview slots to top candidates",
                       interviews=self.interviews)

        # ---- stage 6: outputs -----------------------------------------------------------
        return self.write_outputs(approved)

    # -------------------------------------------------------------------------
    def write_outputs(self, approved: bool) -> dict:
        m = self.memory
        shortlist = []
        for c in m.ranked()[: self.top_k]:
            shortlist.append({
                "rank": c.rank, "candidate_id": c.candidate_id, "name": c.profile.name,
                "email": c.profile.email, "score": c.total_score, "rationale": c.rationale,
                "interview_slot": c.slot, "schedule_note": c.schedule_note,
                "requirement_breakdown": [
                    {"requirement_id": x.requirement_id, "requirement": x.requirement, "weight": x.weight,
                     "score": x.score, "justification": x.justification, "evidence": x.evidence}
                    for x in c.req_results]})
        rejected = [{"candidate_id": c.candidate_id, "file": c.source_file, "errors": c.errors}
                    for c in m.pool.values() if c.errors]
        final = {"job_title": m.job_title,
                 "requirements": [r.__dict__ for r in m.requirements],
                 "ranked_shortlist": shortlist,
                 "not_shortlisted": [{"rank": c.rank, "candidate_id": c.candidate_id, "name": c.profile.name,
                                      "score": c.total_score, "rationale": c.rationale}
                                     for c in m.ranked()[self.top_k:]],
                 "unprocessed_resumes": rejected,
                 "bias_review": {"approved": approved, "rounds": m.review_history},
                 "run_info": {"tool_mode": self.tools.mode, "llm": self.llm.name,
                              "agents": [a.name for a in (self.parser, self.matcher, self.ranker, self.guard, self.scheduler)]}}
        (self.out_dir / "ranked_shortlist.json").write_text(json.dumps(final, indent=2), encoding="utf-8")
        (self.out_dir / "trace.json").write_text(json.dumps(m.events, indent=2), encoding="utf-8")
        (self.out_dir / "ranked_shortlist.md").write_text(self._markdown(final), encoding="utf-8")
        m.persist()
        return final

    @staticmethod
    def _markdown(f: dict) -> str:
        L = [f"# Ranked shortlist - {f['job_title']}", "",
             "| Rank | Candidate | Score | One-line rationale | Interview slot |", "|---|---|---|---|---|"]
        for s in f["ranked_shortlist"]:
            slot = s["interview_slot"]
            when = (f"{slot['date']} {slot['start']}-{slot['end']} ({slot['interviewer']})" if slot
                    else s["schedule_note"] or "-")
            L.append(f"| {s['rank']} | {s['name']} ({s['candidate_id']}) | {s['score']} | {s['rationale']} | {when} |")
        L += ["", "## Per-candidate score justification (named requirements)"]
        for s in f["ranked_shortlist"]:
            L += ["", f"### #{s['rank']} {s['name']} - {s['score']}/100", "",
                  "| Req | Requirement | Weight | Score | Why | Evidence from resume |", "|---|---|---|---|---|---|"]
            for b in s["requirement_breakdown"]:
                L.append(f"| {b['requirement_id']} | {b['requirement']} | {b['weight']:g} | {b['score']:.2f} | "
                         f"{b['justification']} | {b['evidence']} |")
        L += ["", "## Bias-guard review"]
        for r in f["bias_review"]["rounds"]:
            L.append(f"- Round {r['round']}: {'APPROVED' if r['approved'] else 'FLAGGED'} - checks: {r['checks']}")
            for fl in r["flags"]:
                L.append(f"  - {fl['candidate_id']} [{fl['category']}] {fl['message']}")
        if f["not_shortlisted"]:
            L += ["", "## Ranked but not shortlisted"]
            L += [f"- #{x['rank']} {x['name']} ({x['score']}): {x['rationale']}" for x in f["not_shortlisted"]]
        if f["unprocessed_resumes"]:
            L += ["", "## Resumes that could not be processed"]
            L += [f"- {x['file']}: {'; '.join(x['errors'])}" for x in f["unprocessed_resumes"]]
        return "\n".join(L) + "\n"
