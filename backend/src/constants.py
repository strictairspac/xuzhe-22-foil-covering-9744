from enum import StrEnum


class Role(StrEnum):
    ADMIN = "admin"
    OPERATOR = "operator"
    VIEWER = "viewer"


class Status(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class Action(StrEnum):
    NEW_INPUT = "input.created"
    QUEUE = "run.queued"
    COMPLETE = "run.finished"
    ROLLS_REGISTERED = "rolls.registered"
    ROLLS_CORRECTED = "rolls.corrected"
    CONTRACT_VERSIONED = "contract.versioned"
    TRIAL_RECORDED = "trial.recorded"
    CHANGE_RECORDED = "change.recorded"
    CHANGE_VERIFIED = "change.verified"
    CHANGE_ACTIVATED = "change.activated"


class TrialState(StrEnum):
    RECORDED = "recorded"
    VERIFIED = "verified"
    INVALIDATED = "invalidated"


class ChangeState(StrEnum):
    PENDING = "pending"
    VERIFIED = "verified"
    ACTIVE = "active"
    FAILED = "failed"


WRITERS = frozenset({Role.ADMIN, Role.OPERATOR})
LEASE_MS = 60_000
MAX_ATTEMPTS = 3
