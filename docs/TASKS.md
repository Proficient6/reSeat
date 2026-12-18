# Workstream handoff

| Owner and branch | First change | Integration gate |
| --- | --- | --- |
| M1 · feature/optimizer · backend/optimizer/ | Implement hard constraints through solve() on the separation fixture, then integer scores and repair. | Match small exhaustive optima, preserve incumbents on timeout and expose stage evidence and conflict IDs. |
| M2 · feature/backend · backend/api/, infra/ | Implement versioned event persistence and an async route behind the existing client. | Exercise a real container job, conditional writes, authenticated ownership, retries and a stale publish on AWS. |
| M3 · feature/frontend · frontend/ | Extend the fixture screen with guest/table editing and central-client error states. | Demonstrate polling, infeasibility, old/new assignments and version conflicts with both adapters. |
| M4 · feature/qa · backend/tests/, backend/ai/ | Build an independent verifier from the schemas and fixture invariants. | Reject any hard violation, recompute scores/moves, check deployed real-worker provenance, validate unconfirmed parser suggestions. |

M1 and M4 jointly own datasets/ and benchmarks/. M2 coordinates shared contracts. All four review docs/ and affected changes.

Day 1 freezes contracts and integrates the mock path. Day 2 targets real initial and repair jobs. Day 3 tests the 400-guest workload, conflict reporting and AWS path before feature freeze. Day 4 fixes integration blockers and records actual demo evidence.

## Current integration handoff (M2 branch, review before merging)

M2's `feature/backend` branch contains the versioned event API, a draft Step Functions worker handoff, plan reads, and a proposed organizer/attendee seating contract. M3's basic UI is incorporated locally, but the attendee portal still uses browser-local synthetic data. M1's real solver and M4's independent verifier are not connected. The worker marks its output `UNCHECKED` and a missing solver produces a failed job; no route publishes a plan. Do not describe this branch as a working real seating deployment.

### M3: connect the two frontend views

1. Review `schemas/openapi.yaml` and `docs/INTEGRATION.md` with M2 before accepting the proposed shared contract. In particular, confirm the organizer-managed `PUT /events/{id}/attendee-links` request and the role-shaped `GET /events/{id}/seating` response. Report any field or UX changes to M2 so the schema, generated types, backend tests and client change together.
2. Add the agreed sign-in flow and pass its JWT through the central real API client. Do not send a browser-selected `role` as authorization. The backend derives identity from verified JWT claims, event ownership and organizer-created attendee links.
3. For an organizer, render the complete **published, verified** plan from `GET /events/{id}/seating`. For a linked attendee, render only that attendee's `guestId` and `tableId`. Handle no published plan, no link, no seat, unauthorized access and stale data clearly. Keep drafts in the organizer workflow only.
4. Keep the existing browser-local attendee request screen visibly labeled mock until there is a separately reviewed request API. A mock move must never appear as a solver assignment or published result.
5. Regenerate `frontend/src/types/api.d.ts`, run the frontend typecheck/build and request tests, then demonstrate both organizer and attendee responses against the real API once M2 supplies a published-plan test environment. Coordinate changes to M3-owned files and the shared contract with M2 before merging.

### M4: own AWS test environment and independent verification

1. Use M4's authorized AWS account for the team test environment. Agree with M2 on one region, stack naming, JWT issuer/audience, CORS origin, access roles, cost budget and cleanup owner. Give each teammate their own scoped identity and temporary credentials; do not share the root login or access keys. Keep all credentials outside Git.
2. Install and check AWS CLI, AWS SAM CLI and Docker on the machine that will build/deploy. Validate `infra/template.yaml`, build both Lambda images, and report exact tool versions, results and errors. Review IAM permissions and the new attendee-link table. Do not treat local Python tests as proof that the SAM stack builds or runs in AWS.
3. Build the independent verifier in M4's owned test/QA workstream. It must recompute coverage, hard violations, preferences and movement from the frozen scenario and reject invalid candidates. Test wrong guest/table IDs, duplicate or missing assignments, closed tables, capacity, accessible slots, locks and hard rules. A solver's own `VERIFIED` claim is not evidence.
4. With M1 and M2, exercise a real worker call on a small synthetic scenario, including feasible, infeasible, timeout, infrastructure failure, duplicate submission, stale version and interrupted execution. Check that a failed service is not reported as mathematical infeasibility and that no mock or unverified plan can be published. Record observed AWS results and costs; do not invent benchmark numbers.
5. Prepare the account and validation now, but do not deploy this branch as a complete optimization service. M1's solver, M4's verifier, safe publication, retry recovery and an agreed authentication flow are release gates. Request M2's review of infrastructure or contract changes before merging.

### M2 follow-up

Finish conditional publication and independently verified worker output after M1 and M4 handoffs. Resolve job idempotency, interrupted `RUNNING` recovery, retention, region, issuer/audience and production sign-in with the team. The current branch remains a reviewable integration draft until those gates pass.
