"""Tests for the independent verifier.

Fixture checks use the shared catalog. Mutation checks break known-good plans.
Hand-built scenarios cover each hard rule, scoring and movement on their own.
"""
from copy import deepcopy
from itertools import product

import pytest

from backend.api.contracts import read_json, validate
from backend.verifier import apply_verification, verify

CASES = {case["id"]: case for case in read_json("datasets/fixtures/catalog.json")}
FEASIBLE = [key for key, case in CASES.items() if case["expected"] == "FEASIBLE"]
INFEASIBLE = [key for key, case in CASES.items() if case["expected"] == "INFEASIBLE"]


# ---------- builders ----------

def guest(gid, **extra):
    return {"id": gid, "name": f"Guest {gid}", "rsvpStatus": "CONFIRMED",
            "requiresAccessibleSeat": False, "preferences": [], **extra}


def table(tid, capacity=2, slots=0, active=True, tags=()):
    return {"id": tid, "capacity": capacity, "accessibleSlots": slots, "active": active,
            "x": 0, "y": 0, "tags": list(tags)}


def rule(rid, kind, guest_ids=None, hard=True, weight=None, confirmed=True, group_id=None):
    out = {"id": rid, "type": kind, "hard": hard, "confirmed": confirmed}
    if guest_ids is not None:
        out["guestIds"] = guest_ids
    if group_id is not None:
        out["groupId"] = group_id
    if weight is not None:
        out["weight"] = weight
    return out


def scenario(guests, tables, constraints=(), groups=()):
    return {"groups": list(groups), "guests": list(guests), "tables": list(tables),
            "constraints": list(constraints)}


def seat(**placements):
    return [{"guestId": g, "tableId": t} for g, t in placements.items()]


def base():
    return scenario([guest("A"), guest("B"), guest("C")], [table("T1"), table("T2")])


def violation_messages(sc, plan, previous=None):
    return [v["message"] for v in verify(sc, plan, previous)["violations"]]


def solver_result(assignments, status="FEASIBLE", **metrics):
    merged = {"assignedGuests": len(assignments), "hardViolations": None, "preferenceScore": None,
              "movementCount": None, "durationMs": 5, "movementBound": None,
              "minimumMovementProven": False}
    merged.update(metrics)
    return {"source": "SOLVER", "status": status, "assignments": assignments,
            "verification": "UNCHECKED", "metrics": merged, "stages": [],
            "diagnostics": [], "verifiedAlternatives": []}


def envelope(result, plan_id="p0"):
    return {"planId": plan_id, "eventId": "e", "eventVersion": 1, "result": result}


def check_plan(result):
    validate("Plan", envelope(result, "p"))


# ---------- shared fixtures ----------

def fixture_assignments(case):
    return read_json(case["result"])["assignments"] if "result" in case else case["witness"]


def baseline_of(case):
    prev = case.get("previous")
    return read_json(CASES[prev]["result"])["assignments"] if prev else None


def every_plan(sc):
    guests = [g["id"] for g in sc["guests"] if g["rsvpStatus"] == "CONFIRMED"]
    tables = [t["id"] for t in sc["tables"]]
    assert len(guests) <= 5 and len(tables) <= 3, "exhaustive check is for tiny fixtures only"
    for choice in product(tables, repeat=len(guests)):
        yield [{"guestId": g, "tableId": t} for g, t in zip(guests, choice)]


@pytest.mark.parametrize("key", FEASIBLE)
def test_fixture_plans_pass_with_expected_facts(key):
    case = CASES[key]
    found = verify(read_json(case["scenario"]), fixture_assignments(case), baseline_of(case))
    assert found["violations"] == []
    assert found["preferenceScore"] == case["maxScore"]
    assert found["movementCount"] == case.get("minMoves")


@pytest.mark.parametrize("key", FEASIBLE)
def test_best_valid_plan_matches_catalog(key):
    case = CASES[key]
    sc, base_plan = read_json(case["scenario"]), baseline_of(case)
    best = None
    for plan in every_plan(sc):
        found = verify(sc, plan, base_plan)
        if found["violations"]:
            continue
        pair = (found["movementCount"] or 0, -found["preferenceScore"])
        best = pair if best is None else min(best, pair)
    assert best == (case.get("minMoves", 0), -case["maxScore"])


@pytest.mark.parametrize("key", INFEASIBLE)
def test_every_plan_of_infeasible_fixture_is_rejected(key):
    sc = read_json(CASES[key]["scenario"])
    assert all(verify(sc, plan)["violations"] for plan in every_plan(sc))


