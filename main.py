#!/usr/bin/env python3
"""Recruitment Screening & Interview Scheduling Pipeline - multi-agent system (CLI entry point)."""
import argparse, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from agents.coordinator import PipelineCoordinator  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jd", default=ROOT / "data" / "job_description.txt")
    ap.add_argument("--resumes", default=ROOT / "data" / "resumes")
    ap.add_argument("--availability", default=ROOT / "data" / "availability.json")
    ap.add_argument("--out", default=ROOT / "output")
    ap.add_argument("--top-k", type=int, default=5, help="size of the ranked shortlist")
    ap.add_argument("--interviews", type=int, default=5, help="how many top candidates get interview slots")
    ap.add_argument("--use-sk", action="store_true", help="invoke tools through Semantic Kernel")
    ap.add_argument("--llm", action="store_true", help="use an LLM (via Semantic Kernel) to write rationales")
    ap.add_argument("--demo-bias", action="store_true",
                    help="simulate a biased rationale to demonstrate the Bias-Guard reflection loop")
    ap.add_argument("--trace", action="store_true", help="print the full agent trace")
    a = ap.parse_args()

    coord = PipelineCoordinator(a.jd, a.resumes, a.availability, a.out, a.top_k, a.interviews,
                                use_llm=a.llm, use_sk=a.use_sk, demo_bias=a.demo_bias)
    final = coord.run()

    print(f"\n=== RANKED SHORTLIST: {final['job_title']} ===")
    for s in final["ranked_shortlist"]:
        slot = s["interview_slot"]
        when = f"{slot['date']} {slot['start']} ({slot['slot_id']})" if slot else "NO SLOT"
        print(f"#{s['rank']} {s['name']:<16} {s['score']:>5}  {when}\n     {s['rationale']}")
    br = final["bias_review"]
    print(f"\nBias-guard: {'APPROVED' if br['approved'] else 'NOT APPROVED'} after {len(br['rounds'])} round(s)")
    for x in final["unprocessed_resumes"]:
        print(f"Skipped {x['file']}: {'; '.join(x['errors'])}")
    if a.trace:
        print("\n--- AGENT TRACE ---")
        for e in coord.memory.events:
            print(f"[{e['t']:>6}s] {e['agent']:<20} {e['action']:<20} {e['detail']}")
    print(f"\nFiles written to {Path(a.out)}: ranked_shortlist.md / .json, trace.json, memory_snapshot.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
