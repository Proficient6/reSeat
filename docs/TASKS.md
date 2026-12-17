# Workstream handoff

| Owner and branch | First change | Integration gate |
| --- | --- | --- |
| M1 · feature/optimizer · backend/optimizer/ | Implement hard constraints through solve() on the separation fixture, then integer scores and repair. | Match small exhaustive optima, preserve incumbents on timeout and expose stage evidence and conflict IDs. |
| M2 · feature/backend · backend/api/, infra/ | Implement versioned event persistence and an async route behind the existing client. | Exercise a real container job, conditional writes, authenticated ownership, retries and a stale publish on AWS. |
| M3 · feature/frontend · frontend/ | Extend the fixture screen with guest/table editing and central-client error states. | Demonstrate polling, infeasibility, old/new assignments and version conflicts with both adapters. |
| M4 · feature/qa · backend/tests/, backend/ai/ | Build an independent verifier from the schemas and fixture invariants. | Reject any hard violation, recompute scores/moves, check deployed real-worker provenance, validate unconfirmed parser suggestions. |

M1 and M4 jointly own datasets/ and benchmarks/. M2 coordinates shared contracts. All four review docs/ and affected changes.

Day 1 freezes contracts and integrates the mock path. Day 2 targets real initial and repair jobs. Day 3 tests the 400-guest workload, conflict reporting and AWS path before feature freeze. Day 4 fixes integration blockers and records actual demo evidence.
