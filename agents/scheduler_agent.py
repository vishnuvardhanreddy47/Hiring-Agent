"""SCHEDULER AGENT - assigns interview slots to the top candidates using the availability tool."""
from __future__ import annotations
from core.models import Message
from .base import BaseAgent


class SchedulerAgent(BaseAgent):
    name = "SchedulerAgent"
    role = "Assign interview slots to the top-ranked candidates from the availability tool."

    @staticmethod
    def _fits(slot: dict, windows: list[dict]) -> bool:
        return any(w["date"] == slot["date"] and w["from"] <= slot["start"] and slot["end"] <= w["to"]
                   for w in windows)

    def run(self, msg: Message) -> dict:
        n = int(msg.payload.get("interviews", 5))
        top = self.memory.ranked()[:n]
        scheduled = waitlisted = 0
        for c in top:                                   # best-ranked candidates pick first
            windows = self.tools.call("calendar", "get_candidate_windows", email=c.profile.email)
            open_slots = self.tools.call("calendar", "list_open_slots")
            self.log("tool_check", f"{c.candidate_id}: {len(windows)} availability windows, {len(open_slots)} open slots")
            chosen = next((s for s in open_slots if self._fits(s, windows)), None)
            if chosen:
                res = self.tools.call("calendar", "book_slot", slot_id=chosen["slot_id"], candidate_id=c.candidate_id)
                if res["ok"]:
                    c.slot, c.stage = chosen, "scheduled"
                    c.schedule_note = "Scheduled at earliest mutually available slot."
                    scheduled += 1
                    self.log("booked", f"{c.candidate_id} rank#{c.rank} -> {chosen['slot_id']} {chosen['date']} {chosen['start']}")
                    continue
            c.stage = "waitlisted"
            c.schedule_note = ("No overlap between candidate availability and interviewer slots - "
                               "request new availability from candidate.")
            waitlisted += 1
            self.log("no_slot", f"{c.candidate_id}: {c.schedule_note}")
        for c in self.memory.ranked()[n:]:
            c.schedule_note = f"Outside top {n}: not scheduled."
        return {"scheduled": scheduled, "waitlisted": waitlisted}
