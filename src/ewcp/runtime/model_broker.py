"""Model broker — per-WorkRun virtual keys over the LLMGateway (M-EA3).

Invariant 7: every paid model call in the general lane goes through the
kernel gateway under a WorkRun-scoped virtual key — adapters never see
a provider credential. The broker mints an opaque key when the executor
opens the run's session, binds it to a BudgetGuard charged at
`cap_usd`, and resolves key -> guard on every call. Unknown key, key
minted for another run, or a spent budget deny BEFORE the provider
client is invoked (fail-closed). Guards re-seed spent spend from the
durable ledger so a restart cannot reset a run's cap.

In-process seam: the kernel is mounted in the gateway process, so the
embedding adapter resolves the live broker via `get_broker()` —
`create_app` publishes the wired instance (or clears it).
"""

from __future__ import annotations

import secrets
import threading
from dataclasses import dataclass
from decimal import Decimal

from ewcp.kernel.errors import KernelError
from ewcp.runtime.llm_gateway import BudgetGuard, LLMGateway, ModelClient

_BROKER: "ModelBroker | None" = None
_BROKER_LOCK = threading.Lock()


def set_broker(broker: "ModelBroker | None") -> None:
    """Publish (or clear) the process broker — called by create_app."""
    global _BROKER
    with _BROKER_LOCK:
        _BROKER = broker


def get_broker() -> "ModelBroker | None":
    """The broker serving this process — None when unwired."""
    with _BROKER_LOCK:
        return _BROKER


@dataclass
class _Session:
    workrun_id: str
    guard: BudgetGuard


class ModelGovernanceError(KernelError):
    """Virtual-key resolution or session binding failed — deny closed."""


class ModelBroker:
    """Mint and serve WorkRun-scoped virtual keys for governed calls.

    `complete()` is the governed entry point the embedding adapter
    calls: key lookup -> gateway precheck/reserve/call/meter/charge.
    """

    def __init__(
        self,
        *,
        client: ModelClient,
        price_per_mtok_usd: Decimal,
        cap_usd: Decimal,
        max_output_tokens: int,
        store=None,
    ) -> None:
        self._gw = LLMGateway(
            client=client,
            price_per_1k_tokens_usd=price_per_mtok_usd / Decimal("1000"),
            store=store,
        )
        self._cap = Decimal(cap_usd)
        self._max_output_tokens = int(max_output_tokens)
        self._store = store
        self._lock = threading.Lock()
        self._by_key: dict[str, _Session] = {}
        self._key_by_run: dict[str, str] = {}

    @property
    def cap_usd(self) -> Decimal:
        return self._cap

    def open_session(self, workrun_id: str) -> str:
        """Mint (or return) the run's virtual key. Stable for the run's
        lifetime — a fresh key only after close_session or restart."""
        with self._lock:
            key = self._key_by_run.get(workrun_id)
            if key is not None:
                return key
            key = f"vk-{workrun_id}-{secrets.token_hex(8)}"
            spent = Decimal("0")
            if self._store is not None:
                spent = sum(
                    e.usd for e in self._store.load_ledger(workrun_id)
                )
            guard = BudgetGuard(
                workrun_id=workrun_id,
                cap_usd=self._cap,
                spent_usd=spent,
            )
            self._by_key[key] = _Session(workrun_id, guard)
            self._key_by_run[workrun_id] = key
            return key

    def close_session(self, workrun_id: str) -> None:
        """Retire the run's key — terminal accounting stays in the
        ledger; the key itself can no longer spend."""
        with self._lock:
            key = self._key_by_run.pop(workrun_id, None)
            if key is not None:
                self._by_key.pop(key, None)

    def _resolve(self, virtual_key: str, workrun_id: str) -> _Session:
        session = self._by_key.get(virtual_key)
        if session is None:
            raise ModelGovernanceError(
                f"unknown virtual key for run {workrun_id} — denied "
                "(fail-closed)"
            )
        if session.workrun_id != workrun_id:
            raise ModelGovernanceError(
                "virtual key does not belong to run "
                f"{workrun_id} — denied (fail-closed)"
            )
        return session

    def complete(
        self,
        *,
        virtual_key: str,
        workrun_id: str,
        model: str,
        messages: list[dict],
        tools: list | None = None,
        tool_choice=None,
        max_output_tokens: int | None = None,
        **kwargs,
    ) -> dict:
        """Governed completion: key -> guard -> gateway -> client."""
        with self._lock:
            session = self._resolve(virtual_key, workrun_id)
        bound = (
            max_output_tokens
            if max_output_tokens is not None
            else self._max_output_tokens
        )
        return self._gw.complete(
            session.guard,
            model,
            messages,
            max_output_tokens=bound,
            virtual_key=virtual_key,
            tools=tools,
            tool_choice=tool_choice,
            **kwargs,
        )
