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
    def __init__(self, dynamodb, s3, table, bucket):
        self.dynamodb, self.s3 = dynamodb, s3
        self.table, self.bucket = table, bucket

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
