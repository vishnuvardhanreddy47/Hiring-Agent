"""Availability / calendar tool used by the Scheduler Agent (stateful: remembers bookings)."""
from __future__ import annotations
import json
from pathlib import Path
from typing import Annotated
from core.sk_compat import kernel_function


class CalendarPlugin:
    def __init__(self, availability_path: Path):
        data = json.loads(Path(availability_path).read_text(encoding="utf-8"))
        self.slots = {s["slot_id"]: s for s in data["interviewer_slots"]}
        self.windows = {k.lower(): v for k, v in data.get("candidate_availability", {}).items()}
        self.bookings: dict[str, str] = {}

    @kernel_function(name="list_open_slots", description="List interviewer slots that are not yet booked.")
    def list_open_slots(self) -> str:
        open_slots = [s for sid, s in self.slots.items() if sid not in self.bookings]
        return json.dumps(sorted(open_slots, key=lambda s: (s["date"], s["start"])))

    @kernel_function(name="get_candidate_windows", description="Get the time windows a candidate is available.")
    def get_candidate_windows(self, email: Annotated[str, "Candidate e-mail address"]) -> str:
        return json.dumps(self.windows.get(email.lower(), []))

    @kernel_function(name="book_slot", description="Book an interviewer slot for a candidate.")
    def book_slot(self,
                  slot_id: Annotated[str, "Slot id, e.g. S01"],
                  candidate_id: Annotated[str, "Candidate id, e.g. C001"]) -> str:
        if slot_id not in self.slots:
            return json.dumps({"ok": False, "error": f"unknown slot {slot_id}"})
        if slot_id in self.bookings:
            return json.dumps({"ok": False, "error": f"slot {slot_id} already booked"})
        self.bookings[slot_id] = candidate_id
        return json.dumps({"ok": True, "slot": self.slots[slot_id]})