@pytest.mark.parametrize("key", FEASIBLE)
def test_mutated_fixture_plans_are_rejected(key):
    case = CASES[key]
    sc, plan, base_plan = read_json(case["scenario"]), fixture_assignments(case), baseline_of(case)
    mutants = [plan + [{"guestId": "GHOST", "tableId": plan[0]["tableId"]}]]
    for i, entry in enumerate(plan):
        mutants.append(plan[:i] + plan[i + 1:])
        mutants.append(plan + [{"guestId": entry["guestId"], "tableId": "NOPE"}])
        mutants.append(plan[:i] + [{"guestId": entry["guestId"], "tableId": "NOPE"}] + plan[i + 1:])
    for mutant in mutants:
        assert verify(sc, mutant, base_plan)["violations"]


# ---------- each hard rule ----------

def sc_pending():
    return scenario([guest("A"), guest("B"), guest("C"), guest("D", rsvpStatus="PENDING")],
                    [table("T1"), table("T2")])


def sc_cancelled():
    return scenario([guest("A"), guest("B"), guest("C"), guest("D", rsvpStatus="CANCELLED")],
                    [table("T1"), table("T2")])


def sc_inactive():
    return scenario([guest("A"), guest("B"), guest("C")],
                    [table("T1"), table("T2"), table("T3", active=False)])


def sc_access():
    return scenario([guest("A", requiresAccessibleSeat=True), guest("B", requiresAccessibleSeat=True),
                     guest("C")], [table("T1", slots=1), table("T2", slots=1)])


def sc_lock():
    return scenario([guest("A", lockedTableId="T2"), guest("B"), guest("C")],
                    [table("T1"), table("T2")])


def sc_separate():
    return scenario([guest("A"), guest("B"), guest("C")], [table("T1"), table("T2")],
                    [rule("R1", "SEPARATE", ["A", "B"])])


def sc_together():
    return scenario([guest("A"), guest("B"), guest("C")], [table("T1"), table("T2")],
                    [rule("R1", "TOGETHER", ["A", "B"])])


def sc_group():
    groups = [{"id": "G1", "name": "Family"}]
    return scenario([guest("A", groupId="G1"), guest("B", groupId="G1"), guest("C", groupId="G1")],
                    [table("T1", capacity=3), table("T2", capacity=3)],
                    [rule("R1", "GROUP_TOGETHER", hard=True, group_id="G1")], groups)


HARD_CASES = [
    ("missing", base, seat(A="T1", B="T1"), "Confirmed guest C has no assignment"),
    ("duplicate", base, seat(A="T1", B="T1", C="T2") + seat(A="T2"), "Guest A is assigned more than once"),
    ("same-table-twice", base, seat(A="T1", B="T1", C="T2") + seat(A="T1"), "Guest A is assigned more than once"),
    ("unknown-guest", base, seat(A="T1", B="T1", C="T2", GHOST="T2"), "Unknown guest GHOST is assigned"),
    ("pending-assigned", sc_pending, seat(A="T1", B="T1", C="T2", D="T2"), "Guest D is assigned but is not confirmed"),
    ("cancelled-assigned", sc_cancelled, seat(A="T1", B="T1", C="T2", D="T2"), "Guest D is assigned but is not confirmed"),
    ("unknown-table", base, seat(A="T1", B="T1", C="T9"), "Guest C is assigned to unknown table T9"),
    ("inactive-table", sc_inactive, seat(A="T1", B="T1", C="T3"), "Guest C is assigned to inactive table T3"),
    ("capacity", base, seat(A="T1", B="T1", C="T1"), "Table T1 exceeds capacity (3 > 2)"),
    ("accessible-slots", sc_access, seat(A="T1", B="T1", C="T2"), "Table T1 exceeds accessible slots (2 > 1)"),
    ("locked-seat", sc_lock, seat(A="T1", B="T1", C="T2"), "Guest A must sit at table T2 but is at T1"),
    ("hard-separate", sc_separate, seat(A="T1", B="T1", C="T2"), "Hard rule R1 (SEPARATE) is not satisfied"),
    ("hard-together", sc_together, seat(A="T1", B="T2", C="T2"), "Hard rule R1 (TOGETHER) is not satisfied"),
    ("hard-group", sc_group, seat(A="T1", B="T1", C="T2"), "Hard rule R1 (GROUP_TOGETHER) is not satisfied"),
]


@pytest.mark.parametrize(("name", "build", "plan", "message"), HARD_CASES, ids=[c[0] for c in HARD_CASES])
def test_each_hard_violation_is_reported(name, build, plan, message):
    assert message in violation_messages(build(), plan)


