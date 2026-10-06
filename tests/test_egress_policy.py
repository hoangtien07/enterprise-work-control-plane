"""DataEgressPolicy + ModelBroker egress wiring (Q38, M-EA5 item 1).

DoD: tenant classified sensitive → nội dung file/tool-output không rời
runtime tới model call — spy client chứng minh gateway không nhận được
byte nào khi policy refuse. Tenant không khai báo → sensitive
(fail-closed); demo/default được phép (Q5-amend-2).
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ewcp.kernel.errors import KernelError
from ewcp.policy.egress import (
    DataEgressPolicy,
    EgressDenied,
    NON_SENSITIVE,
    SENSITIVE,
)
from ewcp.runtime.model_broker import ModelBroker


class _SpyClient:
    """Provider stub — ghi nhận mọi call để chứng minh không byte nào
    rời runtime khi egress bị refuse."""

    def __init__(self):
        self.calls: list[dict] = []

    def complete(self, model, messages, **kwargs):
        self.calls.append({"model": model, "messages": messages, **kwargs})
        return {
            "text": "ok",
            "usage": {"total_tokens": 100},
        }


def _broker(policy=None) -> tuple[ModelBroker, _SpyClient]:
    spy = _SpyClient()
    broker = ModelBroker(
        client=spy,
        price_per_mtok_usd=Decimal("0.4"),
        cap_usd=Decimal("0.10"),
        max_output_tokens=512,
        egress_policy=policy or DataEgressPolicy(),
    )
    return broker, spy


def _complete_args(**over):
    args = {
        "virtual_key": "vk-x",
        "workrun_id": "wr-1",
        "model": "m",
        "messages": [
            {"role": "user", "content": "file content bytes never leave"}
        ],
    }
    args.update(over)
    return args


class TestPolicyUnit:
    def test_unknown_tenant_refuses(self):
        """Fail-closed: tenant không khai báo classification → sensitive."""
        policy = DataEgressPolicy()
        assert not policy.allows("acme-real")
        assert policy.classification("acme-real") == SENSITIVE
        with pytest.raises(EgressDenied):
            policy.check("acme-real")

    def test_demo_and_default_builtin_allow(self):
        """Q5-amend-2: demo lane chỉ chạy fixture ẩn danh → allow."""
        policy = DataEgressPolicy()
        assert policy.allows("demo")
        assert policy.allows("default")
        policy.check("demo")

    def test_env_map_wires_classification(self):
        policy = DataEgressPolicy.from_env(
            {"EWCP_TENANT_DATA_CLASS": "acme=non_sensitive,beta=sensitive"}
        )
        assert policy.allows("acme")
        assert not policy.allows("beta")
        assert not policy.allows("gamma")  # không khai báo → sensitive

    def test_env_can_classify_demo_sensitive(self):
        """Deploy muốn siết cả demo lane — env override builtin allow."""
        policy = DataEgressPolicy.from_env(
            {"EWCP_TENANT_DATA_CLASS": "demo=sensitive"}
        )
        assert not policy.allows("demo")

    def test_env_rejects_unknown_class(self):
        with pytest.raises(KernelError):
            DataEgressPolicy.from_env(
                {"EWCP_TENANT_DATA_CLASS": "acme=secret"}
            )

    def test_env_rejects_malformed_entry(self):
        with pytest.raises(KernelError):
            DataEgressPolicy.from_env(
                {"EWCP_TENANT_DATA_CLASS": "not-a-pair"}
            )

    def test_classifications_rejects_unknown_at_construct(self):
        with pytest.raises(KernelError):
            DataEgressPolicy({"acme": "purple"})

    def test_none_tenant_is_sensitive(self):
        """Session không gắn tenant → fail-closed."""
        with pytest.raises(EgressDenied):
            DataEgressPolicy().check(None)


class TestBrokerEgress:
    def test_sensitive_tenant_data_never_reaches_model(self):
        """DoD: complete() deny trước khi gọi client — spy thấy 0 call
        kể cả khi message chứa nội dung file."""
        broker, spy = _broker(DataEgressPolicy())
        key = broker.open_session("wr-1", tenant_id="acme")
        with pytest.raises(EgressDenied, match="egress refused"):
            broker.complete(
                **_complete_args(
                    virtual_key=key,
                    messages=[{
                        "role": "user",
                        "content": "private file body",
                    }],
                )
            )
        assert spy.calls == []  # không byte nào rời runtime

    def test_sensitive_tenant_refuses_before_provider_call(self):
        """Deny xảy ra dù virtual key hợp lệ và budget còn — egress
        check đứng giữa resolve và gateway/client."""
        broker, spy = _broker(DataEgressPolicy())
        key = broker.open_session("wr-1", tenant_id="acme")
        for _ in range(3):
            with pytest.raises(EgressDenied):
                broker.complete(
                    **_complete_args(virtual_key=key)
                )
        assert spy.calls == []

    def test_demo_tenant_egress_allowed(self):
        """Q5-amend-2: demo tenant qua gateway như cũ."""
        broker, spy = _broker()
        key = broker.open_session("wr-1", tenant_id="demo")
        out = broker.complete(**_complete_args(virtual_key=key))
        assert out["text"] == "ok"
        assert len(spy.calls) == 1

    def test_env_classified_tenant_allowed(self):
        broker, spy = _broker(
            DataEgressPolicy.from_env(
                {"EWCP_TENANT_DATA_CLASS": "acme=non_sensitive"}
            )
        )
        key = broker.open_session("wr-1", tenant_id="acme")
        broker.complete(**_complete_args(virtual_key=key))
        assert len(spy.calls) == 1

    def test_tool_outputs_also_blocked(self):
        """Tool-call payload (file content qua tool result) cũng chịu
        cùng gate — deny trước khi cả turn rời runtime."""
        broker, spy = _broker(DataEgressPolicy())
        key = broker.open_session("wr-1", tenant_id="acme")
        with pytest.raises(EgressDenied):
            broker.complete(
                **_complete_args(
                    virtual_key=key,
                    messages=[
                        {"role": "assistant",
                         "tool_calls": [{"id": "1"}]},
                        {"role": "tool",
                         "content": "tool output with file bytes"},
                    ],
                )
            )
        assert spy.calls == []

    def test_egress_error_is_kernel_error(self):
        """EgressDenied là KernelError — caller bắt qua base class như
        ModelGovernanceError."""
        broker, _ = _broker()
        key = broker.open_session("wr-1", tenant_id="acme")
        with pytest.raises(KernelError):
            broker.complete(**_complete_args(virtual_key=key))
