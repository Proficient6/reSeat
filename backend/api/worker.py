"""Step Functions worker entry point. Solver output stays unverified until M4's verifier is wired."""
import json
import logging

from .contracts import validate
from .handler import _store

LOG = logging.getLogger(__name__)


def process(job_id, store, solve):
    item = store.start_job(job_id)
    if item is None:
        return {"jobId": job_id, "claimed": False}
    try:
        scenario = json.loads(store.s3.get_object(
            Bucket=store.bucket, Key=item["scenarioKey"]["S"])["Body"].read())
        request = json.loads(item["request"]["S"])
        if request["mode"] != "INITIAL":
            raise ValueError("Repair requires a verified baseline")
        options = {"timeLimitSeconds": 30, "randomSeed": 0, **request.get("options", {})}
        result = solve(scenario, previous_plan=None, options=options)
        if result.get("source") != "SOLVER":
            raise ValueError("Worker returned non-solver provenance")
        # A solver cannot verify itself. Do not accept a claimed verification status.
        result = {**result, "verification": "UNCHECKED",
                  "metrics": {**result["metrics"], "hardViolations": None}}
        plan = {"planId": job_id.replace("job-", "plan-", 1),
                "eventId": item["eventId"]["S"],
                "eventVersion": int(item["eventVersion"]["N"]), "result": result}
        validate("Plan", plan)
        store.finish_job(item, plan)
        return {"jobId": job_id, "status": "SUCCEEDED"}
    except Exception as error:
        # Guest data and solver messages must not enter CloudWatch logs.
        LOG.error("Worker failed: %s", type(error).__name__)
        store.fail_job(job_id)
        return {"jobId": job_id, "status": "FAILED"}


def lambda_handler(event, context):
    from backend.optimizer.solver import solve

    return process(event["jobId"], _store(), solve)