@pytest.mark.parametrize(("name", "build", "plan"), [
    ("cancelled-guest-may-be-absent", sc_cancelled, seat(A="T1", B="T1", C="T2")),
    ("pending-guest-may-be-absent", sc_pending, seat(A="T1", B="T1", C="T2")),
    ("separate-ok", sc_separate, seat(A="T1", B="T2", C="T2")),
    ("together-ok", sc_together, seat(A="T2", B="T2", C="T1")),
    ("group-ok", sc_group, seat(A="T1", B="T1", C="T1")),
    ("lock-ok", sc_lock, seat(A="T2", B="T1", C="T1")),
    ("access-ok", sc_access, seat(A="T1", B="T2", C="T2")),
], ids=["cancelled-absent", "pending-absent", "separate", "together", "group", "lock", "access"])
def test_valid_plans_have_no_violations(name, build, plan):
    assert verify(build(), plan)["violations"] == []


def test_related_ids_follow_schema_pattern():
    found = verify(base(), seat(A="T1", B="T1", C="T2", **{"bad id!": "T2"}))["violations"]
    assert found
    for item in found:
        assert all(" " not in i and "!" not in i for i in item["relatedIds"])


# ---------- rules, scoring, movement ----------

def test_soft_rules_score_when_satisfied_and_never_violate():
    sc = scenario([guest("A"), guest("B"), guest("C")], [table("T1"), table("T2")],
                  [rule("R1", "TOGETHER", ["A", "B"], hard=False, weight=5),
                   rule("R2", "SEPARATE", ["A", "C"], hard=False, weight=3)])
    good = verify(sc, seat(A="T1", B="T1", C="T2"))
    assert good["violations"] == [] and good["preferenceScore"] == 8
    bad = verify(sc, seat(A="T1", B="T2", C="T1"))
    assert bad["violations"] == [] and bad["preferenceScore"] == 0


def test_unconfirmed_rules_are_ignored():
    sc = scenario([guest("A"), guest("B")], [table("T1"), table("T2")],
                  [rule("R1", "SEPARATE", ["A", "B"], confirmed=False),
                   rule("R2", "TOGETHER", ["A", "B"], hard=False, weight=9, confirmed=False)])
    found = verify(sc, seat(A="T1", B="T1"))
    assert found["violations"] == [] and found["preferenceScore"] == 0


def test_rule_with_fewer_than_two_confirmed_participants_is_skipped():
    sc = scenario([guest("A"), guest("B", rsvpStatus="CANCELLED")], [table("T1"), table("T2")],
                  [rule("R1", "TOGETHER", ["A", "B"], hard=False, weight=7)])
    found = verify(sc, seat(A="T1"))
    assert found["violations"] == [] and found["preferenceScore"] == 0


def test_group_rule_counts_only_confirmed_members():
    groups = [{"id": "G1", "name": "Family"}]
    sc = scenario([guest("A", groupId="G1"), guest("B", groupId="G1"),
                   guest("C", groupId="G1", rsvpStatus="CANCELLED")],
                  [table("T1"), table("T2")],
                  [rule("R1", "GROUP_TOGETHER", hard=False, weight=4, group_id="G1")], groups)
    found = verify(sc, seat(A="T2", B="T2"))
    assert found["violations"] == [] and found["preferenceScore"] == 4


def test_confirmed_tag_preferences_score_by_table_tags():
    prefs = [{"tag": "quiet", "weight": 4, "confirmed": True},
             {"tag": "stage", "weight": 6, "confirmed": False}]
    sc = scenario([guest("A", preferences=prefs)], [table("T1", tags=["quiet", "stage"]), table("T2")])
    assert verify(sc, seat(A="T1"))["preferenceScore"] == 4
    assert verify(sc, seat(A="T2"))["preferenceScore"] == 0


def test_movement_counts_only_guests_present_in_both_plans():
    before = seat(A="T1", B="T1", C="T2", D="T2")
    sc = scenario([guest("A"), guest("B"), guest("C"), guest("E")],
                  [table("T1", capacity=3), table("T2", capacity=3)])
    found = verify(sc, seat(A="T1", B="T2", C="T2", E="T1"), before)
    assert found["movementCount"] == 1
    assert verify(sc, seat(A="T1", B="T2", C="T2", E="T1"))["movementCount"] is None


# ---------- apply_verification ----------

def test_valid_plan_becomes_verified_and_input_is_untouched():
    result = solver_result(seat(A="T1", B="T2", C="T2"))
    snapshot = deepcopy(result)
    out = apply_verification(base_with_rule(), result)
    assert result == snapshot and out is not result
    assert out["verification"] == "VERIFIED" and out["status"] == "FEASIBLE"
    assert out["metrics"]["hardViolations"] == 0
    assert out["metrics"]["preferenceScore"] == 0 and out["metrics"]["movementCount"] is None
    check_plan(out)


