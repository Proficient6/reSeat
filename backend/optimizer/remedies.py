"""Local what-if scenarios for organizer review. All edits are made on copies."""
from copy import deepcopy
from dataclasses import dataclass

from .types import Result, Scenario


@dataclass
class RemedyPreview:
    """Hand the trial snapshot and its candidate to the verifier before persistence."""
    description: str
    related_ids: list[str]
    scenario: Scenario
    result: Result


def proposed_edits(scenario: Scenario):
    """Yield independent, single-edit trials for seat shortages or clashing locks."""
    guests = scenario["guests"]
    confirmed = {g["id"]: g for g in guests if g["rsvpStatus"] == "CONFIRMED"}
    active = [t for t in scenario["tables"] if t["active"]]
    shortage = len(confirmed) - sum(t["capacity"] for t in active)
    if shortage > 0:
        # Releasing a lock cannot create a missing seat. Test a physical capacity
        # change only; an ordinary seat adds no accessible slots.
        for index, table in enumerate(scenario["tables"]):
            if table["active"]:
                trial = deepcopy(scenario)
                capacity = table["capacity"] + shortage
                trial["tables"][index]["capacity"] = capacity
                tid = table["id"]
                description = (f"Confirm with the venue that table {tid} can seat {capacity}, "
                               f"then approve changing its capacity from {table['capacity']} to {capacity}.")
                yield description, [tid], trial
        return

    locks = {}
    for rule in scenario["constraints"]:
        if rule["hard"] and rule["confirmed"] and rule["type"] == "SEPARATE":
            a, b = rule["guestIds"]
            if a in confirmed and b in confirmed:
                table = confirmed[a].get("lockedTableId")
                if table is not None and table == confirmed[b].get("lockedTableId"):
                    for guest in (a, b):
                        locks.setdefault(guest, []).append(rule["id"])
    for index, guest in enumerate(guests):
        gid = guest["id"]
        if gid in locks:
            trial = deepcopy(scenario)
            tid = trial["guests"][index].pop("lockedTableId")
            description = f"Approve releasing guest {gid}'s lock on table {tid}."
            yield description, [gid, tid, *locks[gid]], trial
