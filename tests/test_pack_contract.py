"""P0 pack contract — DoD: a third outcome pack must work with ZERO
edits to app.py / router.py beyond a `register()` call.

`_EchoPipeline` + `ECHO_SPEC` below stand in for "pack #3". If the API
layer is truly spec-driven, registering the spec via
`create_app(extra_specs=...)` is enough: POST /tasks keyword-routes the
intent, the pipeline runs under the grant-gated executor, ask-back
decisions dispatch on stable option ids, inputs resume the run, and
"approve" seals a manifest — with no pack name appearing anywhere
outside this spec.
"""
import hashlib
import io
import json
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.kernel.evidence import CheckResult, StateCheck
from ewcp.kernel.models import (
    DecisionOption,
    Deliverable,
    HumanDecision,
    TaskRequest,
)
from ewcp.kernel.outcome import (
    InputReq,
    OutcomeRegistry,
    OutcomeSpec,
    RouteInfo,
)
from ewcp.runtime.router import route_intent


# -- pack #3 (test-local dummy) ------------------------------------------------


def _res(p: Path) -> str:
    return str(p).lstrip("/")


@dataclass
class _EchoStep:
    """Same Step protocol the executor checks (name/requires/run)."""

    name: str
    fn: Callable[[], None]
    requires: tuple[str, str] | None = None
    deliverables: tuple[Deliverable, ...] = ()

    def run(self, task: TaskRequest) -> None:
        self.fn()


class _EchoPipeline:
    """Trivial deterministic pack: list .txt docs; a doc named
    `bad-*` counts as an anomaly that a human must disposition."""

    def __init__(self, docs_dir: Path, work_dir: Path, run_id=None):
        self.docs_dir = Path(docs_dir)
        self.work_dir = Path(work_dir)
        self.run_id = run_id or "echo"
        self.out_dir = self.work_dir / self.run_id
        self.docs: list[str] = []
        self.ingest_errors: list[str] = []
        self.skipped: list[str] = []
        self.result: dict | None = None
        self.deliverables: tuple[Deliverable, ...] = ()

    def ingest(self) -> None:
        self.docs = sorted(
            p.name for p in self.docs_dir.iterdir() if p.is_file()
        )

    def analyze(self) -> None:
        self.result = {
            "doc_count": len(self.docs),
            "bad_docs": [d for d in self.docs if "bad-" in d],
        }

    def export(self) -> None:
        assert self.result is not None
        self.out_dir.mkdir(parents=True, exist_ok=True)
        js = self.out_dir / "echo_result.json"
        js.write_text(json.dumps(self.result))
        self.deliverables = (
            Deliverable(
                "echo-json",
                hashlib.sha256(js.read_bytes()).hexdigest(),
                "echo_result",
                str(js),
            ),
        )

    def steps(self) -> list[_EchoStep]:
        export_step = _EchoStep(
            "export", self.export, requires=("write", _res(self.out_dir))
        )
        base_export = self.export

        def run_and_declare() -> None:
            base_export()
            export_step.deliverables = self.deliverables

        export_step.fn = run_and_declare
        return [
            _EchoStep(
                "ingest",
                self.ingest,
                requires=("read", _res(self.docs_dir)),
            ),
            _EchoStep("analyze", self.analyze),
            export_step,
        ]


def _echo_factory(task, run_input: Path, out_parent: Path, run_id=None):
    return _EchoPipeline(run_input / "docs", out_parent, run_id=run_id)


def _echo_ask_back(run, pipeline) -> list[HumanDecision]:
    bad = (pipeline.result or {}).get("bad_docs") or []
    if not bad:
        return []
    return [
        HumanDecision(
            workrun_id=run.workrun_id,
            prompt=(
                f"{len(bad)} file đánh dấu 'bad-' — xử lý thế nào?"
            ),
            options=(
                DecisionOption("keep_and_submit", "giữ nguyên và trình duyệt"),
                DecisionOption(
                    "fix_docs_rerun",
                    "sửa tài liệu rồi chạy lại",
                    action="await_input",
                    follow_up_prompt="Upload zip tài liệu đã sửa (docs_zip)",
                ),
            ),
            kind="option_choice",
        )
    ]


def _echo_build_checks(pipeline, run) -> list[StateCheck]:
    res = pipeline.result or {}
    return [
        StateCheck(
            name="echo_partition",
            result=(
                CheckResult.PASS
                if res.get("doc_count") == len(pipeline.docs)
                else CheckResult.FAIL
            ),
            detail=json.dumps(res),
            validator_ref="echo:v1",
        )
    ]


def _echo_summarize(pipeline) -> dict:
    return {"n_docs": len(pipeline.docs)}


