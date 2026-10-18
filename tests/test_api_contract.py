"""API wire-contract tests — pin the JSON shapes the external product
frontend (ewcp-product workbench, frontend/src/ewcp/api.ts) consumes.

Bug class pinned: the frontend previously assumed shapes the kernel
does not emit — uppercase statuses (AWAITING_INPUT/CANDIDATE/VERIFIED
vs. lowercase awaiting_input/candidate_complete/verified), a
`confirm_value` decision kind, a numeric `confidence` on recon rows,
and a top-level `ok` on /verify. These tests exercise the real
endpoints (TestClient + seeded runs, same harness as test_api.py /
test_request_agent.py) and FAIL if a wire contract drifts — never
test the enum in place of the endpoint.
"""
import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.kernel.models import Deliverable, TaskStatus
from ewcp.kernel.persistence import SqliteStore

FIX = Path(__file__).parent.parent / "fixtures" / "recon"
DOSSIER_FIX = FIX / "real_anonymized"


# -- the wire contract (must match the frontend's declared types) -----------

# TaskStatus values the frontend must handle. `received` exists in the
# enum but is never wire-visible — a run only persists after it has
# moved to awaiting_input or through an attempt; adding a new
# wire-visible status is a contract change and must fail here.
RUN_STATUSES = {
    "running",
    "awaiting_approval",
    "awaiting_input",
    "candidate_complete",
    "verified",
    "failed",
    "cancelled",
}

# Decision kinds the kernel emits on the wire. The frontend renders
# DecisionCards keyed by kind; `confirm_value` was an assumed kind the
# kernel never produced — it stays forbidden.
DECISION_KINDS = {
    "option_choice",
    "anomaly_confirm",
    "missing_input",
    "approval",
}
FORBIDDEN_KINDS = {"confirm_value"}


