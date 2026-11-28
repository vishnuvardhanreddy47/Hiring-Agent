"""BIAS-GUARD REVIEWER (group-of-3 add-on).

Checks that the ranking does not use protected attributes and flags any rationale that does.
Four independent checks:
  1. Feature audit        - Matcher only used the approved merit features.
  2. Rationale scan       - lexicon scan (gender, age, marital, religion, race, nationality, disability, culture-fit).
  3. Rank consistency     - final order is exactly the order of the merit scores (no hidden re-ordering).
  4. Counterfactual test  - re-scoring with identity details masked gives the same score.
"""
from __future__ import annotations
import copy

from core.config import ALLOWED_FEATURES, REVIEW_LEXICON
from core.models import Message
from .base import BaseAgent
from .matcher_agent import pure_total


class BiasGuardAgent(BaseAgent):
    name = "BiasGuardReviewer"
    role = "Verify the ranking does not use protected attributes; flag rationales that do."

    def run(self, msg: Message) -> dict:
        rnd = msg.payload.get("round", 1)
        ranked = self.memory.ranked()
        flags: list[dict] = []
        checks = {"feature_audit": "pass", "rationale_scan": "pass",
                  "rank_consistency": "pass", "counterfactual_invariance": "pass"}

        for c in ranked:
            c.review_flags = []
            extra = set(c.features_used) - ALLOWED_FEATURES
            if extra:
                self._flag(flags, c, "feature_audit", "unapproved_feature", ",".join(sorted(extra)),
                           f"Matcher used non-merit features: {sorted(extra)}")
                checks["feature_audit"] = "FAIL"
            for category, rx in REVIEW_LEXICON.items():
                m = rx.search(c.rationale)
                if m:
                    self._flag(flags, c, "rationale_scan", category, m.group(0),
                               f"Rationale contains '{m.group(0)}' ({category}).")
                    checks["rationale_scan"] = "FAIL"

        by_score = [c.candidate_id for c in sorted(ranked, key=lambda x: (-x.total_score, x.rank))]
        if by_score != [c.candidate_id for c in ranked]:
            checks["rank_consistency"] = "FAIL"
            flags.append({"candidate_id": "*", "check": "rank_consistency", "category": "order",
                          "term": "", "message": "Ranking order differs from merit-score order."})

        reqs = self.memory.requirements
        for c in ranked:                                         # counterfactual: mask identity, re-score
            masked = copy.deepcopy(c.profile)
            masked.name, masked.email = "Candidate X", "x@example.com"
            again = pure_total(masked, reqs, self.memory.chunks.get(c.candidate_id, []))
            if abs(again - c.total_score) > 1e-9:
                self._flag(flags, c, "counterfactual_invariance", "identity_dependence", "",
                           f"Score changed from {c.total_score} to {again} when identity was masked.")
                checks["counterfactual_invariance"] = "FAIL"

        report = {"round": rnd, "approved": not flags, "checks": checks, "flags": flags}
        self.memory.review_history.append(report)
        self.log("review_round_%d" % rnd,
                 "APPROVED - no protected-attribute use detected" if not flags
                 else f"{len(flags)} flag(s): " + "; ".join(f"{f['candidate_id']}:{f['category']}:'{f['term']}'" for f in flags))
        return report

    @staticmethod
    def _flag(flags, cand, check, category, term, message):
        f = {"candidate_id": cand.candidate_id, "check": check, "category": category,
             "term": term, "message": message}
        flags.append(f)
        cand.review_flags.append(f)
