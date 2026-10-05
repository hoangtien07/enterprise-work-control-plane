"""P2a email-intake spike — inbound email -> governed intake.

POST /intake/email accepts one RFC822 MIME message (webhook relay:
Postfix pipe, Stalwart, Mailgun `body-mime`, SES). A bearer/X-Ewcp-
Email-Token credential maps to a tenant (EWCP_EMAIL_TOKENS); a
per-tenant sender allowlist (EWCP_EMAIL_SENDERS) gates who may submit.
Attachments map onto the routed spec's declared input slots —
nothing bypasses the intake lane: missing inputs still land
AWAITING_INPUT + a missing_input ask-back. Message-ID dedupes relay
redelivery through the same idempotency store as /tasks. Telemetry
emits route_via="email"; sender/subject persist only as hashes.
"""
import hashlib
import io
import json
import sqlite3
import unicodedata
import zipfile
from email.message import EmailMessage
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.kernel.email_ingest import (
    map_attachments,
    message_id_key,
    parse_allowlist,
    parse_email_tokens,
    parse_mime,
    sender_allowed,
)
from ewcp.kernel.persistence import SqliteStore
from ewcp.outcomes.invoice_recon.spec import SPEC as RECON_SPEC
from ewcp.outcomes.three_way_match.spec import SPEC as THREE_WAY_SPEC

FIX = Path(__file__).parent.parent / "fixtures" / "recon"

TOKEN = "tok-demo-1"
HDR = {"X-Ewcp-Email-Token": TOKEN}
INTENT = "đối soát hóa đơn kỳ 2025-09 mst 0300000001"


