# ReSeat engineering agreement

Read the root and applicable module AGENTS.md, docs/ and schemas/ before implementing a task. Use the module map in docs/TASKS.md to find the owner. Coordinate edits to another owner's files first. Members 1 and 4 share datasets/ and benchmarks/. Everyone shares schemas/ and docs/. Member 2 coordinates contract reviews.

Canonical JSON Schema and OpenAPI files are the single source of truth. Never silently change routes, field names, enums or schemas. Review changes with affected owners and update clients, fixtures, tests and docs together. Ask for approval before consequential architecture changes and record them in docs/DECISIONS.md. Justify every new dependency.

Keep changes small enough to review. Test through the affected entry points before reporting completion. Report commands, observed results and blockers. Never fabricate benchmarks. Never commit AWS credentials, API keys, tokens or real guest information.

Only confirmed guests and rules enter optimization. Preserve every hard requirement. Never report an invalid plan as feasible or publish a plan with hard violations. Keep mock output visibly identified. Publishing requires a current, independently verified real solver plan. A timeout without an incumbent is UNKNOWN. Only proof establishes infeasibility or optimality. Distinguish infrastructure failure from mathematical outcomes.

After initial setup, never push directly to main. Use an owned workstream branch and reviewed PR. Never force-push shared history.
