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
    CheckContext,
    ContextField,
    InputReq,
    OutcomeRegistry,
    OutcomeSpec,
    RouteInfo,
)
from ewcp.runtime.router import route_intent


# -- pack #3 (test-local dummy) ------------------------------------------------


def _res(p: Path) -> str:
    return p.as_posix().lstrip("/")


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
    `bad-*` counts as an anomaly that a human must disposition. The
    second input slot is optional + multi-file so the contract test
    covers flag-on-missing and multi-file landing (G5); `min_docs`/
    `strict` exercise context_schema coercion (G6)."""

    def __init__(
        self,
        docs_dir: Path,
        supplements_dir: Path,
        work_dir: Path,
        run_id=None,
        min_docs: int = 1,
        strict: bool = False,
        input_flags=(),
    ):
        self.docs_dir = Path(docs_dir)
        self.supplements_dir = Path(supplements_dir)
        self.work_dir = Path(work_dir)
        self.run_id = run_id or "echo"
        self.out_dir = self.work_dir / self.run_id
        self.min_docs = min_docs
        self.strict = strict
        self.input_flags = tuple(input_flags)
        self.docs: list[str] = []
        self.supplements: list[str] = []
        self.ingest_errors: list[str] = []
        self.skipped: list[str] = []
        self.result: dict | None = None
        self.deliverables: tuple[Deliverable, ...] = ()

    def ingest_docs(self) -> None:
        self.docs = (
            sorted(p.name for p in self.docs_dir.iterdir() if p.is_file())
            if self.docs_dir.is_dir()
            else []
        )

    def ingest_supplements(self) -> None:
        self.supplements = (
            sorted(
                p.name for p in self.supplements_dir.iterdir() if p.is_file()
            )
            if self.supplements_dir.is_dir()
            else []
        )

    def ingest(self) -> None:
        self.ingest_docs()
        self.ingest_supplements()

    def canonicals(self) -> dict:
        """Canonical input entities keyed by pack vocabulary — the
        build_checks contract reads these, never pipeline attrs."""
        return {"docs": self.docs, "supplements": self.supplements}

    def analyze(self) -> None:
        self.result = {
            "doc_count": len(self.docs),
            "supplement_count": len(self.supplements),
            "bad_docs": [d for d in self.docs if "bad-" in d],
            "min_docs": self.min_docs,
            "strict": self.strict,
            "input_flags": list(self.input_flags),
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
                "ingest-docs",
                self.ingest_docs,
                requires=("read", _res(self.docs_dir)),
            ),
            _EchoStep(
                "ingest-supplements",
                self.ingest_supplements,
                requires=("read", _res(self.supplements_dir)),
            ),
            _EchoStep("analyze", self.analyze),
            export_step,
        ]


def _echo_factory(task, run_input: Path, out_parent: Path, run_id=None):
    return _EchoPipeline(
        run_input / "docs",
        run_input / "supplements",
        out_parent,
        run_id=run_id,
        min_docs=int(task.context.get("min_docs") or 1),
        strict=bool(task.context.get("strict", False)),
        input_flags=task.context.get("input_flags") or (),
    )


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


def echo_build_checks(
    canonicals: dict,
    result: dict | None,
    deliverables: tuple[Deliverable, ...] = (),
    context: CheckContext | None = None,
) -> list[StateCheck]:
    """G2 signature: canonical data per input slot + the bound task
    context — never the pipeline/run objects."""
    res = result or {}
    task_ctx = (context or CheckContext()).task_context
    docs = list(canonicals.get("docs") or ())
    supplements = list(canonicals.get("supplements") or ())
    part_ok = (
        res.get("doc_count") == len(docs)
        and res.get("supplement_count") == len(supplements)
    )
    params_ok = (
        res.get("min_docs") == task_ctx.get("min_docs", 1)
        and bool(res.get("strict")) == bool(task_ctx.get("strict", False))
        and list(res.get("input_flags") or [])
        == list(task_ctx.get("input_flags") or [])
    )
    return [
        StateCheck(
            name="echo_partition",
            result=CheckResult.PASS if part_ok else CheckResult.FAIL,
            detail=json.dumps(res),
            validator_ref="echo:v1",
        ),
        StateCheck(
            name="echo_params",
            result=CheckResult.PASS if params_ok else CheckResult.FAIL,
            detail=json.dumps(
                {
                    "result": {
                        "min_docs": res.get("min_docs"),
                        "strict": res.get("strict"),
                        "input_flags": res.get("input_flags"),
                    },
                    "context": {
                        "min_docs": task_ctx.get("min_docs"),
                        "strict": task_ctx.get("strict"),
                        "input_flags": task_ctx.get("input_flags"),
                    },
                },
                ensure_ascii=False,
            ),
            validator_ref="echo:v1",
        ),
    ]


def _echo_summarize(pipeline) -> dict:
    return {"n_docs": len(pipeline.docs)}


ECHO_SPEC = OutcomeSpec(
    outcome_type="echo_check",
    required_checks=("echo_partition", "echo_params"),
    description="Kiểm tra echo docs (contract test pack)",
    requires_inputs=(
        InputReq("docs_zip", ".zip", "Zip chứa file txt"),
        InputReq(
            "supplements",
            ".txt,.csv",
            "Tài liệu bổ sung (nhiều file, tuỳ chọn)",
            required=False,
            multiple=True,
            on_missing="flag",
            missing_flag="NO_SUPPLEMENT",
        ),
    ),
    context_schema=(
        ContextField("batch_no", "str", required=True, label_vn="Số batch"),
        ContextField(
            "min_docs", "int", default=1, label_vn="Số file tối thiểu"
        ),
        ContextField("strict", "bool", default=False),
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
    build_checks=echo_build_checks,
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
        data={
            "intent": "kiểm tra echo docs",
            "tenant_id": "demo",
            "batch_no": "b-1",
        },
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
        data={
            "intent": "kiểm tra echo docs",
            "tenant_id": "demo",
            "batch_no": "b-1",
        },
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
        data={"tenant_id": "demo", "batch_no": "b-1"},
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
    assert echo["required_checks"] == ["echo_partition", "echo_params"]
    # G5/G6 wire: optional/multi semantics + declared context fields are
    # additive keys on the same objects the pane already reads
    assert echo["requires_inputs"] == [
        {
            "name": "docs_zip",
            "accept": ".zip",
            "label_vn": "Zip chứa file txt",
            "required": True,
            "multiple": False,
            "on_missing": "ask",
            "missing_flag": None,
        },
        {
            "name": "supplements",
            "accept": ".txt,.csv",
            "label_vn": "Tài liệu bổ sung (nhiều file, tuỳ chọn)",
            "required": False,
            "multiple": True,
            "on_missing": "flag",
            "missing_flag": "NO_SUPPLEMENT",
        },
    ]
    assert echo["context_schema"] == [
        {
            "name": "batch_no",
            "type": "str",
            "required": True,
            "default": None,
            "label_vn": "Số batch",
        },
        {
            "name": "min_docs",
            "type": "int",
            "required": False,
            "default": 1,
            "label_vn": "Số file tối thiểu",
        },
        {
            "name": "strict",
            "type": "bool",
            "required": False,
            "default": False,
            "label_vn": "",
        },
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


# -- G5: optional inputs flag instead of blocking; multi-file slots -------------


def test_optional_input_flags_run_without_blocking(client):
    """`required=False, on_missing="flag"` — a missing slot never opens
    missing_input; the run binds the declared flag into its context and
    the seal carries it (echo_params checks context vs result)."""
    resp = client.post(
        "/tasks",
        data={
            "intent": "kiểm tra echo docs",
            "tenant_id": "demo",
            "batch_no": "b-1",
        },
        files={"docs_zip": ("d.zip", _docs_zip("a.txt"),
                            "application/zip")},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "candidate_complete"
    assert body["input_flags"] == ["NO_SUPPLEMENT"]
    assert not any(
        q["kind"] == "missing_input" for q in body["pending_questions"]
    )
    # the flag is bound on the task context the seal checks against
    resp = client.post(
        f"/workruns/{body['workrun_id']}/decisions",
        json={"decided_by": "k@x.vn", "answer": "approve"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "verified"


def test_multi_file_slot_lands_all_files_and_clears_flag(client):
    """`multiple=True`: one field carries several files — all land under
    the slot dir; a present slot means no flag."""
    resp = client.post(
        "/tasks",
        data={
            "intent": "kiểm tra echo docs",
            "tenant_id": "demo",
            "batch_no": "b-2",
        },
        files=[
            ("docs_zip", ("d.zip", _docs_zip("a.txt"),
                          "application/zip")),
            ("supplements", ("s1.txt", b"one", "text/plain")),
            ("supplements", ("s2.txt", b"two", "text/plain")),
            ("supplements", ("s3.csv", b"x,y", "text/csv")),
        ],
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "candidate_complete"
    assert body["input_flags"] == []
    wid = body["workrun_id"]
    out = client.get(f"/workruns/{wid}/outcome")
    assert out.status_code == 200
    assert out.json()["result"]["supplement_count"] == 3
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "k@x.vn", "answer": "approve"},
    )
    assert resp.json()["status"] == "verified"


def test_required_slot_still_gates_but_optional_never_does(client):
    """Required inputs keep missing_input semantics; an absent optional
    slot is never part of the ask-back prompt."""
    resp = client.post(
        "/tasks",
        data={
            "intent": "kiểm tra echo docs",
            "tenant_id": "demo",
            "batch_no": "b-3",
        },
        files=[("supplements", ("s1.txt", b"one", "text/plain"))],
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "awaiting_input"
    [q] = body["pending_questions"]
    assert q["kind"] == "missing_input"
    assert "Zip chứa file txt" in q["prompt"]  # the required slot
    assert "Tài liệu bổ sung" not in q["prompt"]

    # resume on the required slot — the supplements already delivered
    # in the first post stay on disk, so the flag stays absent (flags
    # reflect slot state on the run, not this request's files)
    resp = client.post(
        f"/tasks/{body['workrun_id']}/inputs",
        files={"docs_zip": ("d.zip", _docs_zip("a.txt"),
                            "application/zip")},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "candidate_complete"
    assert body["input_flags"] == []


def test_flag_stamps_on_resume_when_slot_never_supplied(client):
    """Flags are computed at dispatch time from the persisted slots — a
    resumed run gets the same flag a fresh run would."""
    resp = client.post(
        "/tasks",
        data={
            "intent": "kiểm tra echo docs",
            "tenant_id": "demo",
            "batch_no": "b-4",
        },
    )
    body = resp.json()
    assert body["status"] == "awaiting_input"
    wid = body["workrun_id"]
    resp = client.post(
        f"/tasks/{wid}/inputs",
        files={"docs_zip": ("d.zip", _docs_zip("a.txt"),
                            "application/zip")},
    )
    body = resp.json()
    assert body["status"] == "candidate_complete"
    assert body["input_flags"] == ["NO_SUPPLEMENT"]


def test_single_file_slot_rejects_multiple_files(client):
    """A slot without `multiple` takes exactly one file — silently
    dropping the rest would corrupt the input set."""
    resp = client.post(
        "/tasks",
        data={"intent": "đối soát hóa đơn", "tenant_id": "demo"},
        files=[
            ("books", ("a.csv", b"a", "text/csv")),
            ("books", ("b.csv", b"b", "text/csv")),
        ],
    )
    assert resp.status_code == 422


# -- G6: per-spec context_schema ------------------------------------------------


def test_context_schema_required_and_coercion(client):
    """Schema-required fields 422 on both intake paths; declared types
    coerce form strings before the pipeline/see/seal see them."""
    zip_files = {
        "docs_zip": ("d.zip", _docs_zip("a.txt"), "application/zip")
    }
    # required field missing -> 422 (direct run AND routed intake)
    resp = client.post(
        "/outcomes/echo_check/run",
        data={"tenant_id": "demo"},
        files=zip_files,
    )
    assert resp.status_code == 422 and "batch_no" in resp.text
    resp = client.post(
        "/tasks",
        data={"intent": "kiểm tra echo docs", "tenant_id": "demo"},
        files=zip_files,
    )
    assert resp.status_code == 422 and "batch_no" in resp.text
    # bad scalar -> 422
    resp = client.post(
        "/tasks",
        data={
            "intent": "kiểm tra echo docs",
            "tenant_id": "demo",
            "batch_no": "b-1",
            "min_docs": "abc",
        },
        files=zip_files,
    )
    assert resp.status_code == 422
    # coercion: "3" -> int, "true" -> bool — the sealed context carries
    # typed values, not the raw form strings
    resp = client.post(
        "/tasks",
        data={
            "intent": "kiểm tra echo docs",
            "tenant_id": "demo",
            "batch_no": "b-1",
            "min_docs": "3",
            "strict": "true",
        },
        files=zip_files,
    )
    assert resp.status_code == 200, resp.text
    wid = resp.json()["workrun_id"]
    res = client.get(f"/workruns/{wid}/outcome").json()["result"]
    assert res["min_docs"] == 3 and res["strict"] is True
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "k@x.vn", "answer": "approve"},
    )
    assert resp.json()["status"] == "verified"
    # declared default applies when the field is absent
    resp = client.post(
        "/tasks",
        data={
            "intent": "kiểm tra echo docs",
            "tenant_id": "demo",
            "batch_no": "b-2",
        },
        files=zip_files,
    )
    assert resp.status_code == 200, resp.text
    wid = resp.json()["workrun_id"]
    res = client.get(f"/workruns/{wid}/outcome").json()["result"]
    assert res["min_docs"] == 1 and res["strict"] is False


# -- contract types -------------------------------------------------------------


def test_input_req_missing_semantics_and_multi():
    req = InputReq("docs_zip", ".zip", "zip")
    assert req.required and req.missing_semantics == "ask"
    assert req.is_multi  # zip slots land as dirs — same mechanics
    opt = InputReq("sup", ".txt", "l", required=False)
    assert opt.missing_semantics == "proceed" and not opt.is_multi
    flag = InputReq(
        "receipts", ".pdf", "l", required=False, on_missing="flag"
    )
    assert flag.missing_semantics == "flag"
    assert flag.flag_value == "MISSING_RECEIPTS"  # derived from name
    named = InputReq(
        "receipts", ".pdf", "l",
        required=False, on_missing="flag", missing_flag="NO_RECEIPT",
    )
    assert named.flag_value == "NO_RECEIPT"
    multi = InputReq(
        "po_files", ".pdf,.xml", "l", required=False, multiple=True
    )
    assert multi.is_multi and multi.slot_name == "po_files"
    assert InputReq("b", ".csv", "l").slot_name == "b.csv"
    with pytest.raises(ValueError):
        InputReq("x", ".txt", "l", on_missing="bogus")
    with pytest.raises(ValueError):
        InputReq("x", ".txt", "l", required=True, on_missing="flag")
    with pytest.raises(ValueError):
        InputReq("x", ".txt", "l", missing_flag="NOPE")  # flag w/o flag


def test_context_field_declares_valid_type():
    with pytest.raises(ValueError):
        ContextField("x", "date")


def test_build_checks_canonical_signature():
    """spec.build_checks is callable as (canonicals, result,
    deliverables, context) — G2's slot-keyed signature, no pipeline."""
    checks = ECHO_SPEC.build_checks(
        {"docs": ["a.txt"], "supplements": ["s1.txt"]},
        {
            "doc_count": 1,
            "supplement_count": 1,
            "min_docs": 2,
            "strict": True,
            "input_flags": [],
            "bad_docs": [],
        },
        (),
        CheckContext(
            task_context={"min_docs": 2, "strict": True,
                          "input_flags": []}
        ),
    )
    assert {c.name for c in checks} == {"echo_partition", "echo_params"}
    assert all(c.result is CheckResult.PASS for c in checks)
    # bound context diverging from what the pipeline ran on -> FAIL
    checks = ECHO_SPEC.build_checks(
        {"docs": ["a.txt"], "supplements": ["s1.txt"]},
        {
            "doc_count": 1,
            "supplement_count": 1,
            "min_docs": 2,
            "strict": True,
            "input_flags": ["NO_SUPPLEMENT"],
            "bad_docs": [],
        },
        (),
        CheckContext(task_context={"min_docs": 1}),
    )
    params = next(c for c in checks if c.name == "echo_params")
    assert params.result is CheckResult.FAIL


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
