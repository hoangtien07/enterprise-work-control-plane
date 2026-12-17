"""Spec 002 — request-agent flow: intent -> route -> ask-back -> seal.

Kernel: AWAITING_INPUT + decision kinds + resume.
API: POST /tasks (+inputs), ask-back chain, /verify, thread view.
Router: keyword + LLM-fake + registry-as-last-word.
"""
import hashlib
import io
from dataclasses import replace
import json
import zipfile
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.runtime.llm_gateway import LLMGateway, BudgetGuard
from ewcp.kernel.models import Deliverable, HumanDecision, TaskStatus, DecisionStatus
from ewcp.kernel.outcome import OutcomeRegistry
from ewcp.kernel.persistence import SqliteStore
from ewcp.outcomes.invoice_recon.spec import SPEC
from ewcp.runtime.router import route_intent

FIX = Path(__file__).parent.parent / "fixtures" / "recon"


@pytest.fixture()
def store_dir(tmp_path):
    return tmp_path / "store"


@pytest.fixture()
def client(tmp_path, store_dir):
    app = create_app(store_dir=store_dir, work_dir=tmp_path / "work")
    return TestClient(app)


def _zip_of(dirpath: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for p in sorted(dirpath.glob("*.xml")):
            z.write(p, p.name)
    return buf.getvalue()


def _post_task(client, *, intent, files=None, data=None, headers=None):
    d = {"intent": intent, "tenant_id": "demo"}
    d.update(data or {})
    return client.post(
        "/tasks", data=d, files=files or {}, headers=headers or {}
    )


def _uploads():
    return {
        "invoices_zip": (
            "invoices.zip", _zip_of(FIX / "invoices"), "application/zip"
        ),
        "books": (
            "misa_export.csv",
            (FIX / "books" / "misa_export.csv").read_bytes(),
            "text/csv",
        ),
    }


# -- kernel: ask-back lifecycle -----------------------------------------------

def test_awaiting_input_then_resume_same_run(client, store_dir):
    # no files -> intake pauses with a missing_input question
    resp = _post_task(client, intent="đối soát hóa đơn tháng 9")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "awaiting_input"
    assert body["step_label"] == "Chờ thêm đầu vào"
    [q] = body["pending_questions"]
    assert q["kind"] == "missing_input"
    assert "Thiếu đầu vào" in q["prompt"]
    wid = body["workrun_id"]
    tid = body["thread_id"]

    # supply the missing inputs -> same run resumes, attempt 2
    resp = client.post(f"/tasks/{wid}/inputs", files=_uploads())
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["workrun_id"] == wid  # same run, not a new one
    assert body["status"] == "candidate_complete"

    # thread view keeps the request linked
    resp = client.get(f"/tasks/{tid}", params={"tenant_id": "demo"})
    assert resp.status_code == 200
    runs = resp.json()["runs"]
    assert [r["workrun_id"] for r in runs] == [wid]

    run = SqliteStore(store_dir / "runs.db").load_run(wid)
    assert len(run.attempts) == 1  # resume = attempt seq continues


def test_partial_input_still_waits(client):
    resp = _post_task(client, intent="đối soát hóa đơn")
    wid = resp.json()["workrun_id"]
    # only books supplied -> invoices still missing -> stays awaiting
    resp = client.post(
        f"/tasks/{wid}/inputs",
        files={
            "books": (
                "misa_export.csv",
                (FIX / "books" / "misa_export.csv").read_bytes(),
                "text/csv",
            )
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "awaiting_input"
    assert body["pending_questions"]


def test_ask_back_chain_then_approve(client):
    resp = _post_task(
        client, intent="đối soát hóa đơn tháng 9", files=_uploads()
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "candidate_complete"
    wid = body["workrun_id"]

    kinds = {q["kind"] for q in body["pending_questions"]}
    # fixtures produce MISSING_BOOK/INVOICE + AMOUNT_MISMATCH/DUPLICATE
    assert kinds == {"option_choice", "anomaly_confirm"}

    # approval blocked while questions pending
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    )
    assert resp.status_code == 409

    for q in body["pending_questions"]:
        answer = (
            "xác nhận đúng"
            if q["kind"] == "anomaly_confirm"
            else "giữ nguyên và trình duyệt"
        )
        resp = client.post(
            f"/workruns/{wid}/decisions",
            json={
                "decided_by": "kt@x.vn",
                "answer": answer,
                "decision_id": q["decision_id"],
            },
        )
        assert resp.status_code == 200, resp.text

    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "verified"


def test_option_choice_exclude_reruns(client):
    resp = _post_task(
        client, intent="đối soát hóa đơn", files=_uploads()
    )
    wid = resp.json()["workrun_id"]
    qs = resp.json()["pending_questions"]
    opt = next(q for q in qs if q["kind"] == "option_choice")
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={
            "decided_by": "kt@x.vn",
            "answer": "bỏ qua dòng lệch và chạy lại",
            "decision_id": opt["decision_id"],
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "candidate_complete"
    # exception rows are gone from the new attempt's questions/result
    assert not any(
        q["kind"] == "option_choice" for q in body["pending_questions"]
    )


def test_option_choice_fix_books_awaits_input(client):
    resp = _post_task(
        client, intent="đối soát hóa đơn", files=_uploads()
    )
    wid = resp.json()["workrun_id"]
    qs = resp.json()["pending_questions"]
    opt = next(q for q in qs if q["kind"] == "option_choice")
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={
            "decided_by": "kt@x.vn",
            "answer": "sửa sổ rồi chạy lại",
            "decision_id": opt["decision_id"],
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "awaiting_input"
    kinds = {q["kind"] for q in body["pending_questions"]}
    assert "missing_input" in kinds


def test_request_changes_pauses_for_new_inputs(client):
    resp = _post_task(
        client, intent="đối soát hóa đơn", files=_uploads()
    )
    wid = resp.json()["workrun_id"]
    for q in resp.json()["pending_questions"]:
        answer = (
            "xác nhận đúng"
            if q["kind"] == "anomaly_confirm"
            else "giữ nguyên và trình duyệt"
        )
        client.post(
            f"/workruns/{wid}/decisions",
            json={
                "decided_by": "kt@x.vn",
                "answer": answer,
                "decision_id": q["decision_id"],
            },
        )
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "request_changes"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "awaiting_input"

    # new inputs -> resume -> candidate again (attempt 2)
    resp = client.post(f"/tasks/{wid}/inputs", files=_uploads())
    assert resp.status_code == 200
    assert resp.json()["status"] == "candidate_complete"


def test_clarify_when_intent_unresolved(client):
    resp = _post_task(client, intent="xin chào, hôm nay trời đẹp")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "clarify"
    assert body["clarify_question"]


# -- verify-by-them ------------------------------------------------------------

def _sealed_run(client) -> str:
    resp = _post_task(
        client, intent="đối soát hóa đơn", files=_uploads()
    )
    wid = resp.json()["workrun_id"]
    for q in resp.json()["pending_questions"]:
        answer = (
            "xác nhận đúng"
            if q["kind"] == "anomaly_confirm"
            else "giữ nguyên và trình duyệt"
        )
        client.post(
            f"/workruns/{wid}/decisions",
            json={
                "decided_by": "kt@x.vn",
                "answer": answer,
                "decision_id": q["decision_id"],
            },
        )
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    )
    assert resp.json()["status"] == "verified"
    return wid


def test_verify_pass_and_tamper_fail(client):
    wid = _sealed_run(client)

    ev = client.get(f"/workruns/{wid}/evidence")
    assert ev.status_code == 200
    ev_body = ev.json()
    assert ev_body["manifest"]["manifest_hash"]
    assert ev_body["deliverables"]

    # fetch the real artifact bytes for the upload side
    dl = client.get(f"/workruns/{wid}").json()["deliverables"]
    files = [
        (
            "files",
            (
                Path(d["uri"]).name,
                client.get(
                    f"/workruns/{wid}/deliverables/{d['deliverable_id']}"
                ).content,
            ),
        )
        for d in dl
    ]
    resp = client.post(
        "/verify",
        files=[("evidence_json", ("evidence.json", json.dumps(ev_body)))]
        + files,
    )
    assert resp.status_code == 200
    assert resp.json()["verdict"] == "PASS"

    # tamper one byte -> FAIL naming the artifact
    tampered = files[0][1][1] + b"x"
    resp = client.post(
        "/verify",
        files=[("evidence_json", ("evidence.json", json.dumps(ev_body)))]
        + files[1:]
        + [("files", (files[0][1][0], tampered))],
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["verdict"] == "FAIL"
    # artifacts are sorted by deliverable_id (manifest order) — locate
    # the tampered one by id rather than by position
    bad = next(
        a
        for a in body["artifacts"]
        if a["deliverable_id"] == dl[0]["deliverable_id"]
    )
    assert bad["ok"] is False
    # name-match found the file — wrong digest reads as tampered,
    # not as "chưa upload"
    assert bad["missing"] is False
    assert bad["got_sha256"] == hashlib.sha256(tampered).hexdigest()


def test_verify_legacy_manifest_tamper_not_missing(client):
    """Manifests sealed before `name` was recorded: the verifier must
    still name-match via the loose top-level deliverables so a tampered
    file reads as 'hash lệch', not 'chưa upload'."""
    wid = _sealed_run(client)
    ev_body = client.get(f"/workruns/{wid}/evidence").json()
    # simulate a pre-name manifest: strip names from the sealed view only
    for d in ev_body["manifest"]["deliverables"]:
        d.pop("name", None)

    dl = client.get(f"/workruns/{wid}").json()["deliverables"]
    files = [
        (
            "files",
            (
                Path(d["uri"]).name,
                client.get(
                    f"/workruns/{wid}/deliverables/{d['deliverable_id']}"
                ).content,
            ),
        )
        for d in dl
    ]
    tampered = files[0][1][1] + b"x"
    resp = client.post(
        "/verify",
        files=[("evidence_json", ("evidence.json", json.dumps(ev_body)))]
        + files[1:]
        + [("files", (files[0][1][0], tampered))],
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["verdict"] == "FAIL"
    bad = next(
        a
        for a in body["artifacts"]
        if a["deliverable_id"] == dl[0]["deliverable_id"]
    )
    assert bad["missing"] is False
    assert bad["got_sha256"] == hashlib.sha256(tampered).hexdigest()


# -- ingest-error ask-back ----------------------------------------------------

def test_ingest_error_offers_fix_or_continue(client):
    """A zip mixing good and corrupt docs opens a fix-or-continue
    question instead of silently dropping the bad file."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        first = sorted((FIX / "invoices").glob("*.xml"))[0]
        z.write(first, first.name)
        z.writestr("broken.xml", b"<invoice><unclosed")
    resp = _post_task(
        client,
        intent="đối soát hóa đơn",
        files={
            "invoices_zip": ("inv.zip", buf.getvalue(), "application/zip"),
            "books": (
                "misa_export.csv",
                (FIX / "books" / "misa_export.csv").read_bytes(),
                "text/csv",
            ),
        },
    )
    body = resp.json()
    assert body["status"] == "candidate_complete"
    wid = body["workrun_id"]
    assert body["ingest_errors"]
    q = next(
        q
        for q in body["pending_questions"]
        if "tiếp tục bỏ qua file lỗi" in q["options"]
    )
    # fix path pauses the run for a corrected upload
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={
            "decided_by": "kt@x.vn",
            "answer": "dừng lại sửa file rồi chạy lại",
            "decision_id": q["decision_id"],
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "awaiting_input"
    assert any(
        qq["kind"] == "missing_input" for qq in body["pending_questions"]
    )


def test_ingest_error_continue_records_answer(client):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        first = sorted((FIX / "invoices").glob("*.xml"))[0]
        z.write(first, first.name)
        z.writestr("broken.xml", b"not xml at all")
    resp = _post_task(
        client,
        intent="đối soát hóa đơn",
        files={
            "invoices_zip": ("inv.zip", buf.getvalue(), "application/zip"),
            "books": (
                "misa_export.csv",
                (FIX / "books" / "misa_export.csv").read_bytes(),
                "text/csv",
            ),
        },
    )
    body = resp.json()
    wid = body["workrun_id"]
    q = next(
        q
        for q in body["pending_questions"]
        if "tiếp tục bỏ qua file lỗi" in q["options"]
    )
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={
            "decided_by": "kt@x.vn",
            "answer": "tiếp tục bỏ qua file lỗi",
            "decision_id": q["decision_id"],
        },
    )
    assert resp.status_code == 200
    # answered and still a candidate — no rerun, no input pause
    assert resp.json()["status"] == "candidate_complete"


# -- outcome detail -----------------------------------------------------------

def test_outcome_endpoint_recon(client):
    wid = _sealed_run(client)
    resp = client.get(f"/workruns/{wid}/outcome")
    assert resp.status_code == 200
    body = resp.json()
    assert body["outcome_type"] == "invoice_recon"
    assert body["result"]  # exported recon rows


def _tamper_declared_deliverables(store_dir, wid, deliverables):
    """Corrupt the stored deliverable declaration below the store API.

    Sealed rows are immutable through SqliteStore (N05
    _sealed_guard_run) — the only way a bad declaration can exist is a
    write that bypasses the API entirely (raw SQL, disk tampering).
    The /outcome endpoint must still refuse to serve it."""
    import sqlite3

    payload = json.dumps(
        [
            [d.deliverable_id, d.sha256, d.kind, d.uri]
            for d in deliverables
        ]
    )
    conn = sqlite3.connect(store_dir / "runs.db")
    try:
        conn.execute(
            "UPDATE workruns SET deliverables_json=? WHERE workrun_id=?",
            (payload, wid),
        )
        conn.execute(
            "UPDATE attempts SET deliverables_json=? WHERE workrun_id=?",
            (payload, wid),
        )
        conn.commit()
    finally:
        conn.close()


def test_outcome_requires_declared_deliverable(client, store_dir):
    # no directory-scan fallback: a run whose record declares no matching
    # deliverable must 404 even though the export file exists under out/
    wid = _sealed_run(client)
    _tamper_declared_deliverables(store_dir, wid, ())
    resp = client.get(f"/workruns/{wid}/outcome")
    assert resp.status_code == 404


def test_outcome_uri_outside_own_task_rejected(client, store_dir):
    # containment is per-task: a declared URI resolving into a sibling
    # task's dir must 403 — shared work_dir ancestry is not enough
    wid = _sealed_run(client)
    store = SqliteStore(store_dir / "runs.db")
    run = store.load_run(wid)
    d = next(
        x for x in run.deliverables if Path(x.uri).name == "reconciliation.json"
    )
    store.close()
    planted_dir = Path(d.uri).parents[3] / "other_task" / "out"
    planted_dir.mkdir(parents=True)
    planted = planted_dir / "reconciliation.json"
    planted.write_text('{"rows": []}')
    _tamper_declared_deliverables(
        store_dir,
        wid,
        (Deliverable(d.deliverable_id, d.sha256, d.kind, str(planted)),),
    )
    resp = client.get(f"/workruns/{wid}/outcome")
    assert resp.status_code == 403


def test_ingest_books_unreadable_is_loud(tmp_path):
    # OSError on the ledger is not "zero rows" — must propagate so the run
    # fails instead of sealing a report where every book row is missing
    from ewcp.outcomes.invoice_recon.pipeline import InvoiceReconPipeline

    p = InvoiceReconPipeline(
        invoices_dir=tmp_path,
        books_file=tmp_path / "absent.csv",
        work_dir=tmp_path,
    )
    with pytest.raises(OSError):
        p.ingest_books()


def test_books_missing_columns_keeps_headers_out_of_error():
    # customer-controlled header names never reach ingest_errors or the
    # decision prompt built on them — structure only, not data
    from ewcp.outcomes.invoice_recon.ingest.books import (
        BooksParseError,
        parse_books_csv,
    )

    with pytest.raises(BooksParseError) as ei:
        parse_books_csv(io.StringIO("secret_col_a,secret_col_b\n1,2\n"))
    assert "secret_col" not in str(ei.value)
    assert "cols" in str(ei.value)


def test_ingest_error_nonnumeric_amount_quarantined(client):
    # Decimal('abc') raises InvalidOperation outside InvoiceParseError —
    # still one bad file, not a dead run
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        xml = (FIX / "invoices" / "inv_001.xml").read_text().replace(
            "<ThanhTien>1000000</ThanhTien>", "<ThanhTien>abc</ThanhTien>"
        )
        z.writestr("bad_amount.xml", xml)
        z.writestr(
            "inv_002.xml",
            (FIX / "invoices" / "inv_002.xml").read_bytes(),
        )
    resp = _post_task(
        client,
        intent="đối soát hóa đơn",
        files={
            "invoices_zip": (
                "invoices.zip", buf.getvalue(), "application/zip"
            ),
            "books": (
                "misa_export.csv",
                (FIX / "books" / "misa_export.csv").read_bytes(),
                "text/csv",
            ),
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "candidate_complete"
    assert any("bad_amount.xml" in e for e in body["ingest_errors"])


def test_ingest_error_undecodable_books_quarantined(client):
    # non-UTF-8 ledger raises UnicodeDecodeError outside BooksParseError —
    # quarantine + fix-or-continue question, not a dead run
    resp = _post_task(
        client,
        intent="đối soát hóa đơn",
        files={
            "invoices_zip": (
                "invoices.zip", _zip_of(FIX / "invoices"),
                "application/zip",
            ),
            "books": (
                "misa_export.csv", b"\xff\xfe ma s\xf4,5000", "text/csv"
            ),
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "candidate_complete"
    assert any("books.csv" in e for e in body["ingest_errors"])
    assert any(q["kind"] == "option_choice" for q in body["pending_questions"])


# -- router ------------------------------------------------------------------

def test_router_keyword():
    reg = OutcomeRegistry()
    reg.register(SPEC)
    res = route_intent("đối soát hóa đơn kỳ 2025-09", reg)
    assert res.outcome_type == "invoice_recon"
    assert res.context["ky"] == "2025-09"
    assert res.via == "keyword"


def test_router_llm_fake_and_registry_last_word():
    reg = OutcomeRegistry()
    reg.register(SPEC)

    class Fake:
        def complete(self, model, messages, **kw):
            return {
                "text": '{"outcome_type": "invoice_recon", "ky": "2025-09"}',
                "usage": {"total_tokens": 10},
            }

    gw = LLMGateway(Fake(), Decimal("0.001"))
    res = route_intent(
        "làm giùm việc", reg, llm=gw,
        guard=BudgetGuard("wr", Decimal("1")), model="m",
    )
    assert res.outcome_type == "invoice_recon"
    assert res.via == "llm"

    class Hallucinating:
        def complete(self, model, messages, **kw):
            return {
                "text": '{"outcome_type": "not_a_real_outcome"}',
                "usage": {"total_tokens": 10},
            }

    gw = LLMGateway(Hallucinating(), Decimal("0.001"))
    res = route_intent(
        "đối soát hóa đơn", reg, llm=gw,
        guard=BudgetGuard("wr", Decimal("1")), model="m",
    )
    # invented outcome dropped -> keyword fallback still routes it
    assert res.outcome_type == "invoice_recon"
    assert res.via == "keyword"


# -- kernel units -------------------------------------------------------------

def test_awaiting_input_transition_and_attempt_seq(tmp_path):
    from ewcp.kernel.models import TaskRequest, TaskMode, WorkRun

    task = TaskRequest(intent="x", mode=TaskMode.GOVERNED_OUTCOME,
                       outcome_type="invoice_recon", tenant_id="t")
    run = WorkRun(task=task)
    run.mark_awaiting_input()
    assert run.status is TaskStatus.AWAITING_INPUT
    # attempts only start on dispatch — none yet
    assert run.attempts == []


# -- PR #23 review fixes ------------------------------------------------------

def test_first_upload_persists_through_awaiting(client):
    """Partial upload at intake lands on disk — supplying only the
    remaining input later resumes the same run (previously the first
    upload was silently dropped and the run could never resume)."""
    uploads = _uploads()
    resp = _post_task(
        client,
        intent="đối soát hóa đơn",
        files={"invoices_zip": uploads["invoices_zip"]},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "awaiting_input"
    wid = resp.json()["workrun_id"]

    resp = client.post(
        f"/tasks/{wid}/inputs", files={"books": uploads["books"]}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "candidate_complete"


def test_request_changes_then_approve_seals(client):
    """request_changes -> corrected re-run -> approve must be allowed;
    the earlier decided approval cannot wedge the corrected run."""
    resp = _post_task(client, intent="đối soát hóa đơn", files=_uploads())
    wid = resp.json()["workrun_id"]
    for q in resp.json()["pending_questions"]:
        client.post(
            f"/workruns/{wid}/decisions",
            json={
                "decided_by": "kt@x.vn",
                "answer": (
                    "xác nhận đúng"
                    if q["kind"] == "anomaly_confirm"
                    else "giữ nguyên và trình duyệt"
                ),
                "decision_id": q["decision_id"],
            },
        )
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "request_changes"},
    )
    assert resp.json()["status"] == "awaiting_input"
    resp = client.post(f"/tasks/{wid}/inputs", files=_uploads())
    assert resp.json()["status"] == "candidate_complete"
    for q in resp.json()["pending_questions"]:
        client.post(
            f"/workruns/{wid}/decisions",
            json={
                "decided_by": "kt@x.vn",
                "answer": (
                    "xác nhận đúng"
                    if q["kind"] == "anomaly_confirm"
                    else "giữ nguyên và trình duyệt"
                ),
                "decision_id": q["decision_id"],
            },
        )
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "verified"


def test_reject_still_blocks_approve(client):
    """A rejected result still cannot be approved unchanged."""
    resp = _post_task(client, intent="đối soát hóa đơn", files=_uploads())
    wid = resp.json()["workrun_id"]
    for q in resp.json()["pending_questions"]:
        client.post(
            f"/workruns/{wid}/decisions",
            json={
                "decided_by": "kt@x.vn",
                "answer": (
                    "xác nhận đúng"
                    if q["kind"] == "anomaly_confirm"
                    else "giữ nguyên và trình duyệt"
                ),
                "decision_id": q["decision_id"],
            },
        )
    client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "reject"},
    )
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    )
    assert resp.status_code == 409


def test_ingest_error_sanitized(client):
    """Quarantined ingest errors echo the uploader's own filename (needed
    for the fix-or-continue question) but must not leak file CONTENT —
    error text is user-facing, so parse detail stays structural."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(
            "evil_secret_name.xml",
            "<broken>SECRET_CELL_VALUE_42",
        )
    resp = _post_task(
        client,
        intent="đối soát hóa đơn",
        files={
            "invoices_zip": ("z.zip", buf.getvalue(), "application/zip"),
            "books": _uploads()["books"],
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ingest_errors"]
    text = " ".join(body["ingest_errors"])
    assert "evil_secret_name.xml" in text  # which file failed = feature
    assert "SECRET_CELL_VALUE_42" not in text  # not the content


# -- seal: manifest authenticity ----------------------------------------------

@pytest.fixture()
def sealed_client(tmp_path, store_dir, monkeypatch):
    monkeypatch.setenv("EWCP_SEAL_KEY", "test-seal-key")
    app = create_app(store_dir=store_dir, work_dir=tmp_path / "work_seal")
    return TestClient(app)


def _verify_files(client, wid, ev_body):
    dl = client.get(f"/workruns/{wid}").json()["deliverables"]
    return [
        (
            "files",
            (
                Path(d["uri"]).name,
                client.get(
                    f"/workruns/{wid}/deliverables/{d['deliverable_id']}"
                ).content,
            ),
        )
        for d in dl
    ]


def test_sealed_evidence_verifies(sealed_client):
    wid = _sealed_run(sealed_client)
    ev_body = sealed_client.get(f"/workruns/{wid}/evidence").json()
    assert ev_body["manifest"]["seal"]
    resp = sealed_client.post(
        "/verify",
        files=[("evidence_json", ("e.json", json.dumps(ev_body)))]
        + _verify_files(sealed_client, wid, ev_body),
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["verdict"] == "PASS"
    assert body["seal_ok"] is True


def test_forged_manifest_fails_seal(sealed_client):
    """A fabricated evidence export with a self-consistent sha256 but no
    valid seal must FAIL — without the seal, /verify was forgeable."""
    wid = _sealed_run(sealed_client)
    ev_body = sealed_client.get(f"/workruns/{wid}/evidence").json()
    forged = json.loads(json.dumps(ev_body))
    forged["manifest"]["seal"] = "0" * 64
    resp = sealed_client.post(
        "/verify",
        files=[("evidence_json", ("e.json", json.dumps(forged)))]
        + _verify_files(sealed_client, wid, ev_body),
    )
    body = resp.json()
    assert body["verdict"] == "FAIL"
    assert body["seal_ok"] is False

    # strip the seal entirely — same verdict
    forged["manifest"].pop("seal", None)
    resp = sealed_client.post(
        "/verify",
        files=[("evidence_json", ("e.json", json.dumps(forged)))]
        + _verify_files(sealed_client, wid, ev_body),
    )
    assert resp.json()["verdict"] == "FAIL"


def test_verify_file_cap(tmp_path, store_dir):
    app = create_app(
        store_dir=store_dir,
        work_dir=tmp_path / "work_cap",
        max_zip_entries=3,
    )
    c = TestClient(app)
    resp = c.post(
        "/verify",
        files=[("evidence_json", ("e.json", "{}"))]
        + [("files", (f"f{i}", b"x")) for i in range(4)],
    )
    assert resp.status_code == 413


def test_reject_then_request_changes_unwedges(client):
    """Latest approval decision gates, not any historical reject:
    reject -> request_changes -> new attempt -> approve must seal."""
    resp = _post_task(client, intent="đối soát hóa đơn", files=_uploads())
    wid = resp.json()["workrun_id"]
    for q in resp.json()["pending_questions"]:
        client.post(
            f"/workruns/{wid}/decisions",
            json={
                "decided_by": "kt@x.vn",
                "answer": (
                    "xác nhận đúng"
                    if q["kind"] == "anomaly_confirm"
                    else "giữ nguyên và trình duyệt"
                ),
                "decision_id": q["decision_id"],
            },
        )
    client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "reject"},
    )
    assert client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    ).status_code == 409
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "request_changes"},
    )
    assert resp.status_code == 200, resp.text
    run = client.get(f"/workruns/{wid}").json()
    assert run["status"] == "awaiting_input"
    # rerun with the same inputs, answer the new questions, approve
    inputs = {
        "invoices_zip": _uploads()["invoices_zip"],
        "books": _uploads()["books"],
    }
    resp = client.post(f"/tasks/{wid}/inputs", files=inputs)
    assert resp.status_code == 200, resp.text
    for q in resp.json()["pending_questions"]:
        client.post(
            f"/workruns/{wid}/decisions",
            json={
                "decided_by": "kt@x.vn",
                "answer": (
                    "xác nhận đúng"
                    if q["kind"] == "anomaly_confirm"
                    else "giữ nguyên và trình duyệt"
                ),
                "decision_id": q["decision_id"],
            },
        )
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    )
    assert resp.json()["status"] == "verified"


def test_substituted_deliverable_fails_verify(sealed_client):
    """Declared digests live in the sealed manifest — editing the loose
    evidence array cannot launder a replaced artifact."""
    wid = _sealed_run(sealed_client)
    ev_body = sealed_client.get(f"/workruns/{wid}/evidence").json()
    files = _verify_files(sealed_client, wid, ev_body)
    tampered = json.loads(json.dumps(ev_body))
    # attacker substitutes a deliverable with different bytes and edits
    # the loose declaration to match
    bad = b"tampered report bytes"
    bad_sha = hashlib.sha256(bad).hexdigest()
    tampered["deliverables"][0]["sha256"] = bad_sha
    files[0] = ("files", (tampered["deliverables"][0]["name"], bad))
    resp = sealed_client.post(
        "/verify",
        files=[("evidence_json", ("e.json", json.dumps(tampered)))]
        + files,
    )
    body = resp.json()
    assert body["verdict"] == "FAIL"


def test_direct_manifest_persists(store_dir, tmp_path):
    """Constructing VerificationManifest without `seal` must default to
    None — a class attr collision made it default to the factory method
    and broke persistence."""
    from ewcp.kernel.evidence import (
        CheckResult,
        StateCheck,
        VerificationManifest,
    )

    store_dir.mkdir(parents=True, exist_ok=True)
    store = SqliteStore(store_dir / "direct.db")
    m = VerificationManifest(
        workrun_id="wr-x",
        checks=(StateCheck(name="c", result=CheckResult.PASS),),
        manifest_hash="abc123",
    )
    assert m.seal is None
    store.save_manifest(m)
    loaded = store.load_manifest("wr-x")
    assert loaded.seal is None
    assert loaded.manifest_hash == "abc123"
    store.close()


def test_verify_aggregate_cap(tmp_path, store_dir):
    """Many files each under the per-read bound still trip the combined
    unpacked limit."""
    app = create_app(
        store_dir=store_dir,
        work_dir=tmp_path / "work_agg",
        max_unpacked_bytes=100,
    )
    c = TestClient(app)
    resp = c.post(
        "/verify",
        files=[("evidence_json", ("e.json", "{}"))]
        + [("files", (f"f{i}", b"x" * 40)) for i in range(3)],
    )
    assert resp.status_code == 413


def test_retention_sweep_frees_pipeline(tmp_path, store_dir):
    """Swept runs must not keep parsed inputs cached in app.state.
    M-EA5: the sweep is status-gated — a candidate_complete run paused
    on questions is alive and kept; only a dead row is collected."""
    app = create_app(
        store_dir=store_dir,
        work_dir=tmp_path / "work_ret",
        retention_days=0,
    )
    c = TestClient(app)
    resp = _post_task(c, intent="đối soát hóa đơn", files=_uploads())
    wid = resp.json()["workrun_id"]
    assert app.state.pipelines.get(wid) is not None
    # live run survives the sweep — its pipeline stays cached
    _post_task(c, intent="đối soát hóa đơn", files=_uploads())
    assert app.state.pipelines.get(wid) is not None
    # simulate the run finishing: dead status makes it sweepable
    import sqlite3

    conn = sqlite3.connect(store_dir / "runs.db")
    conn.execute(
        "UPDATE workruns SET status='verified' WHERE workrun_id=?",
        (wid,),
    )
    conn.commit()
    conn.close()
    _post_task(c, intent="đối soát hóa đơn", files=_uploads())
    assert app.state.pipelines.get(wid) is None


def test_intake_with_zip_only_keeps_waiting_for_books(client, tmp_path):
    """Regression (BenchC): a zip-only intake must NOT write a 0-byte
    books.csv — the empty file used to satisfy the supply_inputs `have`
    check, bypass the books gate and run with an empty ledger."""
    resp = _post_task(
        client,
        intent="đối soát hóa đơn",
        files={
            "invoices_zip": (
                "z.zip", _zip_of(FIX / "invoices"), "application/zip"
            )
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "awaiting_input"
    wid = body["workrun_id"]
    task_id = body["thread_id"]
    # no phantom 0-byte books.csv on disk
    assert not (tmp_path / "work" / task_id / "input" / "books.csv").exists()

    # supply only the books slot — invoices already on disk -> resumes
    resp = client.post(
        f"/tasks/{wid}/inputs",
        files={
            "books": (
                "misa_export.csv",
                (FIX / "books" / "misa_export.csv").read_bytes(),
                "text/csv",
            )
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "candidate_complete"


def test_run_view_decision_shows_latest_decided(client):
    """_run_view['decision'] must show the MOST RECENT decided decision
    (the approval), not the first one answered — list_decisions orders
    by created_at asc, so a naive next() returns the stalest answer."""
    resp = _post_task(
        client, intent="đối soát hóa đơn", files=_uploads()
    )
    wid = resp.json()["workrun_id"]
    # answer every pending question first (mirrors
    # test_ask_back_chain_then_approve)
    for q in resp.json()["pending_questions"]:
        answer = (
            "xác nhận đúng"
            if q["kind"] == "anomaly_confirm"
            else "giữ nguyên và trình duyệt"
        )
        resp = client.post(
            f"/workruns/{wid}/decisions",
            json={
                "decision_id": q["decision_id"],
                "decided_by": "Kế toán viên",
                "answer": answer,
            },
        )
        assert resp.status_code == 200, resp.text
    # approve — the LAST decided decision
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "Kế toán trưởng", "answer": "approve"},
    )
    assert resp.status_code == 200, resp.text
    view = client.get(f"/workruns/{wid}").json()
    assert view["decision"]["decided_by"] == "Kế toán trưởng"
    assert view["decision"]["answer"] == "approve"


def test_run_view_decision_tracks_decided_at_not_created_at(client):
    """Out-of-order answers: the view must show the LAST-ANSWERED
    decision, not the last-created one — list_decisions orders by
    created_at, so position in the list is not recency."""
    resp = _post_task(
        client, intent="đối soát hóa đơn", files=_uploads()
    )
    wid = resp.json()["workrun_id"]
    qs = resp.json()["pending_questions"]
    assert len(qs) >= 2

    def ans(q, who):
        answer = (
            "xác nhận đúng"
            if q["kind"] == "anomaly_confirm"
            else "giữ nguyên và trình duyệt"
        )
        return client.post(
            f"/workruns/{wid}/decisions",
            json={
                "decision_id": q["decision_id"],
                "decided_by": who,
                "answer": answer,
            },
        )

    # answer the LAST-created question first, then the FIRST-created —
    # the view must report the second answer (later decided_at)
    resp = ans(qs[-1], "先に回答")
    assert resp.status_code == 200, resp.text
    resp = ans(qs[0], "後から回答")
    assert resp.status_code == 200, resp.text
    view = client.get(f"/workruns/{wid}").json()
    assert view["decision"]["decided_by"] == "後から回答"


# -- POST /tasks idempotency ----------------------------------------------------

def test_tasks_idempotent_replay_same_key(client):
    h = {"Idempotency-Key": "req-1"}
    r1 = _post_task(
        client, intent="đối soát hóa đơn", files=_uploads(), headers=h
    )
    assert r1.status_code == 200, r1.text
    assert "idempotent-replay" not in r1.headers
    r2 = _post_task(
        client, intent="đối soát hóa đơn", files=_uploads(), headers=h
    )
    assert r2.status_code == 200, r2.text
    assert r2.headers.get("idempotent-replay") == "true"
    assert r2.json()["workrun_id"] == r1.json()["workrun_id"]
    # exactly one run exists for the double-submitted request
    runs = client.get("/workruns", params={"tenant_id": "demo"}).json()
    assert len(runs) == 1


def test_tasks_different_keys_new_runs(client):
    r1 = _post_task(
        client, intent="đối soát hóa đơn", files=_uploads(),
        headers={"Idempotency-Key": "k-1"},
    )
    r2 = _post_task(
        client, intent="đối soát hóa đơn", files=_uploads(),
        headers={"Idempotency-Key": "k-2"},
    )
    assert r2.json()["workrun_id"] != r1.json()["workrun_id"]
    assert "idempotent-replay" not in r2.headers


def test_tasks_no_key_never_deduped(client):
    """Without a key, identical intents stay separate runs — repeated
    work minutes apart can be legitimate (no heuristic dedupe)."""
    r1 = _post_task(client, intent="đối soát hóa đơn", files=_uploads())
    r2 = _post_task(client, intent="đối soát hóa đơn", files=_uploads())
    assert r2.json()["workrun_id"] != r1.json()["workrun_id"]
    assert "idempotent-replay" not in r2.headers


def test_tasks_idempotency_key_scoped_per_tenant(tmp_path):
    """Same key under another tenant must NOT hit — keys partition by
    tenant like every other read."""
    app = create_app(
        store_dir=tmp_path / "s",
        work_dir=tmp_path / "w",
        tenant_keys={"k-a": "tenant-a", "k-b": "tenant-b"},
    )
    c = TestClient(app)
    r1 = c.post(
        "/tasks",
        headers={"X-Api-Key": "k-a", "Idempotency-Key": "shared"},
        data={"intent": "đối soát hóa đơn"},
        files=_uploads(),
    )
    r2 = c.post(
        "/tasks",
        headers={"X-Api-Key": "k-b", "Idempotency-Key": "shared"},
        data={"intent": "đối soát hóa đơn"},
        files=_uploads(),
    )
    assert r1.status_code == 200 and r2.status_code == 200
    assert "idempotent-replay" not in r2.headers
    assert r2.json()["workrun_id"] != r1.json()["workrun_id"]
    # each tenant sees only its own run
    for key, wid in (("k-a", r1.json()["workrun_id"]),
                     ("k-b", r2.json()["workrun_id"])):
        runs = c.get("/workruns", headers={"X-Api-Key": key}).json()
        assert [r["workrun_id"] for r in runs] == [wid]


def test_tasks_idempotency_awaiting_input_replays(client):
    """A keyed request that pauses for missing input must also replay:
    the paused run is the record, not a new run per retry."""
    h = {"Idempotency-Key": "k-miss"}
    r1 = _post_task(client, intent="đối soát hóa đơn", headers=h)
    assert r1.json()["status"] == "awaiting_input"
    r2 = _post_task(client, intent="đối soát hóa đơn", headers=h)
    assert r2.headers.get("idempotent-replay") == "true"
    assert r2.json()["workrun_id"] == r1.json()["workrun_id"]
    assert r2.json()["status"] == "awaiting_input"


def test_tasks_idempotency_expired_key_reruns(tmp_path):
    app = create_app(
        store_dir=tmp_path / "s",
        work_dir=tmp_path / "w",
        idempotency_ttl_s=0,
    )
    c = TestClient(app)
    h = {"Idempotency-Key": "k-ttl"}
    r1 = _post_task(c, intent="đối soát hóa đơn", files=_uploads(), headers=h)
    r2 = _post_task(c, intent="đối soát hóa đơn", files=_uploads(), headers=h)
    assert "idempotent-replay" not in r2.headers
    assert r2.json()["workrun_id"] != r1.json()["workrun_id"]


def test_tasks_idempotency_concurrent_one_run(tmp_path):
    """Race: N simultaneous same-key requests -> exactly one run; losers
    replay the winner's id (insert-first-wins via UNIQUE)."""
    import asyncio

    import httpx

    app = create_app(
        store_dir=tmp_path / "s",
        work_dir=tmp_path / "w",
        tenant_keys={"k-a": "tenant-a"},
    )
    ups = _uploads()

    async def go():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://t"
        ) as c:
            h = {"X-Api-Key": "k-a", "Idempotency-Key": "race"}
            d = {"intent": "đối soát hóa đơn"}
            return await asyncio.gather(
                *[
                    c.post("/tasks", headers=h, data=d, files=ups)
                    for _ in range(4)
                ]
            )

    rs = asyncio.run(go())
    assert all(r.status_code == 200 for r in rs)
    wids = {r.json()["workrun_id"] for r in rs}
    assert len(wids) == 1
    assert sum(
        1 for r in rs if r.headers.get("idempotent-replay") == "true"
    ) == 3
    store = SqliteStore(tmp_path / "s" / "runs.db")
    assert len(store.list_runs("tenant-a")) == 1


def test_tasks_idempotency_deleted_run_key_recovers(client):
    """Deleting the run behind a key frees it: the next same-key request
    mints a fresh run instead of replaying into a 404."""
    h = {"Idempotency-Key": "k-del"}
    r1 = _post_task(client, intent="đối soát hóa đơn", files=_uploads(), headers=h)
    wid = r1.json()["workrun_id"]
    assert client.delete(f"/workruns/{wid}").status_code == 204
    r2 = _post_task(client, intent="đối soát hóa đơn", files=_uploads(), headers=h)
    assert r2.status_code == 200
    assert r2.json()["workrun_id"] != wid


# -- evidence.zip + verify permalink ---------------------------------------------

def test_evidence_zip_bundle(sealed_client):
    wid = _sealed_run(sealed_client)
    resp = sealed_client.get(f"/workruns/{wid}/evidence.zip")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/zip"
    assert "evidence-" in resp.headers["content-disposition"]

    z = zipfile.ZipFile(io.BytesIO(resp.content))
    # evidence.json carries the same payload as GET /evidence
    ev_zip = json.loads(z.read("evidence.json"))
    ev_api = sealed_client.get(f"/workruns/{wid}/evidence").json()
    assert ev_zip == ev_api
    assert ev_zip["manifest"]["manifest_hash"]

    # every declared deliverable ships under deliverables/ with bytes
    # matching its sealed sha256
    names = [n for n in z.namelist() if n.startswith("deliverables/")]
    assert len(names) == len(ev_zip["deliverables"])
    by_sha = {
        hashlib.sha256(z.read(n)).hexdigest(): n for n in names
    }
    for d in ev_zip["deliverables"]:
        assert d["sha256"] in by_sha
        assert d["name"] in by_sha[d["sha256"]]


def test_evidence_zip_requires_manifest(client):
    resp = _post_task(client, intent="đối soát hóa đơn", files=_uploads())
    wid = resp.json()["workrun_id"]
    assert client.get(f"/workruns/{wid}/evidence.zip").status_code == 404
    assert client.get(
        "/workruns/nonexistent/evidence.zip"
    ).status_code == 404


def test_evidence_zip_tenant_scoped(tmp_path):
    """The zip is a workrun read: another tenant's key must 404 it."""
    app = create_app(
        store_dir=tmp_path / "s",
        work_dir=tmp_path / "w",
        tenant_keys={"k-a": "tenant-a", "k-b": "tenant-b"},
    )
    c = TestClient(app)
    wid = _sealed_run_keyed(c, "k-a")
    assert c.get(
        f"/workruns/{wid}/evidence.zip", headers={"X-Api-Key": "k-b"}
    ).status_code == 404
    assert c.get(
        f"/workruns/{wid}/evidence.zip", headers={"X-Api-Key": "k-a"}
    ).status_code == 200


def _sealed_run_keyed(client, api_key):
    resp = client.post(
        "/tasks",
        headers={"X-Api-Key": api_key},
        data={"intent": "đối soát hóa đơn"},
        files=_uploads(),
    )
    assert resp.status_code == 200, resp.text
    wid = resp.json()["workrun_id"]
    h = {"X-Api-Key": api_key}
    for q in resp.json()["pending_questions"]:
        answer = (
            "xác nhận đúng"
            if q["kind"] == "anomaly_confirm"
            else "giữ nguyên và trình duyệt"
        )
        client.post(
            f"/workruns/{wid}/decisions",
            headers=h,
            json={
                "decided_by": "kt@x.vn",
                "answer": answer,
                "decision_id": q["decision_id"],
            },
        )
    resp = client.post(
        f"/workruns/{wid}/decisions",
        headers=h,
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    )
    assert resp.json()["status"] == "verified"
    return wid


def test_verify_permalink(sealed_client):
    """GET /verify/{hash} — public permalink proving a seal exists."""
    wid = _sealed_run(sealed_client)
    mh = sealed_client.get(f"/workruns/{wid}/manifest").json()[
        "manifest_hash"
    ]
    # no auth header needed — public by design
    resp = sealed_client.get(f"/verify/{mh}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["workrun_id"] == wid
    assert body["seal_ok"] is True
    assert body["manifest"]["manifest_hash"] == mh
    assert body["manifest"]["seal"]


def test_verify_permalink_no_seal_key(client):
    """Without a seal key the permalink still resolves; seal_ok is null
    (authenticity unprovable — same convention as POST /verify)."""
    wid = _sealed_run(client)
    mh = client.get(f"/workruns/{wid}/manifest").json()["manifest_hash"]
    body = client.get(f"/verify/{mh}").json()
    assert body["workrun_id"] == wid
    assert body["seal_ok"] is None


def test_verify_permalink_unknown_hash(client):
    assert client.get(f"/verify/{'0' * 64}").status_code == 404
    assert client.get("/verify/not-a-hash").status_code == 404


def test_evidence_zip_feeds_post_verify(sealed_client):
    """The zipped bundle is a complete verify input: unzip -> upload ->
    PASS, no other endpoint needed."""
    wid = _sealed_run(sealed_client)
    z = zipfile.ZipFile(
        io.BytesIO(sealed_client.get(f"/workruns/{wid}/evidence.zip").content)
    )
    files = [
        ("files", (Path(n).name, z.read(n)))
        for n in z.namelist()
        if n.startswith("deliverables/")
    ]
    resp = sealed_client.post(
        "/verify",
        files=[
            ("evidence_json", ("evidence.json", z.read("evidence.json")))
        ]
        + files,
    )
    assert resp.json()["verdict"] == "PASS"


# -- demo fixtures endpoint ---------------------------------------------------

def test_demo_fixture_zip_and_csv(client):
    resp = client.get("/demo/fixtures/invoices")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(resp.content)).namelist()
    assert any(n.endswith(".xml") for n in names)

    resp = client.get("/demo/fixtures/books")
    assert resp.status_code == 200
    assert b"," in resp.content[:200]  # csv-ish

    resp = client.get("/demo/fixtures/dossier")
    assert resp.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(resp.content)).namelist()
    assert not any(
        n.startswith("Hồ_Sơ_TT") or n.startswith("_") for n in names
    )

    assert client.get("/demo/fixtures/../etc/passwd").status_code == 404
    assert client.get("/demo/fixtures/nope").status_code == 404


def test_demo_fixture_three_way(client):
    """three_way_match sample data — the pane's demo preset fetches these
    names verbatim; the file slots get raw csv, the zip slot a bundle."""
    for name, fname in (
        ("three_way_po", "po_batch.csv"),
        ("three_way_receipts", "receipts_main.csv"),
        ("three_way_po_clean", "po_clean.csv"),
        ("three_way_receipts_clean", "rcpt_clean.csv"),
        ("three_way_po_corrupt", "po_bad.csv"),
    ):
        resp = client.get(f"/demo/fixtures/{name}")
        assert resp.status_code == 200, name
        assert fname in resp.headers.get("content-disposition", "")
    for name in ("three_way_invoices", "three_way_invoices_clean"):
        resp = client.get(f"/demo/fixtures/{name}")
        assert resp.status_code == 200, name
        assert resp.headers["content-type"] == "application/zip"
        names = zipfile.ZipFile(io.BytesIO(resp.content)).namelist()
        assert any(n.endswith(".xml") for n in names), name


def test_decision_tied_decided_at_prefers_later_created(client, store_dir):
    """When answers share a decided_at instant, the view must still
    surface the later-created decision — tie-break by created_at."""
    resp = _post_task(
        client, intent="đối soát hóa đơn", files=_uploads()
    )
    wid = resp.json()["workrun_id"]
    store = SqliteStore(store_dir / "runs.db")
    ds = store.list_decisions(wid)
    assert len(ds) >= 2
    # fabricate the tie review warned about: same decided_at on both
    for i, d in enumerate(ds[:2]):
        store.save_decision(
            replace(
                d,
                status=DecisionStatus.DECIDED,
                decided_at=1000.0,
                answer="x",
                decided_by=f"decider-{i}",
            )
        )
    view = client.get(f"/workruns/{wid}").json()
    assert view["decision"]["decided_by"] == "decider-1"


def test_ewcp_namespaced_api_key_header(store_dir, tmp_path):
    """The extension contract header X-Ewcp-Api-Key must authenticate the
    same as the legacy X-Api-Key name."""
    app = create_app(
        store_dir=store_dir,
        work_dir=tmp_path / "work_auth2",
        tenant_keys={"k1": "demo"},
    )
    c = TestClient(app)
    assert (
        c.get("/workruns?tenant_id=demo",
              headers={"x-ewcp-api-key": "k1"}).status_code
        == 200
    )
    assert (
        c.get("/workruns?tenant_id=demo",
              headers={"x-api-key": "k1"}).status_code
        == 200
    )
    assert (
        c.get("/workruns?tenant_id=demo",
              headers={"x-ewcp-api-key": "bogus"}).status_code
        == 401
    )
