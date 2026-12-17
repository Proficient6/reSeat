# Synthetic benchmark handoff

M1 and M4 will implement `python -m benchmarks.generate --guests 400 --seed 17 --output scenario.json` from the repository root. The future generator writes one scenario conforming to schemas/input.schema.json. The same arguments must yield byte-identical output. Generate known-feasible cases from a hidden witness and produce deliberately impossible inputs separately. Keep the witness out of solver input.

Run seeded sizes of 50, 100, 200 and 400 guests. Compare a greedy baseline and real CP-SAT on identical snapshots and settings. Record revision, platform, OR-Tools version, seed, budget, actual duration, statuses, verifier findings, scores, movement and bounds. The fixture catalog contains tiny combinatorial oracles only. Benchmark implementation and measurements are pending.
