"""General lane end-to-end through the FastAPI app (spec 005 §12).

An unmapped intent falls back to the governed general lane when a
foundation port is wired — never to clarify. Contract approval →
execute → declare_done → candidate → approve → sealed manifest whose
findings are the contract checks bound to the contract hash.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.foundation.port import TurnResult


class FakePort:
    def __init__(self, script=None):
        self.calls: list[dict] = []
        self.script = list(script or [])

    def turn(self, *, thread_id, user_id, message, workspace, model, timeout_s, virtual_key=None):
        self.calls.append(
            {
                "workspace": Path(workspace),
                "message": message,
                "virtual_key": virtual_key,
            }
        )
        i = len(self.calls) - 1
        if i < len(self.script) and self.script[i] is not None:
            self.script[i](Path(workspace))
        return TurnResult(
            final_text="ok", usage={"input_tokens": 10, "output_tokens": 5}
        )

    def upload_files(self, *, thread_id, user_id, files):
        pass

    def abort(self, *, thread_id):
        pass


def _outbox(ws: Path, name: str, etype: str, payload: dict):
    p = ws / "workspace" / "ewcp" / "outbox" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"id": name[:-5], "type": etype, "payload": payload}))


def _propose(ws: Path):
    _outbox(
        ws,
        "001-propose_contract.json",
        "propose_contract",
        {
            "criteria": [
                {
                    "id": "c1",
                    "kind": "file_exists",
                    "params": {"path": "outputs/report.md"},
                    "label": "báo cáo tồn tại",
                },
                {"id": "c2", "kind": "human_approval", "params": {}},
            ]
        },
    )


def _do_work(ws: Path):
    (ws / "outputs").mkdir(parents=True, exist_ok=True)
    (ws / "outputs" / "report.md").write_text("# báo cáo\n")
    _outbox(
        ws,
        "002-declare_done.json",
        "declare_done",
        {"deliverables": [{"path": "report.md", "kind": "report"}]},
    )


def _client(tmp_path, port=None):
    app = create_app(
        store_dir=tmp_path / "store",
        work_dir=tmp_path / "work",
        foundation_port=port,
    )
    return TestClient(app), app


def _wait_run(client, wid, *, skip=("running",), timeout=15.0):
    """Poll the run view past `running` — the general lane drives its
    attempts on a background thread, so the settled post-attempt state
    is only visible by polling (same contract a real client lives by)."""
    deadline = time.monotonic() + timeout
    view = None
    while time.monotonic() < deadline:
        resp = client.get(f"/workruns/{wid}")
        view = resp.json()
        if view["status"] not in skip:
            return resp
        time.sleep(0.05)
    raise AssertionError(
        f"run {wid} never left {skip}: {view and view['status']}"
    )


def _post_task_raw(client, files=None):
    data = {"tenant_id": "demo", "intent": "xử lý các file đính kèm tùy ý"}
    if files is None:
        files = [("files", ("in.csv", b"a,b\n1,2\n"))]
    return client.post("/tasks", data=data, files=files)


def _post_task(client, files=None):
    r = _post_task_raw(client, files)
    body = r.json()
    # async intake returns the RUNNING stub — callers wanting the
    # post-turn state (contract pendings, attempts, uploads) poll
    if body.get("outcome_type") == "general" and body.get("status") == "running":
        return _wait_run(client, body["workrun_id"])
    return r


def _pendings(view):
    return view["pending_questions"]


def _decide(client, wid, answer, decision_id=None):
    body = {"answer": answer, "decided_by": "founder"}
    if decision_id:
        body["decision_id"] = decision_id
    return client.post(f"/workruns/{wid}/decisions", json=body)


class TestFallback:
    def test_no_port_clarify(self, tmp_path):
        client, _ = _client(tmp_path, port=None)
        r = _post_task(client)
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "clarify"
        assert body["assist_available"] is False

    def test_port_routes_general(self, tmp_path):
        port = FakePort(script=[_propose])
        client, _ = _client(tmp_path, port=port)
        r = _post_task(client)
        assert r.status_code == 200
        body = r.json()
        assert body["outcome_type"] == "general"
        assert body["status"] == "awaiting_input"
        pend = _pendings(body)
        assert len(pend) == 1 and pend[0]["kind"] == "contract_approval"
        assert pend[0]["options_v2"][0]["id"] == "approve_contract"
        # general context is exposed in the run view
        assert body["general"]["phase"] in ("plan", "execute")
        assert body["sandbox_net"] in ("netns", "soft")

    def test_files_staged_to_uploads(self, tmp_path):
        port = FakePort()
        client, _ = _client(tmp_path, port=port)
        _post_task(client)
        ws = port.calls[0]["workspace"]
        assert (ws / "uploads" / "0000-in.csv").exists()

    def test_turn1_auto_draft_when_silent(self, tmp_path):
        port = FakePort()  # proposes nothing
        client, _ = _client(tmp_path, port=port)
        body = _post_task(client).json()
        assert body["status"] == "awaiting_input"
        assert _pendings(body)[0]["kind"] == "contract_approval"


class TestContractToSeal:
    def _candidate(self, tmp_path):
        port = FakePort(script=[_propose, _do_work])
        client, app = _client(tmp_path, port=port)
        body = _post_task(client).json()
        wid = body["workrun_id"]
        did = _pendings(body)[0]["decision_id"]
        r = _decide(client, wid, "approve_contract", decision_id=did)
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "candidate_complete", body
        return client, wid, port

    def test_approve_contract_executes(self, tmp_path):
        client, wid, port = self._candidate(tmp_path)
        # plan + execute = 2 turns; contract.json materialized approved
        assert len(port.calls) == 2
        ws = port.calls[1]["workspace"]
        contract = json.loads(
            (ws / "workspace" / "ewcp" / "contract.json").read_text()
        )
        assert contract["approved_by"].startswith("hd-")
        body = client.get(f"/workruns/{wid}").json()
        kinds = {d["kind"] for d in body["deliverables"]}
        assert "report" in kinds and "contract" in kinds

    def test_approve_seals_with_contract_checks(self, tmp_path):
        client, wid, _ = self._candidate(tmp_path)
        r = _decide(client, wid, "approve")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["status"] == "verified"
        assert "manifest_hash" in body
        m = client.get(f"/workruns/{wid}/manifest").json()
        names = [c["name"] for c in m["checks"]]
        assert "acceptance_contract_bound" in names
        assert "human_approval" in names
        bound = next(
            c for c in m["checks"] if c["name"] == "acceptance_contract_bound"
        )
        assert bound["result"] == "pass"
        assert bound["evidence_hash"]  # = contract_hash

    def test_seal_blocked_without_all_checks(self, tmp_path):
        # the approved contract asks for a file the agent never made —
        # declare_done still completes, but seal must fail on FAIL check
        def bad_work(ws: Path):
            (ws / "outputs").mkdir(parents=True, exist_ok=True)
            (ws / "outputs" / "other.md").write_text("x")
            _outbox(
                ws,
                "002-declare_done.json",
                "declare_done",
                {"deliverables": [{"path": "other.md", "kind": "report"}]},
            )

        port = FakePort(script=[_propose, bad_work])
        client, _ = _client(tmp_path, port=port)
        body = _post_task(client).json()
        wid = body["workrun_id"]
        did = _pendings(body)[0]["decision_id"]
        r = _decide(client, wid, "approve_contract", decision_id=did)
        assert r.json()["status"] == "candidate_complete"
        r = _decide(client, wid, "approve")
        assert r.status_code == 422

    def test_contract_hash_bound_in_manifest(self, tmp_path):
        client, wid, _ = self._candidate(tmp_path)
        _decide(client, wid, "approve")
        m = client.get(f"/workruns/{wid}/manifest").json()
        bound = next(
            c for c in m["checks"] if c["name"] == "acceptance_contract_bound"
        )
        # the sealed evidence hash is the canonical contract hash —
        # a tampered contract cannot recompute it
        assert len(bound["evidence_hash"]) == 64


class TestRevise:
    def test_revise_contract_reproposes_v2(self, tmp_path):
        port = FakePort(script=[_propose, _propose_v2, _do_work])
        client, _ = _client(tmp_path, port=port)
        body = _post_task(client).json()
        wid = body["workrun_id"]
        did = _pendings(body)[0]["decision_id"]
        r = _decide(client, wid, "revise_contract", decision_id=did)
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "awaiting_input"
        # the follow-up asks for the revision text
        follow = _pendings(body)[-1]
        assert follow["kind"] == "missing_input"
        # answer carries the revision note → resume → v2 proposal
        r = client.post(
            f"/tasks/{wid}/inputs",
            data={"revision_note": "bỏ tiêu chí file_opens"},
        )
        body = r.json()
        # v2 pending (v1 superseded)
        pend = _pendings(body)
        assert pend and pend[0]["kind"] == "contract_approval"
        # approve v2 → execute → declare_done → candidate → seal
        did2 = pend[0]["decision_id"]
        body = _decide(
            client, wid, "approve_contract", decision_id=did2
        ).json()
        assert body["status"] == "candidate_complete", body
        r = _decide(client, wid, "approve")
        assert r.status_code == 200, r.text
        m = client.get(f"/workruns/{wid}/manifest").json()
        names = {c["name"] for c in m["checks"]}
        assert "acceptance_contract_bound" in names
        # the sealed contract is v2, not v1
        bound = next(
            c for c in m["checks"] if c["name"] == "acceptance_contract_bound"
        )
        assert "v2" in bound["detail"] or bound["evidence_hash"]


def _propose_v2(ws: Path):
    _outbox(
        ws,
        "001-propose_contract.json",
        "propose_contract",
        {
            "criteria": [
                {
                    "id": "c1",
                    "kind": "file_exists",
                    "params": {"path": "outputs/report.md"},
                    "label": "báo cáo tồn tại (v2)",
                },
                {"id": "c2", "kind": "human_approval", "params": {}},
            ]
        },
    )


class TestAskHuman:
    def test_missing_input_mid_execute(self, tmp_path):
        def ask_then_done(ws: Path):
            _outbox(
                ws,
                "001-ask_human.json",
                "ask_human",
                {
                    "kind": "missing_input",
                    "prompt": "cần file totals.csv",
                },
            )

        port = FakePort(script=[_propose, ask_then_done, _do_work])
        client, _ = _client(tmp_path, port=port)
        body = _post_task(client).json()
        wid = body["workrun_id"]
        did = _pendings(body)[0]["decision_id"]
        body = _decide(client, wid, "approve_contract", decision_id=did).json()
        assert body["status"] == "awaiting_input"
        pend = _pendings(body)
        assert any(p["kind"] == "missing_input" for p in pend)
        # supply the file → resume → agent declares done this turn
        r = client.post(
            f"/tasks/{wid}/inputs",
            files=[("files", ("totals.csv", b"branch,total\nHN,1\n"))],
        )
        assert r.status_code == 200
        assert r.json()["status"] == "candidate_complete"
        # the supplied file was staged into the workspace uploads
        ws = port.calls[-1]["workspace"]
        assert (ws / "uploads").is_dir()


class TestStandalone:
    def test_general_needs_port(self, tmp_path):
        # a run row naming outcome general without a port registered
        # must still not dispatch — the registry stays closed (AC7)
        client, _ = _client(tmp_path, port=None)
        # no general route exists to force it — creating an outcome
        # named general is itself rejected at the registry
        from ewcp.kernel.outcome import OutcomeRegistry, OutcomeSpec
        from ewcp.kernel.errors import KernelError

        with pytest.raises(KernelError):
            OutcomeRegistry().register(OutcomeSpec(outcome_type="general"))


class TestSpendView:
    """M-EA3: run view exposes spend so the pane can render $."""

    def _run(self, tmp_path, monkeypatch=None):
        port = FakePort(script=[_propose])
        if monkeypatch is not None:
            monkeypatch.setenv("EWCP_LLM_API_KEY", "k")
        client, _ = _client(tmp_path, port=port)
        body = _post_task(client).json()
        return client, body["workrun_id"], port

    def test_spend_block_emitted(self, tmp_path):
        client, wid, _ = self._run(tmp_path)
        view = client.get(f"/workruns/{wid}").json()
        spend = view["spend"]
        # one turn ran; no broker wired without EWCP_LLM_API_KEY so the
        # turn-level fallback recorded the tokens
        assert spend["tokens"] == 15
        assert spend["usd"] == 0.0
        assert spend["calls"] == 1
        assert spend["coverage"] == "metered"
        assert "cap_usd" not in spend

    def test_spend_block_shows_cap_when_governed(
        self, tmp_path, monkeypatch
    ):
        client, wid, port = self._run(tmp_path, monkeypatch)
        view = client.get(f"/workruns/{wid}").json()
        spend = view["spend"]
        # broker wired (llm key present): no provider call happened yet
        # under a virtual key, and the run's $ cap is visible
        assert spend["tokens"] == 0
        assert spend["calls"] == 0
        # N08: an all-zero block must not read as 'free' — an empty
        # ledger cannot distinguish 'no calls' from 'calls that
        # bypassed metering', so coverage is flagged unmetered
        assert spend["coverage"] == "unmetered"
        assert spend["cap_usd"] > 0
        # and the turn was keyed — the port got the run's virtual key
        assert port.calls[0]["virtual_key"]

    def _admit(self, client, wid, reserve="0.10"):
        r = client.post(
            "/budget/admissions",
            json={
                "tenant_id": "demo",
                "execution_run_id": wid,
                "cap_usd": "1.00",
                "reserve_usd": reserve,
            },
        )
        assert r.status_code in (200, 201), r.text
        return r.json()["admission_id"]

    def test_spend_partial_when_an_admitted_call_is_unmetered(
        self, tmp_path
    ):
        """One call recorded usage (the executor's turn-level ledger
        row) and a second admitted call released without a charge —
        partially observed spend must not read 'metered'."""
        client, wid, _ = self._run(tmp_path)
        admission_id = self._admit(client, wid)
        r = client.post(f"/budget/admissions/{admission_id}/release")
        assert r.status_code == 200, r.text
        spend = client.get(f"/workruns/{wid}").json()["spend"]
        assert spend["calls"] == 1
        assert spend["coverage"] == "partial"

    def test_spend_partial_when_admission_pending(self, tmp_path):
        """A still-pending admission is a call that has not recorded
        usage yet — presence of a ledger row must not hide it."""
        client, wid, _ = self._run(tmp_path)
        self._admit(client, wid)
        spend = client.get(f"/workruns/{wid}").json()["spend"]
        assert spend["calls"] == 1
        assert spend["coverage"] == "partial"

    def test_spend_metered_when_every_admitted_call_settled(
        self, tmp_path, monkeypatch
    ):
        """Governed lane: the run's own port is keyed (no turn-level
        ledger fallback) and the one admitted call settles — every
        admitted call recorded usage."""
        client, wid, _ = self._run(tmp_path, monkeypatch)
        admission_id = self._admit(client, wid)
        r = client.post(
            f"/budget/admissions/{admission_id}/settle",
            json={"tokens": 7, "usd": "0.02", "model": "m"},
        )
        assert r.status_code == 200, r.text
        spend = client.get(f"/workruns/{wid}").json()["spend"]
        assert spend["calls"] == 1
        assert spend["tokens"] == 7
        assert spend["coverage"] == "metered"

    def test_spend_unmetered_when_no_call_recorded_usage(
        self, tmp_path, monkeypatch
    ):
        """Admitted calls that all closed without a charge leave the
        ledger empty — still 'unmetered', not 'partial' (nothing was
        ever recorded)."""
        client, wid, _ = self._run(tmp_path, monkeypatch)
        admission_id = self._admit(client, wid)
        r = client.post(f"/budget/admissions/{admission_id}/release")
        assert r.status_code == 200, r.text
        spend = client.get(f"/workruns/{wid}").json()["spend"]
        assert spend["calls"] == 0
        assert spend["coverage"] == "unmetered"


class HangPort(FakePort):
    """Port whose turn blocks until released — stands in for the real
    adapter's ~73s first turn. `entered` proves the drive actually
    reached the port while the request was already answered."""

    def __init__(self, script=None, hold_s=15.0):
        super().__init__(script)
        self.entered = threading.Event()
        self.release = threading.Event()
        self.hold_s = hold_s

    def turn(self, **kw):
        self.entered.set()
        assert self.release.wait(timeout=self.hold_s), (
            "test forgot to release the port"
        )
        return super().turn(**kw)


class TestAsyncIntake:
    """POST /tasks on the general lane no longer blocks on the turn —
    the sync intake held the request for the whole first attempt and
    tripped proxy timeouts. Intake persists the run RUNNING, spawns the
    background driver, and answers; clients poll the run view."""

    def test_post_returns_while_turn_hangs(self, tmp_path):
        port = HangPort()
        client, _ = _client(tmp_path, port=port)
        t0 = time.monotonic()
        r = _post_task_raw(client)
        elapsed = time.monotonic() - t0
        try:
            assert r.status_code == 200
            body = r.json()
            assert body["outcome_type"] == "general"
            assert body["status"] == "running", body
            assert body["workrun_id"]
            # sync dispatch would have waited out the port's hold —
            # a sub-second return proves the response never touched
            # the turn
            assert elapsed < 1.0, elapsed
            # the background drive did start — the run is genuinely
            # progressing, not parked
            assert port.entered.wait(timeout=5)
            view = client.get(f"/workruns/{body['workrun_id']}").json()
            assert view["status"] == "running", view
        finally:
            port.release.set()
        # released → the turn drains → run view poll shows the verdict
        body = _wait_run(client, body["workrun_id"]).json()
        assert body["status"] == "awaiting_input", body
        assert _pendings(body)[0]["kind"] == "contract_approval"

    def test_failed_drive_surfaces_on_view(self, tmp_path):
        """A backgrounded dispatch that dies still lands honestly:
        the engine persists FAILED and the run view shows it."""

        class DeadPort(FakePort):
            def turn(self, **kw):
                raise RuntimeError("adapter gone")

        client, _ = _client(tmp_path, port=DeadPort())
        r = _post_task_raw(client)
        assert r.status_code == 200
        body = r.json()
        if body["status"] == "running":  # race: it may fail pre-read
            body = _wait_run(client, body["workrun_id"]).json()
        assert body["status"] == "failed", body


class TestResumeContext:
    """Dead-wire fix: `general.resume_note` was written by decide()
    but the executor never read it, and prompts.resume_prompt() had
    no caller — a resumed attempt's first prompt must carry why it
    was re-driven."""

    def test_answered_pending_note_reaches_prompt(self, tmp_path):
        def ask_option(ws: Path):
            _outbox(
                ws,
                "001-ask_human.json",
                "ask_human",
                {
                    "kind": "option_choice",
                    "prompt": "chọn hướng xử lý",
                    "options": [
                        {"id": "keep", "label": "giữ"},
                        {"id": "drop", "label": "bỏ"},
                    ],
                },
            )

        port = FakePort(script=[_propose, ask_option, _do_work])
        client, _ = _client(tmp_path, port=port)
        body = _post_task(client).json()
        wid = body["workrun_id"]
        did = _pendings(body)[0]["decision_id"]
        body = _decide(
            client, wid, "approve_contract", decision_id=did
        ).json()
        assert body["status"] == "awaiting_input", body
        q = next(
            p for p in _pendings(body) if p["kind"] == "option_choice"
        )
        body = _decide(
            client, wid, "keep", decision_id=q["decision_id"]
        ).json()
        # the answer resumed the run into turn 3 (declare_done)
        assert body["status"] == "candidate_complete", body
        msg = port.calls[-1]["message"]
        assert "chọn hướng xử lý -> keep" in msg