def _zip_of(dirpath: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for p in sorted(dirpath.glob("*.xml")):
            z.write(p, p.name)
    return buf.getvalue()


def _mime(
    *,
    sender="ketoan@corp.vn",
    subject=INTENT,
    text="Em gửi file đối soát tháng 9.",
    attachments=(),
    message_id="<msg-1@corp.vn>",
) -> bytes:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = "inbox+demo@ewcp.local"
    if subject is not None:
        msg["Subject"] = subject
    if message_id is not None:
        msg["Message-ID"] = message_id
    msg.set_content(text)
    for name, data, ctype in attachments:
        maintype, _, subtype = ctype.partition("/")
        msg.add_attachment(
            data, maintype=maintype, subtype=subtype, filename=name
        )
    return msg.as_bytes()


def _full_attachments():
    return (
        ("invoices.zip", _zip_of(FIX / "invoices"), "application/zip"),
        (
            "books.csv",
            (FIX / "books" / "misa_export.csv").read_bytes(),
            "text/csv",
        ),
    )


@pytest.fixture()
def store_dir(tmp_path):
    return tmp_path / "store"


@pytest.fixture()
def app(tmp_path):
    return create_app(
        store_dir=tmp_path / "store",
        work_dir=tmp_path / "work",
        email_tokens={TOKEN: "demo"},
        email_senders={"demo": ("*@corp.vn",)},
    )


@pytest.fixture()
def client(app):
    return TestClient(app)


def _post(client, mime: bytes, headers=None, content_type="message/rfc822"):
    h = {"Content-Type": content_type}
    h.update(headers if headers is not None else HDR)
    return client.post("/intake/email", content=mime, headers=h)


def _metric_rows(store_dir, tenant="demo"):
    return SqliteStore(store_dir / "runs.db").list_metric_events(tenant)


# -- kernel: MIME parse --------------------------------------------------------


def test_parse_mime_extracts_sender_subject_text_attachments():
    parsed = parse_mime(
        _mime(attachments=(("a.csv", b"x,y\n1,2\n", "text/csv"),))
    )
    assert parsed.sender == "ketoan@corp.vn"
    assert parsed.subject == INTENT
    assert "đối soát" in parsed.text
    assert parsed.message_id == "<msg-1@corp.vn>"
    assert parsed.attachments == (("a.csv", b"x,y\n1,2\n"),)


def test_parse_mime_nonascii_subject_and_no_body():
    parsed = parse_mime(_mime(subject="Hóa đơn tháng 9", text=""))
    assert parsed.subject == "Hóa đơn tháng 9"


def test_parse_mime_bare_garbage_has_no_sender():
    assert parse_mime(b"this is not a mime message").sender == ""


def test_parse_email_tokens_both_formats():
    assert parse_email_tokens('{"t1": "acme", "t2": "demo"}') == {
        "t1": "acme",
        "t2": "demo",
    }
    assert parse_email_tokens("t1:acme, t2:demo") == {
        "t1": "acme",
        "t2": "demo",
    }
    assert parse_email_tokens("") == {}


def test_parse_allowlist_both_formats():
    assert parse_allowlist('{"demo": ["a@b.c", "*@corp.vn"]}') == {
        "demo": ("a@b.c", "*@corp.vn"),
    }
    assert parse_allowlist("demo:a@b.c|*@corp.vn,ops:x@y.z") == {
        "demo": ("a@b.c", "*@corp.vn"),
        "ops": ("x@y.z",),
    }
    assert parse_allowlist("") == {}


def test_sender_allowed_exact_and_domain_glob():
    pats = ("*@corp.vn", "boss@other.vn")
    assert sender_allowed("Ketoan@corp.vn", pats)
    assert sender_allowed("boss@other.vn", pats)
    assert not sender_allowed("a@evil.vn", pats)
    assert not sender_allowed("", pats)


# -- kernel: attachment -> input slot mapping ---------------------------------


def test_map_attachments_unique_ext_and_zip():
    atts = (
        ("hoadon.zip", b"zipbytes"),
        ("misa_export.csv", b"csvbytes"),
    )
    uploads, unmapped = map_attachments(RECON_SPEC, atts)
    assert set(uploads) == {"invoices_zip", "books"}
    assert uploads["books"] == [("misa_export.csv", b"csvbytes")]
    assert unmapped == []


def test_map_attachments_name_match_beats_ext_ambiguity():
    """three_way: .xlsx matches po_files AND receipts — only a
    name-prefixed file (tenant convention) maps deterministically."""
    atts = (
        ("receipts-t9.xlsx", b"r"),
        ("data.xlsx", b"ambiguous"),
        ("po_scan.pdf", b"p"),  # .pdf -> po_files only
    )
    uploads, unmapped = map_attachments(THREE_WAY_SPEC, atts)
    assert uploads["receipts"] == [("receipts-t9.xlsx", b"r")]
    assert uploads["po_files"] == [("po_scan.pdf", b"p")]
    assert unmapped == ["data.xlsx"]


def test_map_attachments_multiple_files_one_slot():
    atts = (("po-1.pdf", b"a"), ("po-2.pdf", b"b"))
    uploads, unmapped = map_attachments(THREE_WAY_SPEC, atts)
    assert uploads["po_files"] == [("po-1.pdf", b"a"), ("po-2.pdf", b"b")]
    assert unmapped == []


def test_map_attachments_unknown_ext_unmapped():
    uploads, unmapped = map_attachments(RECON_SPEC, (("logo.png", b"p"),))
    assert uploads == {}
    assert unmapped == ["logo.png"]


def test_message_id_key_is_digest_only():
    key = message_id_key("<secret-msg@corp.vn>")
    assert key.startswith("email:")
    assert "secret-msg" not in key


# -- API: auth + allowlist (fail-closed) --------------------------------------


def test_email_endpoint_disabled_without_tokens(tmp_path):
    """No EWCP_EMAIL_TOKENS -> route is closed, not open."""
    app = create_app(
        store_dir=tmp_path / "s", work_dir=tmp_path / "w"
    )
    resp = _post(TestClient(app), _mime(), headers={})
    assert resp.status_code == 404


def test_email_bad_or_missing_token_401(client):
    assert _post(client, _mime(), headers={}).status_code == 401
    assert (
        _post(
            client, _mime(), headers={"X-Ewcp-Email-Token": "wrong"}
        ).status_code
        == 401
    )
    assert (
        _post(
            client,
            _mime(),
            headers={"Authorization": "Bearer " + TOKEN},
        ).status_code
        == 200
    )


def test_email_sender_not_allowed_403(client):
    resp = _post(client, _mime(sender="intruder@evil.vn"))
    assert resp.status_code == 403


def test_email_tenant_without_allowlist_denies_all(tmp_path):
    app = create_app(
        store_dir=tmp_path / "s",
        work_dir=tmp_path / "w",
        email_tokens={TOKEN: "demo"},
        email_senders={"other-tenant": ("*@corp.vn",)},
    )
    resp = _post(TestClient(app), _mime())
    assert resp.status_code == 403


def test_email_malformed_400(client):
    assert _post(client, b"not a mime message").status_code == 400


# -- API: intake lane ----------------------------------------------------------


def test_email_full_attachments_runs_governed(client, tmp_path):
    resp = _post(client, _mime(attachments=_full_attachments()))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["outcome_type"] == "invoice_recon"
    # ran end-to-end -> candidate, waiting on the ask-back chain
    assert body["status"] == "candidate_complete"
    # inputs landed under canonical slots for the run's task
    run = SqliteStore(tmp_path / "store" / "runs.db").load_run(
        body["workrun_id"]
    )
    run_input = tmp_path / "work" / run.task.task_id / "input"
    assert (run_input / "books.csv").is_file()
    assert (run_input / "invoices").is_dir()
    assert any((run_input / "invoices").iterdir())


def test_email_no_attachments_awaits_input_no_bypass(client, store_dir):
    """A routable email without files must pause AWAITING_INPUT +
    missing_input ask-back — email never bypasses governance."""
    resp = _post(client, _mime())
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "awaiting_input"
    assert body["deliverables"] == []
    assert any(
        q["kind"] == "missing_input" for q in body["pending_questions"]
    )


def test_email_unmapped_attachment_reported(client):
    resp = _post(
        client,
        _mime(
            attachments=_full_attachments()
            + (("logo.png", b"pngbytes", "image/png"),)
        ),
    )
    assert resp.status_code == 200, resp.text
    assert "logo.png" in resp.json().get("unmapped_attachments", [])


def test_email_unroutable_subject_clarifies(client, store_dir):
    resp = _post(
        client, _mime(subject="chào buổi sáng", text="ăn gì chưa?")
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "clarify"
    assert body["clarify_question"]
    intakes = _metric_rows(store_dir)
    assert intakes[-1]["route_via"] == "email"
    assert intakes[-1]["outcome"] is None


def test_email_replay_same_message_id(client):
    mime = _mime(attachments=_full_attachments())
    r1 = _post(client, mime)
    assert r1.status_code == 200
    r2 = _post(client, mime)
    assert r2.status_code == 200
    assert r2.headers.get("idempotent-replay") == "true"
    assert r2.json()["workrun_id"] == r1.json()["workrun_id"]


def test_email_missing_message_id_still_intakes(client):
    mime = _mime(message_id=None)
    r1 = _post(client, mime)
    r2 = _post(client, _mime(message_id=None))
    assert r1.status_code == r2.status_code == 200
    # no Message-ID -> no dedup claim, two separate intakes
    assert r1.json()["workrun_id"] != r2.json()["workrun_id"]


def test_email_metric_route_via_email_no_pii(client, store_dir):
    resp = _post(client, _mime(attachments=_full_attachments()))
    assert resp.status_code == 200
    intakes = _metric_rows(store_dir)
    routed = [
        e
        for e in intakes
        if e["route_via"] == "email" and e["outcome"] == "invoice_recon"
    ]
    assert routed, f"no email intake metric: {intakes}"
    assert routed[-1]["workrun_id"] == resp.json()["workrun_id"]
    for e in intakes:
        row = json.dumps(e, ensure_ascii=False)
        assert "ketoan@corp.vn" not in row
        assert INTENT not in row  # intent/subject -> hash only


def test_email_body_mime_form_field(client):
    """Relays that can't set message/rfc822 (Mailgun inbound posts
    `body-mime` as a form field) get the same lane."""
    resp = client.post(
        "/intake/email",
        data={"body-mime": _mime().decode("utf-8")},
        headers=HDR,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "awaiting_input"


def test_email_caps_enforced(tmp_path):
    app = create_app(
        store_dir=tmp_path / "s",
        work_dir=tmp_path / "w",
        email_tokens={TOKEN: "demo"},
        email_senders={"demo": ("*@corp.vn",)},
        email_max_bytes=256,
    )
    resp = _post(TestClient(app), _mime())
    assert resp.status_code == 413


def test_email_oversize_attachment_413(tmp_path):
    app = create_app(
        store_dir=tmp_path / "s",
        work_dir=tmp_path / "w",
        email_tokens={TOKEN: "demo"},
        email_senders={"demo": ("*@corp.vn",)},
        max_books_bytes=64,
    )
    resp = _post(
        TestClient(app),
        _mime(
            attachments=(("books.csv", b"x" * 128, "text/csv"),)
        ),
    )
    assert resp.status_code == 413


def test_email_missing_context_parity_with_tasks(client):
    """required_context is NOT enforced on the routed lane (/tasks
    intakes without mst/ky still proceed) — email keeps parity: routed
    but inputless -> awaiting_input, not a hard 422."""
    resp = _post(client, _mime(subject="đối soát hóa đơn"))
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "awaiting_input"
