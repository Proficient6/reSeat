"""Independent seating-plan verifier.

Checks a candidate plan against a scenario using only the wire contract
(schemas/input.schema.json and schemas/output.schema.json). This module must
never import backend.optimizer, so a solver bug cannot hide behind shared code.

verify() recomputes violations, preference score and movement from scratch.
apply_verification() turns a real solver result into a VERIFIED or REJECTED one.
It never upgrades a status and never claims that movement is minimal.
"""
import re
from copy import deepcopy

FEASIBLE = {"OPTIMAL", "FEASIBLE"}
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


def _finding(message, *ids):
    """A diagnostic entry. Only IDs that satisfy the schema pattern are listed."""
    related = [i for i in ids if isinstance(i, str) and _ID.fullmatch(i)]
    return {"message": message, "relatedIds": related}


def verify(scenario, assignments, previous_assignments=None):
    """Recompute the facts about a plan.

    scenario: scenario object that already passed schema and reference validation.
    assignments: list of {"guestId", "tableId"}.
    previous_assignments: assignments of the baseline plan, or None for an initial plan.

    Returns {"assignedGuests", "preferenceScore", "movementCount", "violations"}.
    preferenceScore is only meaningful when violations is empty. movementCount is
    None without a baseline. assignedGuests counts distinct guest IDs in the plan.
    """
    guests = {g["id"]: g for g in scenario["guests"]}
    confirmed = {gid: g for gid, g in guests.items() if g["rsvpStatus"] == "CONFIRMED"}
    tables = {t["id"]: t for t in scenario["tables"]}
    violations = []

    # One assignment per guest. The first entry wins for later checks.
    seats = {}
    counts = {}
    for entry in assignments:
        gid = entry["guestId"]
        counts[gid] = counts.get(gid, 0) + 1
        seats.setdefault(gid, entry["tableId"])
    for gid, n in counts.items():
        if n > 1:
            violations.append(_finding(f"Guest {gid} is assigned more than once", gid))

    for gid in seats:
        if gid not in guests:
            violations.append(_finding(f"Unknown guest {gid} is assigned", gid))
        elif gid not in confirmed:
            violations.append(_finding(f"Guest {gid} is assigned but is not confirmed", gid))
    for gid in confirmed:
        if gid not in seats:
            violations.append(_finding(f"Confirmed guest {gid} has no assignment", gid))

    seated = {gid: tid for gid, tid in seats.items() if gid in confirmed}

    by_table = {}
    for gid, tid in seated.items():
        table = tables.get(tid)
        if table is None:
            violations.append(_finding(f"Guest {gid} is assigned to unknown table {tid}", gid, tid))
        elif not table["active"]:
            violations.append(_finding(f"Guest {gid} is assigned to inactive table {tid}", gid, tid))
        else:
            by_table.setdefault(tid, []).append(gid)

    for tid, members in by_table.items():
        table = tables[tid]
        if len(members) > table["capacity"]:
            violations.append(_finding(
                f"Table {tid} exceeds capacity ({len(members)} > {table['capacity']})", tid, *members))
        needing = [g for g in members if confirmed[g]["requiresAccessibleSeat"]]
        if len(needing) > table["accessibleSlots"]:
            violations.append(_finding(
                f"Table {tid} exceeds accessible slots ({len(needing)} > {table['accessibleSlots']})",
                tid, *needing))

    for gid, tid in seated.items():
        lock = confirmed[gid].get("lockedTableId")
        if lock is not None and lock != tid:
            violations.append(_finding(
                f"Guest {gid} must sit at table {lock} but is at {tid}", gid, lock, tid))

    score = 0
    for rule in scenario["constraints"]:
        if not rule["confirmed"]:
            continue
        if rule["type"] == "GROUP_TOGETHER":
            members = [g for g, guest in confirmed.items() if guest.get("groupId") == rule["groupId"]]
        else:
            members = [g for g in rule["guestIds"] if g in confirmed]
        if len(members) < 2:
            continue
        placed = [g for g in members if g in seated]
        if len(placed) < 2:
            continue  # missing guests are already reported above
        together = len({seated[g] for g in placed}) == 1
        satisfied = (not together) if rule["type"] == "SEPARATE" else together
        if satisfied:
            score += rule.get("weight", 0)
        elif rule["hard"]:
            violations.append(_finding(
                f"Hard rule {rule['id']} ({rule['type']}) is not satisfied", rule["id"], *placed))

    for gid, tid in seated.items():
        table = tables.get(tid)
        if table is None:
            continue
        for pref in confirmed[gid]["preferences"]:
            if pref["confirmed"] and pref["tag"] in table["tags"]:
                score += pref["weight"]

    movement = None
    if previous_assignments is not None:
        before = {a["guestId"]: a["tableId"] for a in previous_assignments}
        movement = sum(seats[g] != before[g] for g in seats.keys() & before.keys())

    return {"assignedGuests": len(seats), "preferenceScore": score,
            "movementCount": movement, "violations": violations}


def apply_verification(scenario, result, previous_plan=None):
    """Return a new result carrying the verifier's verdict. The input is not modified.

    result: a Result object. Only source SOLVER can be verified.
    previous_plan: the baseline Plan envelope for REPAIR, or None for INITIAL.
    """
    if result["source"] != "SOLVER":
        raise ValueError("Only results with source SOLVER can be verified")
    updated = deepcopy(result)
    if result["status"] not in FEASIBLE:
        return updated  # nothing to verify, never upgrade a status

    baseline = None
    if previous_plan is not None:
        prior = previous_plan["result"]
        if prior["status"] not in FEASIBLE:
            raise ValueError("The baseline plan is not feasible")
        baseline = prior["assignments"]

    found = verify(scenario, result["assignments"], baseline)
    findings = list(found["violations"])
    reported = result["metrics"]

    if not findings:
        for name in ("assignedGuests", "preferenceScore", "movementCount"):
            value = reported.get(name)
            if value is not None and value != found[name]:
                findings.append(_finding(
                    f"Reported {name} {value} does not match recomputed value {found[name]}"))
        bound = reported.get("movementBound")
        moves = found["movementCount"]
        if bound is not None and moves is not None and moves < bound - 1e-9:
            findings.append(_finding(
                f"Movement count {moves} is below the reported lower bound {bound}"))

    if findings:
        updated.update(status="MODEL_INVALID", verification="REJECTED",
                       assignments=[], verifiedAlternatives=[])
        updated["metrics"].update(
            assignedGuests=0, hardViolations=len(findings), preferenceScore=None,
            movementCount=None, movementBound=None, minimumMovementProven=False)
        updated["diagnostics"] = list(updated["diagnostics"]) + findings
    else:
        updated["verification"] = "VERIFIED"
        updated["metrics"].update(
            assignedGuests=found["assignedGuests"], hardViolations=0,
            preferenceScore=found["preferenceScore"], movementCount=found["movementCount"])
    return updated