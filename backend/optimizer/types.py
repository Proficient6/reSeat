"""Static Python wire types. The JSON Schemas govern runtime validation."""
from typing import Literal, NotRequired, TypedDict


class Group(TypedDict):
    id: str
    name: str


class TagPreference(TypedDict):
    tag: str
    weight: int
    confirmed: bool


class Guest(TypedDict):
    id: str
    name: str
    groupId: NotRequired[str]
    rsvpStatus: Literal["CONFIRMED", "PENDING", "CANCELLED"]
    requiresAccessibleSeat: bool
    preferences: list[TagPreference]
    lockedTableId: NotRequired[str]


class Table(TypedDict):
    id: str
    capacity: int
    accessibleSlots: int
    active: bool
    x: float
    y: float
    tags: list[str]


class Constraint(TypedDict):
    id: str
    type: Literal["SEPARATE", "TOGETHER", "GROUP_TOGETHER"]
    guestIds: NotRequired[list[str]]
    groupId: NotRequired[str]
    hard: bool
    weight: NotRequired[int]
    confirmed: bool


class Scenario(TypedDict):
    groups: list[Group]
    guests: list[Guest]
    tables: list[Table]
    constraints: list[Constraint]


class SolverOptions(TypedDict, total=False):
    timeLimitSeconds: int
    randomSeed: int


type SolverStatus = Literal["OPTIMAL", "FEASIBLE", "INFEASIBLE", "UNKNOWN", "MODEL_INVALID"]


class Assignment(TypedDict):
    guestId: str
    tableId: str


class Metrics(TypedDict):
    assignedGuests: int
    hardViolations: int | None
    preferenceScore: int | None
    movementCount: int | None
    durationMs: int | None
    movementBound: float | None
    minimumMovementProven: bool


class Stage(TypedDict):
    stage: Literal["FEASIBILITY", "MOVEMENT", "PREFERENCE"]
    status: SolverStatus


class Diagnostic(TypedDict):
    message: str
    relatedIds: list[str]


class Alternative(TypedDict):
    description: str
    verifiedPlanId: str


class Result(TypedDict):
    source: Literal["MOCK", "SOLVER"]
    status: SolverStatus
    assignments: list[Assignment]
    verification: Literal["UNCHECKED", "FIXTURE_CHECKED", "VERIFIED", "REJECTED"]
    metrics: Metrics
    stages: list[Stage]
    diagnostics: list[Diagnostic]
    verifiedAlternatives: list[Alternative]


class Plan(TypedDict):
    planId: str
    eventId: str
    eventVersion: int
    result: Result
