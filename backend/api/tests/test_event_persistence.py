"""Handler and store against moto's in-process DynamoDB and S3. No AWS account needed."""
import json

import pytest

pytest.importorskip("moto")  # pip install -r backend/api/requirements-test.txt
import boto3
from moto import mock_aws

from backend.api.contracts import validate
from backend.api.handler import handle
from backend.api.store import EventStore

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
        s3.create_bucket(Bucket="scenarios")
        yield EventStore(dynamodb, s3, "events", "scenarios", "jobs")


def call(store, route, body, event_id=None, owner="owner-1", raw=None):
    request = {"routeKey": route, "headers": {"content-type": "application/json"},
               "body": raw if raw is not None else json.dumps(body),
               "pathParameters": {"id": event_id} if event_id else None,
               "requestContext": {"authorizer": {"jwt": {"claims": {"sub": owner}}}} if owner else {}}
    response = handle(request, store)
    payload = json.loads(response["body"])
    component = "Job" if "/optimize" in route or route.startswith("GET /jobs") else "Event"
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
