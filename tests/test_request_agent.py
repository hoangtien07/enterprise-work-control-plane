"""Spec 002 — request-agent flow: intent -> route -> ask-back -> seal.

Kernel: AWAITING_INPUT + decision kinds + resume.
API: POST /tasks (+inputs), ask-back chain, /verify, thread view.
Router: keyword + LLM-fake + registry-as-last-word.
"""
import hashlib
import io
import json
import zipfile
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.runtime.llm_gateway import LLMGateway, BudgetGuard
from ewcp.kernel.models import HumanDecision, TaskStatus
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


def _post_task(client, *, intent, files=None, data=None):
    d = {"intent": intent, "tenant_id": "demo"}
    d.update(data or {})
    return client.post("/tasks", data=d, files=files or {})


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
    assert body["artifacts"][0]["ok"] is False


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
