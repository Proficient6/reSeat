# ReSeat AWS handoff

M4 owns AWS account setup, authentication resources, deployment and the live smoke test. Use the reviewed M2 commit and record its SHA. M2's original project returned CloudFormation OptInRequired and Cognito SubscriptionRequiredException after a fresh login. Confirm access in the account you plan to use before building or deploying.

Run from the repository root with AWS CLI, SAM CLI and Docker available:

```sh
aws sts get-caller-identity
aws cloudformation list-stacks --region <region> --max-items 1
aws ecr describe-repositories --region <region> --max-items 1
aws cognito-idp list-user-pools --region <region> --max-results 1
sam validate --lint -t infra/template.yaml --region <region>
sam build -t infra/template.yaml
```

If Windows denies access to the previous build directory, choose a fresh directory with sam build --build-dir. Use the template produced by that build for deployment.

Set up the Cognito user pool, public browser app client and an organizer and attendee test user. Use OAuth authorization code with PKCE for browser sign-in. Set JwtIssuer to the actual pool issuer, JwtAudience to the app client ID, OwnerClaim to sub, and AllowedOrigin to M3's exact browser origin, with no trailing slash. The template consumes these settings. It does not create the pool.

When authorized to deploy to the agreed account, use the built template:

```sh
sam deploy --guided --template-file .aws-sam/build/template.yaml --region <region>
```

Use the template path printed by sam build if you chose a custom directory. Review the change set, including image repositories, Lambda roles, data stores, workflow and HTTP API. Record the ApiUrl output after the stack completes.

## Live smoke test

1. Use synthetic guest data. Check that a request without a JWT receives 401. As the organizer, create an event, save a scenario, submit INITIAL and poll the job. Read the plan and confirm SOLVER, OPTIMAL or FEASIBLE, VERIFIED and zero hard violations.
2. Save a new scenario revision and submit REPAIR with the earlier plan as previousPlanId. Poll and read the selected repair. Call GET /plans/{id}/move-explanation with guestId for a moved guest and record the actual conclusion. Save another revision if checking snapshot pinning. A repair that exceeds the explanation search budget may return UNRESOLVED.
3. Publish a current verified repair. Check stale publication returns 409 and never replaces the published plan. Link the attendee's sub to a guest. Check that the organizer sees the full published plan, the linked attendee sees only their own assignment, and an unlinked user receives 403.
4. Send M2 and M3 the commit SHA, region, ApiUrl, public issuer/client/domain configuration, browser origin and observed HTTP outcomes. Keep tokens, credentials and test passwords out of the report.

Repeated optimize submissions can create separate jobs. The workflow can mark interrupted jobs failed via its Catch handler. Confirm that behavior on AWS before relying on it.
