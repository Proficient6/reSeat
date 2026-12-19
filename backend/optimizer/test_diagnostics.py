"""Conflict explanations through the public solve() entry point."""
from copy import deepcopy

import pytest

from backend.api.contracts import read_json, validate
from backend.optimizer import diagnostics, solve
from backend.optimizer.test_repair import baseline


@pytest.mark.parametrize("repair", [False, True])
@pytest.mark.parametrize("case", ["contradictory-locks", "insufficient-capacity"])
def test_fixture_explanation(case, repair):
    scenario = read_json(f"datasets/fixtures/{case}.json")
    original = deepcopy(scenario)
    result = solve(scenario, baseline() if repair else None)
    validate("Plan", {"planId": "p", "eventId": "e", "eventVersion": 2, "result": result})
    assert scenario == original
    assert result["status"] == "INFEASIBLE"
    assert result["assignments"] == [] and result["verifiedAlternatives"] == []
    reason = result["diagnostics"][0]
    if case == "contradictory-locks":
        assert set(reason["relatedIds"]) == {"R1", "A", "B", "T1"}
        for text in ("A is locked to table T1", "B is locked to table T1",
                     "R1 requires guests A and B at different tables"):
            assert text in reason["message"]
    else:
        assert set(reason["relatedIds"]) == {"A", "B", "T1"}
        assert "require 2 seats" in reason["message"]
        assert "provide 1" in reason["message"] and "Shortfall: 1" in reason["message"]


@pytest.mark.parametrize("removed", ["A", "B", "R1"])
def test_each_lock_conflict_member_matters(removed):
    scenario = read_json("datasets/fixtures/contradictory-locks.json")
    if removed == "R1":
        scenario["constraints"][0]["confirmed"] = False
    else:
        guest = next(g for g in scenario["guests"] if g["id"] == removed)
        del guest["lockedTableId"]
    result = solve(scenario)
    assert result["status"] == "FEASIBLE" and not result["diagnostics"]


def test_transitive_conflict_reports_only_participating_rules():
    scenario = read_json("datasets/fixtures/group.json")
    a, b = [g["id"] for g in scenario["guests"]]
    scenario["guests"].append({**scenario["guests"][0], "id": "C"})
    del scenario["guests"][-1]["groupId"]
    scenario["tables"][1]["capacity"] = 3
    together = {"type": "TOGETHER", "guestIds": [b, "C"], "id": "link", "confirmed": True, "hard": True}
    apart = {**together, "type": "SEPARATE", "guestIds": [a, "C"], "id": "apart"}
    scenario["constraints"].extend([together, apart, {**apart, "id": "inactive", "confirmed": False},
                                    {**apart, "id": "soft", "hard": False, "weight": 1}])
    result = solve(scenario)
    assert result["status"] == "INFEASIBLE"
    reason, = result["diagnostics"]
    assert set(reason["relatedIds"]) == {"R1", "G1", a, b, "C", "link", "apart"}


def test_accessibility_shortfall_uses_active_tables_and_confirmed_guests():
    scenario = read_json("datasets/fixtures/accessibility.json")
    for guest in scenario["guests"]:
        guest["requiresAccessibleSeat"] = True
    scenario["guests"].append({**scenario["guests"][0], "id": "pending", "rsvpStatus": "PENDING"})
    scenario["tables"].append({**scenario["tables"][1], "id": "closed", "active": False})
    result = solve(scenario)
    reason, = result["diagnostics"]
    assert "require 2 accessible slots" in reason["message"] and "provide 1" in reason["message"]
    assert "closed" not in reason["relatedIds"] and "pending" not in reason["relatedIds"]


def test_one_extra_seat_resolves_capacity_fixture():
    scenario = read_json("datasets/fixtures/insufficient-capacity.json")
    scenario["tables"][0]["capacity"] += 1
    result = solve(scenario)
    assert result["status"] == "FEASIBLE" and len(result["assignments"]) == 2
    assert result["diagnostics"] == []


def test_no_core_attribution_when_diagnostic_budget_expires(monkeypatch):
    times = iter([0, float("inf")])
    monkeypatch.setattr(diagnostics, "monotonic", lambda: next(times))
    result = solve(read_json("datasets/fixtures/contradictory-locks.json"))
    assert result["status"] == "INFEASIBLE" and result["diagnostics"] == []
