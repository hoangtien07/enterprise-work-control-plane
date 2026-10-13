"""WP-A5a §4 rows 1-3, 5-11 — governed invocation over HTTP.

`POST /outcomes/{outcome_type}/run` is the single typed invoke path:
tenant-key auth, `Idempotency-Key` replay bound to a payload
fingerprint, `invocation_id`/`execution_run_id`/`contract_version`
correlation, kernel-reserved context keys stripped on intake, and the
structured `{detail,error,message,...}` error envelope.
"""

import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.kernel.models import Deliverable
from ewcp.kernel.outcome import (
    ContextField,
    OutcomeSpec,
)
from ewcp.kernel.persistence import SqliteStore

FIX = Path(__file__).parent.parent / "fixtures" / "recon"

KEYS = {"key-a": "tenant-a", "key-b": "tenant-b"}
H_A = {"X-Ewcp-Api-Key": "key-a"}
H_B = {"X-Ewcp-Api-Key": "key-b"}


# -- a minimal spec whose context_schema declares kernel-reserved names --
# every "reserved" ContextField below is a key the kernel owns: caller
# input for it must be stripped, never bound into task.context.


class _MiniStep:
    def __init__(self, name, fn, requires=None):
        self.name = name
        self.fn = fn
        self.requires = requires
        self.deliverables = ()

    def run(self, task):
        self.fn()


class _MiniPipeline:
    """Smallest honest pipeline: reads its input dir, writes one
    deliverable — its `requires` set is exactly what the kernel mints
    the attempt grant from (nothing caller-supplied)."""

    def __init__(self, run_input: Path, out_parent: Path, run_id=None):
        self.input_dir = Path(run_input) / "mini_docs"
        self.run_id = run_id or "r0"
        self.out_dir = Path(out_parent) / self.run_id
        self.result = None
        self.ingest_errors: list = []
        self.skipped: list = []
        self.deliverables: tuple = ()

    def ingest(self):
        pass

    def analyze(self):
        self.result = {"ok": True}

    def canonicals(self):
        return {}

    def export(self):
        self.out_dir.mkdir(parents=True, exist_ok=True)
        p = self.out_dir / "mini_result.json"
        p.write_text(json.dumps(self.result))
        self.deliverables = (
            Deliverable(
                "mini-json",
                hashlib.sha256(p.read_bytes()).hexdigest(),
                "mini_result",
                str(p),
            ),
        )

    def steps(self):
        export_step = _MiniStep(
            "export",
            self.export,
            requires=("write", self.out_dir.as_posix().lstrip("/")),
        )
        base = self.export

        def run_and_declare():
            base()
            export_step.deliverables = self.deliverables

        export_step.fn = run_and_declare
        return [
            _MiniStep(
                "ingest",
                self.ingest,
                requires=("read", self.input_dir.as_posix().lstrip("/")),
            ),
            _MiniStep("analyze", self.analyze),
            export_step,
        ]


def _mini_factory(task, run_input: Path, out_parent: Path, run_id=None):
    return _MiniPipeline(run_input, out_parent, run_id=run_id)


RESERVED_SPEC = OutcomeSpec(
    outcome_type="reserved_probe",
    description="declares kernel-reserved context names on purpose",
    context_schema=tuple(
        ContextField(k)
        for k in (
            # _KERNEL_CTX_KEYS (invoke.py:70-80)
            "thread_id",
            "parent_workrun_id",
            "router_via",
            "general",
            "input_flags",
            "intent",
            "tenant_id",
            # invoke-contract subtree + correlation fields
            "invoke",
            "capability_id",
            "contract_version",
            "invocation_id",
            "execution_run_id",
            # grant/scope-looking fields — inert by construction
            "granted_scopes",
            "grant",
            "capability_grant",
            # a legitimate pack-private key for contrast
            "free_ctx",
        )
    )
    + (ContextField("batch_no", "int"),),
    intent_template="reserved probe run",
    pipeline_factory=_mini_factory,
)


@pytest.fixture()
def env(tmp_path):
    store_dir = tmp_path / "store"
    app = create_app(
        store_dir=store_dir,
        work_dir=tmp_path / "work",
        tenant_keys=dict(KEYS),
        extra_specs=[RESERVED_SPEC],
    )
    return {
        "client": TestClient(app),
        "store": SqliteStore(store_dir / "runs.db"),
    }


