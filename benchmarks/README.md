# Local optimizer benchmarks

Run from the repository root with Python 3.12, the solver requirements and the backend development requirements installed.

```sh
python -m benchmarks.generate --guests 400 --seed 17 --density high --output scenario.json
python -m benchmarks.run --sizes 50 100 200 400 --seeds 17 43 --densities low high --seconds 10 --output rerun.csv
python -m pytest -q benchmarks backend/optimizer backend/tests
```

## Workload

The generator shuffles guest IDs into ten-seat tables to construct a legal hidden seating, then adds a spare table for every ten occupied tables (rounded up). A typical full table has a mandatory family of three and two guests needing accessible slots. Most occupied tables have one locked guest. Each guest requests a weighted table tag. The two densities share the same guests, tables and soft pair rules. Low density adds one mandatory separation per four guests and high density adds one per guest, sampled across different original tables.

INITIAL receives only the scenario. REPAIR receives the same synthetic prior assignment for both algorithms; it closes T1, cancels one guest and adds one new guest. The spare capacity makes these cases known feasible. The generator constructs a post-disruption witness to check the workload, kept out of both algorithms' repair inputs. These measurements cover known-feasible cases. Use the contradictory-lock and insufficient-capacity fixtures for a separate diagnosis demo.

## Algorithms and measurements

Greedy uses the optimizer's hard togetherness preprocessing. It places locked units first, then units with a retained guest at an active prior table, then prioritizes accessibility, group size and separation degree. Among eligible tables it minimizes immediate moves, maximizes earned tag and fully decided soft-rule rewards, then chooses the table with the most free seats. It never revisits a placement. A stuck run reports the unassigned count. Its score and moves are comparable only for a complete valid plan.

CP-SAT uses the normal public solver and its default worker setting. Both algorithms receive the same input fingerprint and time allowance. Timings use a monotonic wall clock around each algorithm call and exclude generation, schema checks, assignment verification and CSV writing. Solver shutdown can carry measured time slightly beyond the internal budget. Runs are sequential, greedy first. Seeds reproduce workload content; timing and parallel solver outcomes can vary.

Each complete plan must pass the existing independent fixture checker for coverage, hard constraints and recomputed preference score. The runner recomputes moves from the same prior seating and compares CP-SAT's reported metrics. The checks do not mark a draft as production-verified. The CSV records the environment, Git HEAD and a digest of the implementation sources, including local uncommitted code. Blank score or move fields mean unavailable or inapplicable; only a proven movement objective sets the proof flag. An OPTIMAL repair has proof for both stages.

## Member 2 and Member 4 handoff

From the checkout root in PowerShell, set `$py` to the project interpreter. The existing nested checkout uses the environment in its parent directory. Choose a new CSV filename on each run.

```powershell
$py = '..\.venv\Scripts\python.exe'
& $py -m benchmarks.run --sizes 400 --seeds 17 --densities high --seconds 10 --include-assignments --output rerun-400.csv
& $py -m pytest -q benchmarks backend/optimizer backend/tests
```

[Fresh handoff measurements and guest-to-table assignments](handoff-400-seed17-high.csv) cover four runs. All seated 400 confirmed guests with zero hard violations under the local checker. INITIAL scored 1562 for greedy and 1591 for CP-SAT (FEASIBLE). Each REPAIR used the same synthetic baseline. Closing T1 displaced ten retained guests. Both algorithms moved exactly those ten and scored 739. CP-SAT proved both the minimum move count and the best score at that count. Greedy supplies a feasible witness. The INITIAL score and all timings can vary on reruns.

### Member 2 — explain a selected repair

Call `explain_move(scenario, previous_plan, repaired_plan, guest_id, options=None)` with the immutable repair scenario, the exact feasible earlier Plan named by that job, the selected SOLVER repair Plan envelope, and the selected guest ID. Bind both records to the same event and the repair to its frozen revision. Options accept `timeLimitSeconds` and `randomSeed`. The counterfactual has its own time budget. Use the returned conclusion, message, proof status and any alternative assignments and score. An unfinished search gives UNRESOLVED. An INFEASIBLE counterfactual proves MUST_MOVE_AT_MINIMUM only at the fixed move count. Candidates require independent checking before use as verified drafts.

