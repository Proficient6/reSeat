"""On-demand counterfactual for one guest in an existing real repair draft."""
from dataclasses import dataclass
from time import monotonic
from typing import Literal

from ortools.sat.python import cp_model

from .model import build_hard_model
from .objectives import movement_expression, preference_expression
from .solver import _search, _solver_options, _tables
from .types import Assignment, Plan, Scenario, SolverOptions, SolverStatus


@dataclass
class MoveExplanation:
    conclusion: Literal["CAN_STAY", "MUST_MOVE_AT_MINIMUM", "UNCHANGED", "NOT_RETAINED", "UNRESOLVED"]
    message: str
    minimum_moves: int | None = None
    counterfactual_status: SolverStatus | None = None
    alternative_assignments: list[Assignment] | None = None
    alternative_score: int | None = None


def explain_move(scenario: Scenario, previous_plan: Plan, repaired_plan: Plan,
                 guest_id: str, options: SolverOptions | None = None) -> MoveExplanation:
    """Explain movement for the exact scenario snapshot and baseline used for repaired_plan.

    Supply trusted, schema-validated plan records. The caller binds the scenario
    and baseline to the job that produced the repair. The counterfactual has
    its own time budget and never modifies either plan or the scenario.
    """
    limit, seed = _solver_options(options)
    deadline = monotonic() + limit
    if (previous_plan["eventId"] != repaired_plan["eventId"]
            or previous_plan["eventVersion"] >= repaired_plan["eventVersion"]):
        raise ValueError("Expected an earlier baseline from the same event.")
    prior = previous_plan["result"]
    result = repaired_plan["result"]
    if prior["status"] not in {"FEASIBLE", "OPTIMAL"} or result["source"] != "SOLVER":
        raise ValueError("Expected a feasible baseline and a real solver result.")
    if result["status"] not in {"FEASIBLE", "OPTIMAL"}:
        return MoveExplanation("UNRESOLVED", "There is no feasible repair draft to explain.")
    old = {a["guestId"]: a["tableId"] for a in prior["assignments"]}
    seats = {a["guestId"]: a["tableId"] for a in result["assignments"]}
    if len(old) != len(prior["assignments"]) or len(seats) != len(result["assignments"]):
        raise ValueError("Duplicate guest in the supplied plan assignments.")
    confirmed = {g["id"] for g in scenario["guests"] if g["rsvpStatus"] == "CONFIRMED"}
    if seats.keys() != confirmed:
        raise ValueError("The repair roster differs from the supplied scenario.")
    count = sum(old[g] != seats[g] for g in old.keys() & seats.keys())
    if count != result["metrics"]["movementCount"]:
        raise ValueError("Repair movement count does not match the supplied baseline.")
    if guest_id not in old or guest_id not in seats:
        return MoveExplanation("NOT_RETAINED", f"{guest_id} has no retained move to explain.")
    origin = old[guest_id]
    if seats[guest_id] == origin:
        return MoveExplanation("UNCHANGED", f"{guest_id} stayed at {origin} in the selected repair.")
    if not result["metrics"]["minimumMovementProven"]:
        return MoveExplanation("UNRESOLVED", "The repair has no proven minimum move count.")

    model, choices, unit_of = build_hard_model(scenario)
    moves = movement_expression(previous_plan, choices, unit_of)
    model.add(moves == count)
    # An absent choice is fixed zero (closed, ineligible, or excluded by a lock).
    model.add(choices[unit_of[guest_id]].get(origin, 0) == 1)
    score = preference_expression(model, scenario, choices, unit_of)
    model.maximize(score)
    solver = cp_model.CpSolver()
    solver.parameters.random_seed = seed
    status = _search(model, solver, deadline, [], "PREFERENCE")
    movement = f"{count} move" if count == 1 else f"{count} moves"
    if status == "INFEASIBLE":
        message = f"Keeping {guest_id} at {origin} is infeasible with exactly {movement}."
        if origin not in {t["id"] for t in scenario["tables"] if t["active"]}:
            message += f" The previous table {origin} is unavailable."
        return MoveExplanation("MUST_MOVE_AT_MINIMUM", message, count, status)
    if status not in {"OPTIMAL", "FEASIBLE"}:
        return MoveExplanation("UNRESOLVED", f"Search ended with {status} before establishing whether "
                               f"{guest_id} could stay at {origin}.", count, status)

    selected = _tables(solver, choices)
    assignments = [{"guestId": gid, "tableId": selected[index]} for gid, index in unit_of.items()]
    reward = solver.value(score)
    message = f"{guest_id} can stay at {origin} with {movement} and preference score {reward}."
    original_score = result["metrics"]["preferenceScore"]
    if reward == original_score:
        message += " This matches both objective values of the selected repair."
    elif status == "OPTIMAL" and original_score is not None and reward < original_score:
        message += f" Keeping this guest here costs at least {original_score - reward} preference points relative to the selected repair."
    return MoveExplanation("CAN_STAY", message, count, status, assignments, reward)
