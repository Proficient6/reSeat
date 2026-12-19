"""Hard seating constraints for a schema- and reference-validated scenario."""
from collections import defaultdict

from ortools.sat.python import cp_model

from .types import Guest, Scenario


def _seating_units(guests, rules):
    """Connected components of the confirmed mandatory togetherness rules."""
    groups = defaultdict(list)
    for guest in guests.values():
        if "groupId" in guest:
            groups[guest["groupId"]].append(guest["id"])

    neighbors = defaultdict(list)
    apart = []
    for rule in rules:
        if not (rule["confirmed"] and rule["hard"]):
            continue
        if rule["type"] == "GROUP_TOGETHER":
            members = groups[rule["groupId"]]
        else:
            members = rule["guestIds"]
            if any(member not in guests for member in members):
                continue  # Pair rules are dormant when a participant is absent.
        if rule["type"] == "SEPARATE":
            apart.append(tuple(members))
        else:
            for member in members[1:]:
                neighbors[members[0]].append(member)
                neighbors[member].append(members[0])

    units: list[list[Guest]] = []
    unit_of: dict[str, int] = {}
    for guest_id in guests:
        if guest_id in unit_of:
            continue
        index = len(units)
        pending = [guest_id]
        unit_of[guest_id] = index
        unit = []
        while pending:
            current = pending.pop()
            unit.append(guests[current])
            for other in neighbors[current]:
                if other not in unit_of:
                    unit_of[other] = index
                    pending.append(other)
        units.append(unit)
    return units, unit_of, apart


def build_hard_model(scenario: Scenario):
    guests = {g["id"]: g for g in scenario["guests"] if g["rsvpStatus"] == "CONFIRMED"}
    tables = [t for t in scenario["tables"] if t["active"]]
    model = cp_model.CpModel()
    required_slots = sum(g["requiresAccessibleSeat"] for g in guests.values())
    if (len(guests) > sum(t["capacity"] for t in tables)
            or required_slots > sum(t["accessibleSlots"] for t in tables)):
        model.add_bool_or([])  # Aggregate shortage already proves a contradiction.
        return model, [], {}

    units, unit_of, apart = _seating_units(guests, scenario["constraints"])
    choices = []
    occupancy = defaultdict(list)
    accessible = defaultdict(list)
    for index, unit in enumerate(units):
        locks = {g["lockedTableId"] for g in unit if "lockedTableId" in g}
        slots = sum(g["requiresAccessibleSeat"] for g in unit)
        row = {}
        for table in tables:
            tid = table["id"]
            if len(unit) > table["capacity"] or slots > table["accessibleSlots"]:
                continue
            if locks and locks != {tid}:
                continue
            selected = model.new_bool_var(f"unit{index}_{tid}")
            row[tid] = selected
            occupancy[tid].append(len(unit) * selected)
            if slots:
                accessible[tid].append(slots * selected)
        # An empty row (e.g. a lock on a closed table) is a contradiction.
        model.add_exactly_one(row.values())
        choices.append(row)

    for table in tables:
        tid = table["id"]
        # A bound above the population adds no restriction.
        if table["capacity"] < len(guests):
            model.add(sum(occupancy[tid]) <= table["capacity"])
        if accessible[tid] and table["accessibleSlots"] < min(table["capacity"], len(guests)):
            model.add(sum(accessible[tid]) <= table["accessibleSlots"])

    conflicts = {tuple(sorted((unit_of[a], unit_of[b]))) for a, b in apart}
    for left, right in sorted(conflicts):
        if left == right:
            model.add_bool_or([])  # A unit must be both together and apart.
            break
        for tid in sorted(choices[left].keys() & choices[right].keys()):
            model.add_at_most_one(choices[left][tid], choices[right][tid])
    return model, choices, unit_of
