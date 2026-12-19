# Workstream handoff

| Owner and branch | First change | Integration gate |
| --- | --- | --- |
| M1 · feature/optimizer · backend/optimizer/ | Implement hard constraints through solve() on the separation fixture, then integer scores and repair. | Match small exhaustive optima, preserve incumbents on timeout and expose stage evidence and conflict IDs. |
| M2 · feature/backend · backend/api/, infra/ | Implement versioned event persistence and an async route behind the existing client. | Exercise a real container job, conditional writes, authenticated ownership, retries and a stale publish on AWS. |
| M3 · feature/frontend · frontend/ | Extend the fixture screen with guest/table editing and central-client error states. | Demonstrate polling, infeasibility, old/new assignments and version conflicts with both adapters. |
| M4 · AWS environment | Prepare the team account, scoped access, AWS CLI, SAM CLI, Docker, region and budget controls. | Report tool versions, template/build results, account and permission blockers to M2; do not deploy an incomplete service. |

M2 owns application and infrastructure integration, including the independent verification boundary. M1 owns solver code. M3 owns frontend code. M4 prepares the AWS environment. M2 coordinates shared contracts; affected owners review their changes.

Day 1 freezes contracts and integrates the mock path. Day 2 targets real initial and repair jobs. Day 3 tests the 400-guest workload, conflict reporting and AWS path before feature freeze. Day 4 fixes integration blockers and records actual demo evidence.

## Current integration handoff (M2 branch, review before merging)

M2’s integration includes M1’s real solver and M4’s independent verifier. The worker stores verified drafts and diagnostics. The API supports repair, conditional publication, attendee links and scoped seating reads. The move explanation contract is ready for M3 review. The attendee UI still uses browser-local synthetic data. The AWS stack awaits deployment and live smoke tests.

### M3: connect the two frontend views

1. Review `schemas/openapi.yaml` and `docs/INTEGRATION.md` with M2 before accepting the proposed shared contract. In particular, confirm the organizer-managed `PUT /events/{id}/attendee-links` request and the role-shaped `GET /events/{id}/seating` response. Report any field or UX changes to M2 so the schema, generated types, backend tests and client change together.
2. Add the agreed sign-in flow and pass its JWT through the central real API client. Do not send a browser-selected `role` as authorization. The backend derives identity from verified JWT claims, event ownership and organizer-created attendee links.
3. For an organizer, render the complete **published, verified** plan from `GET /events/{id}/seating`. For a linked attendee, render only that attendee's `guestId` and `tableId`. Handle no published plan, no link, no seat, unauthorized access and stale data clearly. Keep drafts in the organizer workflow only.
4. Keep the existing browser-local attendee request screen visibly labeled mock until there is a separately reviewed request API. A mock move must never appear as a solver assignment or published result.
5. Regenerate `frontend/src/types/api.d.ts`, run the frontend typecheck/build and request tests, then demonstrate both organizer and attendee responses against the real API once M2 supplies a published-plan test environment. Coordinate changes to M3-owned files and the shared contract with M2 before merging.

### M4: deploy and validate the AWS test environment

1. Use M4's authorized AWS account for the team test environment. Agree with M2 on one region, stack naming, JWT issuer/audience, CORS origin, access roles, cost budget and cleanup owner. Give each teammate their own scoped identity and temporary credentials; do not share the root login or access keys. Keep all credentials outside Git.
2. Install and check AWS CLI, AWS SAM CLI and Docker on the machine that will build/deploy. Validate `infra/template.yaml`, build both Lambda images, and report exact tool versions, results and errors. Review IAM permissions and the new attendee-link table. Do not treat local Python tests as proof that the SAM stack builds or runs in AWS.
3. After M2 shares the reviewed commit, use the commands and smoke checklist in infra/README.md. Give M2 and M3 the tested commit, API URL, public sign-in configuration and observed results.

### M2 follow-up

M2 owns the backend and infrastructure source. M3 reviews the shared explanation and seating contracts. M4 owns AWS deployment and validation. Duplicate optimize submissions can still queue separate jobs. Check worker recovery on AWS before relying on it.
