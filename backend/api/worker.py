"""Step Functions worker entry point with independent candidate verification."""
import json
import logging

from backend.verifier import apply_verification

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
        previous_plan = None
        if request["mode"] == "REPAIR":
            previous_plan = json.loads(store.s3.get_object(
                Bucket=store.bucket, Key=item["previousPlanKey"]["S"])["Body"].read())
            validate("Plan", previous_plan)
            prior = previous_plan["result"]
            if (previous_plan["eventId"] != item["eventId"]["S"] or
                    previous_plan["eventVersion"] >= int(item["eventVersion"]["N"]) or
                    prior["source"] != "SOLVER" or prior["status"] not in ("OPTIMAL", "FEASIBLE") or
                    prior["verification"] != "VERIFIED" or prior["metrics"]["hardViolations"] != 0):
                raise ValueError("Repair baseline is not an earlier verified plan")
        options = {"timeLimitSeconds": 30, "randomSeed": 0, **request.get("options", {})}
        result = solve(scenario, previous_plan=previous_plan, options=options)
        if result.get("source") != "SOLVER":
            raise ValueError("Worker returned non-solver provenance")
        # A solver cannot verify itself. Do not accept a claimed verification status.
        result = {**result, "verification": "UNCHECKED",
                  "metrics": {**result["metrics"], "hardViolations": None}}
        result = apply_verification(scenario, result, previous_plan)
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


def recover_job(job_id, store):
    """Mark a queued or interrupted running job failed after workflow task failure."""
    store.fail_job(job_id)
    return {"jobId": job_id, "status": "FAILED"}


def lambda_handler(event, context):
    store = _store()
    if event.get("recover"):
        return recover_job(event["jobId"], store)
    from backend.optimizer.solver import solve

    return process(event["jobId"], store, solve)
