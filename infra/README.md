# AWS workstream

Start with docs/ARCHITECTURE.md and docs/INTEGRATION.md. The first infrastructure PR should package the Python 3.12 Linux solver image, validate a SAM template and exercise a bounded test job in the agreed account. Track deployment commands and observed results here when the stack exists.

## Event persistence API (not yet deployed)

`template.yaml` serves event creation, scenario save, initial optimization submission, and job polling. Submissions create a durable `QUEUED` job against the saved scenario revision. No worker consumes the queue yet, so polling remains `QUEUED`; repair requests are rejected until verified baseline plans exist. Do not deploy this as a complete optimization service. Required at deploy time: region, `JwtIssuer`, `JwtAudience`. Optional: `OwnerClaim` (default `sub`), `AllowedOrigin`.

Repeated optimization submissions currently create separate jobs. Agree on the idempotency policy before connecting a worker or allowing client retries.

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
