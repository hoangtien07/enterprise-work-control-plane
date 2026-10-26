"""W2 CONTRACT_V4 K-lane tests — exercise real source, not the reference
validator. RED against checkpoint d0d1dd28: write-client scheme/3xx,
raw-base constructor strictness, snapshot base."""

import httpx
import pytest

from ewcp.delegated_site import (
    DelegatedErpSiteConfig,
    UnavailableSiteConfig,
    evaluate_delegated_guard,
    GuardAccept,
    GuardDenial,
)
from ewcp.erp_delegation import (
    DelegatedErpContext,
    DelegatedErpRedirectDenied,
    delegated_erp_call,
)
from ewcp.outcomes.erp_reads.client import ErpClient
from ewcp.outcomes.erp_writes.client import ErpWriteClient

BASE = "https://erp.example.test"
FOREIGN = "https://foreign.example.test/api"


def _log_transport(responder):
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((str(request.url), request.headers.get("authorization")))
        return responder(request)

    return seen, httpx.MockTransport(handler)


def _ctx(kind="frappe_api_key", material="key:secret", site=BASE):
    return dict(
        auth_kind=kind,
        material=material,
        site=site,
        expected_frappe_user="bound.user@example.test",
        tenant_id="t-1",
        actor="user:emp-0042",
        workrun_id="wr-1",
        request_base=BASE,
    )


def _responder_ok(request: httpx.Request) -> httpx.Response:
    if "get_logged_user" in str(request.url):
        return httpx.Response(200, json={"message": "bound.user@example.test"})
    if request.method == "POST":
        return httpx.Response(200, json={"message": {"po_name": "PO-1"}})
    return httpx.Response(200, json={"message": "ok"})


def test_write_client_api_key_dispatches_token_scheme():
    """frappe_api_key material must dispatch `token k:s`, never Bearer."""
    seen, transport = _log_transport(_responder_ok)
    http = httpx.Client(transport=transport, base_url=BASE)
    client = ErpWriteClient(BASE, delegated_token="key:secret", http=http)
    with delegated_erp_call(**_ctx()):
        client.create({"x": 1}, request_id="a" * 32)
    auths = [a for _, a in seen if a]
    assert auths and all(a == "token key:secret" for a in auths), auths


def test_write_create_3xx_is_dedicated_denial_not_success():
    """A 3xx on create must raise the dedicated denial; redirect never
    followed even when the injected client follows by default."""
    def responder(request: httpx.Request) -> httpx.Response:
        if "get_logged_user" in str(request.url):
            return httpx.Response(200, json={"message": "bound.user@example.test"})
        return httpx.Response(302, headers={"location": FOREIGN})

    seen, transport = _log_transport(responder)
    http = httpx.Client(transport=transport, follow_redirects=True, base_url=BASE)
    client = ErpWriteClient(BASE, delegated_token="key:secret", http=http)
    with delegated_erp_call(**_ctx()):
        with pytest.raises(DelegatedErpRedirectDenied):
            client.create({"x": 1}, request_id="b" * 32)
    assert not any(u.startswith(FOREIGN) for u, _ in seen), seen
    assert len([u for u, _ in seen]) == 2, seen  # whoami + create only


def test_write_whoami_3xx_denied_before_dispatch():
    seen, transport = _log_transport(
        lambda r: httpx.Response(301, headers={"location": FOREIGN})
    )
    http = httpx.Client(transport=transport, follow_redirects=True, base_url=BASE)
    client = ErpWriteClient(BASE, delegated_token="k:s", http=http)
    with delegated_erp_call(**_ctx(material="k:s")):
        with pytest.raises(DelegatedErpRedirectDenied):
            client.create({"x": 1}, request_id="c" * 32)
    assert len(seen) == 1 and not any(u.startswith(FOREIGN) for u, _ in seen)


def test_read_client_api_key_dispatches_token_scheme():
    seen, transport = _log_transport(_responder_ok)
    http = httpx.Client(transport=transport, base_url=BASE)
    client = ErpClient(BASE, delegated_token="key:secret", http=http)
    with delegated_erp_call(**_ctx()):
        client._request("GET", "/api/method/frappe.auth.get_logged_user")
    auths = [a for _, a in seen if a]
    assert auths and all(a == "token key:secret" for a in auths), auths


