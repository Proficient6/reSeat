"""AWS-independent CP-SAT entry point for initial seating and staged repair."""
from time import monotonic
from typing import Literal, cast

from ortools.sat.python import cp_model

from .diagnostics import diagnose
from .model import build_hard_model
from .objectives import movement_expression, preference_expression
from .remedies import RemedyPreview, proposed_edits
from .types import Plan, Result, Scenario, SolverOptions, SolverStatus, Stage


def _search(model, solver, deadline, stages: list[Stage],
            name: Literal["FEASIBILITY", "MOVEMENT", "PREFERENCE"]) -> SolverStatus:
    remaining = deadline - monotonic()
    if remaining <= 0:
        return "UNKNOWN"
    solver.parameters.max_time_in_seconds = remaining
    outcome = solver.solve(model)
    status = cast(SolverStatus, solver.status_name(outcome))
    stages.append({"stage": name, "status": status})
    return status


def _tables(solver, choices):
    return [next(tid for tid, var in row.items() if solver.boolean_value(var)) for row in choices]


def _repair(model, choices, unit_of, scenario, previous_plan, solver, deadline, result):
    moves = movement_expression(previous_plan, choices, unit_of)
    score = preference_expression(model, scenario, choices, unit_of)
    model.minimize(moves)
    stages = result["stages"]
    status = _search(model, solver, deadline, stages, "MOVEMENT")
    result["status"] = status
    metrics = result["metrics"]
    if stages and status in {"FEASIBLE", "OPTIMAL", "UNKNOWN"}:
        metrics["movementBound"] = max(0.0, solver.best_objective_bound)
    if status not in {"OPTIMAL", "FEASIBLE"}:
        return []

    selected = _tables(solver, choices)
    count, reward = solver.value(moves), solver.value(score)
    proven = status == "OPTIMAL" or count == metrics["movementBound"]
    # Keep a complete incumbent outside CP-SAT: the next solve may time out.
    model.add(moves == count if proven else moves <= count)
    for row, table in zip(choices, selected):
        model.add_hint(row[table], 1)
    model.maximize(score)
    preference = _search(model, solver, deadline, stages, "PREFERENCE")
    global_optimum = False
    if preference in {"FEASIBLE", "OPTIMAL"}:
        next_count, next_reward = solver.value(moves), solver.value(score)
        if (next_count, -next_reward) < (count, -reward):
            selected = _tables(solver, choices)
            count, reward = next_count, next_reward
        proven = proven or count == metrics["movementBound"]
        global_optimum = proven and preference == "OPTIMAL" and reward == next_reward
    elif preference == "INFEASIBLE":
        raise RuntimeError("Preference model excluded its known movement-stage incumbent.")
    elif preference == "MODEL_INVALID":
        result["status"] = "MODEL_INVALID"
        return []

    metrics.update(movementCount=count, preferenceScore=reward, minimumMovementProven=proven)
    result["status"] = "OPTIMAL" if global_optimum else "FEASIBLE"
    return selected


def solve(scenario: Scenario, previous_plan: Plan | None = None,
          options: SolverOptions | None = None) -> Result:
    """Seat a validated scenario, or repair it against a feasible prior plan.

    The caller validates shape and references and binds the baseline to the event.
    All stages share a wall-clock budget. Independent verification follows solving.
    """
    result, _ = solve_with_remedies(scenario, previous_plan, options)
    return result


def _solver_options(options: SolverOptions | None) -> tuple[int, int]:
    options = {} if options is None else options
    limit = options.get("timeLimitSeconds", 30)
    seed = options.get("randomSeed", 0)
    if (options.keys() - {"timeLimitSeconds", "randomSeed"}
            or type(limit) is not int or not 1 <= limit <= 120
            or type(seed) is not int or not 0 <= seed <= 2147483647):
        raise ValueError("Invalid solver options; see input.schema.json")
    return limit, seed


def solve_with_remedies(scenario: Scenario, previous_plan: Plan | None = None,
                        options: SolverOptions | None = None) -> tuple[Result, list[RemedyPreview]]:
    """Return the canonical result plus up to three feasible, unapplied trial snapshots.

    The original result describes edits requiring approval. A trial has no plan
    ID until the backend independently verifies and stores the modified draft.
    """
    limit, seed = _solver_options(options)

    start = monotonic()
    deadline = start + limit
    result = _solve_candidate(scenario, previous_plan, seed, start, deadline)
    previews: list[RemedyPreview] = []
    if result["status"] != "INFEASIBLE":
        return result, previews

    result["diagnostics"] = diagnose(scenario, deadline)
    if result["diagnostics"] and monotonic() < deadline:
        for description, ids, trial in proposed_edits(scenario):
            trial_start = monotonic()
            if trial_start >= deadline:
                break
            candidate = _solve_candidate(trial, previous_plan, seed, trial_start, deadline)
            if candidate["status"] in {"FEASIBLE", "OPTIMAL"}:
                previews.append(RemedyPreview(description, ids, trial, candidate))
                result["diagnostics"].append({
                    "message": f"Feasible trial ({candidate['status']}). {description}",
                    "relatedIds": ids,
                })
            if len(previews) == 3 or monotonic() >= deadline:
                break
    result["metrics"]["durationMs"] = round((monotonic() - start) * 1000)
    return result, previews


def _solve_candidate(scenario: Scenario, previous_plan: Plan | None, seed: int,
                     start: float, deadline: float) -> Result:
    """Run one solve. A trial cannot recursively propose more edits."""
    model, choices, unit_of = build_hard_model(scenario)
    solver = cp_model.CpSolver()
    solver.parameters.random_seed = seed
    result: Result = {
        "source": "SOLVER", "status": "UNKNOWN", "assignments": [],
        "verification": "UNCHECKED", "stages": [], "diagnostics": [],
        "verifiedAlternatives": [],
        "metrics": {
            "assignedGuests": 0, "hardViolations": None, "preferenceScore": None,
            "movementCount": None, "movementBound": None, "minimumMovementProven": False,
            "durationMs": None,
        },
    }
    if previous_plan is None:
        score = preference_expression(model, scenario, choices, unit_of)
        # A constant score cannot distinguish plans. Preserve the feasibility-only
        # path (and its status contract) for these scenarios.
        stage = "FEASIBILITY" if isinstance(score, int) else "PREFERENCE"
        if stage == "PREFERENCE":
            model.maximize(score)
        status = _search(model, solver, deadline, result["stages"], stage)
        result["status"] = status
        selected = []
        if status in {"OPTIMAL", "FEASIBLE"}:
            selected = _tables(solver, choices)
            result["metrics"]["preferenceScore"] = solver.value(score)
            if stage == "FEASIBILITY":
                result["status"] = "FEASIBLE"
    else:
        selected = _repair(model, choices, unit_of, scenario, previous_plan, solver, deadline, result)

    if result["status"] in {"OPTIMAL", "FEASIBLE"}:
        result["assignments"] = [{"guestId": gid, "tableId": selected[index]}
                                 for gid, index in unit_of.items()]
    result["metrics"]["assignedGuests"] = len(result["assignments"])
    result["metrics"]["durationMs"] = round((monotonic() - start) * 1000)
    return result
