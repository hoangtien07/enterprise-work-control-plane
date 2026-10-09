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


class TenantBudgetExceeded(BudgetExceeded):
    """Tenant window cap (day/month) denied spend — a BudgetExceeded
    whose scope is the tenant's rolling window, not one run's account.
    Carries the structured fields the API reports: which tenant, which
    window, the spend measured inside it, and the configured cap."""

    def __init__(
        self,
        *,
        tenant_id: str,
        window: str,
        spend_usd,
        cap_usd,
    ) -> None:
        self.tenant_id = tenant_id
        self.window = window
        self.spend_usd = spend_usd
        self.cap_usd = cap_usd
        super().__init__(
            f"{tenant_id}: {window}-window tenant spend ${spend_usd}"
            f" + new spend would breach cap ${cap_usd}"
        )


class BudgetCapMismatch(KernelError):
    """Declared cap differs from the budget account's pinned cap."""


class BudgetAdmissionStateError(KernelError):
    """Admission lifecycle violation — settling a released reservation,
    releasing a settled one, or touching a reservation that does not
    exist."""
