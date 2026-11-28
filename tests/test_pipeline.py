import sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from agents.coordinator import PipelineCoordinator
from core.config import REVIEW_LEXICON


def run(**kw):
    out = tempfile.mkdtemp()
    c = PipelineCoordinator(ROOT / "data/job_description.txt", ROOT / "data/resumes",
                            ROOT / "data/availability.json", out, **kw)
    return c, c.run()


class PipelineTests(unittest.TestCase):
    def test_ranking_and_outputs(self):
        c, f = run()
        scores = [s["score"] for s in f["ranked_shortlist"]]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertEqual(f["ranked_shortlist"][0]["name"], "Aarav Mehta")
        self.assertTrue(all(s["rationale"] for s in f["ranked_shortlist"]))
        self.assertTrue(all(len(s["requirement_breakdown"]) == len(f["requirements"]) for s in f["ranked_shortlist"]))

    def test_corrupt_resume_is_isolated(self):
        _, f = run()
        self.assertEqual(len(f["unprocessed_resumes"]), 1)

    def test_no_double_booking(self):
        _, f = run()
        slots = [s["interview_slot"]["slot_id"] for s in f["ranked_shortlist"] if s["interview_slot"]]
        self.assertEqual(len(slots), len(set(slots)))

    def test_protected_attributes_never_reach_pool(self):
        c, _ = run()
        for cand in c.memory.active():
            blob = " ".join(ch["text"] for ch in c.memory.chunks[cand.candidate_id])
            for rx in REVIEW_LEXICON["marital_family_status"], REVIEW_LEXICON["religion"]:
                self.assertIsNone(rx.search(blob), blob)
            self.assertEqual(set(cand.features_used), {"skills", "experience_years", "education_level"})

    def test_bias_guard_catches_and_fixes(self):
        c, f = run(demo_bias=True)
        rounds = f["bias_review"]["rounds"]
        self.assertFalse(rounds[0]["approved"])
        self.assertTrue(f["bias_review"]["approved"])
        self.assertGreater(len(rounds), 1)


if __name__ == "__main__":
    unittest.main()