def _zip_of(dirpath: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for p in sorted(dirpath.glob("*.xml")):
            z.write(p, p.name)
    return buf.getvalue()


def _dossier_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for p in sorted(DOSSIER_FIX.glob("*.txt")):
            if p.name.startswith("Hồ_Sơ_TT"):
                continue  # composite dossier copy — would double-count
            z.write(p, p.name)
    return buf.getvalue()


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


def _post_task(client, *, intent, files=None):
    return client.post(
        "/tasks",
        data={"intent": intent, "tenant_id": "demo"},
        files=files or {},
    )


def _recon_candidate(client) -> dict:
    resp = _post_task(
        client, intent="đối soát hóa đơn", files=_uploads()
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _sealed_recon_run(client) -> str:
    body = _recon_candidate(client)
    wid = body["workrun_id"]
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
    assert resp.json()["status"] == "verified"
    return wid


@pytest.fixture()
def client(tmp_path):
    app = create_app(store_dir=tmp_path / "store", work_dir=tmp_path / "work")
    return TestClient(app)


def _assert_run_status(body: dict) -> None:
    status = body["status"]
    assert isinstance(status, str)
    assert status == status.lower(), f"status not lowercase: {status!r}"
    assert status in RUN_STATUSES, f"unexpected wire status {status!r}"


def _assert_pending_question(q: dict) -> None:
    """Keys + kind the frontend's DecisionCard consumes."""
    assert set(q) >= {"decision_id", "kind", "prompt", "options"}
    assert isinstance(q["decision_id"], str)
    assert isinstance(q["prompt"], str)
    assert isinstance(q["options"], list)
    assert q["kind"] in DECISION_KINDS, (
        f"kernel emitted decision kind {q['kind']!r} — the frontend "
        "has no card for it"
    )
    assert q["kind"] not in FORBIDDEN_KINDS


# -- run payload: status is lowercase, from the pinned set -------------------

def test_status_enum_serializes_lowercase():
    """Wire values are TaskStatus enum .value — pin the source so an
    enum member renamed uppercase fails here even if unreachable via
    the API today."""
    for s in TaskStatus:
        assert isinstance(s.value, str)
        assert s.value == s.value.lower(), f"{s.name} -> {s.value!r}"


def test_run_view_status_contract(client):
    # AWAITING_INPUT via intake pause
    resp = _post_task(client, intent="đối soát hóa đơn")
    assert resp.status_code == 200
    body = resp.json()
    _assert_run_status(body)
    assert body["status"] == "awaiting_input"

    # CANDIDATE_COMPLETE via uploads
    body = _recon_candidate(client)
    _assert_run_status(body)
    assert body["status"] == "candidate_complete"
    wid = body["workrun_id"]

    # the same shape on GET /workruns/{id}, list, and thread views
    got = client.get(f"/workruns/{wid}")
    assert got.status_code == 200
    _assert_run_status(got.json())
    assert got.json()["status"] == "candidate_complete"

    listed = client.get("/workruns", params={"tenant_id": "demo"})
    assert listed.status_code == 200
    for item in listed.json():
        _assert_run_status(item)

    thread = client.get(
        f"/tasks/{body['thread_id']}", params={"tenant_id": "demo"}
    )
    assert thread.status_code == 200
    for run in thread.json()["runs"]:
        _assert_run_status(run)

    # VERIFIED via approval — also checks the decisions-endpoint body
    wid = _sealed_recon_run(client)
    got = client.get(f"/workruns/{wid}")
    _assert_run_status(got.json())
    assert got.json()["status"] == "verified"


# -- decision objects embedded in run/task payloads --------------------------

def test_pending_question_kinds_contract(client):
    observed: set[str] = set()

    # missing_input: intake without the required uploads
    body = _post_task(client, intent="đối soát hóa đơn").json()
    assert body["pending_questions"]
    for q in body["pending_questions"]:
        _assert_pending_question(q)
        observed.add(q["kind"])

    # option_choice + anomaly_confirm: ask-backs over the fixture run
    body = _recon_candidate(client)
    for q in body["pending_questions"]:
        _assert_pending_question(q)
        observed.add(q["kind"])
    # embedded in the run view too, not just the POST response
    got = client.get(f"/workruns/{body['workrun_id']}").json()
    for q in got["pending_questions"]:
        _assert_pending_question(q)

    # coverage pin: the three ask-back kinds the frontend renders must
    # all still be emitted by these flows
    assert observed == {
        "missing_input",
        "option_choice",
        "anomaly_confirm",
    }
    assert not (observed & FORBIDDEN_KINDS)


# -- POST /verify response ---------------------------------------------------

def _verify_call(client, wid: str, tamper: bool = False):
    ev_resp = client.get(f"/workruns/{wid}/evidence")
    assert ev_resp.status_code == 200
    ev_body = ev_resp.json()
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
    if tamper:
        files[0] = (
            "files",
            (files[0][1][0], files[0][1][1] + b"x"),
        )
    resp = client.post(
        "/verify",
        files=[("evidence_json", ("evidence.json", json.dumps(ev_body)))]
        + files,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_verify_response_contract(client):
    wid = _sealed_recon_run(client)

    body = _verify_call(client, wid)
    # the frontend reads verdict + manifest_ok + artifacts — there is
    # no top-level `ok` (each artifact carries its own `ok` flag)
    assert body["verdict"] in {"PASS", "FAIL"}
    assert body["verdict"] == "PASS"
    assert type(body["manifest_ok"]) is bool
    assert isinstance(body["artifacts"], list) and body["artifacts"]
    assert "ok" not in body
    for a in body["artifacts"]:
        assert set(a) >= {
            "deliverable_id",
            "name",
            "expected_sha256",
            "got_sha256",
            "ok",
            "missing",
        }
        assert type(a["ok"]) is bool
        assert type(a["missing"]) is bool

    body = _verify_call(client, wid, tamper=True)
    assert body["verdict"] == "FAIL"
    assert type(body["manifest_ok"]) is bool
    assert "ok" not in body
    assert any(a["ok"] is False for a in body["artifacts"])


def test_verify_tolerates_tuple_deliverable_refs(client):
    """Uploads are attacker-controlled — a list-shaped deliverable entry
    ([id, sha, kind, uri] positional tuple, the recon storage shape)
    used to crash POST /verify with 500. It must yield a verdict."""
    wid = _sealed_recon_run(client)
    r = client.get(f"/workruns/{wid}/evidence")
    assert r.status_code == 200, r.text
    ev = r.json()
    # rewrite every deliverable entry to the positional-tuple shape
    if ev.get("deliverables"):
        ev["deliverables"] = [
            ["x-id", "deadbeef" * 8, "kind"] for _ in ev["deliverables"]
        ]
    man = ev.get("manifest") or {}
    man["deliverables"] = [
        ["x-id", "deadbeef" * 8, "kind", "u"]
        for _ in (man.get("deliverables") or [1])
    ]
    ev["manifest"] = man
    resp = client.post(
        "/verify",
        files=[
            ("evidence_json", ("evidence.json", json.dumps(ev))),
            ("files", ("seed.bin", b"x")),
        ],
    )
    # a verdict (or validation error) — never a 500 crash
    assert resp.status_code in (200, 400, 422), f"crashed: {resp.status_code} {resp.text[:200]}"


def test_verify_tolerates_malformed_checks(client):
    """Non-dict check entries in an uploaded manifest must not crash
    the canonical recompute — same class as the deliverable tuples."""
    wid = _sealed_recon_run(client)
    ev = client.get(f"/workruns/{wid}/evidence").json()
    (ev.get("manifest") or {})["checks"] = ["not-a-dict", None, 42]
    resp = client.post(
        "/verify",
        files=[
            ("evidence_json", ("evidence.json", json.dumps(ev))),
            ("files", ("seed.bin", b"x")),
        ],
    )
    assert resp.status_code in (200, 400, 422), f"crashed: {resp.status_code} {resp.text[:200]}"


def test_verify_tolerates_malformed_container_shapes(client):
    """A malformed upload — missing deliverable_id keys, non-dict
    manifest, null arrays — must yield a verdict or 400, never a 500."""
    wid = _sealed_recon_run(client)
    ev = client.get(f"/workruns/{wid}/evidence").json()
    # dict entry missing deliverable_id — must be filtered, not KeyError
    (ev.get("manifest") or {})["deliverables"] = [{"sha256": "x"}]
    ev["deliverables"] = None
    (ev.get("manifest") or {})["checks"] = None
    resp = client.post(
        "/verify",
        files=[
            ("evidence_json", ("evidence.json", json.dumps(ev))),
            ("files", ("seed.bin", b"x")),
        ],
    )
    assert resp.status_code in (200, 400, 422), f"crashed: {resp.status_code} {resp.text[:200]}"
    # manifest as non-dict — man/man_pre coerce to {}
    ev["manifest"] = 42
    resp = client.post(
        "/verify",
        files=[
            ("evidence_json", ("evidence.json", json.dumps(ev))),
            ("files", ("seed.bin", b"x")),
        ],
    )
    assert resp.status_code in (200, 400, 422), f"crashed: {resp.status_code} {resp.text[:200]}"
    # truthy non-iterable array fields — `or []` alone doesn't guard 42
    ev["manifest"] = {"deliverables": 42, "checks": 42}
    ev["deliverables"] = 42
    resp = client.post(
        "/verify",
        files=[
            ("evidence_json", ("evidence.json", json.dumps(ev))),
            ("files", ("seed.bin", b"x")),
        ],
    )
    assert resp.status_code in (200, 400, 422), f"crashed: {resp.status_code} {resp.text[:200]}"
    # unhashable deliverable_id (list/dict) — truthy but unhashable, used
    # as dict key in loose_names/declared comprehensions
    ev["deliverables"] = [{"deliverable_id": [1], "sha256": "x"}]
    ev["manifest"] = {"deliverables": [{"deliverable_id": {"a": 1}}]}
    resp = client.post(
        "/verify",
        files=[
            ("evidence_json", ("evidence.json", json.dumps(ev))),
            ("files", ("seed.bin", b"x")),
        ],
    )
    assert resp.status_code in (200, 400, 422), f"crashed: {resp.status_code} {resp.text[:200]}"
    # non-str manifest_hash/seal — _seal_ok must not crash
    ev["manifest"] = {"manifest_hash": 42, "seal": {}}
    resp = client.post(
        "/verify",
        files=[
            ("evidence_json", ("evidence.json", json.dumps(ev))),
            ("files", ("seed.bin", b"x")),
        ],
    )
    assert resp.status_code in (200, 400, 422), f"crashed: {resp.status_code} {resp.text[:200]}"


def test_verify_rejects_oversized_int_and_deep_nesting(client):
    """json.loads raises raw ValueError on int tokens past the digit
    limit (Python >=3.11) and RecursionError on deep nesting — both
    must yield 400, not 500."""
    big_int = b'{"x": 1' + b"0" * 5000 + b"}"
    resp = client.post(
        "/verify",
        files=[
            ("evidence_json", ("evidence.json", big_int)),
            ("files", ("seed.bin", b"x")),
        ],
    )
    assert resp.status_code in (400, 422), f"crashed: {resp.status_code}"
    deep = b'{"manifest": {"checks": ' + b"[" * 980 + b"]" * 980 + b"}}"
    resp = client.post(
        "/verify",
        files=[
            ("evidence_json", ("evidence.json", deep)),
            ("files", ("seed.bin", b"x")),
        ],
    )
    # parses fine under the scanner's depth limit -> verdict path; only
    # a 500 indicates an uncaught RecursionError
    assert resp.status_code in (200, 400, 422), f"crashed: {resp.status_code}"


def test_verify_deep_echoed_fields_do_not_500(client):
    """Nested values in fields that survive to the response (manifest_hash
    echo, deliverable name/sha) must not RecursionError during response
    serialization — they are scalar-coerced."""
    wid = _sealed_recon_run(client)
    ev = client.get(f"/workruns/{wid}/evidence").json()
    deep_val = json.loads("[" * 200 + "]" * 200)  # parses; deep if echoed
    ev["manifest"]["manifest_hash"] = deep_val
    ev["manifest"]["deliverables"] = [
        {"deliverable_id": "d1", "sha256": deep_val, "name": deep_val}
    ]
    resp = client.post(
        "/verify",
        files=[
            ("evidence_json", ("evidence.json", json.dumps(ev))),
            ("files", ("seed.bin", b"x")),
        ],
    )
    assert resp.status_code in (200, 400, 422), f"crashed: {resp.status_code}"
    if resp.status_code == 200:
        # pins the fix: container echoes must be scalar-coerced —
        # reverting _echo_scalar surfaces the raw lists here
        body = resp.json()
        assert body["manifest_hash"] == "list"
        arts = body["artifacts"]
        assert arts and arts[0]["expected_sha256"] == "list"
        assert arts[0]["name"] == "list"


# -- GET /workruns/{id} counts + /outcome payload ----------------------------

def _assert_counts(counts: dict) -> None:
    # frontend RunView.counts — which keys exist is pack-owned
    # (spec.summarize); every emitted entry is an int field, not
    # bool/float/str
    assert isinstance(counts, dict)
    for v in counts.values():
        assert type(v) is int


def test_recon_counts_and_outcome_contract(client):
    wid = _sealed_recon_run(client)

    got = client.get(f"/workruns/{wid}").json()
    _assert_counts(got["counts"])
    assert got["counts"]["invoices"] > 0
    assert got["counts"]["book_rows"] > 0

    resp = client.get(f"/workruns/{wid}/outcome")
    assert resp.status_code == 200
    body = resp.json()
    assert body["outcome_type"] == "invoice_recon"
    result = body["result"]
    assert isinstance(result, list) and result
    for row in result:
        # exact row shape — a field added/removed/renamed is a wire
        # contract change and must fail here
        assert set(row) == {
            "status",
            "source",
            "sources",
            "confidence",
            "detail",
        }
        assert isinstance(row["status"], str)
        assert isinstance(row["source"], str)
        assert isinstance(row["sources"], list)
        # kernel emits confidence as a string enum (exact|candidate),
        # never a number — the frontend's `confidence?: number` only
        # renders for numerics, and it once rendered NaN% off this
        # field. A numeric confidence on the wire must fail here.
        assert not isinstance(row["confidence"], (int, float))


def test_dossier_counts_and_outcome_contract(client):
    resp = _post_task(
        client,
        intent="kiểm tra hồ sơ chứng từ lô hàng",
        files={"dossier_zip": ("d.zip", _dossier_zip(), "application/zip")},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    wid = body["workrun_id"]

    got = client.get(f"/workruns/{wid}").json()
    _assert_counts(got["counts"])
    assert got["counts"]["docs"] > 0  # dossier outcome reports docs

    resp = client.get(f"/workruns/{wid}/outcome")
    assert resp.status_code == 200
    body = resp.json()
    assert body["outcome_type"] == "dossier_check"
    result = body["result"]
    assert isinstance(result, dict)
    # frontend DossierResult: {verdict: "pass"|"fail", rows, documents}
    assert result["verdict"] in {"pass", "fail"}
    assert isinstance(result["rows"], list) and result["rows"]
    for row in result["rows"]:
        assert set(row) == {"check", "status", "detail", "doc_refs"}
        assert row["status"] in {"pass", "warn", "fail"}
    assert isinstance(result["documents"], list) and result["documents"]
    for d in result["documents"]:
        assert isinstance(d["file"], str)
        assert isinstance(d["doc_type"], str)


# -- error envelope: {"detail": ...} ----------------------------------------

def test_error_responses_carry_detail(tmp_path):
    """Every non-2xx the frontend surfaces must carry `detail` — the
    client renders it verbatim."""
    keyed = TestClient(
        create_app(
            store_dir=tmp_path / "ks",
            work_dir=tmp_path / "kw",
            tenant_keys={"k-a": "tenant-a"},
        )
    )

    # 401 — missing/bogus key against a keyed app
    r = keyed.get("/workruns")
    assert r.status_code == 401 and "detail" in r.json()

    # 404 — unknown run (dev-mode client)
    plain = TestClient(
        create_app(
            store_dir=tmp_path / "ps", work_dir=tmp_path / "pw"
        )
    )
    r = plain.get("/workruns/nonexistent")
    assert r.status_code == 404 and "detail" in r.json()

    # 409 — a decision on a run that is not a candidate
    body = _post_task(plain, intent="đối soát hóa đơn").json()
    r = plain.post(
        f"/workruns/{body['workrun_id']}/decisions",
        json={"decided_by": "x@x.vn", "answer": "approve"},
    )
    assert r.status_code == 409 and "detail" in r.json()

    # 403 — outcome URI planted outside the run's own task dir
    store_dir = tmp_path / "s3"
    work_dir = tmp_path / "w3"
    c = TestClient(create_app(store_dir=store_dir, work_dir=work_dir))
    wid = _sealed_recon_run(c)
    store = SqliteStore(store_dir / "runs.db")
    run = store.load_run(wid)
    d = next(
        x
        for x in run.deliverables
        if Path(x.uri).name == "reconciliation.json"
    )
    planted_dir = Path(d.uri).parents[3] / "other_task" / "out"
    planted_dir.mkdir(parents=True)
    planted = planted_dir / "reconciliation.json"
    planted.write_text('{"rows": []}')
    run.deliverables = (
        Deliverable(d.deliverable_id, d.sha256, d.kind, str(planted)),
    )
    store.save_run(run)
    r = c.get(f"/workruns/{wid}/outcome")
    assert r.status_code == 403 and "detail" in r.json()
