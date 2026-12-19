"""Versioned event persistence: DynamoDB holds the head, S3 holds immutable scenarios."""
import json
import logging
import uuid

from botocore.exceptions import BotoCoreError, ClientError

from .contracts import ApiError

LOG = logging.getLogger(__name__)


def _conflict():
    return ApiError(409, "VERSION_CONFLICT", "The event has changed. Reload its current revision.")


def _condition_failed(error):
    return error.response["Error"]["Code"] == "ConditionalCheckFailedException"


def _event(item):
    event = {"eventId": item["eventId"]["S"], "ownerId": item["ownerId"]["S"],
             "version": int(item["version"]["N"])}
    if "publishedPlanId" in item:
        event["publishedPlanId"] = item["publishedPlanId"]["S"]
    return event


class EventStore:
    def __init__(self, dynamodb, s3, table, bucket, jobs_table=None, links_table=None):
        self.dynamodb, self.s3 = dynamodb, s3
        self.table, self.bucket = table, bucket
        self.jobs_table = jobs_table
        self.links_table = links_table

    def create(self, owner_id):
        event = {"eventId": f"event-{uuid.uuid4().hex}", "ownerId": owner_id, "version": 1}
        self.dynamodb.put_item(
            TableName=self.table,
            Item={"eventId": {"S": event["eventId"]}, "ownerId": {"S": owner_id},
                  "version": {"N": "1"}},
            ConditionExpression="attribute_not_exists(eventId)",
        )
        return event

    def _item(self, event_id):
        response = self.dynamodb.get_item(
            TableName=self.table, Key={"eventId": {"S": event_id}}, ConsistentRead=True)
        return response.get("Item")

    def get(self, event_id, owner_id):
        item = self._item(event_id)
        if item is None:
            raise ApiError(404, "NOT_FOUND", "Unknown resource")
        event = _event(item)
        if event["ownerId"] != owner_id:
            raise ApiError(403, "FORBIDDEN", "Not the owner of this event")
        return event

    def _discard(self, key):
        """Best effort: a failed cleanup must not replace the 409."""
        try:
            self.s3.delete_object(Bucket=self.bucket, Key=key)
        except (BotoCoreError, ClientError) as error:
            LOG.warning("Orphan snapshot %s not deleted: %s", key, type(error).__name__)

    def save_scenario(self, event, expected_version, scenario):
        """event is the result of get(); scenario is already validated."""
        if event["version"] != expected_version:
            raise _conflict()
        next_version = expected_version + 1
        # Unique per attempt: a losing writer can never replace the winner's snapshot.
        key = f"events/{event['eventId']}/scenarios/{next_version}-{uuid.uuid4().hex}.json"
        self.s3.put_object(
            Bucket=self.bucket, Key=key, ContentType="application/json",
            Body=json.dumps(scenario, separators=(",", ":"), allow_nan=False).encode())
        try:
            response = self.dynamodb.update_item(
                TableName=self.table,
                Key={"eventId": {"S": event["eventId"]}},
                UpdateExpression="SET #version = :next, scenarioKey = :key",
                ConditionExpression="#version = :expected AND ownerId = :owner",
                ExpressionAttributeNames={"#version": "version"},
                ExpressionAttributeValues={
                    ":next": {"N": str(next_version)}, ":expected": {"N": str(expected_version)},
                    ":owner": {"S": event["ownerId"]}, ":key": {"S": key}},
                ReturnValues="ALL_NEW",
            )
        except ClientError as error:
            if not _condition_failed(error):
                raise
            # An SDK retry of a write that already landed also fails the condition.
            item = self._item(event["eventId"])
            if item and item.get("scenarioKey", {}).get("S") == key:
                return _event(item)
            # Head is at next_version under another key, so another writer won and ours
            # was never referenced. If the head has moved further, keep it: unprovable.
            if item and int(item["version"]["N"]) == next_version:
                self._discard(key)
            raise _conflict() from None
        return _event(response["Attributes"])

    def create_job(self, event, request):
        """Atomically queue work only for the currently saved event revision."""
        previous_key = None
        if request["mode"] == "REPAIR":
            previous_id = request["previousPlanId"]
            try:
                previous = self.get_plan(previous_id, event["ownerId"])
            except ApiError as error:
                if error.status == 404:
                    raise ApiError(422, "INVALID_INPUT", "Unknown repair baseline") from None
                raise
            prior = previous["result"]
            if (previous["eventId"] != event["eventId"] or
                    previous["eventVersion"] >= request["eventVersion"] or
                    prior["source"] != "SOLVER" or
                    prior["status"] not in ("OPTIMAL", "FEASIBLE") or
                    prior["verification"] != "VERIFIED" or
                    prior["metrics"]["hardViolations"] != 0):
                raise ApiError(422, "INVALID_INPUT", "Repair requires an earlier verified plan for this event")
            previous_item = self.dynamodb.get_item(
                TableName=self.jobs_table,
                Key={"jobId": {"S": previous_id.replace("plan-", "job-", 1)}},
                ConsistentRead=True)["Item"]
            previous_key = previous_item["planKey"]
        item = self._item(event["eventId"])
        if not item or int(item["version"]["N"]) != request["eventVersion"]:
            raise _conflict()
        if "scenarioKey" not in item:
            raise ApiError(422, "INVALID_INPUT", "Save a scenario before optimizing.")
        job = {"jobId": f"job-{uuid.uuid4().hex}", "status": "QUEUED",
               "eventId": event["eventId"], "eventVersion": request["eventVersion"],
               "source": "SOLVER"}
        job_item = {"jobId": {"S": job["jobId"]}, "ownerId": {"S": event["ownerId"]},
                    "eventId": {"S": event["eventId"]},
                    "eventVersion": {"N": str(job["eventVersion"])},
                    "status": {"S": "QUEUED"}, "source": {"S": "SOLVER"},
                    "scenarioKey": item["scenarioKey"],
                    "request": {"S": json.dumps(request, separators=(",", ":"))}}
        if previous_key is not None:
            job_item["previousPlanKey"] = previous_key
        try:
            self.dynamodb.transact_write_items(TransactItems=[
                {"ConditionCheck": {"TableName": self.table,
                                    "Key": {"eventId": {"S": event["eventId"]}},
                                    "ConditionExpression": "#version = :version AND ownerId = :owner AND scenarioKey = :key",
                                    "ExpressionAttributeNames": {"#version": "version"},
                                    "ExpressionAttributeValues": {
                                        ":version": {"N": str(job["eventVersion"])},
                                        ":owner": {"S": event["ownerId"]},
                                        ":key": item["scenarioKey"]}}},
                {"Put": {"TableName": self.jobs_table, "Item": job_item,
                         "ConditionExpression": "attribute_not_exists(jobId)"}},
            ])
        except ClientError as error:
            if error.response["Error"]["Code"] == "TransactionCanceledException":
                raise _conflict() from None
            raise
        return job

    def get_job(self, job_id, owner_id):
        response = self.dynamodb.get_item(
            TableName=self.jobs_table, Key={"jobId": {"S": job_id}}, ConsistentRead=True)
        item = response.get("Item")
        if item is None:
            raise ApiError(404, "NOT_FOUND", "Unknown resource")
        if item["ownerId"]["S"] != owner_id:
            raise ApiError(403, "FORBIDDEN", "Not the owner of this job")
        job = {"jobId": item["jobId"]["S"], "status": item["status"]["S"],
                "eventId": item["eventId"]["S"],
                "eventVersion": int(item["eventVersion"]["N"]),
                "source": item["source"]["S"]}
        if "planId" in item:
            job["planId"] = item["planId"]["S"]
        if "error" in item:
            job["error"] = json.loads(item["error"]["S"])
        return job

    def _plan_job(self, plan_id, owner_id):
        response = self.dynamodb.get_item(
            TableName=self.jobs_table, Key={"jobId": {"S": plan_id.replace("plan-", "job-", 1)}},
            ConsistentRead=True)
        item = response.get("Item")
        if item is None or item.get("planId", {}).get("S") != plan_id:
            raise ApiError(404, "NOT_FOUND", "Unknown resource")
        if item["ownerId"]["S"] != owner_id:
            raise ApiError(403, "FORBIDDEN", "Not the owner of this plan")
        return item

    def _read_snapshot(self, key):
        return json.loads(self.s3.get_object(Bucket=self.bucket, Key=key)["Body"].read())

    def get_plan(self, plan_id, owner_id):
        item = self._plan_job(plan_id, owner_id)
        return self._read_snapshot(item["planKey"]["S"])

    def get_move_explanation_inputs(self, plan_id, owner_id):
        """Resolve the repair and its inputs using the completed job's pinned records."""
        item = self._plan_job(plan_id, owner_id)
        request = json.loads(item.get("request", {}).get("S", "{}"))
        if (item.get("status", {}).get("S") != "SUCCEEDED" or
                request.get("mode") != "REPAIR" or "previousPlanKey" not in item):
            raise ApiError(422, "INVALID_INPUT", "Select a completed repair plan.")
        repair = self._read_snapshot(item["planKey"]["S"])
        scenario = self._read_snapshot(item["scenarioKey"]["S"])
        baseline = self._read_snapshot(item["previousPlanKey"]["S"])
        if (repair["planId"] != plan_id or repair["eventId"] != item["eventId"]["S"] or
                repair["eventVersion"] != int(item["eventVersion"]["N"]) or
                baseline["planId"] != request["previousPlanId"] or
                baseline["eventId"] != repair["eventId"] or
                baseline["eventVersion"] >= repair["eventVersion"]):
            raise ValueError("Stored repair inputs do not match the job")
        return scenario, baseline, repair

    def publish_plan(self, plan_id, owner_id, expected_version):
        """Atomically publish only a current independently verified real plan."""
        plan = self.get_plan(plan_id, owner_id)
        event = self.get(plan["eventId"], owner_id)
        if event["version"] != expected_version or plan["eventVersion"] != expected_version:
            raise _conflict()
        result = plan["result"]
        if (result["source"] != "SOLVER" or
                result["status"] not in ("OPTIMAL", "FEASIBLE") or
                result["verification"] != "VERIFIED" or
                result["metrics"]["hardViolations"] != 0):
            raise ApiError(409, "PUBLISH_REJECTED", "Plan is not an independently verified real solution")
        try:
            response = self.dynamodb.update_item(
                TableName=self.table, Key={"eventId": {"S": event["eventId"]}},
                UpdateExpression="SET publishedPlanId = :plan, #version = :next",
                ConditionExpression="#version = :expected AND ownerId = :owner AND attribute_exists(scenarioKey)",
                ExpressionAttributeNames={"#version": "version"},
                ExpressionAttributeValues={
                    ":plan": {"S": plan_id}, ":next": {"N": str(expected_version + 1)},
                    ":expected": {"N": str(expected_version)}, ":owner": {"S": owner_id}},
                ReturnValues="ALL_NEW")
        except ClientError as error:
            if _condition_failed(error):
                raise _conflict() from None
            raise
        return _event(response["Attributes"])

    def link_attendee(self, event_id, owner_id, attendee_subject, guest_id):
        event = self.get(event_id, owner_id)
        item = self._item(event_id)
        if "scenarioKey" not in item:
            raise ApiError(422, "INVALID_INPUT", "Save a scenario before linking attendees")
        scenario = json.loads(self.s3.get_object(
            Bucket=self.bucket, Key=item["scenarioKey"]["S"])["Body"].read())
        if guest_id not in {guest["id"] for guest in scenario["guests"]}:
            raise ApiError(422, "INVALID_INPUT", "Unknown guest reference", "/guestId")
        link = {"eventId": event_id, "attendeeSubject": attendee_subject, "guestId": guest_id}
        try:
            self.dynamodb.transact_write_items(TransactItems=[
                {"ConditionCheck": {"TableName": self.table, "Key": {"eventId": {"S": event_id}},
                                    "ConditionExpression": "#version = :version AND ownerId = :owner AND scenarioKey = :key",
                                    "ExpressionAttributeNames": {"#version": "version"},
                                    "ExpressionAttributeValues": {
                                        ":version": {"N": str(event["version"])},
                                        ":owner": {"S": owner_id}, ":key": item["scenarioKey"]}}},
                {"Put": {"TableName": self.links_table,
                         "Item": {"linkId": {"S": f"{event_id}#{attendee_subject}"},
                                  "eventId": {"S": event_id}, "attendeeSubject": {"S": attendee_subject},
                                  "guestId": {"S": guest_id}}}},
            ])
        except ClientError as error:
            if error.response["Error"]["Code"] == "TransactionCanceledException":
                raise _conflict() from None
            raise
        return link

    def get_seating(self, event_id, subject):
        item = self._item(event_id)
        if item is None:
            raise ApiError(404, "NOT_FOUND", "Unknown resource")
        organizer = item["ownerId"]["S"] == subject
        if not organizer:
            response = self.dynamodb.get_item(
                TableName=self.links_table,
                Key={"linkId": {"S": f"{event_id}#{subject}"}}, ConsistentRead=True)
            link = response.get("Item")
            if link is None:
                raise ApiError(403, "FORBIDDEN", "No attendee access to this event")
        if "publishedPlanId" not in item:
            raise ApiError(404, "NOT_FOUND", "No published seating for this event")
        plan = self.get_plan(item["publishedPlanId"]["S"], item["ownerId"]["S"])
        result = plan["result"]
        if (plan["eventId"] != event_id or result["source"] != "SOLVER" or
                result["status"] not in ("OPTIMAL", "FEASIBLE") or
                result["verification"] != "VERIFIED" or
                result["metrics"]["hardViolations"] != 0):
            raise ApiError(404, "NOT_FOUND", "No verified published seating")
        if organizer:
            return {"role": "ORGANIZER", "plan": plan}
        guest_id = link["guestId"]["S"]
        assignment = next((a for a in result["assignments"] if a["guestId"] == guest_id), None)
        if assignment is None:
            raise ApiError(404, "NOT_FOUND", "No published seat for this attendee")
        return {"role": "ATTENDEE", "eventId": event_id, "planId": plan["planId"],
                "eventVersion": plan["eventVersion"], "guestId": guest_id,
                "tableId": assignment["tableId"]}

    def start_job(self, job_id):
        """Claim a queued job once. A repeated worker invocation must not solve twice."""
        try:
            response = self.dynamodb.update_item(
                TableName=self.jobs_table, Key={"jobId": {"S": job_id}},
                UpdateExpression="SET #status = :running",
                ConditionExpression="#status = :queued",
                ExpressionAttributeNames={"#status": "status"},
                ExpressionAttributeValues={":running": {"S": "RUNNING"}, ":queued": {"S": "QUEUED"}},
                ReturnValues="ALL_NEW")
        except ClientError as error:
            if _condition_failed(error):
                return None
            raise
        return response["Attributes"]

    def finish_job(self, item, plan):
        """Store the draft before exposing SUCCEEDED; leave abandoned objects unreferenced."""
        job_id = item["jobId"]["S"]
        key = f"events/{item['eventId']['S']}/plans/{plan['planId']}.json"
        self.s3.put_object(Bucket=self.bucket, Key=key, ContentType="application/json",
                           Body=json.dumps(plan, separators=(",", ":"), allow_nan=False).encode(),
                           IfNoneMatch="*")
        self.dynamodb.update_item(
            TableName=self.jobs_table, Key={"jobId": {"S": job_id}},
            UpdateExpression="SET #status = :succeeded, planId = :id, planKey = :key",
            ConditionExpression="#status = :running AND ownerId = :owner",
            ExpressionAttributeNames={"#status": "status"},
            ExpressionAttributeValues={":succeeded": {"S": "SUCCEEDED"},
                                       ":running": {"S": "RUNNING"},
                                       ":owner": item["ownerId"], ":id": {"S": plan["planId"]},
                                       ":key": {"S": key}})

    def fail_job(self, job_id):
        """A service failure is not a mathematical UNKNOWN or INFEASIBLE result."""
        error = {"code": "INTERNAL_ERROR", "message": "Optimization service failed"}
        try:
            self.dynamodb.update_item(
                TableName=self.jobs_table, Key={"jobId": {"S": job_id}},
                UpdateExpression="SET #status = :failed, #error = :error",
                ConditionExpression="#status IN (:queued, :running)",
                ExpressionAttributeNames={"#status": "status", "#error": "error"},
                ExpressionAttributeValues={":failed": {"S": "FAILED"},
                                           ":queued": {"S": "QUEUED"}, ":running": {"S": "RUNNING"},
                                           ":error": {"S": json.dumps(error)}})
        except ClientError as error:
            if not _condition_failed(error):
                raise
