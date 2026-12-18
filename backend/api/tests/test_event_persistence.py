"""Handler and store against moto's in-process DynamoDB and S3. No AWS account needed."""
import json

import pytest

pytest.importorskip("moto")  # pip install -r backend/api/requirements-test.txt
import boto3
from moto import mock_aws

from backend.api.contracts import validate
from backend.api.handler import handle
from backend.api.store import EventStore
from backend.api.worker import process

SAVE = "PUT /events/{id}/scenario"
SCENARIO = {
    "groups": [], "constraints": [],
    "guests": [{"id": "A", "name": "Guest A", "rsvpStatus": "CONFIRMED",
                "requiresAccessibleSeat": False, "preferences": []}],
    "tables": [{"id": "T1", "capacity": 2, "accessibleSlots": 0, "active": True,
                "x": 1.5, "y": 2, "tags": []}],
}


@pytest.fixture
def store(monkeypatch):
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        monkeypatch.setenv(name, "testing")
    with mock_aws():
        dynamodb = boto3.client("dynamodb", region_name="us-east-1")
        s3 = boto3.client("s3", region_name="us-east-1")
        dynamodb.create_table(
            TableName="events", BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName": "eventId", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "eventId", "AttributeType": "S"}])
        dynamodb.create_table(
            TableName="jobs", BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName": "jobId", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "jobId", "AttributeType": "S"}])
        dynamodb.create_table(
            TableName="links", BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName": "linkId", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "linkId", "AttributeType": "S"}])
        s3.create_bucket(Bucket="scenarios")
        yield EventStore(dynamodb, s3, "events", "scenarios", "jobs", "links")


def call(store, route, body, event_id=None, owner="owner-1", raw=None):
    request = {"routeKey": route, "headers": {"content-type": "application/json"},
               "body": raw if raw is not None else json.dumps(body),
               "pathParameters": {"id": event_id} if event_id else None,
               "requestContext": {"authorizer": {"jwt": {"claims": {"sub": owner}}}} if owner else {}}
    response = handle(request, store)
    payload = json.loads(response["body"])
    component = ("Plan" if route.startswith("GET /plans") else
                 "SeatingResponse" if route.endswith("/seating") else
                 "AttendeeLink" if route.endswith("/attendee-links") else
                 "Job" if "/optimize" in route or route.startswith("GET /jobs") else "Event")
    validate(component if response["statusCode"] < 300 else "Error", payload)
    return response["statusCode"], payload


def create(store):
    status, event = call(store, "POST /events", {})
    assert status == 201 and event["version"] == 1 and event["ownerId"] == "owner-1"
    return event["eventId"]


def snapshots(store):
    return [o["Key"] for o in store.s3.list_objects_v2(Bucket="scenarios").get("Contents", [])]


def head(store, event_id):
    return store.dynamodb.get_item(TableName="events", Key={"eventId": {"S": event_id}})["Item"]


def stored(store, event_id):
    key = head(store, event_id)["scenarioKey"]["S"]
    return json.loads(store.s3.get_object(Bucket="scenarios", Key=key)["Body"].read())


def save(store, event_id, version, scenario=SCENARIO, **kwargs):
    return call(store, SAVE, {"eventVersion": version, "scenario": scenario}, event_id, **kwargs)


def test_save_increments_version_and_keeps_snapshots_immutable(store):
    event_id = create(store)
    assert save(store, event_id, 1)[1]["version"] == 2
    first = head(store, event_id)["scenarioKey"]["S"]
    renamed = {**SCENARIO, "guests": [{**SCENARIO["guests"][0], "name": "Renamed"}]}
    assert save(store, event_id, 2, renamed)[1]["version"] == 3
    assert stored(store, event_id) == renamed
    old = store.s3.get_object(Bucket="scenarios", Key=first)["Body"].read()
    assert json.loads(old) == SCENARIO


def test_stale_save_conflicts_without_writing(store):
    event_id = create(store)
    save(store, event_id, 1)
    before = snapshots(store)
    status, error = save(store, event_id, 1)
    assert (status, error["code"]) == (409, "VERSION_CONFLICT")
    assert snapshots(store) == before


def test_concurrent_writer_loses_at_the_conditional_update(store):
    event_id = create(store)
    stale = store.get(event_id, "owner-1")
    save(store, event_id, 1)
    winner = head(store, event_id)["scenarioKey"]
    with pytest.raises(Exception) as caught:
        store.save_scenario(stale, 1, SCENARIO)
    assert caught.value.body["code"] == "VERSION_CONFLICT"
    assert head(store, event_id)["scenarioKey"] == winner
    assert snapshots(store) == [winner["S"]]


def test_retried_write_that_already_landed_succeeds(store):
    event_id = create(store)
    real = store.dynamodb.update_item

    def twice(**kwargs):
        real(**kwargs)
        return real(**kwargs)

    store.dynamodb.update_item = twice
    assert save(store, event_id, 1)[1]["version"] == 2


@pytest.mark.parametrize(("owner", "event_id", "status", "code"), [
    (None, None, 401, "UNAUTHORIZED"), ("other", None, 403, "FORBIDDEN"),
    ("auth0|x", None, 403, "FORBIDDEN"), ("owner-1", "event-missing", 404, "NOT_FOUND"),
])
def test_identity_and_lookup(store, owner, event_id, status, code):
    real_id = create(store)
    result = save(store, event_id or real_id, 1, owner=owner)
    assert (result[0], result[1]["code"]) == (status, code)
    assert not snapshots(store)


@pytest.mark.parametrize(("raw", "status"), [
    ("{", 400), ('{"eventVersion": NaN}', 400), ("", 400), ("{}", 422),
])
def test_bad_bodies(store, raw, status):
    event_id = create(store)
    assert call(store, SAVE, None, event_id, raw=raw)[0] == status
    assert not snapshots(store)


def test_invalid_utf8_is_bad_request(store):
    event_id = create(store)
    request = {"routeKey": SAVE, "headers": {"content-type": "application/json"},
               "body": "//4=", "isBase64Encoded": True,
               "pathParameters": {"id": event_id},
               "requestContext": {"authorizer": {"jwt": {"claims": {"sub": "owner-1"}}}}}
    response = handle(request, store)
    assert response["statusCode"] == 400
    assert json.loads(response["body"])["code"] == "INVALID_INPUT"
    assert not snapshots(store)


def test_reference_errors_are_422_with_path(store):
    event_id = create(store)
    broken = {**SCENARIO, "guests": [{**SCENARIO["guests"][0], "lockedTableId": "absent"}]}
    status, error = save(store, event_id, 1, broken)
    assert (status, error["path"]) == (422, "/guests/0/lockedTableId")
    assert not snapshots(store)


def test_storage_failure_is_500_and_leaves_version(store):
    event_id = create(store)
    store.bucket = "absent"
    status, error = save(store, event_id, 1)
    assert (status, error["code"]) == (500, "INTERNAL_ERROR")
    assert head(store, event_id)["version"]["N"] == "1"


def test_400_guest_scenario_round_trips(store):
    event_id = create(store)
    scenario = {**SCENARIO, "guests": [{**SCENARIO["guests"][0], "id": f"G{i}"} for i in range(400)]}
    assert save(store, event_id, 1, scenario)[0] == 200
    assert stored(store, event_id) == scenario


def test_job_is_queued_against_saved_revision_and_poll_is_stable(store):
    event_id = create(store)
    assert save(store, event_id, 1)[0] == 200
    route = "POST /events/{id}/optimize"
    status, job = call(store, route, {"mode": "INITIAL", "eventVersion": 2}, event_id)
    assert status == 202 and job["status"] == "QUEUED"
    assert "planId" not in job
    for _ in range(2):
        assert call(store, "GET /jobs/{id}", None, job["jobId"]) == (200, job)
    item = store.dynamodb.get_item(TableName="jobs", Key={"jobId": {"S": job["jobId"]}})["Item"]
    assert item["scenarioKey"] == head(store, event_id)["scenarioKey"]


def test_job_requires_saved_current_scenario_and_owner(store):
    event_id = create(store)
    route = "POST /events/{id}/optimize"
    request = {"mode": "INITIAL", "eventVersion": 1}
    assert call(store, route, request, event_id)[0] == 422
    save(store, event_id, 1)
    assert call(store, route, request, event_id)[1]["code"] == "VERSION_CONFLICT"
    assert call(store, route, {**request, "eventVersion": 2}, event_id, owner="other")[0] == 403
    _, job = call(store, route, {**request, "eventVersion": 2}, event_id)
    assert call(store, "GET /jobs/{id}", None, job["jobId"], owner="other")[0] == 403
    assert call(store, "GET /jobs/{id}", None, "job-missing")[0] == 404


def test_repair_is_rejected_until_verified_baseline_exists(store):
    event_id = create(store)
    save(store, event_id, 1)
    status, error = call(store, "POST /events/{id}/optimize",
                         {"mode": "REPAIR", "eventVersion": 2, "previousPlanId": "plan-1"}, event_id)
    assert (status, error["code"]) == (422, "INVALID_INPUT")


def _queued(store):
    event_id = create(store)
    save(store, event_id, 1)
    _, job = call(store, "POST /events/{id}/optimize",
                  {"mode": "INITIAL", "eventVersion": 2}, event_id)
    return job


def _solver_result(scenario, previous_plan, options):
    assert scenario == SCENARIO and previous_plan is None
    assert options == {"timeLimitSeconds": 30, "randomSeed": 0}
    return {"source": "SOLVER", "status": "FEASIBLE",
            "assignments": [{"guestId": "A", "tableId": "T1"}],
            "verification": "VERIFIED",  # A solver's own claim must be discarded.
            "metrics": {"assignedGuests": 1, "hardViolations": 0,
                        "preferenceScore": 0, "movementCount": None, "durationMs": 1,
                        "movementBound": None, "minimumMovementProven": False},
            "stages": [], "diagnostics": [], "verifiedAlternatives": []}


def test_worker_claims_snapshot_and_exposes_unverified_immutable_plan(store):
    job = _queued(store)
    assert process(job["jobId"], store, _solver_result)["status"] == "SUCCEEDED"
    status, done = call(store, "GET /jobs/{id}", None, job["jobId"])
    assert status == 200 and done["planId"].startswith("plan-")
    assert done["source"] == "SOLVER" and done["status"] == "SUCCEEDED"
    status, plan = call(store, "GET /plans/{id}", None, done["planId"])
    assert status == 200 and plan["result"]["verification"] == "UNCHECKED"
    assert plan["result"]["metrics"]["hardViolations"] is None
    assert call(store, "GET /plans/{id}", None, done["planId"], owner="other")[0] == 403
    assert process(job["jobId"], store, _solver_result)["claimed"] is False
    assert call(store, "GET /plans/{id}", None, done["planId"]) == (200, plan)


def test_worker_failure_is_service_error_without_plan(store):
    job = _queued(store)
    def unavailable(*args, **kwargs):
        raise NotImplementedError("solver is not available")
    assert process(job["jobId"], store, unavailable)["status"] == "FAILED"
    status, done = call(store, "GET /jobs/{id}", None, job["jobId"])
    assert status == 200 and done["status"] == "FAILED"
    assert done["error"]["code"] == "INTERNAL_ERROR" and "planId" not in done


def test_mock_result_cannot_be_recorded_as_solver_output(store):
    job = _queued(store)
    def mock(*args, **kwargs):
        return {**_solver_result(SCENARIO, None, {"timeLimitSeconds": 30, "randomSeed": 0}),
                "source": "MOCK"}
    assert process(job["jobId"], store, mock)["status"] == "FAILED"
    assert call(store, "GET /jobs/{id}", None, job["jobId"])[1]["status"] == "FAILED"


def test_dispatch_failure_marks_durable_job_failed(store):
    event_id = create(store)
    save(store, event_id, 1)
    def unavailable(job_id):
        raise RuntimeError("state machine unavailable")
    request = {"routeKey": "POST /events/{id}/optimize",
               "headers": {"content-type": "application/json"},
               "body": json.dumps({"mode": "INITIAL", "eventVersion": 2}),
               "pathParameters": {"id": event_id},
               "requestContext": {"authorizer": {"jwt": {"claims": {"sub": "owner-1"}}}}}
    response = handle(request, store, dispatch=unavailable)
    assert response["statusCode"] == 500
    items = store.dynamodb.scan(TableName="jobs")["Items"]
    assert len(items) == 1 and items[0]["status"]["S"] == "FAILED"


def test_organizer_links_verified_identity_to_existing_guest(store):
    event_id = create(store)
    save(store, event_id, 1)
    body = {"attendeeSubject": "attendee-1", "guestId": "A"}
    route = "PUT /events/{id}/attendee-links"
    assert call(store, route, body, event_id, owner="other")[0] == 403
    assert call(store, route, {**body, "guestId": "unknown"}, event_id)[1]["path"] == "/guestId"
    status, link = call(store, route, body, event_id)
    assert status == 200 and link == {"eventId": event_id, **body}
    assert call(store, "GET /events/{id}/seating", None, event_id, owner="attendee-1")[0] == 404
    assert call(store, "GET /events/{id}/seating", None, event_id, owner="stranger")[0] == 403


def test_published_seating_is_full_for_owner_and_one_seat_for_attendee(store):
    event_id = create(store)
    save(store, event_id, 1)
    call(store, "PUT /events/{id}/attendee-links",
         {"attendeeSubject": "attendee-1", "guestId": "A"}, event_id)
    plan_id, job_id = "plan-test", "job-test"
    plan = {"planId": plan_id, "eventId": event_id, "eventVersion": 2,
            "result": {**_solver_result(SCENARIO, None, {"timeLimitSeconds": 30, "randomSeed": 0})}}
    validate("Plan", plan)
    key = f"events/{event_id}/plans/{plan_id}.json"
    store.s3.put_object(Bucket="scenarios", Key=key, Body=json.dumps(plan).encode())
    store.dynamodb.put_item(TableName="jobs", Item={
        "jobId": {"S": job_id}, "ownerId": {"S": "owner-1"}, "planId": {"S": plan_id},
        "planKey": {"S": key}})
    store.dynamodb.update_item(TableName="events", Key={"eventId": {"S": event_id}},
                               UpdateExpression="SET publishedPlanId = :id",
                               ExpressionAttributeValues={":id": {"S": plan_id}})
    route = "GET /events/{id}/seating"
    assert call(store, route, None, event_id)[1] == {"role": "ORGANIZER", "plan": plan}
    assert call(store, route, None, event_id, owner="attendee-1")[1] == {
        "role": "ATTENDEE", "eventId": event_id, "planId": plan_id,
        "eventVersion": 2, "guestId": "A", "tableId": "T1"}
    assert call(store, route, None, event_id, owner="stranger")[0] == 403
    plan["result"]["verification"] = "UNCHECKED"
    plan["result"]["metrics"]["hardViolations"] = None
    store.s3.put_object(Bucket="scenarios", Key=key, Body=json.dumps(plan).encode())
    assert call(store, route, None, event_id, owner="attendee-1")[0] == 404
    plan["result"]["source"] = "MOCK"
    plan["result"]["verification"] = "FIXTURE_CHECKED"
    plan["result"]["metrics"]["hardViolations"] = 0
    plan["result"]["metrics"]["durationMs"] = None
    store.s3.put_object(Bucket="scenarios", Key=key, Body=json.dumps(plan).encode())
    assert call(store, route, None, event_id, owner="attendee-1")[0] == 404
