"""Public interface for the future CP-SAT worker."""
from .types import Plan, Result, Scenario, SolverOptions


def solve(scenario: Scenario, previous_plan: Plan | None = None,
          options: SolverOptions | None = None) -> Result:
    """Accept a canonical scenario and optional prior Plan envelope; return output.schema.json.

    The caller binds a prior plan to the same event. Member 1 owns modeling,
    stage evidence and diagnostics. Independent verification follows solving.
    """
    raise NotImplementedError("CP-SAT implementation is pending. Use the separate fixture service for mock runs.")
