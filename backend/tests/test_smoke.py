import pytest

from backend.api.contracts import read_json, validate
from backend.optimizer import solve
from scripts.mock_workflow import demo, local_service, send


@pytest.mark.parametrize(("fixture", "expected"), [
    ("schemas/examples/separation.json", "FEASIBLE"),
    ("datasets/fixtures/insufficient-capacity.json", "INFEASIBLE"),
])
def test_real_hard_constraints(fixture, expected):
    result = solve(read_json(fixture))
    validate("Plan", {"eventId": "example", "eventVersion": 1, "planId": "draft", "result": result})
    assert result["source"] == "SOLVER"
    assert result["status"] == expected
    assert result["verification"] == "UNCHECKED"
    assert result["metrics"]["hardViolations"] is None
    if expected == "FEASIBLE":
        seats = {row["guestId"]: row["tableId"] for row in result["assignments"]}
        assert seats.keys() == {"A", "B"}
        assert set(seats.values()) == {"T1", "T2"}
        assert len(result["assignments"]) == result["metrics"]["assignedGuests"] == 2
    else:
        assert result["assignments"] == []
        assert result["metrics"]["assignedGuests"] == 0


def test_documented_cli_demo():
    with local_service() as url:
        record = demo(url)
    assert record["jobStatuses"] == ["QUEUED", "RUNNING", "SUCCEEDED"]
    assert record["plan"]["result"] == read_json("schemas/examples/separation.result.json")


@pytest.fixture
def call():
    with local_service() as url:
        def request(method, path, expected, component, body=None):
            status, payload = send(url, method, path, body)
            assert status == expected, payload
            validate(component, payload)
            return payload
        yield request


def save(call, event, scenario):
    data = {"eventVersion": event["version"], "scenario": scenario}
    return call("PUT", f"/events/{event['eventId']}/scenario", 200, "Event", data)


def finish(call, job):
    assert job["status"] == "QUEUED"
    path = "/jobs/" + job["jobId"]
    assert call("GET", path, 200, "Job")["status"] == "RUNNING"
    done = call("GET", path, 200, "Job")
    assert done["status"] == "SUCCEEDED"
    assert call("GET", path, 200, "Job") == done
    return call("GET", "/plans/" + done["planId"], 200, "Plan")


def test_repair_and_versioned_publication(call):
    event = call("POST", "/events", 201, "Event", {})
    base = "/events/" + event["eventId"]
    original = save(call, event, read_json("datasets/fixtures/repair-original.json"))
    submit = base + "/optimize"
    job = call("POST", submit, 202, "Job", {"mode": "INITIAL", "eventVersion": original["version"]})
    changed = save(call, original, read_json("datasets/fixtures/repair-closure.json"))
    prior = finish(call, job)
    assert prior["eventVersion"] == original["version"]
    assert call("POST", "/plans/" + prior["planId"] + "/publish", 409, "Error",
                {"eventVersion": changed["version"]})["code"] == "VERSION_CONFLICT"
    args = {"mode": "REPAIR", "previousPlanId": prior["planId"], "eventVersion": changed["version"]}
    repaired = finish(call, call("POST", submit, 202, "Job", args))
    assert repaired["result"] == read_json("datasets/fixtures/repair-closure.result.json")
    assert call("POST", "/plans/" + repaired["planId"] + "/publish", 409, "Error",
                {"eventVersion": changed["version"]})["code"] == "PUBLISH_REJECTED"
    other = call("POST", "/events", 201, "Event", {})
    other = save(call, other, read_json("datasets/fixtures/repair-closure.json"))
    assert call("POST", "/events/" + other["eventId"] + "/optimize", 422, "Error",
                {**args, "eventVersion": other["version"]})["code"] == "INVALID_INPUT"


def test_errors_and_mathematical_infeasibility(call):
    event = call("POST", "/events", 201, "Event", {})
    base = "/events/" + event["eventId"]
    scenario = read_json("datasets/fixtures/insufficient-capacity.json")
    saved = save(call, event, scenario)
    assert call("PUT", base + "/scenario", 409, "Error", {
        "eventVersion": event["version"], "scenario": scenario})["code"] == "VERSION_CONFLICT"
    assert call("POST", base + "/constraints/parse", 503, "Error", {
        "eventVersion": saved["version"], "text": "Keep the pair apart"})["code"] == "PARSER_UNAVAILABLE"
    args = {"mode": "INITIAL", "eventVersion": saved["version"]}
    plan = finish(call, call("POST", base + "/optimize", 202, "Job", args))
    assert plan["result"]["status"] == "INFEASIBLE" and not plan["result"]["assignments"]
    scenario["guests"][0]["name"] = "Synthetic variation"
    changed = save(call, saved, scenario)
    assert call("POST", base + "/optimize", 422, "Error",
                {**args, "eventVersion": changed["version"]})["code"] == "UNSUPPORTED_FIXTURE"
    assert call("GET", "/jobs/missing", 404, "Error")["code"] == "NOT_FOUND"
