# Architecture

The local React client calls a loopback Python HTTP service through the Vite proxy. Its in-memory records and fixture replay exercise the planned API boundary. The optimizer imports no AWS code.

## Production flow

1. Amplify hosts the frontend. A centralized adapter calls API Gateway. An authenticated API Lambda checks event ownership, validates the request and uses conditional DynamoDB writes for event versions.
2. Save an immutable scenario and any baseline plan in S3. Create a QUEUED job referencing those snapshots. Step Functions passes identifiers to the worker and tracks execution.
3. Build the Python 3.12 OR-Tools worker as a Docker image in ECR. The worker Lambda invokes the pure solver. Independent verification checks a candidate before it can become a publishable draft.
4. Store results or diagnostics in S3, with job and plan metadata in DynamoDB. CloudWatch records job IDs, durations, statuses and infrastructure errors. Omit guest details from logs.
5. The UI polls the job, fetches the plan and shows metrics or conflicts. On organizer approval, the API conditionally publishes against the current event version. Stale drafts remain available for comparison.
6. Optional Bedrock parsing runs behind the API. Validate references and present ambiguities for organizer review. A scenario save with confirmed rules is the activation step.

Member 2 owns SAM resources, role permissions, deployment configuration and retry recovery. Review authentication, region and operational budgets before deploying.
