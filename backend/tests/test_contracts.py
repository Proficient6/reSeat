"""Contract checks and exhaustive fixture-only oracles for at most five guests."""
from copy import deepcopy
from itertools import product

import pytest
from jsonschema import Draft202012Validator
from openapi_spec_validator import validate as validate_spec

from backend.api.contracts import ApiError, OPENAPI, SCHEMAS, read_json, validate, validate_references

CASES = {case["id"]: case for case in read_json("datasets/fixtures/catalog.json")}


def test_contract_documents():
    for name in ("input.schema.json", "output.schema.json"):
        Draft202012Validator.check_schema(read_json(SCHEMAS / name))
    validate_spec(OPENAPI, base_uri=(SCHEMAS / "openapi.yaml").as_uri())


def score_if_valid(scenario, seats):
    guests = {g["id"]: g for g in scenario["guests"] if g["rsvpStatus"] == "CONFIRMED"}
    tables = {t["id"]: t for t in scenario["tables"] if t["active"]}
    if seats.keys() != guests.keys() or not set(seats.values()) <= tables.keys():
        return None
    for tid, table in tables.items():
        seated = [guests[g] for g, t in seats.items() if t == tid]
        if len(seated) > table["capacity"] or sum(g["requiresAccessibleSeat"] for g in seated) > table["accessibleSlots"]:
            return None
    score = 0
    for gid, guest in guests.items():
        if guest.get("lockedTableId", seats[gid]) != seats[gid]:
            return None
        score += sum(p["weight"] for p in guest["preferences"]
                     if p["confirmed"] and p["tag"] in tables[seats[gid]]["tags"])
    for rule in scenario["constraints"]:
        if not rule["confirmed"]:
            continue
        if rule["type"] == "GROUP_TOGETHER":
            ids = [gid for gid, g in guests.items() if g.get("groupId") == rule["groupId"]]
        else:
            ids = [gid for gid in rule["guestIds"] if gid in guests]
        if len(ids) < 2:
            continue
        together = len({seats[g] for g in ids}) == 1
        satisfied = not together if rule["type"] == "SEPARATE" else together
        if rule["hard"] and not satisfied:
            return None
        if satisfied:
            score += rule.get("weight", 0)
    return score


def as_map(assignments):
    seats = {a["guestId"]: a["tableId"] for a in assignments}
    assert len(seats) == len(assignments), "duplicate guest"
    return seats


@pytest.mark.parametrize("key", CASES)
def test_synthetic_fixture(key):
    case = CASES[key]
    scenario = read_json(case["scenario"])
    validate("Scenario", scenario)
    validate_references(scenario)
    result = read_json(case["result"]) if "result" in case else None
    if result:
        validate("Plan", {"eventId": "example", "planId": "example", "eventVersion": 2, "result": result})
        assert result["status"] == case["expected"]
        assert result["source"] == "MOCK"
    baseline = {}
    if "previous" in case:
        baseline = as_map(read_json(CASES[case["previous"]]["result"])["assignments"])

    def objectives(seats):
        score = score_if_valid(scenario, seats)
        if score is not None:
            moves = sum(seats[g] != baseline[g] for g in seats.keys() & baseline.keys())
            return moves, -score  # lexicographic minimum

    guest_ids = [g["id"] for g in scenario["guests"] if g["rsvpStatus"] == "CONFIRMED"]
    table_ids = [t["id"] for t in scenario["tables"]]
    assert len(guest_ids) <= 5 and len(table_ids) <= 3, "fixture oracle is for tiny cases only"
    candidates = (objectives(dict(zip(guest_ids, choice))) for choice in product(table_ids, repeat=len(guest_ids)))
    best = min((pair for pair in candidates if pair is not None), default=None)
    if case["expected"] == "INFEASIBLE":
        assert best is None
        if result:
            assert result["assignments"] == []
        return
    expected = (case.get("minMoves", 0), -case["maxScore"])
    witness = as_map(result["assignments"] if result else case["witness"])
    assert objectives(witness) == best == expected
    if result:
        assert result["verification"] == "FIXTURE_CHECKED"
        assert result["metrics"]["assignedGuests"] == len(witness)
        assert result["metrics"]["hardViolations"] == 0
        assert result["metrics"]["movementCount"] == case.get("minMoves")
        assert result["metrics"]["preferenceScore"] == case["maxScore"]


@pytest.mark.parametrize(("entity", "field", "value"), [
    ("guests", "id", "B"), ("guests", "groupId", "absent"), ("guests", "lockedTableId", "absent"),
    ("tables", "accessibleSlots", 2), ("constraints", "guestIds", ["A", "absent"]),
])
def test_invalid_references(entity, field, value):
    scenario = read_json(CASES["separation"]["scenario"])
    scenario[entity][0][field] = value
    with pytest.raises(ApiError, match="Duplicate|Unknown|exceed"):
        validate_references(scenario)


@pytest.mark.parametrize("update", [
    {"mode": "REPAIR"}, {"previousPlanId": "old"}, {"options": {"timeLimitSeconds": 121}},
    {"options": {"randomSeed": -1}}, {"options": {"workers": 256}}, {"event_version": 1}
])
def test_request_rejects_invalid_options_or_mode(update):
    with pytest.raises(ApiError):
        validate("OptimizationRequest", {"mode": "INITIAL", "eventVersion": 1, **update})


@pytest.mark.parametrize("status", ["UNKNOWN", "INFEASIBLE", "MODEL_INVALID"])
def test_unresolved_status_forbids_assignments(status):
    result = read_json(CASES["separation"]["result"])
    result["status"] = status
    with pytest.raises(ApiError):
        validate("Plan", {"eventId": "e", "eventVersion": 1, "planId": "p", "result": result})


def test_rules_and_proposals():
    rule = read_json(CASES["separation"]["scenario"])["constraints"][0]
    for changes in ({"guestIds": ["A", "A"]}, {"weight": 3}, {"hard": False}, {"groupId": "g"}):
        scenario = read_json(CASES["separation"]["scenario"])
        scenario["constraints"] = [{**rule, **changes}]
        with pytest.raises(ApiError):
            validate("Scenario", scenario)
    proposal = {"suggestions": [deepcopy(rule)], "warnings": []}
    with pytest.raises(ApiError):
        validate("ParseResponse", proposal)
    proposal["suggestions"][0]["confirmed"] = False
    validate("ParseResponse", proposal)


def test_rejected_real_candidate_has_findings_and_no_seating():
    result = read_json(CASES["insufficient-capacity"]["result"])
    result.update(source="SOLVER", status="MODEL_INVALID", verification="REJECTED")
    result["metrics"].update(durationMs=1, hardViolations=2)
    plan = {"planId": "p", "eventId": "e", "eventVersion": 1, "result": result}
    validate("Plan", plan)
    result["status"] = "FEASIBLE"
    with pytest.raises(ApiError):
        validate("Plan", plan)


def test_solver_status_requires_evidence_for_optimal():
    result = read_json(CASES["separation"]["result"])
    plan = {"planId": "p", "eventId": "e", "eventVersion": 1, "result": result}
    result["status"] = "OPTIMAL"
    with pytest.raises(ApiError):
        validate("Plan", plan)
    result.update(source="SOLVER", verification="VERIFIED")
    result["metrics"]["durationMs"] = 1
    with pytest.raises(ApiError):
        validate("Plan", plan)
    result["stages"] = [{"stage": "PREFERENCE", "status": "OPTIMAL"}]
    validate("Plan", plan)
