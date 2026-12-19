"""Compare one-pass greedy and CP-SAT sequentially on identical validated snapshots."""
import argparse
import csv
import hashlib
import json
import os
import platform
import subprocess
from pathlib import Path
from time import perf_counter

import ortools

from backend.api.contracts import validate, validate_references
from backend.optimizer import solve
from backend.tests.test_contracts import as_map, score_if_valid
from .generate import disrupt, generate
from .greedy import greedy


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def source_digest():
    root = Path(__file__).resolve().parents[1]
    paths = [*root.glob("benchmarks/*.py"), *root.glob("backend/optimizer/*.py"),
             root / "backend/tests/test_contracts.py"]
    return digest({p.relative_to(root).as_posix(): p.read_text(encoding="utf-8") for p in sorted(paths)
                   if not p.name.startswith("test_") or p.name == "test_contracts.py"})


def prior_plan(witness, score):
    # Recorded synthetic starting arrangement, shared by both algorithms.
    return {"eventId": "benchmark", "eventVersion": 1, "planId": "baseline", "result": {
        "source": "MOCK", "status": "FEASIBLE", "verification": "UNCHECKED",
        "assignments": [{"guestId": g, "tableId": t} for g, t in witness.items()],
        "metrics": {"assignedGuests": len(witness), "hardViolations": None, "preferenceScore": score,
                    "durationMs": None, "movementCount": None, "movementBound": None, "minimumMovementProven": False},
        "stages": [], "diagnostics": [], "verifiedAlternatives": []}}


def run_case(size, seed, density, seconds, include_assignments=False):
    initial, old = generate(size, seed, density)
    changed, repaired = disrupt(initial, old)
    old_score = score_if_valid(initial, old)
    if old_score is None or score_if_valid(changed, repaired) is None:
        raise ValueError("Generator witness failed the independent hard checks.")
    plan = prior_plan(old, old_score)
    validate("Plan", plan)
    for mode, scenario in [("INITIAL", initial), ("REPAIR", changed)]:
        validate("Scenario", scenario)
        validate_references(scenario)
        previous = old if mode == "REPAIR" else {}
        instance = digest([scenario, previous])
        for algorithm in ("greedy", "cp-sat"):
            start = perf_counter()
            bound, proof, stages = None, None, ""
            if algorithm == "greedy":
                status, seats = greedy(scenario, previous, seconds)
                elapsed = perf_counter() - start
            else:
                result = solve(scenario, plan if previous else None,
                               {"timeLimitSeconds": seconds, "randomSeed": seed})
                elapsed = perf_counter() - start
                validate("Plan", {"eventId": "benchmark", "eventVersion": 2, "planId": "run", "result": result})
                status, seats = result["status"], as_map(result["assignments"])
                stages = " ".join(s["stage"] + "=" + s["status"] for s in result["stages"])
                bound = result["metrics"]["movementBound"]
                proof = result["metrics"]["minimumMovementProven"] if previous else None
                if status in {"INFEASIBLE", "MODEL_INVALID"}:
                    raise ValueError(f"{status} on a known-feasible scenario")
            score = score_if_valid(scenario, seats)
            complete = score is not None
            moves = sum(seats[g] != previous[g] for g in seats.keys() & previous.keys()) if complete and previous else None
            if complete != (status in {"OPTIMAL", "FEASIBLE"}):
                raise ValueError(f"Independent check disagrees with {algorithm} status {status}")
            if algorithm == "cp-sat" and (score != result["metrics"]["preferenceScore"]
                                           or moves != result["metrics"]["movementCount"]):
                raise ValueError("CP-SAT metrics disagree with independent recomputation")
            row = dict(guests=size, seed=seed, density=density, mode=mode, algorithm=algorithm,
                       status=status, valid=complete, assigned=len(seats), unassigned=size-len(seats),
                       hardViolations=0 if complete else None, score=score, moves=moves,
                       movementBound=bound, minimumMovementProven=proof, stages=stages,
                       wallMs=round(elapsed * 1000, 3), budgetSeconds=seconds, snapshotSHA256=instance)
            if include_assignments:
                row["assignments"] = json.dumps(seats, sort_keys=True, separators=(",", ":"))
            yield row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", type=int, nargs="+", default=[50, 100, 200, 400])
    parser.add_argument("--seeds", type=int, nargs="+", default=[17, 43])
    parser.add_argument("--densities", nargs="+", choices=["low", "high"], default=["low", "high"])
    parser.add_argument("--seconds", type=int, choices=range(1, 121), default=10, metavar="1..120")
    parser.add_argument("--output", type=Path, required=True, help="Path for a new CSV")
    parser.add_argument("--include-assignments", action="store_true",
                        help="Include the guest-to-table map for independent replay")
    args = parser.parse_args()
    meta = dict(head=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                sourceSHA256=source_digest(), python=platform.python_version(), ortools=ortools.__version__,
                platform=platform.platform(), processor=platform.processor(), logicalCPUs=os.cpu_count(),
                cpSatWorkers="OR-Tools default")
    writer = None
    with args.output.open("x", encoding="utf-8", newline="") as out:
        for size in args.sizes:
            for seed in args.seeds:
                for density in args.densities:
                    for row in run_case(size, seed, density, args.seconds, args.include_assignments):
                        row.update(meta)
                        if writer is None:
                            writer = csv.DictWriter(out, fieldnames=row.keys())
                            writer.writeheader()
                        writer.writerow(row)
                        out.flush()
                    print(f"Completed {size} guests, seed {seed}, {density} density", flush=True)


if __name__ == "__main__":
    main()