def base_with_rule():
    return sc_separate()


def test_invalid_plan_is_rejected_with_findings_and_no_seating():
    out = apply_verification(sc_separate(), solver_result(seat(A="T1", B="T1", C="T2")))
    assert out["status"] == "MODEL_INVALID" and out["verification"] == "REJECTED"
    assert out["assignments"] == [] and out["verifiedAlternatives"] == []
    metrics = out["metrics"]
    assert metrics["hardViolations"] >= 1 and metrics["assignedGuests"] == 0
    assert metrics["preferenceScore"] is None and metrics["movementCount"] is None
    assert metrics["movementBound"] is None and metrics["minimumMovementProven"] is False
    assert any("R1" in d["message"] for d in out["diagnostics"])
    check_plan(out)


def soft_together():
    return scenario([guest("A"), guest("B"), guest("C")], [table("T1"), table("T2")],
                    [rule("R1", "TOGETHER", ["A", "B"], hard=False, weight=5)])


def test_reported_score_must_match_recomputed_score():
    plan = seat(A="T1", B="T1", C="T2")
    assert apply_verification(soft_together(), solver_result(plan, preferenceScore=5))["verification"] == "VERIFIED"
    wrong = apply_verification(soft_together(), solver_result(plan, preferenceScore=4))
    assert wrong["verification"] == "REJECTED" and wrong["status"] == "MODEL_INVALID"
    filled = apply_verification(soft_together(), solver_result(plan))
    assert filled["verification"] == "VERIFIED" and filled["metrics"]["preferenceScore"] == 5


def test_reported_assigned_guests_must_match():
    out = apply_verification(sc_separate(), solver_result(seat(A="T1", B="T2", C="T2"), assignedGuests=2))
    assert out["verification"] == "REJECTED"


def repair_baseline():
    return envelope(solver_result(seat(A="T1", B="T2", C="T2")))


def test_repair_recomputes_movement_from_baseline():
    plan = seat(A="T1", B="T2", C="T1")
    ok = apply_verification(sc_separate(), solver_result(plan, movementCount=1), repair_baseline())
    assert ok["verification"] == "VERIFIED" and ok["metrics"]["movementCount"] == 1
    filled = apply_verification(sc_separate(), solver_result(plan), repair_baseline())
    assert filled["metrics"]["movementCount"] == 1
    wrong = apply_verification(sc_separate(), solver_result(plan, movementCount=2), repair_baseline())
    assert wrong["verification"] == "REJECTED"
    check_plan(ok)


def test_initial_result_cannot_report_movement():
    out = apply_verification(sc_separate(), solver_result(seat(A="T1", B="T2", C="T2"), movementCount=0))
    assert out["verification"] == "REJECTED"


def test_movement_below_reported_bound_is_rejected_and_proof_flags_are_not_touched():
    plan = seat(A="T1", B="T2", C="T1")
    bad = apply_verification(sc_separate(), solver_result(plan, movementBound=2.0), repair_baseline())
    assert bad["verification"] == "REJECTED"
    good = apply_verification(sc_separate(), solver_result(plan, movementBound=1.0), repair_baseline())
    assert good["verification"] == "VERIFIED"
    assert good["metrics"]["movementBound"] == 1.0 and good["metrics"]["minimumMovementProven"] is False


def test_optimal_status_is_preserved_when_valid():
    result = solver_result(seat(A="T1", B="T2", C="T2"), status="OPTIMAL")
    result["stages"] = [{"stage": "PREFERENCE", "status": "OPTIMAL"}]
    out = apply_verification(sc_separate(), result)
    assert out["status"] == "OPTIMAL" and out["verification"] == "VERIFIED"
    check_plan(out)


def test_mock_results_cannot_be_verified():
    result = solver_result(seat(A="T1", B="T2", C="T2"))
    result["source"] = "MOCK"
    with pytest.raises(ValueError):
        apply_verification(sc_separate(), result)


@pytest.mark.parametrize("status", ["UNKNOWN", "INFEASIBLE", "MODEL_INVALID"])
def test_non_feasible_results_are_returned_unchanged(status):
    result = solver_result([], status=status, assignedGuests=0)
    out = apply_verification(sc_separate(), result)
    assert out == result and out is not result


def test_infeasible_baseline_is_an_error():
    prior = envelope(solver_result([], status="INFEASIBLE", assignedGuests=0))
    with pytest.raises(ValueError):
        apply_verification(sc_separate(), solver_result(seat(A="T1", B="T2", C="T2")), prior)