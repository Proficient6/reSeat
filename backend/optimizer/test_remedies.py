"""Independent checks of the hypothetical drafts produced by the real solver."""
from copy import deepcopy

import pytest

from backend.api.contracts import read_json, validate
from backend.optimizer import solve_with_remedies
from backend.optimizer.test_repair import baseline
from backend.tests.test_contracts import as_map, score_if_valid


@pytest.mark.parametrize("repair", [False, True])
@pytest.mark.parametrize("fixture", ["contradictory-locks", "insufficient-capacity"])
def test_approval_previews(fixture, repair):
    scenario = read_json(f"datasets/fixtures/{fixture}.json")
    original = deepcopy(scenario)
    previous = baseline() if repair else None
    result, previews = solve_with_remedies(scenario, previous)
    assert result["status"] == "INFEASIBLE" and result["assignments"] == []
    assert result["verifiedAlternatives"] == []
    assert len(previews) == (2 if fixture == "contradictory-locks" else 1)
    approvals = result["diagnostics"][1:]
    assert len(approvals) == len(previews)
    for i, (preview, approval) in enumerate(zip(previews, approvals)):
        expected = deepcopy(original)
        if fixture == "contradictory-locks":
            guest = expected["guests"][i]
            assert f"guest {guest['id']}'s lock on table T1" in preview.description
            del guest["lockedTableId"]
        else:
            expected["tables"][0]["capacity"] = 2
            assert "Confirm with the venue" in preview.description
            assert "capacity from 1 to 2" in preview.description
        assert preview.scenario == expected
        assert preview.description in approval["message"]
        assert approval["relatedIds"] == preview.related_ids
        candidate = preview.result
        assert candidate["source"] == "SOLVER" and candidate["status"] in {"FEASIBLE", "OPTIMAL"}
        validate("Plan", {"eventId": "e", "eventVersion": 2, "planId": "trial", "result": candidate})
        seats = as_map(candidate["assignments"])
        assert score_if_valid(expected, seats) == candidate["metrics"]["preferenceScore"]
        if previous:
            old = as_map(previous["result"]["assignments"])
            assert candidate["metrics"]["movementCount"] == sum(seats[g] != old[g] for g in seats.keys() & old.keys())
    assert scenario == original


def test_unworkable_capacity_change_is_omitted():
    scenario = read_json("datasets/fixtures/insufficient-capacity.json")
    scenario["guests"][0]["requiresAccessibleSeat"] = True
    result, previews = solve_with_remedies(scenario)
    assert result["status"] == "INFEASIBLE" and previews == []
    assert len(result["diagnostics"]) == 1
