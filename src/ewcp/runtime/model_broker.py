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

import logging
import secrets
import threading
import time
from dataclasses import dataclass
from decimal import Decimal

from ewcp.kernel.errors import KernelError, TenantBudgetExceeded
from ewcp.runtime.llm_gateway import BudgetGuard, LLMGateway, ModelClient

_log = logging.getLogger(__name__)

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
    tenant_id: str | None = None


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
        egress_policy=None,
        window_caps: tuple = (),
    ) -> None:
        self._gw = LLMGateway(
            client=client,
            price_per_1k_tokens_usd=price_per_mtok_usd / Decimal("1000"),
            store=store,
        )
        self._cap = Decimal(cap_usd)
        self._max_output_tokens = int(max_output_tokens)
        self._store = store
        # P1 tenant day/month ceilings: (name, window_seconds, cap)
        # tuples checked per-call against the shared ledger. A real
        # breach denies BEFORE the provider is invoked; a failed spend
        # read is best-effort here (pane path) — the governed
        # /budget/admissions endpoint fails closed instead.
        self._window_caps = window_caps
        # Q38/M-EA5: per-tenant data-egress gate checked on every
        # governed call BEFORE the provider client is invoked. None
        # -> default policy (unlisted tenants refuse, fail-closed).
        if egress_policy is None:
            from ewcp.policy.egress import DataEgressPolicy

            egress_policy = DataEgressPolicy()
        self._egress = egress_policy
        self._lock = threading.Lock()
        self._by_key: dict[str, _Session] = {}
        self._key_by_run: dict[str, str] = {}

    @property
    def cap_usd(self) -> Decimal:
        return self._cap

    def open_session(
        self, workrun_id: str, tenant_id: str | None = None
    ) -> str:
        """Mint (or return) the run's virtual key. Stable for the run's
        lifetime — a fresh key only after close_session or restart.
        ``tenant_id`` binds the session's data-egress classification:
        every governed call under this key checks it before payload
        leaves the runtime (Q38)."""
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
            self._by_key[key] = _Session(workrun_id, guard, tenant_id)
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

    def _check_tenant_windows(self, tenant_id: str | None) -> None:
        """P1 tenant day/month ceilings — deny BEFORE the provider
        call when the tenant's rolling-window spend is at cap. The
        pane path is best-effort on store errors (log + proceed):
        the governed admission endpoint owns the fail-closed read."""
        if not self._window_caps or tenant_id is None:
            return
        if self._store is None:
            return
        now = time.time()
        for name, secs, cap in self._window_caps:
            try:
                spend = self._store.tenant_spend(tenant_id, now - secs)
            except TenantBudgetExceeded:
                raise
            except Exception:
                _log.warning(
                    "tenant %s %s-window spend read failed — "
                    "pane best-effort, call proceeds",
                    tenant_id,
                    name,
                )
                continue
            if spend >= cap:
                raise TenantBudgetExceeded(
                    tenant_id=tenant_id,
                    window=name,
                    spend_usd=spend,
                    cap_usd=cap,
                )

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
        """Governed completion: key -> egress check -> tenant window
        cap -> guard -> gateway -> client."""
        with self._lock:
            session = self._resolve(virtual_key, workrun_id)
        # Q38: tenant classified sensitive -> the whole turn payload
        # (messages + tool outputs) must not leave the runtime — deny
        # before the gateway/client ever sees it
        self._egress.check(session.tenant_id)
        self._check_tenant_windows(session.tenant_id)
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
