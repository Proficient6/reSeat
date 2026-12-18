# AWS workstream

Start with docs/ARCHITECTURE.md and docs/INTEGRATION.md. The first infrastructure PR should package the Python 3.12 Linux solver image, validate a SAM template and exercise a bounded test job in the agreed account. Track deployment commands and observed results here when the stack exists.

## Versioned API and worker handoff (not yet deployed)

`template.yaml` serves event creation, scenario save, initial optimization submission, job polling, and plan reads. Submissions create a durable `QUEUED` job against the saved scenario revision, then start a Step Functions Standard execution named by job ID. The worker claims the job, reads the pinned S3 snapshot, and calls the pure solver. A returned result is stored as an immutable plan with `UNCHECKED` verification; a solver cannot verify itself. A service error, including the current unimplemented solver, sets the job to `FAILED` with no plan. Repair and publication remain unavailable until M1's solver and M4's independent verifier are integrated. Do not deploy this as a complete optimization service. Required at deploy time: region, `JwtIssuer`, `JwtAudience`. Optional: `OwnerClaim` (default `sub`), `AllowedOrigin`.

Repeated optimization submissions currently create separate jobs. Agree on the idempotency policy before connecting a worker or allowing client retries.
An abrupt worker runtime exit after claiming a job can leave it `RUNNING`; add a recovery path before production use. The workflow, container image, IAM and runtime compatibility still require SAM validation and an AWS smoke test in the agreed account.

Run from the repository root once the account is agreed (needs AWS SAM CLI and Docker):

```sh
sam validate --lint -t infra/template.yaml --region <region>
sam build -t infra/template.yaml
sam deploy --guided --region <region>
```

Local tests (no AWS account):

```sh
python -m pip install -c backend/constraints.txt -r backend/api/requirements-test.txt
python -m pytest -q backend/api/tests
```
