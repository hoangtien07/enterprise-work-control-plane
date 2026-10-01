"""LLM gateway — every paid model call goes through here.

Multi-provider by design (founder constraint: optimize $/verified-outcome).
M-0 keeps the seam thin: a BudgetGuard per WorkRun + a ModelClient protocol.
LiteLLM (or equivalent) plugs in later — pulled by the first real LLM_STEP
task, not pushed now.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from ewcp.kernel.errors import BudgetExceeded


@dataclass
class BudgetGuard:
    """Per-WorkRun spend cap — deny further calls once exceeded."""

    workrun_id: str
    cap_usd: Decimal
    spent_usd: Decimal = Decimal("0")

    def charge(self, usd: Decimal) -> None:
        if self.spent_usd + usd > self.cap_usd:
            raise BudgetExceeded(
                f"{self.workrun_id}: ${self.spent_usd + usd} > cap ${self.cap_usd}"
            )
        self.spent_usd += usd


class ModelClient(Protocol):
    """Provider-agnostic completion seam — LiteLLM-compatible signature."""

    def complete(self, model: str, messages: list[dict], **kwargs: object) -> dict:
        ...


class LLMGateway:
    """Routes model calls: budget check -> client -> cost accounting."""

    def __init__(self, client: ModelClient, price_per_1k_tokens_usd: Decimal) -> None:
        self._client = client
        self._price = price_per_1k_tokens_usd

    def complete(self, guard: BudgetGuard, model: str,
                 messages: list[dict], **kwargs: object) -> dict:
        resp = self._client.complete(model=model, messages=messages, **kwargs)
        usage = resp.get("usage", {})
        tokens = Decimal(usage.get("total_tokens", 0))
        guard.charge(tokens * self._price / Decimal("1000"))
        return resp
