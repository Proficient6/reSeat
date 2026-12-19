"""Real repair runs compared with independent tiny-case checks."""
from itertools import product

import pytest

from backend.api.contracts import read_json, validate
from backend.optimizer import solve, solver as implementation
from backend.tests.test_contracts import as_map, score_if_valid


def baseline():
    result = read_json("datasets/fixtures/repair-original.result.json")
    return {"eventId": "e", "eventVersion": 1, "planId": "prior", "result": result}


def repair(scenario):
    result = solve(scenario, baseline())
    validate("Plan", {"eventId": "e", "eventVersion": 2, "planId": "draft", "result": result})
    return result


@pytest.mark.parametrize(("fixture", "minimum"), [("repair-closure", 2), ("rsvp-change", 0)])
def test_proved_fixture_repair(fixture, minimum):
    scenario = read_json(f"datasets/fixtures/{fixture}.json")
    result = repair(scenario)
    seats = as_map(result["assignments"])
    old = as_map(baseline()["result"]["assignments"])
    assert score_if_valid(scenario, seats) == result["metrics"]["preferenceScore"] == 0
    assert sum(old[g] != seats[g] for g in old.keys() & seats.keys()) == minimum
    assert result["metrics"]["movementBound"] == result["metrics"]["movementCount"] == minimum
    assert result["metrics"]["minimumMovementProven"]
    assert result["status"] == "OPTIMAL" and result["verification"] == "UNCHECKED"
    assert result["stages"] == [{"stage": name, "status": "OPTIMAL"} for name in ("MOVEMENT", "PREFERENCE")]


def test_preferences_break_ties_after_movement():
    scenario = read_json("datasets/fixtures/rsvp-change.json")
    tables = [table["id"] for table in scenario["tables"]]
    scenario["tables"][2]["tags"] = ["warm"]
    scenario["groups"] = [{"id": "G", "name": "Family"}]
    for guest in scenario["guests"]:
        if guest["id"] in {"C", "D", "E"}:
            guest["groupId"] = "G"
        # B could earn 100 points by moving. New arrival E can earn 4 for free.
        if guest["id"] in {"B", "E"}:
            weight = 100 if guest["id"] == "B" else 4
            guest["preferences"] = [{"tag": "warm", "weight": weight, "confirmed": True}]
    scenario["constraints"] = [
        {"id": "family", "type": "GROUP_TOGETHER", "groupId": "G", "weight": 9},
        {"id": "apart", "type": "SEPARATE", "guestIds": ["B", "E"], "weight": 3},
        {"id": "pair", "type": "TOGETHER", "guestIds": ["B", "E"], "weight": 2},
    ]
    for rule in scenario["constraints"]:
        rule.update(hard=False, confirmed=True)
    guests = [g["id"] for g in scenario["guests"] if g["rsvpStatus"] == "CONFIRMED"]
    old = as_map(baseline()["result"]["assignments"])
    candidates = []
    for assignment in product(tables, repeat=len(guests)):
        seats = dict(zip(guests, assignment))
        reward = score_if_valid(scenario, seats)
        if reward is not None:
            moves = sum(old[g] != seats[g] for g in old.keys() & seats.keys())
            candidates.append((moves, -reward))
    result = repair(scenario)
    metrics = result["metrics"]
    assert min(candidates) == (metrics["movementCount"], -metrics["preferenceScore"]) == (0, -7)
    assert result["status"] == "OPTIMAL"
    seats = as_map(result["assignments"])
    assert seats["E"] == "T3" and seats["B"] == "T1"
    assert score_if_valid(scenario, seats) == 7

    # Make the three-person group achievable at zero moves; award its weight once.
    scenario["tables"][1]["capacity"] = 3
    result = repair(scenario)
    assert result["metrics"]["movementCount"] == 0
    assert result["metrics"]["preferenceScore"] == 12
    assert score_if_valid(scenario, as_map(result["assignments"])) == 12


def test_unresolved_preference_stage_keeps_movement_incumbent(monkeypatch):
    search = implementation._search

    def stop_second(model, solver, deadline, stages, name):
        if name == "PREFERENCE":
            stages.append({"stage": name, "status": "UNKNOWN"})
            return "UNKNOWN"
        return search(model, solver, deadline, stages, name)

    monkeypatch.setattr(implementation, "_search", stop_second)
    scenario = read_json("datasets/fixtures/repair-closure.json")
    result = repair(scenario)
    assert result["status"] == "FEASIBLE" and result["metrics"]["minimumMovementProven"]
    assert result["metrics"]["movementCount"] == 2
    assert score_if_valid(scenario, as_map(result["assignments"])) == result["metrics"]["preferenceScore"]


def test_deadline_expires_before_search(monkeypatch):
    times = iter([0, 31, 31])
    monkeypatch.setattr(implementation, "monotonic", lambda: next(times))
    result = repair(read_json("datasets/fixtures/repair-closure.json"))
    assert result["status"] == "UNKNOWN" and result["stages"] == []
    assert not result["assignments"] and not result["metrics"]["minimumMovementProven"]
    assert result["metrics"]["movementBound"] is None
    assert result["metrics"]["movementCount"] is None


def test_optimal_preferences_alone_cannot_prove_minimum_moves(monkeypatch):
    # Simulate incomplete movement evidence while using actual feasible assignments.
    search = implementation._search

    def incomplete_movement(model, solver, deadline, stages, name):
        status = search(model, solver, deadline, stages, name)
        if name == "MOVEMENT":
            assert status == "OPTIMAL"
            stages[-1]["status"] = "FEASIBLE"
            return "FEASIBLE"
        return status

    monkeypatch.setattr(implementation, "_search", incomplete_movement)
    monkeypatch.setattr(implementation.cp_model.CpSolver, "best_objective_bound", property(lambda self: 0.0))
    result = repair(read_json("datasets/fixtures/repair-closure.json"))
    assert result["stages"][-1] == {"stage": "PREFERENCE", "status": "OPTIMAL"}
    assert result["status"] == "FEASIBLE"
    assert result["metrics"]["movementCount"] == 2 and result["metrics"]["movementBound"] == 0
    assert not result["metrics"]["minimumMovementProven"]


def test_repair_can_be_infeasible():
    result = repair(read_json("datasets/fixtures/insufficient-capacity.json"))
    assert result["status"] == "INFEASIBLE"
    assert not result["assignments"] and result["metrics"]["preferenceScore"] is None
