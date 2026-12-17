# ReSeat project specification

Wedding planners must seat a changing roster of roughly 400 or more guests. The MVP imports synthetic guest CSVs, edits local venue coordinates and rules, runs CP-SAT, displays a verified draft and compares assignments after a closure or RSVP change. An organizer explicitly publishes a current draft. A manual editor must work when Bedrock is unavailable.

## Feasibility

Seat each CONFIRMED guest exactly once at an active table. Respect capacity, accessible slots and guest locks. A confirmed SEPARATE pair sits apart, TOGETHER pairs share a table, and GROUP_TOGETHER applies to the group's confirmed members. Only hard rules are mandatory. If a pair loses a participant its rule is dormant. Empty and singleton groups impose no restriction. A guest requiring accessibility consumes one accessible slot within total capacity. Keep references to closed tables valid so contradictory locks can be diagnosed.

## Quality and repair

Each confirmed guest preference rewards a matching table tag once at its integer weight. Each confirmed soft rule rewards its weight once when satisfied by its participating guests. Dormant rules earn zero. Score is the sum. INITIAL maximizes score over feasible assignments. REPAIR first minimizes changed table IDs among previously assigned guests still confirmed, then maximizes score. Exclude new and cancelled guests. If minimum movement is proved, fix it before the preference stage. With only an incumbent, constrain moves to at most that incumbent and report the remaining uncertainty. Preserve a valid incumbent across timeouts. Report stage statuses and available bounds. Claim global optimality only when every applicable objective is proved.

## Outcomes

Malformed documents or broken references produce validation errors. Valid but impossible combinations belong to the solver. Return conflict diagnostics tied to input IDs and offer remedies only after checking the modified scenario. The future independent verifier recomputes coverage, hard violations, movement and score before release.

## Foundation and delivery

This checkout provides contracts, synthetic fixtures, an HTTP mock and a React smoke screen. The four-day MVP adds real solving, verification, a 2D venue with occupancy and old/new assignments, versioned asynchronous AWS jobs and a reproducible 400-guest demonstration. Optional Bedrock proposes structured rules for human confirmation. Seating decisions belong to CP-SAT. Defer 3D, messaging, payments, concurrent editing and model training.