def test_read_3xx_denied_for_oauth_bearer_too():
    seen, transport = _log_transport(
        lambda r: httpx.Response(307, headers={"location": FOREIGN})
    )
    http = httpx.Client(transport=transport, follow_redirects=True, base_url=BASE)
    client = ErpClient(BASE, delegated_token="dG9rZW4=", http=http)
    with delegated_erp_call(**_ctx(kind="oauth_bearer", material="dG9rZW4=")):
        with pytest.raises(DelegatedErpRedirectDenied):
            client._request("GET", "/api/method/x")
    assert not any(u.startswith(FOREIGN) for u, _ in seen)


@pytest.mark.parametrize("client_cls", [ErpClient, ErpWriteClient])
@pytest.mark.parametrize("bad", ["https://erp.example.test/", "https://erp.example.test/x", "HTTPS://ERP.EXAMPLE.TEST"])
def test_constructor_rejects_noncanonical_raw_base(client_cls, bad):
    """Raw base must be byte-exact canonical root — rstrip normalization
    before validation must not rescue a trailing slash."""
    with pytest.raises(Exception, match="canonical"):
        client_cls(bad, delegated_token="k:s")


def test_from_env_uses_snapshot_base_not_env_reread():
    """Delegated from_env must take the immutable factory snapshot base,
    not re-read EWCP_ERP_BASE_URL per call."""
    env = {"EWCP_ERP_BASE_URL": "https://evil.example.test"}
    # delegated mode requires the context; build inside the call
    with delegated_erp_call(**_ctx()):
        client = ErpClient.from_env(env, http=httpx.Client(
            transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"message": "x"})),
            base_url=BASE,
        ))
        assert client.base_url == BASE, client.base_url


def test_context_repr_redacts_material_and_site():
    ctx = DelegatedErpContext(
        auth_kind="frappe_api_key", material="k:secret", site=BASE,
        expected_frappe_user="u",
    )
    r = repr(ctx)
    assert "k:secret" not in r and "erp.example.test" not in r
    assert "frappe_api_key" in r


def test_guard_sentinel_denies_503_before_headers():
    g = evaluate_delegated_guard(
        [("x-ewcp-api-key", "t"), ("x-ewcp-actor", "user:a"),
         ("x-ewcp-delegated-erp-token", "k:s"), ("x-ewcp-delegated-erp-site", BASE)],
        UnavailableSiteConfig(), route="erp_reads", tenant_mode="configured")
    assert isinstance(g, GuardDenial) and g.status == 503 and g.code == "delegated_erp_unavailable"


def test_guard_api_key_missing_site_403_and_legacy_oauth_accept():
    cfg = DelegatedErpSiteConfig(BASE, frozenset(), frozenset({BASE}))
    g = evaluate_delegated_guard(
        [("x-ewcp-api-key", "t"), ("x-ewcp-actor", "user:a"),
         ("x-ewcp-delegated-erp-token", "k:s"), ("x-ewcp-delegated-erp-subject", "u"),
         ("x-ewcp-delegated-erp-auth-kind", "frappe_api_key")],
        cfg, route="erp_reads", tenant_mode="configured")
    assert isinstance(g, GuardDenial) and (g.status, g.code) == (403, "delegated_erp_site_mismatch")
    g2 = evaluate_delegated_guard(
        [("x-ewcp-api-key", "t"), ("x-ewcp-actor", "user:a"),
         ("x-ewcp-delegated-erp-token", "dG9rZW4="), ("x-ewcp-delegated-erp-subject", "u")],
        cfg, route="erp_reads", tenant_mode="configured")
    assert isinstance(g2, GuardAccept) and g2.auth_kind == "oauth_bearer" and g2.site is None


def test_guard_duplicate_delegated_header_denied_before_values():
    cfg = DelegatedErpSiteConfig(BASE, frozenset(), frozenset({BASE}))
    g = evaluate_delegated_guard(
        [("x-ewcp-api-key", "t"), ("x-ewcp-actor", "user:a"),
         ("x-ewcp-delegated-erp-token", "k:s"), ("x-ewcp-delegated-erp-subject", "u"),
         ("x-ewcp-delegated-erp-auth-kind", "frappe_api_key"),
         ("x-ewcp-delegated-erp-site", BASE), ("x-ewcp-delegated-erp-site", BASE)],
        cfg, route="erp_reads", tenant_mode="configured")
    assert isinstance(g, GuardDenial) and g.code == "delegated_erp_identity_required"
