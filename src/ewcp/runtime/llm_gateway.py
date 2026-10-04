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
    """Per-WorkRun spend cap — deny further calls once exceeded."""

    workrun_id: str
    cap_usd: Decimal
    spent_usd: Decimal = Decimal("0")
    ledger: list[SpendEntry] = field(default_factory=list)

    def precheck(self) -> None:
        """Deny before the call when the cap is already spent (Q8)."""
        if self.spent_usd >= self.cap_usd:
            raise BudgetExceeded(
                f"{self.workrun_id}: budget spent — ${self.spent_usd} >= cap ${self.cap_usd}"
            )

    def charge(
        self, usd: Decimal, model: str = "", tokens: int = 0
    ) -> SpendEntry:
        if usd < 0:
            raise ValueError("cannot charge a negative amount")
        if self.spent_usd + usd > self.cap_usd:
            raise BudgetExceeded(
                f"{self.workrun_id}: ${self.spent_usd + usd} > cap ${self.cap_usd}"
            )
        self.spent_usd += usd
        entry = SpendEntry(
            workrun_id=self.workrun_id, model=model, tokens=tokens, usd=usd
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

    def complete(self, guard: BudgetGuard, model: str,
                 messages: list[dict], **kwargs: object) -> dict:
        guard.precheck()  # deny at cap — client must not be invoked
        resp = self._client.complete(model=model, messages=messages, **kwargs)
        usage = resp.get("usage") or {}
        tokens = usage.get("total_tokens")
        if tokens is None:
            # Founder Q8: missing usage -> deny, never charge blind
            raise BudgetExceeded(
                f"{guard.workrun_id}: provider returned no usage — denying "
                "charge accounting (fail-closed)"
            )
        usd = Decimal(tokens) * self._price / Decimal("1000")
        entry = guard.charge(usd, model=model, tokens=int(tokens))
        if self._store is not None:
            self._store.save_spend(entry)
        return resp
