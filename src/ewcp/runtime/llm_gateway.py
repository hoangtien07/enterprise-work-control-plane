"""LLM gateway — every paid model call goes through here.

Multi-provider by design (founder constraint: optimize $/verified-outcome).
Budget rules (founder Q8): deny at cap *before* the call, deny on missing
usage — never charge what we can't account for. Every charge lands in a
ledger for audit.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Protocol

from ewcp.kernel.errors import BudgetExceeded
from ewcp.kernel.models import SpendEntry

__all__ = ["BudgetGuard", "LLMGateway", "ModelClient", "SpendEntry"]


@dataclass
class BudgetGuard:
    """Per-WorkRun spend cap — deny further calls once exceeded.

    `reserved_usd` holds worst-case cost during an in-flight call:
    precheck alone only stops a call when the cap is *already* spent,
    so a call's actual (bigger) cost could overshoot the cap — the
    reservation closes that gap (precheck+reserve before the provider
    call, reconcile the metered charge after).
    """

    workrun_id: str
    cap_usd: Decimal
    spent_usd: Decimal = Decimal("0")
    reserved_usd: Decimal = Decimal("0")
    ledger: list[SpendEntry] = field(default_factory=list)

    def precheck(self) -> None:
        """Deny before the call when the cap is already spent (Q8)."""
        if self.spent_usd >= self.cap_usd:
            raise BudgetExceeded(
                f"{self.workrun_id}: budget spent — ${self.spent_usd} >= cap ${self.cap_usd}"
            )

    def reserve(self, usd: Decimal) -> None:
        """Hold worst-case cost before the call — denied when
        spent + already-reserved + this reserve would breach the cap.
        Fail-closed means the provider is never invoked."""
        if usd < 0:
            raise ValueError("cannot reserve a negative amount")
        if self.spent_usd + self.reserved_usd + usd > self.cap_usd:
            raise BudgetExceeded(
                f"{self.workrun_id}: ${self.spent_usd + self.reserved_usd + usd}"
                f" worst-case > cap ${self.cap_usd}"
            )
        self.reserved_usd += usd

    def release(self, usd: Decimal) -> None:
        """Free a reservation after the call reconciles (or errors)."""
        self.reserved_usd = max(Decimal("0"), self.reserved_usd - usd)

    def charge(
        self,
        usd: Decimal,
        model: str = "",
        tokens: int = 0,
        virtual_key: str = "",
    ) -> SpendEntry:
        if usd < 0:
            raise ValueError("cannot charge a negative amount")
        if self.spent_usd + usd > self.cap_usd:
            raise BudgetExceeded(
                f"{self.workrun_id}: ${self.spent_usd + usd} > cap ${self.cap_usd}"
            )
        self.spent_usd += usd
        entry = SpendEntry(
            workrun_id=self.workrun_id,
            model=model,
            tokens=tokens,
            usd=usd,
            virtual_key=virtual_key,
        )
        self.ledger.append(entry)
        return entry


class ModelClient(Protocol):
    """Provider-agnostic completion seam — LiteLLM-compatible signature."""

    def complete(self, model: str, messages: list[dict], **kwargs: object) -> dict:
        ...


class LLMGateway:
    """Routes model calls: budget pre-check -> client -> metered accounting.

    `store` (optional) persists every SpendEntry — the ledger must survive
    a restart so budget accounting is auditable, not just in-memory."""

    def __init__(
        self,
        client: ModelClient,
        price_per_1k_tokens_usd: Decimal,
        store: object | None = None,
    ) -> None:
        self._client = client
        self._price = price_per_1k_tokens_usd
        self._store = store

    @staticmethod
    def _est_prompt_tokens(messages: list[dict]) -> int:
        """Worst-case input estimate — ~2 chars/token for Vietnamese
        prompts so len/2 over-estimates English but stays honest for
        the tenant's real workload."""
        return max(
            1,
            sum(len(str(m.get("content", ""))) for m in messages) // 2,
        )

    def complete(self, guard: BudgetGuard, model: str,
                 messages: list[dict], max_output_tokens: int | None = None,
                 virtual_key: str = "",
                 **kwargs: object) -> dict:
        """precheck -> reserve worst-case -> call -> meter -> release.

        `max_output_tokens` bounds the response AND prices the
        reservation: the gateway reserves (est prompt + max_output) *
        price before the provider is invoked — a call that could
        breach the cap is denied before money is spent."""
        guard.precheck()  # deny at cap — client must not be invoked
        reserved: Decimal | None = None
        if max_output_tokens is not None:
            if max_output_tokens <= 0:
                raise ValueError("max_output_tokens must be positive")
            est = self._est_prompt_tokens(messages) + max_output_tokens
            reserved = Decimal(est) * self._price / Decimal("1000")
            guard.reserve(reserved)
        try:
            if max_output_tokens is not None:
                kwargs.setdefault("max_output_tokens", max_output_tokens)
            resp = self._client.complete(
                model=model, messages=messages, **kwargs
            )
            usage = resp.get("usage") or {}
            tokens = usage.get("total_tokens")
            if tokens is None:
                # Founder Q8: missing usage -> deny, never charge blind
                raise BudgetExceeded(
                    f"{guard.workrun_id}: provider returned no usage — denying "
                    "charge accounting (fail-closed)"
                )
            usd = Decimal(tokens) * self._price / Decimal("1000")
            entry = guard.charge(
                usd,
                model=model,
                tokens=int(tokens),
                virtual_key=virtual_key,
            )
            if self._store is not None:
                self._store.save_spend(entry)
            return resp
        finally:
            if reserved is not None:
                guard.release(reserved)
