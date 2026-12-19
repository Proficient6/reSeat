"""API Gateway HTTP API (payload 2.0) adapter. JWTs are verified by the gateway authorizer."""
import base64
import json
import logging
import os
import re
from functools import lru_cache

from .contracts import ApiError, validate, validate_references
from .store import EventStore

LOG = logging.getLogger(__name__)
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
MAX_BODY_BYTES = 4_000_000


def _owner(request, claim):
    try:
        claims = request["requestContext"]["authorizer"]["jwt"]["claims"]
        owner = claims[claim]
    except (KeyError, TypeError):
        raise ApiError(401, "UNAUTHORIZED", "Authentication required") from None
    if not isinstance(owner, str) or not ID.fullmatch(owner):
        raise ApiError(403, "FORBIDDEN", "Identity cannot be used as an owner ID")
    return owner


def _reject_constant(value):
    raise ValueError(value)


def _body(request):
    headers = {k.lower(): v for k, v in (request.get("headers") or {}).items()}
    if headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise ApiError(400, "INVALID_INPUT", "Expected application/json")
    try:
        raw = request.get("body") or ""
        data = base64.b64decode(raw, validate=True) if request.get("isBase64Encoded") else raw.encode()
        if not 0 < len(data) <= MAX_BODY_BYTES:
            raise ApiError(400, "INVALID_INPUT", "Expected a JSON body of at most 4 MB")
        return json.loads(data.decode("utf-8"), parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        raise ApiError(400, "INVALID_INPUT", "Malformed JSON") from None


def handle(request, store, owner_claim="sub", dispatch=None):
    try:
        owner = _owner(request, owner_claim)
        route = request.get("routeKey")
        if route == "POST /events":
            validate("CreateEvent", _body(request))
            status, payload = 201, store.create(owner)
        elif route == "PUT /events/{id}/attendee-links":
            event_id = (request.get("pathParameters") or {}).get("id", "")
            if not ID.fullmatch(event_id):
                raise ApiError(404, "NOT_FOUND", "Unknown resource")
            body = _body(request)
            validate("AttendeeLinkRequest", body)
            status, payload = 200, store.link_attendee(
                event_id, owner, body["attendeeSubject"], body["guestId"])
        elif route == "GET /events/{id}/seating":
            event_id = (request.get("pathParameters") or {}).get("id", "")
            if not ID.fullmatch(event_id):
                raise ApiError(404, "NOT_FOUND", "Unknown resource")
            status, payload = 200, store.get_seating(event_id, owner)
        elif route == "PUT /events/{id}/scenario":
            event_id = (request.get("pathParameters") or {}).get("id", "")
            if not ID.fullmatch(event_id):
                raise ApiError(404, "NOT_FOUND", "Unknown resource")
            event = store.get(event_id, owner)
            body = _body(request)
            validate("SaveScenario", body)
            if body["eventVersion"] == event["version"]:  # stale writes report 409, not 422
                validate_references(body["scenario"])
            status, payload = 200, store.save_scenario(event, int(body["eventVersion"]), body["scenario"])
        elif route == "POST /events/{id}/optimize":
            event_id = (request.get("pathParameters") or {}).get("id", "")
            if not ID.fullmatch(event_id):
                raise ApiError(404, "NOT_FOUND", "Unknown resource")
            event = store.get(event_id, owner)
            body = _body(request)
            validate("OptimizationRequest", body)
            status, payload = 202, store.create_job(event, body)
            if dispatch is not None:
                try:
                    dispatch(payload["jobId"])
                except Exception:
                    store.fail_job(payload["jobId"])
                    raise
        elif route == "GET /jobs/{id}":
            job_id = (request.get("pathParameters") or {}).get("id", "")
            if not ID.fullmatch(job_id):
                raise ApiError(404, "NOT_FOUND", "Unknown resource")
            status, payload = 200, store.get_job(job_id, owner)
        elif route == "GET /plans/{id}/move-explanation":
            plan_id = (request.get("pathParameters") or {}).get("id", "")
            if not ID.fullmatch(plan_id):
                raise ApiError(404, "NOT_FOUND", "Unknown resource")
            guest_id = (request.get("queryStringParameters") or {}).get("guestId", "")
            if not ID.fullmatch(guest_id):
                raise ApiError(422, "INVALID_INPUT", "Supply a valid guestId.", "/guestId")
            status, payload = 200, _move_explanation(store, plan_id, owner, guest_id)
        elif route == "GET /plans/{id}":
            plan_id = (request.get("pathParameters") or {}).get("id", "")
            if not ID.fullmatch(plan_id):
                raise ApiError(404, "NOT_FOUND", "Unknown resource")
            status, payload = 200, store.get_plan(plan_id, owner)
        elif route == "POST /plans/{id}/publish":
            plan_id = (request.get("pathParameters") or {}).get("id", "")
            if not ID.fullmatch(plan_id):
                raise ApiError(404, "NOT_FOUND", "Unknown resource")
            body = _body(request)
            validate("PublishRequest", body)
            status, payload = 200, store.publish_plan(plan_id, owner, body["eventVersion"])
        else:
            raise ApiError(404, "NOT_FOUND", "Unknown route")
    except ApiError as error:
        status, payload = error.status, error.body
    except Exception as error:
        # Type only: exception messages can echo guest data.
        LOG.error("Unhandled %s", type(error).__name__)
        status, payload = 500, {"code": "INTERNAL_ERROR", "message": "Unexpected service failure"}
    return {"statusCode": status, "headers": {"Content-Type": "application/json"},
            "body": json.dumps(payload)}


def _move_explanation(store, plan_id, owner, guest_id):
    from backend.optimizer import explain_move

    scenario, baseline, repair = store.get_move_explanation_inputs(plan_id, owner)
    try:
        for plan in (baseline, repair):
            validate("Plan", plan)
    except ApiError as error:
        raise ValueError("Invalid stored plan") from error
    for plan in (baseline, repair):
        result = plan["result"]
        if (result["source"] != "SOLVER" or result["verification"] != "VERIFIED" or
                result["status"] not in ("OPTIMAL", "FEASIBLE") or
                result["metrics"]["hardViolations"] != 0):
            raise ApiError(422, "INVALID_INPUT", "Explanation requires verified feasible plans.")
    if not any(guest["id"] == guest_id for guest in scenario["guests"]) and not any(
            assignment["guestId"] == guest_id for assignment in baseline["result"]["assignments"]):
        raise ApiError(404, "NOT_FOUND", "Guest is absent from the repair and its baseline.")
    explanation = explain_move(scenario, baseline, repair, guest_id, {"timeLimitSeconds": 5})
    return {"planId": plan_id, "guestId": guest_id, "source": "SOLVER",
            "conclusion": explanation.conclusion, "message": explanation.message,
            "minimumMoves": explanation.minimum_moves,
            "counterfactualStatus": explanation.counterfactual_status}


@lru_cache(maxsize=1)
def _store():
    import boto3  # region and credentials come from the Lambda environment

    return EventStore(boto3.client("dynamodb"), boto3.client("s3"),
                      os.environ["RESEAT_EVENTS_TABLE"], os.environ["RESEAT_SCENARIOS_BUCKET"],
                      os.environ["RESEAT_JOBS_TABLE"], os.environ["RESEAT_LINKS_TABLE"])


def lambda_handler(request, context):
    import boto3
    from botocore.exceptions import ClientError

    state_machine = boto3.client("stepfunctions")
    arn = os.environ["RESEAT_WORKFLOW_ARN"]

    def dispatch(job_id):
        try:
            state_machine.start_execution(
                stateMachineArn=arn, name=job_id, input=json.dumps({"jobId": job_id}))
        except ClientError as error:
            if error.response["Error"]["Code"] != "ExecutionAlreadyExists":
                raise

    return handle(request, _store(), os.environ.get("RESEAT_OWNER_CLAIM", "sub"), dispatch)