def _invoke(client, outcome="reserved_probe", headers=None, data=None, files=None, idem=None):
    h = dict(headers or {})
    if idem:
        h["Idempotency-Key"] = idem
    return client.post(
        f"/outcomes/{outcome}/run",
        data=data or {},
        files=files or {},
        headers=h,
    )


def _recon_files(books: bytes | None = None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for p in sorted((FIX / "invoices").glob("*.xml")):
            z.write(p, p.name)
    return {
        "invoices_zip": ("invoices.zip", buf.getvalue(), "application/zip"),
        "books": (
            "misa_export.csv",
            books if books is not None else (FIX / "books" / "misa_export.csv").read_bytes(),
            "text/csv",
        ),
    }


_RECON_CTX = {"mst_doanh_nghiep": "0300000001", "ky": "2025-09"}


# row 1 — forged grant: bad or absent tenant key ----------------------
def test_invoke_forged_key_401(env):
    client = env["client"]
    r = _invoke(client, headers={"X-Ewcp-Api-Key": "forged"})
    assert r.status_code == 401
    assert r.json()["error"] == "unauthenticated"
    r = _invoke(client)  # no key at all under a keyed app
    assert r.status_code == 401
    assert r.json()["error"] == "unauthenticated"


# row 3 — revoked grant: constructor-time keys, restart = revocation --
def test_invoke_revoked_key_401(tmp_path):
    app1 = create_app(
        store_dir=tmp_path / "s1",
        work_dir=tmp_path / "w1",
        tenant_keys=dict(KEYS),
        extra_specs=[RESERVED_SPEC],
    )
    r1 = _invoke(TestClient(app1), headers=H_A)
    assert r1.status_code == 200, r1.text
    # revocation is env change + restart: the rebuilt app no longer
    # knows key-a even though the same deployment served it a moment ago
    app2 = create_app(
        store_dir=tmp_path / "s2",
        work_dir=tmp_path / "w2",
        tenant_keys={"key-b": "tenant-b"},
        extra_specs=[RESERVED_SPEC],
    )
    r2 = _invoke(TestClient(app2), headers=H_A)
    assert r2.status_code == 401
    assert r2.json()["error"] == "unauthenticated"


# row 5 — wrong tenant: tenant B reads tenant A's run -----------------
def test_cross_tenant_run_404(env):
    client = env["client"]
    r = _invoke(client, headers=H_A)
    assert r.status_code == 200, r.text
    wid = r.json()["workrun_id"]
    # existence hides behind 404 — cross-tenant runs are invisible
    assert client.get(f"/workruns/{wid}", headers=H_B).status_code == 404
    assert client.get(f"/workruns/{wid}", headers=H_A).status_code == 200


# row 6 — body tenant_id != authenticated tenant ----------------------
def test_tenant_mismatch_403(env):
    client = env["client"]
    r = _invoke(client, headers=H_A, data={"tenant_id": "tenant-b"})
    assert r.status_code == 403
    assert r.json()["error"] == "tenant_mismatch"
    # a declared tenant matching the key proceeds (budget @2610 parity)
    r = _invoke(client, headers=H_A, data={"tenant_id": "tenant-a"})
    assert r.status_code == 200, r.text


# row 7 — schema-invalid args get a stable error code -----------------
def test_schema_invalid_422(env):
    client = env["client"]
    r = _invoke(client, headers=H_A, data={"batch_no": "not-an-int"})
    assert r.status_code == 422
    assert r.json()["error"] == "schema_invalid"
    # missing required inputs get their own code
    r = _invoke(
        client,
        outcome="invoice_recon",
        headers=H_A,
        data=_RECON_CTX,
        files={},
    )
    assert r.status_code == 422
    assert r.json()["error"] == "missing_required_input"
    assert "missing" in r.json()


# row 8 — Idempotency-Key replay --------------------------------------
def test_idempotent_replay(env):
    client = env["client"]
    data = {"free_ctx": "same-payload"}
    r1 = _invoke(client, headers=H_A, data=data, idem="invk-1")
    assert r1.status_code == 200, r1.text
    r2 = _invoke(client, headers=H_A, data=data, idem="invk-1")
    assert r2.status_code == 200
    assert r2.headers.get("idempotent-replay") == "true"
    assert r2.json()["workrun_id"] == r1.json()["workrun_id"]
    assert r2.json()["invocation_id"] == r1.json()["invocation_id"]
    # one run, not two
    runs = client.get("/workruns", headers=H_A).json()
    assert len(runs) == 1


# row 9 — same key, different payload -> 409 ---------------------------
def test_idem_conflict_409(env):
    client = env["client"]
    _invoke(client, headers=H_A, data={"free_ctx": "v1"}, idem="invk-2")
    r = _invoke(client, headers=H_A, data={"free_ctx": "v2"}, idem="invk-2")
    assert r.status_code == 409
    assert r.json()["error"] == "idempotency_payload_mismatch"
    # file bytes are part of the fingerprint too
    files1 = _recon_files()
    r1 = _invoke(
        client,
        outcome="invoice_recon",
        headers=H_A,
        data=_RECON_CTX,
        files=files1,
        idem="invk-3",
    )
    assert r1.status_code == 200, r1.text
    files2 = _recon_files(books=b"different books bytes")
    r = _invoke(
        client,
        outcome="invoice_recon",
        headers=H_A,
        data=_RECON_CTX,
        files=files2,
        idem="invk-3",
    )
    assert r.status_code == 409
    assert r.json()["error"] == "idempotency_payload_mismatch"
    # and the same payload replays cleanly
    r = _invoke(
        client,
        outcome="invoice_recon",
        headers=H_A,
        data=_RECON_CTX,
        files=_recon_files(),
        idem="invk-3",
    )
    assert r.status_code == 200
    assert r.headers.get("idempotent-replay") == "true"
    assert r.json()["workrun_id"] == r1.json()["workrun_id"]


# row 8b — correlation ids are not payload (ADR 0006) ------------------
def test_idem_replay_ignores_correlation_ids(env):
    """A retry that mints fresh invocation_id/execution_run_id is the
    SAME semantic request — correlation fields are per-attempt metadata
    stripped from run context, so they must not break the dedup binding.
    Clients that mint per-attempt correlation ids (the product lane's
    ewcp_invoke) could otherwise never replay."""
    client = env["client"]
    r1 = _invoke(
        client,
        headers=H_A,
        data={"free_ctx": "same", "invocation_id": "inv-first",
              "execution_run_id": "erun-1"},
        idem="invk-4",
    )
    assert r1.status_code == 200, r1.text
    r2 = _invoke(
        client,
        headers=H_A,
        data={"free_ctx": "same", "invocation_id": "inv-second",
              "execution_run_id": "erun-2"},
        idem="invk-4",
    )
    assert r2.status_code == 200
    assert r2.headers.get("idempotent-replay") == "true"
    assert r2.json()["workrun_id"] == r1.json()["workrun_id"]
    # the stored run keeps its ORIGINAL correlation ids on replay
    assert r2.json()["invocation_id"] == "inv-first"
    runs = client.get("/workruns", headers=H_A).json()
    assert len(runs) == 1


# row 10 — unsupported contract_version -------------------------------
def test_unsupported_version_409(env):
    client = env["client"]
    r = _invoke(client, headers=H_A, data={"contract_version": "2"})
    assert r.status_code == 409
    assert r.json()["error"] == "unsupported_version"
    # v1 (the only version) is accepted
    r = _invoke(client, headers=H_A, data={"contract_version": "1"})
    assert r.status_code == 200, r.text


# row 11 — prompt-injected kernel-reserved context keys ---------------
def test_reserved_keys_stripped(env):
    client = env["client"]
    r = _invoke(
        client,
        headers=H_A,
        data={
            "free_ctx": "legit",
            "thread_id": "evil-thread",
            "general": "x",
            "invoke": "pwned",
            "input_flags": "NO_CHECK",
            "intent": "hijacked",
            "router_via": "caller",
            "parent_workrun_id": "wr-x",
            "granted_scopes": "write:*",
            "grant": "admin",
            "capability_grant": "all",
            "capability_id": "pack:other",
            "invocation_id": "inv-override",
            "execution_run_id": "er-override",
        },
    )
    assert r.status_code == 200, r.text
    view = r.json()
    # kernel-owned keys never bind caller values
    assert view["thread_id"] is None
    assert view["general"] is None
    run = env["store"].load_run(view["workrun_id"])
    ctx = run.task.context
    for k in (
        "thread_id",
        "parent_workrun_id",
        "router_via",
        "general",
        "intent",
        "tenant_id",
        "invoke_payload",  # see below: 'invoke' is the kernel subtree
        "granted_scopes",
        "grant",
        "capability_grant",
        "contract_version",
        "invocation_id",
        "execution_run_id",
        "capability_id",
    ):
        assert k not in ctx, k
    # input_flags is restamped kernel-side each dispatch, never caller's
    assert ctx.get("input_flags") == []
    # a legit pack-private key still passes through
    assert ctx["free_ctx"] == "legit"
    # 'invoke' is the kernel-reserved subtree: stamped, not injected
    assert isinstance(ctx["invoke"], dict)
    assert ctx["invoke"]["capability_id"] == "pack:reserved_probe"
    assert ctx["invoke"]["invocation_id"] == "inv-override"
    assert ctx["invoke"]["execution_run_id"] == "er-override"


# row 2 — scope-like payload fields are inert --------------------------
def test_invoke_authority_fields_stripped(env):
    client = env["client"]
    r = _invoke(
        client,
        headers=H_A,
        data={
            "granted_scopes": "(*,*)",
            "grant": "full",
            "capability_grant": "yes",
        },
    )
    assert r.status_code == 200, r.text
    view = r.json()
    assert view["status"] == "candidate_complete"
    run = env["store"].load_run(view["workrun_id"])
    for k in ("granted_scopes", "grant", "capability_grant"):
        assert k not in run.task.context
    # the attempt's grant was minted kernel-side from the pipeline's
    # declared requires — exactly two scopes, nothing caller-supplied
    grant_events = [
        e
        for e in view["attempts"][0]["receipt"]
        if e.get("type") == "grant_issued"
    ]
    assert grant_events and grant_events[0]["scopes"] == 2


# checklist item 3 — correlation echo ----------------------------------
def test_run_view_echoes_correlation(env):
    client = env["client"]
    r = _invoke(
        client,
        headers=H_A,
        data={"invocation_id": "inv-42", "execution_run_id": "erun-7"},
    )
    assert r.status_code == 200, r.text
    view = r.json()
    wid = view["workrun_id"]
    assert view["capability_id"] == "pack:reserved_probe"
    assert view["contract_version"] == "1"
    assert view["invocation_id"] == "inv-42"
    assert view["execution_run_id"] == "erun-7"
    # echo is stable across GET /workruns/{id}
    got = client.get(f"/workruns/{wid}", headers=H_A).json()
    assert got["invocation_id"] == "inv-42"
    assert got["execution_run_id"] == "erun-7"
    assert got["capability_id"] == "pack:reserved_probe"
    # absent invocation_id -> kernel mints inv-*
    r2 = _invoke(client, headers=H_A)
    assert r2.status_code == 200
    assert r2.json()["invocation_id"].startswith("inv-")
    assert r2.json()["execution_run_id"] is None
    # >255-char invocation_id is a schema violation
    r3 = _invoke(client, headers=H_A, data={"invocation_id": "x" * 300})
    assert r3.status_code == 422
    # a non-invoked run (pack via /tasks router) echoes nulls, not stale
    # invoke fields — the correlation fields are invoke-path metadata
    t = client.post(
        "/tasks",
        data={
            "tenant_id": "tenant-a",
            "intent": "đối soát hoá đơn",
            **_RECON_CTX,
        },
        files=_recon_files(),
        headers=H_A,
    )
    assert t.status_code == 200, t.text
    assert t.json()["workrun_id"]
    assert t.json()["invocation_id"] is None
    assert t.json()["capability_id"] is None
    assert t.json()["execution_run_id"] is None
    assert t.json()["contract_version"] is None
