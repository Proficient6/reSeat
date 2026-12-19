"""Warm seating uses confirmed tag preferences and the normal INITIAL/REPAIR API."""
import pytest

from backend.api.contracts import read_json, validate
from backend.optimizer import solve
from backend.tests.test_contracts import as_map, score_if_valid


def warmth_case():
    scenario = read_json("schemas/examples/separation.json")
    scenario["constraints"] = []
    scenario["tables"][1]["tags"] = ["warm"]
    scenario["guests"][0]["preferences"] = [{"tag": "warm", "weight": 8, "confirmed": True}]
    return scenario


def as_plan(result):
    plan = {"eventId": "example", "planId": "prior", "eventVersion": 1, "result": result}
    validate("Plan", plan)
    return plan


def test_initial_warmth_matches_best_feasible_assignment():
    scenario = warmth_case()
    # Either guest can take either seat. Only A requested warmth.
    warm = {"A": "T2", "B": "T1"}
    cool = {"A": "T1", "B": "T2"}
    assert score_if_valid(scenario, warm) == 8
    assert score_if_valid(scenario, cool) == 0
    result = solve(scenario)
    as_plan(result)
    assert result["status"] == "OPTIMAL"
    assert result["stages"] == [{"stage": "PREFERENCE", "status": "OPTIMAL"}]
    assert as_map(result["assignments"]) == warm
    assert result["metrics"]["preferenceScore"] == 8
    assert result["metrics"]["movementCount"] is None


@pytest.mark.parametrize("condition", ["unconfirmed", "locked-to-cool"])
def test_warmth_is_a_confirmed_soft_preference(condition):
    scenario = warmth_case()
    guest = scenario["guests"][0]
    if condition == "unconfirmed":
        guest["preferences"][0]["confirmed"] = False
    else:
        guest["lockedTableId"] = "T1"
    result = solve(scenario)
    assert result["status"] in {"FEASIBLE", "OPTIMAL"}
    assert score_if_valid(scenario, as_map(result["assignments"])) == result["metrics"]["preferenceScore"] == 0


def test_new_arrival_takes_warm_vacancy_and_stays_in_subsequent_repair():
    scenario = warmth_case()
    a, b = scenario["guests"]
    a["rsvpStatus"] = "PENDING"
    b["lockedTableId"] = "T1"
    baseline = as_plan(solve(scenario))
    del b["lockedTableId"]
    a["rsvpStatus"] = "CONFIRMED"
    for _ in range(2):
        result = solve(scenario, baseline)
        assert result["status"] == "OPTIMAL"
        assert as_map(result["assignments"]) == {"A": "T2", "B": "T1"}
        assert result["metrics"]["movementCount"] == 0
        assert result["metrics"]["preferenceScore"] == 8
        baseline = as_plan(result)


def test_higher_confirmed_weight_gets_scarce_warm_seat():
    scenario = warmth_case()
    scenario["guests"][1]["preferences"] = [{"tag": "warm", "weight": 3, "confirmed": True}]
    result = solve(scenario)
    assert result["status"] == "OPTIMAL"
    assert as_map(result["assignments"]) == {"A": "T2", "B": "T1"}
    assert result["metrics"]["preferenceScore"] == 8


def test_vacant_warm_seat_move_requires_explicit_repair_requirement():
    scenario = warmth_case()
    scenario["guests"] = scenario["guests"][:1]
    guest = scenario["guests"][0]
    guest["lockedTableId"] = "T1"
    baseline = as_plan(solve(scenario))
    del guest["lockedTableId"]
    ordinary = solve(scenario, baseline)
    assert as_map(ordinary["assignments"]) == {"A": "T1"}
    assert ordinary["metrics"]["movementCount"] == 0
    guest["lockedTableId"] = "T2"
    requested = solve(scenario, baseline)
    assert as_map(requested["assignments"]) == {"A": "T2"}
    assert requested["metrics"]["movementCount"] == requested["metrics"]["movementBound"] == 1
    assert requested["metrics"]["preferenceScore"] == 8