Run this example after setting `$py` above. In revision 1, the demo helper seats both guests at T1 with two seats and no separation rule. Revision 2 uses the separation fixture with one seat at each table.

```powershell
@'
from backend.api.contracts import read_json
from backend.optimizer import solve, explain_move
from backend.optimizer.test_explanations import plan, previous_at_t1
from backend.tests.test_contracts import as_map

scenario = read_json("schemas/examples/separation.json")
previous = previous_at_t1(scenario)
repair = plan(solve(scenario, previous), 2)
chosen = as_map(repair["result"]["assignments"])
moved, = [g for g, t in chosen.items() if t != "T1"]
why = explain_move(scenario, previous, repair, moved)
print("Selected", chosen, "score", repair["result"]["metrics"]["preferenceScore"])
print(why.conclusion, as_map(why.alternative_assignments), why.message)
'@ | & $py -
```

Either guest can take T2. Pinning the selected mover to T1 gives CAN_STAY and the opposite assignment with one move and score zero. If A requests warmth at weight eight and only T2 is warm, the optimum seats A at T2 and B at T1. Keeping A at T1 still takes one move and costs eight points. In the companion fixture, closing T1 forces A and B to T2 together for two moves. Splitting the remaining capacity across two one-seat tables is infeasible.

```powershell
& $py -m pytest -q backend/optimizer/test_explanations.py
```

### Member 4 — replay the saved assignments

Use the generator to reconstruct both frozen inputs. Compare each saved map with the independent fixture checker and count moves only for guests present in both plans. G0399 cancelled from T4 and guest `new` arrived. The ten retained guests from T1 establish a movement lower bound even without running CP-SAT.

```powershell
@'
import csv
import json
from benchmarks.generate import generate, disrupt
from benchmarks.run import digest
from backend.tests.test_contracts import score_if_valid

initial, old = generate(400, 17, "high")
changed, _ = disrupt(initial, old)
with open("benchmarks/handoff-400-seed17-high.csv", newline="") as f:
    for row in csv.DictReader(f):
        repair = row["mode"] == "REPAIR"
        scenario = changed if repair else initial
        seats = json.loads(row["assignments"])
        assert digest([scenario, old if repair else {}]) == row["snapshotSHA256"]
        assert len(seats) == int(row["assigned"]) == 400
        assert score_if_valid(scenario, seats) == int(row["score"])
        if repair:
            moved = {g for g in old.keys() & seats.keys() if old[g] != seats[g]}
            assert moved == {g for g in old if old[g] == "T1"}
            assert len(moved) == int(row["moves"]) == 10
        print(row["mode"], row["algorithm"], row["score"], row["moves"] or "-")
'@ | & $py -
```

## Recorded local run

[results.csv](results.csv) contains 64 runs on Windows 11, Python 3.12.5 and OR-Tools 9.14.6206 on a machine reporting 12 logical CPUs. All 64 assignments passed the fixture checker. The table reports mean INITIAL preference scores over four inputs per size and counts the CP-SAT runs with proof.

| Guests | Greedy mean score | CP-SAT mean score | INITIAL optimal | REPAIR optimal |
| ---: | ---: | ---: | ---: | ---: |
| 50 | 191.00 | 197.50 | 4/4 | 4/4 |
| 100 | 378.00 | 386.00 | 4/4 | 4/4 |
| 200 | 750.75 | 774.00 | 3/4 | 4/4 |
| 400 | 1535.75 | 1560.25 | 0/4 | 4/4 |

CP-SAT improved INITIAL scores in 14 of 16 comparisons and tied twice. At 400 guests, greedy took 21–38 ms for INITIAL. CP-SAT took 10.18–10.25 s and returned FEASIBLE on all four. For REPAIR, greedy matched CP-SAT's move count in all 16 comparisons. CP-SAT also proved the best preference score at that move count in all 16 and improved on greedy's repair score twice.

For a 400-guest demo example, seed 17 at high density produced an INITIAL score of 1591 with CP-SAT and 1562 with greedy. For the separate REPAIR trial from the common prior, both moved ten retained guests and scored 739. CP-SAT's movement bound was ten and both stages reported OPTIMAL in 2.69 s total. This suite supports claims about these synthetic closures with spare capacity. Repeated latency measurements, production verification and deployed worker measurements belong to the integration handoff.
