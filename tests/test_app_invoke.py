"""E2E (TestClient): general run → invoke_capability → governed sub-run
through the app's real wiring (_invoke_run_governed → _sync_execute →
_post_run_decisions) — and the sub-run sealing through the SAME
/workruns/<wid>/decisions approve path a POST /tasks run takes.

Proves M-EA2 end-to-end: the parent's pack_checks_pass criterion blocks
the seal while the sub-run is unsealed and passes once it seals —
satisfied from the store, not self-report.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from tests.test_executor_invoke import MINI_SPEC, _zip_bytes


class _Port:
    """Scripted FakePort — one callable per turn, writing outbox
    envelopes and workspace files."""

    def __init__(self, script):
        self.calls: list[Path] = []
        self.script = list(script)

    def turn(self, *, thread_id, user_id, message, workspace, model,
             timeout_s, virtual_key=None):
        from ewcp.foundation.port import TurnResult

        ws = Path(workspace)
        self.calls.append(ws)
        i = len(self.calls) - 1
        if i < len(self.script) and self.script[i] is not None:
            self.script[i](ws)
        return TurnResult(
            final_text="ok", usage={"input_tokens": 1, "output_tokens": 1}
        )

    def upload_files(self, *, thread_id, user_id, files):
        pass

    def abort(self, *, thread_id):
        pass


def _outbox(ws: Path, name: str, etype: str, payload: dict):
    p = ws / "workspace" / "ewcp" / "outbox" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        json.dumps({"id": name[:-5], "type": etype, "payload": payload})
    )


def _inbox(ws: Path, env_id: str) -> dict:
    p = ws / "workspace" / "ewcp" / "inbox" / f"{env_id}.json"
    return json.loads(p.read_text())


def _plan(ws: Path):
    # contract: report file + the mini pack must seal + human approve
    up = ws / "uploads"
    up.mkdir(parents=True, exist_ok=True)
    (up / "docs.zip").write_bytes(_zip_bytes("a.txt", "b.txt"))
    _outbox(
        ws,
        "001-propose_contract.json",
        "propose_contract",
        {
            "criteria": [
                {
                    "id": "c1",
                    "kind": "file_exists",
                    "params": {"path": "report.txt"},
                },
                {
                    "id": "subseal",
                    "kind": "pack_checks_pass",
                    "params": {"capability": "mini_check"},
                },
                {"id": "c3", "kind": "human_approval", "params": {}},
            ]
        },
    )


def _exec_invoke(ws: Path):
    _outbox(
        ws,
        "002-invoke_capability.json",
        "invoke_capability",
        {
            "capability": "pack:mini_check",
            "inputs": {"docs_zip": "uploads/docs.zip"},
            "context": {"batch_no": "B1"},
        },
    )
    (ws / "outputs").mkdir(parents=True, exist_ok=True)
    (ws / "outputs" / "report.txt").write_text("parent deliverable\n")
    _outbox(
        ws,
        "009-declare_done.json",
        "declare_done",
        {"deliverables": [{"path": "report.txt", "kind": "report"}]},
    )


def _wait_run(client, wid, *, timeout=15.0, headers=None):
    """General intake is async — poll the run view past `running` to
    the settled post-attempt state a real client would poll for."""
    deadline = time.monotonic() + timeout
    view = None
    while time.monotonic() < deadline:
        resp = client.get(f"/workruns/{wid}", headers=headers)
        view = resp.json()
        if view["status"] != "running":
            return resp
        time.sleep(0.05)
    raise AssertionError(
        f"run {wid} still running after {timeout}s: {view}"
    )


def _post_task(client, headers=None):
    r = client.post(
        "/tasks",
        data={
            "tenant_id": "demo",
            "intent": "tổng hợp tài liệu bất kỳ lên báo cáo",
        },
        files=[("files", ("seed.txt", b"seed\n"))],
        headers=headers,
    )
    body = r.json()
    if body.get("status") == "running":
        return _wait_run(client, body["workrun_id"], headers=headers)
    return r


def _decide(client, wid, answer, decision_id=None):
    body = {"answer": answer, "decided_by": "founder"}
    if decision_id:
        body["decision_id"] = decision_id
    return client.post(f"/workruns/{wid}/decisions", json=body)


def test_invoke_pack_subrun_e2e(tmp_path):
    port = _Port(script=[_plan, _exec_invoke])
    app = create_app(
        store_dir=tmp_path / "store",
        work_dir=tmp_path / "work",
        foundation_port=port,
        extra_specs=(MINI_SPEC,),
    )
    client = TestClient(app)

    # -- plan turn: general lane, contract proposed -----------------
    body = _post_task(client).json()
    wid = body["workrun_id"]
    assert body["outcome_type"] == "general"
    did = body["pending_questions"][0]["decision_id"]

    # -- approve contract → execute turn runs invoke ----------------
    body = _decide(client, wid, "approve_contract", did).json()
    assert body["status"] == "candidate_complete", body

    ws = port.calls[1]
    # the approved contract (kernel-written materialization) carries
    # the un-reserved pack criterion
    contract = json.loads(
        (ws / "workspace" / "ewcp" / "contract.json").read_text()
    )
    kinds = {c["kind"] for c in contract["criteria"]}
    assert "pack_checks_pass" in kinds
    box = _inbox(ws, "002-invoke_capability")
    assert box["status"] == "pending"
    assert box["capability"] == "pack:mini_check"
    sub_wid = box["run_view"]["workrun_id"]

    # the sub-run went through the real governed path
    sub = client.get(
        f"/workruns/{sub_wid}", params={"tenant_id": "demo"}
    ).json()
    assert sub["outcome_type"] == "mini_check"
    assert sub["status"] == "candidate_complete"
    assert sub["deliverables"], sub
    # staged inputs landed under its slot layout
    slot = (
        tmp_path
        / "work"
        / box["run_view"]["task_id"]
        / "input"
        / "docs"
    )
    assert sorted(p.name for p in slot.iterdir()) == [
        "0000-a.txt",
        "0001-b.txt",
    ]

    # -- parent seal blocked while the sub-run is unsealed ----------
    r = _decide(client, wid, "approve")
    assert r.status_code == 422, r.text

    # -- human approves the sub-run → it seals ----------------------
    r = _decide(client, sub_wid, "approve")
    assert r.status_code == 200, r.text
    sub_manifest_hash = r.json()["manifest_hash"]

    # -- now the parent's pack_checks_pass measures the seal --------
    r = _decide(client, wid, "approve")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "verified"
    m = client.get(f"/workruns/{wid}/manifest").json()
    got = next(c for c in m["checks"] if c["name"] == "subseal")
    assert got["result"] == "pass"
    assert got["evidence_hash"] == sub_manifest_hash


def test_invoke_denies_unauthenticated_tenant(tmp_path):
    """A sub-run spawned via invoke binds the PARENT's tenant — a
    different tenant's key cannot even read it (404, existence hidden)."""
    port = _Port(script=[_plan, _exec_invoke])
    app = create_app(
        store_dir=tmp_path / "store",
        work_dir=tmp_path / "work",
        foundation_port=port,
        extra_specs=(MINI_SPEC,),
        tenant_keys={"k-demo": "demo", "k-intruder": "intruder"},
    )
    client = TestClient(app)
    h = {"X-Api-Key": "k-demo"}
    body = _post_task(client, headers=h).json()
    wid = body["workrun_id"]
    did = body["pending_questions"][0]["decision_id"]
    client.post(
        f"/workruns/{wid}/decisions",
        json={"answer": "approve_contract", "decision_id": did},
        headers=h,
    )
    ws = port.calls[1]
    sub_wid = _inbox(ws, "002-invoke_capability")["run_view"]["workrun_id"]
    # the sub-run exists and is readable under the parent's tenant
    assert client.get(f"/workruns/{sub_wid}", headers=h).status_code == 200
    # cross-tenant read → 404 (existence hidden, not 403)
    assert (
        client.get(
            f"/workruns/{sub_wid}", headers={"X-Api-Key": "k-intruder"}
        ).status_code
        == 404
    )
