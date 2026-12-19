"""Exercise the real model against independent fixture checks."""
from copy import deepcopy

import pytest

from backend.api.contracts import read_json
from backend.optimizer import solve
from backend.tests.test_contracts import CASES, as_map, score_if_valid


@pytest.mark.parametrize("case", CASES.values(), ids=CASES.keys())
def test_initial_feasibility_on_catalog(case):
    scenario = read_json(case["scenario"])
    result = solve(scenario)
    if case["expected"] == "FEASIBLE":
        assert result["status"] in {"OPTIMAL", "FEASIBLE"}
        actual = score_if_valid(scenario, as_map(result["assignments"]))
        assert actual == result["metrics"]["preferenceScore"] == case["maxScore"]
    else:
        assert result["status"] == case["expected"]
        assert not result["assignments"]


def test_transitive_togetherness_and_dormant_rules():
    scenario = read_json(CASES["group"]["scenario"])
    first, second = scenario["guests"]
    third = {**first, "id": "C"}
    del third["groupId"]
    scenario["guests"].append(third)
    scenario["tables"][1]["capacity"] = 3
    pair = {"id": "pair", "type": "TOGETHER", "guestIds": [second["id"], "C"],
            "confirmed": True, "hard": True}
    apart = {**pair, "id": "apart", "type": "SEPARATE", "guestIds": [first["id"], "C"]}
    scenario["constraints"].extend([pair, apart])
    assert solve(scenario)["status"] == "INFEASIBLE"
    for change in ({"hard": False, "weight": 1}, {"confirmed": False}):
        variant = deepcopy(scenario)
        variant["constraints"][-1].update(change)
        result = solve(variant)
        assert result["status"] == "FEASIBLE"
        assert score_if_valid(variant, as_map(result["assignments"])) is not None
    third["rsvpStatus"] = "CANCELLED"
    seats = as_map(solve(scenario)["assignments"])
    assert score_if_valid(scenario, seats) is not None


def test_locked_accessible_guests_compete_for_the_same_slot():
    scenario = read_json(CASES["separation"]["scenario"])
    scenario["constraints"] = []
    for table in scenario["tables"]:
        table.update(capacity=2, accessibleSlots=1)
    for guest in scenario["guests"]:
        guest.update(requiresAccessibleSeat=True, lockedTableId="T1")
    assert solve(scenario)["status"] == "INFEASIBLE"
    scenario["guests"][1]["lockedTableId"] = "T2"
    assert score_if_valid(scenario, as_map(solve(scenario)["assignments"])) is not None
    scenario["tables"][0]["active"] = False
    assert solve(scenario)["status"] == "INFEASIBLE"


def test_empty_roster():
    result = solve({"guests": [], "groups": [], "tables": [], "constraints": []})
    assert result["status"] == "FEASIBLE"
    assert result["assignments"] == []
