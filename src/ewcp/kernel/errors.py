"""Kernel errors — explicit, typed, never silent."""


class KernelError(Exception):
    """Base for all kernel errors."""


class UnregisteredStrategy(KernelError):
    """Dispatch hit an ExecutionStrategy with no registered executor.

    Expected day-1 for FOUNDATION_AGENT: the seam exists, the adapter is
    pulled in later by gate evidence (M9 — abstraction pulled, not pushed).
    """


class UnregisteredOutcome(KernelError):
    """A GOVERNED_OUTCOME task named an outcome_type with no OutcomeSpec."""


class CapabilityDenied(KernelError):
    """Capability Gateway denied an action — fail-closed by default."""


class VerificationFailed(KernelError):
    """End-state verification rejected a candidate completion."""


class CandidateCompletionOnly(KernelError):
    """Raised when something tries to close a WorkRun on self-report alone."""


class InvalidTransition(KernelError):
    """Illegal WorkRun status transition (terminal states are sticky)."""


class BudgetExceeded(KernelError):
    """LLM gateway budget cap hit for a WorkRun."""


class BudgetCapMismatch(KernelError):
    """Declared cap differs from the budget account's pinned cap."""


class BudgetAdmissionStateError(KernelError):
    """Admission lifecycle violation — settling a released reservation,
    releasing a settled one, or touching a reservation that does not
    exist."""