ECHO_SPEC = OutcomeSpec(
    outcome_type="echo_check",
    required_checks=("echo_partition",),
    description="Kiểm tra echo docs (contract test pack)",
    requires_inputs=(
        InputReq("docs_zip", ".zip", "Zip chứa file txt"),
    ),
    route=RouteInfo(
        patterns=(r"\becho\b",),
        label="kiểm tra echo docs",
        example="kiểm tra echo docs",
        description="kiểm tra tài liệu echo",
    ),
    intent_template="Kiểm tra echo docs",
    correction_prompt="Upload zip tài liệu đã sửa (docs_zip)",
    pipeline_factory=_echo_factory,
    ask_back=_echo_ask_back,
    build_checks=_echo_build_checks,
    summarize=_echo_summarize,
    result_basename="echo_result.json",
)


def _docs_zip(*names: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n in names:
            z.writestr(n, f"content of {n}")
    return buf.getvalue()


@pytest.fixture()
def client(tmp_path):
    app = create_app(
        store_dir=tmp_path / "store",
        work_dir=tmp_path / "work",
        extra_specs=[ECHO_SPEC],
    )
    return TestClient(app)


# -- DoD: pack #3 end-to-end ---------------------------------------------------


def test_third_pack_e2e_zero_app_edits(client):
    """The contract test the P0 task is for: register() alone must carry
    a pack through route -> run -> ask-back -> resume -> seal -> /outcome
    without app.py/router.py knowing the pack exists."""
    resp = client.post(
        "/tasks",
        data={"intent": "kiểm tra echo docs", "tenant_id": "demo"},
        files={
            "docs_zip": ("d.zip", _docs_zip("a.txt", "bad-1.txt"),
                         "application/zip"),
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["outcome_type"] == "echo_check"
    assert body["status"] == "candidate_complete"
    wid = body["workrun_id"]

    # spec's ask_back produced the pending question — slugs exposed
    [q] = body["pending_questions"]
    assert q["kind"] == "option_choice"
    assert "giữ nguyên và trình duyệt" in q["options"]  # wire labels
    ids = {o["id"]: o["label"] for o in q["options_v2"]}
    assert ids["fix_docs_rerun"] == "sửa tài liệu rồi chạy lại"

    # dispatch on the STABLE ID — the pane posts the slug, not the label
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={
            "decided_by": "kt@x.vn",
            "answer": "fix_docs_rerun",
            "decision_id": q["decision_id"],
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "awaiting_input"
    mi = next(
        qq for qq in body["pending_questions"]
        if qq["kind"] == "missing_input"
    )
    assert "docs_zip" in mi["prompt"]

    # resupply a fixed archive -> same run resumes and completes
    resp = client.post(
        f"/tasks/{wid}/inputs",
        files={"docs_zip": ("d.zip", _docs_zip("a.txt", "ok.txt"),
                            "application/zip")},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["workrun_id"] == wid
    assert body["status"] == "candidate_complete"
    assert not body["pending_questions"]

    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "verified"

    resp = client.get(f"/workruns/{wid}/outcome")
    assert resp.status_code == 200
    assert resp.json()["result"]["doc_count"] == 2


def test_third_pack_record_option_records(client):
    """Action-less options just record the answer — the generic record
    path must not need a pack name either."""
    resp = client.post(
        "/tasks",
        data={"intent": "kiểm tra echo docs", "tenant_id": "demo"},
        files={"docs_zip": ("d.zip", _docs_zip("bad-1.txt"),
                            "application/zip")},
    )
    wid = resp.json()["workrun_id"]
    q = resp.json()["pending_questions"][0]
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={
            "decided_by": "kt@x.vn",
            "answer": "keep_and_submit",
            "decision_id": q["decision_id"],
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "candidate_complete"
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    )
    assert resp.json()["status"] == "verified"


def test_third_pack_direct_run_endpoint(client):
    """POST /outcomes/{type}/run is generated from the spec — the echo
    pack gets a direct-run endpoint it never asked for."""
    resp = client.post(
        "/outcomes/echo_check/run",
        data={"tenant_id": "demo"},
        files={"docs_zip": ("d.zip", _docs_zip("a.txt"),
                            "application/zip")},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "candidate_complete"
    # and an unregistered type still 404s
    assert client.post(
        "/outcomes/no_such_pack/run",
        data={"tenant_id": "demo"},
    ).status_code == 404


# -- GET /outcomes wire shape --------------------------------------------------


def test_outcomes_endpoint_lists_registry(client):
    resp = client.get("/outcomes")
    assert resp.status_code == 200
    by_type = {o["outcome_type"]: o for o in resp.json()}
    assert set(by_type) >= {"invoice_recon", "dossier_check", "echo_check"}
    echo = by_type["echo_check"]
    assert echo["description"] == ECHO_SPEC.description
    assert echo["required_checks"] == ["echo_partition"]
    assert echo["requires_inputs"] == [
        {
            "name": "docs_zip",
            "accept": ".zip",
            "label_vn": "Zip chứa file txt",
            "required": True,
        }
    ]


def test_outcomes_endpoint_respects_auth(tmp_path):
    app = create_app(
        store_dir=tmp_path / "store",
        work_dir=tmp_path / "work",
        tenant_keys={"k-a": "tenant-a"},
    )
    c = TestClient(app)
    assert c.get("/outcomes").status_code == 401
    assert c.get("/outcomes", headers={"X-Api-Key": "k-a"}).status_code == 200


# -- decision slugs: stable ids over display text -------------------------------


def test_options_carry_slug_and_label(client):
    """Pending questions expose options_v2 [{id, label}] — the wire slug
    is the stable id; `options` stays the label list the old pane posts
    back verbatim."""
    resp = client.post(
        "/tasks",
        data={"intent": "đối soát hóa đơn", "tenant_id": "demo"},
        files=_recon_uploads(),
    )
    q = next(
        qq for qq in resp.json()["pending_questions"]
        if qq["kind"] == "option_choice"
    )
    assert all(isinstance(o, str) for o in q["options"])
    ids = {o["id"] for o in q["options_v2"]}
    assert "exclude_rerun" in ids and "fix_books_rerun" in ids


def test_legacy_label_answer_still_dispatches(client):
    """Old panes post the VN label verbatim — map label->id once instead
    of breaking them (wire-compat decision)."""
    resp = client.post(
        "/tasks",
        data={"intent": "đối soát hóa đơn", "tenant_id": "demo"},
        files=_recon_uploads(),
    )
    wid = resp.json()["workrun_id"]
    q = next(
        qq for qq in resp.json()["pending_questions"]
        if qq["kind"] == "option_choice"
    )
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={
            "decided_by": "kt@x.vn",
            "answer": "bỏ qua dòng lệch và chạy lại",  # legacy label
            "decision_id": q["decision_id"],
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "candidate_complete"
    # exclusion re-run happened: the exception question is gone
    assert not any(
        qq["kind"] == "option_choice" for qq in body["pending_questions"]
    )


def test_slug_answer_stored_not_label(client, tmp_path):
    """decide() records the option ID so audits/dispatches never depend
    on display text."""
    from ewcp.kernel.persistence import SqliteStore

    resp = client.post(
        "/tasks",
        data={"intent": "đối soát hóa đơn", "tenant_id": "demo"},
        files=_recon_uploads(),
    )
    wid = resp.json()["workrun_id"]
    q = next(
        qq for qq in resp.json()["pending_questions"]
        if qq["kind"] == "option_choice"
    )
    client.post(
        f"/workruns/{wid}/decisions",
        json={
            "decided_by": "kt@x.vn",
            "answer": "sửa sổ rồi chạy lại",  # label in -> slug stored
            "decision_id": q["decision_id"],
        },
    )
    d = SqliteStore(tmp_path / "store" / "runs.db").load_decision(
        q["decision_id"]
    )
    assert d.answer == "fix_books_rerun"


# -- router reads the registry ---------------------------------------------------


def test_router_keyword_routes_unknown_pack_via_registry():
    """route_intent sees the third pack's pattern through the registry —
    no router.py edit, no whitelist entry."""
    reg = OutcomeRegistry()
    reg.register(ECHO_SPEC)
    res = route_intent("kiểm tra echo docs này", reg)
    assert res.outcome_type == "echo_check"
    assert res.via == "keyword"


def test_router_clarify_generated_from_registry():
    """The clarify sentence must list what the registry actually knows —
    registering pack #3 changes the prompt without a router edit."""
    reg = OutcomeRegistry()
    reg.register(ECHO_SPEC)
    res = route_intent("xin chào", reg)
    assert res.outcome_type is None
    assert "kiểm tra echo docs" in res.clarify_question


def test_router_llm_whitelist_is_registry(tmp_path):
    """An LLM picking the third pack routes only because the registry
    knows it — the allowed set is `spec in registry`, not a literal."""
    from decimal import Decimal

    from ewcp.runtime.llm_gateway import BudgetGuard, LLMGateway

    reg = OutcomeRegistry()
    reg.register(ECHO_SPEC)

    class Fake:
        def complete(self, model, messages, **kw):
            return {
                "text": '{"outcome_type": "echo_check"}',
                "usage": {"total_tokens": 5},
            }

    gw = LLMGateway(Fake(), Decimal("0.001"))
    res = route_intent(
        "việc gì đó", reg, llm=gw,
        guard=BudgetGuard("wr", Decimal("1")), model="m",
    )
    assert res.outcome_type == "echo_check"
    assert res.via == "llm"


# -- helpers --------------------------------------------------------------------


def _recon_uploads():
    fix = Path(__file__).parent.parent / "fixtures" / "recon"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for p in sorted((fix / "invoices").glob("*.xml")):
            z.write(p, p.name)
    return {
        "invoices_zip": ("inv.zip", buf.getvalue(), "application/zip"),
        "books": (
            "b.csv",
            (fix / "books" / "misa_export.csv").read_bytes(),
            "text/csv",
        ),
    }
