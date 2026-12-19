# Integration contract

Use schemas/openapi.yaml for HTTP and the two JSON Schema documents for records. Field names are camelCase. Relative references resolve inside schemas/. TypeScript declarations are generated with `npm --prefix frontend run types:generate`. CI checks for drift. Python resolves references locally without network access.

## Scenario and solver

The input document validates a scenario at its root. Its $defs also define the event, optimization request and options. Required properties and enums are explicit. Omit optional groupId, lockedTableId and publishedPlanId when absent. IDs are case-sensitive ASCII strings of 1–64 characters. IDs are unique within each entity kind. An optional tag preference with no matching table earns zero. All guest, group and table ID references must resolve even in dormant rules. Coordinates are in local venue units.

Save validates shape, uniqueness, references and accessibleSlots ≤ capacity. Impossible combinations such as two incompatible guests locked to the same table remain structurally valid. The backend turns invalid JSON into HTTP 400 and schema or reference errors into 422 with code, message and an optional JSON Pointer path. Schema validation paths refer to the request body. Cross-reference paths refer to the scenario.

`solve(scenario, previous_plan=None, options=None)` accepts the scenario object, an optional prior Plan envelope and an optional options object. A missing baseline selects initial mode. Default total timeLimitSeconds is 30 (range 1–120), and randomSeed is 0 (range 0–2147483647). JSON Schema defaults are annotations. The real solver must apply them. REPAIR requires a feasible earlier plan belonging to the same event.

The output document validates the result inside the API's Plan envelope. source identifies MOCK or SOLVER. assignments contain guestId and tableId. UNKNOWN, INFEASIBLE and MODEL_INVALID carry an empty assignment list. Use null for unavailable measurements. A missing incumbent cannot produce a preference score or movement count. INITIAL movementCount is null. stages records actual solver stage statuses and durationMs measures solver execution. movementBound is the best available lower bound on moves. Set minimumMovementProven only with supporting repair-stage evidence. A timed-out search may return FEASIBLE with a valid incumbent. Unverified candidates cannot be published.

## Thin HTTP path

A rejected real candidate becomes MODEL_INVALID with verification REJECTED, a positive hardViolations count and an empty assignment list. Keep the verifier's findings in diagnostics. The API must never publish this record.

| Operation | Success | Handoff |
| --- | --- | --- |
| POST /events with {} | 201 Event | The real API derives ownerId from the authenticated identity. Local owner is mock-owner. |
| PUT /events/{id}/scenario | 200 Event | Send eventVersion and scenario. Compare the current version, then save and increment it. |
| POST /events/{id}/constraints/parse | 200 ParseResponse | Send text and eventVersion. Return unconfirmed rules and warnings. Mock returns 503. |
| POST /events/{id}/optimize | 202 Job | Send mode and eventVersion, plus previousPlanId for REPAIR. Freeze the input revision. |
| GET /jobs/{id} | 200 Job | Poll QUEUED and RUNNING. SUCCEEDED includes planId for any mathematical outcome. FAILED includes a service error. |
| GET /plans/{id} | 200 Plan | Read eventId, eventVersion and result from the immutable draft or diagnostic record. |
| GET /plans/{id}/move-explanation?guestId=... | 200 MoveExplanation | Event owner selects a verified repair and a guest. The API uses the repair job’s frozen scenario and baseline. The counterfactual search has a five-second budget. Show UNRESOLVED as inconclusive. |
| PUT /events/{id}/attendee-links | 200 AttendeeLink | Organizer links a signed-in attendee subject to an existing guest ID in the saved scenario. The subject comes from the identity provider, not a browser role flag. |
| GET /events/{id}/seating | 200 SeatingResponse | After publication, the owner receives the complete verified plan. A linked attendee receives only their own guestId and tableId. No draft, mock or unverified result is exposed here. |
| POST /plans/{id}/publish | 200 Event | Send eventVersion. Require current request and draft versions, SOLVER provenance, OPTIMAL or FEASIBLE, independent VERIFIED status and zero hard violations. Atomically record publishedPlanId and increment version. |

Handle 401/403 for real authentication and ownership, 404 for unknown IDs, 409 VERSION_CONFLICT for stale data and 409 PUBLISH_REJECTED for ineligible publication. Keep a stale draft for comparison. Reconcile with the current event before resubmitting. An infrastructure failure sets the job to FAILED. A successful worker run can return INFEASIBLE or UNKNOWN.

## Mock-to-real handoff

Start both local processes using the README. The mock adapter uses /mock-api and Vite proxies to port 8787. The service handles one request at a time, allocates deterministic IDs, pins a result at submission and advances once per poll. Repeated terminal reads are stable. Exact fixture content and the appropriate baseline select the recorded result. Bounded options are accepted and have no effect on fixture playback. Other valid scenarios return 422 UNSUPPORTED_FIXTURE. Responses carry X-ReSeat-Source: MOCK and job/result bodies carry source. FIXTURE_CHECKED refers to fixture tests. The mock refuses every publication.

M1 hands off the pure solve function and evidence fields. M4 supplies the independent verifier and owns AWS setup, deployment and live smoke tests. M2 integrates the verifier into the worker and owns the backend and SAM source. M3 selects real mode with VITE_API_MODE=real and VITE_API_BASE_URL, then wires the real adapter's token provider to the agreed sign-in flow. The real adapter rejects mock provenance. The scaffold includes no real sign-in flow. A hosted static build needs a configured real backend or an explicit mock proxy.

The organizer/attendee contract requires M3 review before commit. M3 sends the authenticated token and calls the appropriate route; the backend derives identity from verified JWT claims and event ownership or an organizer-created attendee link. The current browser-local attendee request demo is not connected to these routes. Publication and sign-in remain prerequisites for an attendee to receive a real seat.

## Tests to add before release

- M1 compares actual CP-SAT results with exhaustive tiny cases, tests limited budgets, objective bounds, retained incumbents, model errors and sufficient conflict sets.
- M4 mutates generated plans to test every hard violation, checks large seeded workloads, re-solves alternatives, checks text ambiguities and verifies a real worker was called.
- M2 exercises container packaging, JWT ownership, transactional version checks, immutable snapshots, idempotent retries, service failures, stale drafts and concurrent publication on AWS.
- M3 and M4 exercise UI errors, long-running jobs, infeasibility and real before/after comparison through the central client.

For contract changes, start with a small schema PR coordinated by M2. Update examples and tests, regenerate the frontend types, run the README checks and obtain affected owners' review.
