"""Counterfactual witnesses are checked without relying on CP-SAT tie order."""
from copy import deepcopy

import pytest

from backend.api.contracts import read_json, validate
from backend.optimizer import explain_move, explanations, solve
from backend.tests.test_contracts import as_map, score_if_valid


def plan(result, version):
    record = {"eventId": "example", "planId": f"p{version}", "eventVersion": version, "result": result}
    validate("Plan", record)
    return record


def previous_at_t1(scenario):
    before = deepcopy(scenario)
    before["constraints"] = []
    for table in before["tables"]:
        table["active"] = table["id"] == "T1"
    before["tables"][0]["capacity"] = len(before["guests"])
    return plan(solve(before), 1)


def test_companion_closure_and_one_seat_shortfall():
    scenario = read_json("datasets/fixtures/accessibility-companion.json")
    before = deepcopy(scenario)
    for table in before["tables"]:
        table["active"] = table["id"] == "T1"
    previous = plan(solve(before), 1)
    assert as_map(previous["result"]["assignments"]) == {"A": "T1", "B": "T1"}
    repaired = plan(solve(scenario, previous), 2)
    result = repaired["result"]
    assert as_map(result["assignments"]) == {"A": "T2", "B": "T2"}
    assert score_if_valid(scenario, as_map(result["assignments"])) == 0
    assert result["metrics"]["movementCount"] == result["metrics"]["movementBound"] == 2
    for guest in ("A", "B"):
        why = explain_move(scenario, previous, repaired, guest)
        assert why.conclusion == "MUST_MOVE_AT_MINIMUM" and why.counterfactual_status == "INFEASIBLE"
        assert "T1 is unavailable" in why.message
    # T2 and T3 now each have one seat and one accessible slot.
    scenario["tables"][1]["capacity"] = 1
    assert solve(scenario, previous)["status"] == "INFEASIBLE"


def test_either_a_or_b_can_move():
    scenario = read_json("schemas/examples/separation.json")
    previous = previous_at_t1(scenario)
    repaired = plan(solve(scenario, previous), 2)
    result = repaired["result"]
    assert result["status"] == "OPTIMAL"
    assert result["metrics"]["movementCount"] == result["metrics"]["movementBound"] == 1
    chosen = as_map(result["assignments"])
    moved, = [g for g in chosen if chosen[g] != "T1"]
    snapshot = deepcopy((scenario, previous, repaired))
    why = explain_move(scenario, previous, repaired, moved)
    assert why.conclusion == "CAN_STAY" and why.minimum_moves == 1
    alternate = as_map(why.alternative_assignments)
    assert alternate[moved] == "T1" and set(alternate.values()) == {"T1", "T2"}
    assert chosen != alternate and score_if_valid(scenario, alternate) == why.alternative_score == 0
    assert (scenario, previous, repaired) == snapshot


def test_optional_at_minimum_can_have_preference_cost():
    scenario = read_json("schemas/examples/separation.json")
    scenario["tables"][1]["tags"] = ["warm"]
    scenario["guests"][0]["preferences"] = [{"tag": "warm", "weight": 8, "confirmed": True}]
    previous = previous_at_t1(scenario)
    repaired = plan(solve(scenario, previous), 2)
    assert repaired["result"]["metrics"]["preferenceScore"] == 8
    why = explain_move(scenario, previous, repaired, "A")
    assert why.conclusion == "CAN_STAY" and why.counterfactual_status == "OPTIMAL"
    assert score_if_valid(scenario, as_map(why.alternative_assignments)) == why.alternative_score == 0
    assert "8 preference points" in why.message


@pytest.mark.parametrize("which_plan", ["baseline", "repair"])
def test_explanation_rejects_two_tables_for_one_guest(which_plan):
    scenario = read_json("schemas/examples/separation.json")
    previous = previous_at_t1(scenario)
    repaired = plan(solve(scenario, previous), 2)
    supplied = previous if which_plan == "baseline" else repaired
    assignments = supplied["result"]["assignments"]
    first = assignments[0]
    other_table = "T2" if first["tableId"] == "T1" else "T1"
    assignments.insert(0, {**first, "tableId": other_table})
    validate("Plan", supplied)
    with pytest.raises(ValueError, match="Duplicate guest"):
        explain_move(scenario, previous, repaired, "A")


def test_forced_at_minimum_even_when_old_table_is_open():
    scenario = read_json("schemas/examples/separation.json")
    scenario["guests"].append({**scenario["guests"][1], "id": "C"})
    scenario["constraints"][0].update(type="TOGETHER", guestIds=["B", "C"])
    for table in scenario["tables"]:
        table["capacity"] = 2
    previous = previous_at_t1(scenario)
    repaired = plan(solve(scenario, previous), 2)
    why = explain_move(scenario, previous, repaired, "A")
    assert why.minimum_moves == 1 and why.conclusion == "MUST_MOVE_AT_MINIMUM"
    assert why.counterfactual_status == "INFEASIBLE"
    # A can stay if both B and C move; the proof is specific to one move.
    assert score_if_valid(scenario, {"A": "T1", "B": "T2", "C": "T2"}) == 0


def test_unresolved_and_inapplicable_cases(monkeypatch):
    scenario = read_json("schemas/examples/separation.json")
    previous = previous_at_t1(scenario)
    repaired = plan(solve(scenario, previous), 2)
    chosen = as_map(repaired["result"]["assignments"])
    moved, = [g for g in chosen if chosen[g] == "T2"]
    stayed, = [g for g in chosen if chosen[g] == "T1"]
    assert explain_move(scenario, previous, repaired, stayed).conclusion == "UNCHANGED"
    assert explain_move(scenario, previous, repaired, "other").conclusion == "NOT_RETAINED"
    monkeypatch.setattr(explanations, "_search", lambda *args: "UNKNOWN")
    why = explain_move(scenario, previous, repaired, moved)
    assert why.conclusion == "UNRESOLVED" and why.counterfactual_status == "UNKNOWN"
    assert why.alternative_assignments is None
    repaired["result"]["metrics"]["minimumMovementProven"] = False
    repaired["result"]["status"] = "FEASIBLE"
    assert explain_move(scenario, previous, repaired, moved).counterfactual_status is None
    previous["eventId"] = "different"
    with pytest.raises(ValueError, match="same event"):
        explain_move(scenario, previous, repaired, moved)
