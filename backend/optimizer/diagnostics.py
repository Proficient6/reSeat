"""Explain a proved infeasible scenario using counts or named CP-SAT assumptions."""
from collections import defaultdict
from time import monotonic

from ortools.sat.python import cp_model

from .model import build_hard_model
from .types import Diagnostic, Scenario


def diagnose(scenario: Scenario, deadline: float) -> list[Diagnostic]:
    """Called only after INFEASIBLE. Return no attribution if diagnosis runs out of time."""
    if monotonic() >= deadline:
        return []
    guests = [g for g in scenario["guests"] if g["rsvpStatus"] == "CONFIRMED"]
    active = [t for t in scenario["tables"] if t["active"]]
    required_access = [g for g in guests if g["requiresAccessibleSeat"]]
    for participants, field, label in (
        (guests, "capacity", "seats"),
        (required_access, "accessibleSlots", "accessible slots"),
    ):
        demand = len(participants)
        available = sum(t[field] for t in active)
        if demand > available:
            return [{
                "message": (f"Confirmed guests require {demand} {label}. "
                            f"Active tables provide {available}. Shortfall: {demand - available}."),
                "relatedIds": list(dict.fromkeys([g["id"] for g in participants] + [t["id"] for t in active])),
            }]

    # Keep the usual occupancy and accessibility model. Reintroduce each lock and
    # named hard rule behind its own assumption; premerging groups or filtering
    # rows by locks here would leave their effects in force even without the rule.
    unlocked = []
    for guest in guests:
        copy = guest.copy()
        copy.pop("lockedTableId", None)
        unlocked.append(copy)
    model, choices, unit_of = build_hard_model({**scenario, "guests": unlocked, "constraints": []})
    facts: dict[int, Diagnostic] = {}

    def assume(message, ids):
        literal = model.new_bool_var(f"requirement_{len(facts)}")
        model.add_assumption(literal)
        facts[literal.index] = {"message": message, "relatedIds": ids}
        return literal

    groups = defaultdict(list)
    number = {t["id"]: i for i, t in enumerate(active)}
    table_of = {}
    for guest in guests:
        gid = guest["id"]
        row = choices[unit_of[gid]]
        table_of[gid] = sum(number[t] * selected for t, selected in row.items())
        if "groupId" in guest:
            groups[guest["groupId"]].append(gid)
        if "lockedTableId" in guest:
            tid = guest["lockedTableId"]
            lock = assume(f"Guest {gid} is locked to table {tid}.", [gid, tid])
            model.add(row.get(tid, 0) == 1).only_enforce_if(lock)

    for rule in scenario["constraints"]:
        if not rule["hard"] or not rule["confirmed"]:
            continue
        rid = rule["id"]
        if rule["type"] == "GROUP_TOGETHER":
            group = rule["groupId"]
            members = groups[group]
            if len(members) < 2:
                continue
            ids = [rid, group, *members]
            message = f"Rule {rid} requires the {len(members)} confirmed members of group {group} at one table."
        else:
            members = rule["guestIds"]
            if any(g not in table_of for g in members):
                continue
            ids = [rid, *members]
            location = "different tables" if rule["type"] == "SEPARATE" else "the same table"
            message = f"Rule {rid} requires guests {members[0]} and {members[1]} at {location}."

        literal = assume(message, ids)
        first = table_of[members[0]]
        for gid in members[1:]:
            other = table_of[gid]
            relation = first != other if rule["type"] == "SEPARATE" else first == other
            model.add(relation).only_enforce_if(literal)

    remaining = deadline - monotonic()
    if remaining <= 0:
        return []
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.max_time_in_seconds = remaining
    if solver.solve(model) != cp_model.INFEASIBLE:
        return []
    core = [facts[i] for i in solver.sufficient_assumptions_for_infeasibility()]
    if not core:
        return [{"message": "Active-table capacity and accessibility cannot accommodate the confirmed roster.",
                 "relatedIds": [t["id"] for t in active]}]
    explanation = " ".join(fact["message"] for fact in core)
    return [{
        "message": f"These requirements conflict under the current table limits. {explanation}",
        "relatedIds": list(dict.fromkeys(key for fact in core for key in fact["relatedIds"])),
    }]
