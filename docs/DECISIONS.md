# Decision log

| Foundation decision | Reason and consequence |
| --- | --- |
| JSON Schema draft 2020-12 and OpenAPI 3.1 with relative file references | Python, HTTP and the client share portable wire contracts. Serve or copy the schemas directory as a unit. |
| Stable IDs scoped by event and entity kind, explicit groups | Renames preserve relationships. Dangling references are input errors. |
| One scenario per event revision | A successful scenario save increments version, beginning at version 1 after creation. Publication records a pointer and increments the version atomically. |
| Pure solve function and external verifier | Mathematical results remain usable locally. Publication trusts only a successful independent check. |
| One HTTP mock implementation with a Vite development proxy | Frontend and command-line smoke tests exercise the same job transitions and immutable fixture data. No duplicate browser solver or backend framework. |
| Deterministic poll-driven jobs in memory | Local demos are repeatable. Restart clears state. Fixture durations and solver evidence are unavailable. |
| Two bounded solver controls | A single total time budget and random seed keep the initial worker contract small. |
| Small integer preference rewards | A pair, group or tag reward can be recomputed independently. |

## Awaiting team approval

- M1 and M4 should review weights, time budget bounds and tie handling on equal optima against seeded workloads.
- M2 should confirm AWS region, JWT issuer, owner derivation, job idempotency strategy, retention and concurrency before cloud deployment.
- M2 and M3 should agree on production sign-in, CORS and UX for stale drafts.
- M2 and M3 should review the proposed attendee link and published seating routes, including how organizer-issued links are created and corrected. Browser-supplied role labels must not grant organizer access.
- The seven kickoff routes support submission and polling. M2 and M3 should agree on an event/scenario read contract before adding reload, editing across sessions or recovery from stale writes.
- M4 should confirm Bedrock access and proposal vocabulary. Manual rules remain the MVP path.
