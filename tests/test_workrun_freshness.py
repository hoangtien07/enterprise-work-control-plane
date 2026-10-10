"""N05 — governed workrun late-update freshness.

Pins the HONEST current behavior of post-seal and post-purge mutation
surfaces, measured at the store and API layers. Every test documents a
verdict used by docs/program/WORKRUN_FRESHNESS.md:

  FRESH        — sealed truth cannot diverge through this path
  STALE-SAFE   — mutation possible, but a checkable signal exists
  STALE-SILENT — mutation possible with no freshness signal at all

Mechanisms under test:
- ``SqliteStore._save_run_rows`` (persistence.py:679) — plain UPSERT,
  no seal-awareness: any persisted field on a VERIFIED run rewrites.
- ``SqliteStore._save_manifest_row`` (persistence.py:991) —
  ``INSERT OR REPLACE`` keyed on workrun_id: a second manifest for the
  same run silently replaces the sealed row.
- ``SqliteStore.delete_run`` (persistence.py:2052) — content rows go;
  manifests + decisions + ledger survive (audit carve-out A7a-8).
- ``verify_permalink`` (app.py:4456), ``_run_view`` (app.py:1262),
  ``list_run_statuses`` (persistence.py:829) — read surfaces.
"""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.kernel.errors import KernelError
from ewcp.kernel.evidence import (
    CheckResult,
    StateCheck,
    VerificationManifest,
)
from ewcp.kernel.models import (
    Deliverable,
    HumanDecision,
    TaskMode,
    TaskRequest,
    TaskStatus,
)
from ewcp.kernel.persistence import SqliteStore
from ewcp.kernel.run import ExecutionStrategy, ExecutorRegistry, WorkRunEngine

KEYS = {"k-a": "tenant-a", "k-b": "tenant-b"}
SEAL = b"freshness-seal-key"

_OUT = Deliverable(
    deliverable_id="d-1",
    kind="report",
    sha256="a" * 64,
    uri="out/report.json",
)


class _Completing:
    """Executor that signals done with one declared deliverable."""

    def execute(self, ctx, task, complete):
        complete((_OUT,))
        return TaskStatus.CANDIDATE_COMPLETE


def _store(tmp_path) -> SqliteStore:
    return SqliteStore(tmp_path / "runs.db")


def _seal_run(
    store: SqliteStore,
    *,
    tenant: str = "tenant-a",
    checks: tuple[StateCheck, ...] = (
        StateCheck("ok", CheckResult.PASS),
    ),
    seal_key: bytes | None = SEAL,
):
    """Drive one real run through the engine to a sealed VERIFIED row."""
    engine = WorkRunEngine(
        ExecutorRegistry(), store=store, seal_key=seal_key
    )
    engine._registry.register(
        ExecutionStrategy.DETERMINISTIC, _Completing()
    )
    run = engine.run(
        TaskRequest(
            intent="x",
            mode=TaskMode.GOVERNED_WORKFLOW,
            tenant_id=tenant,
        ),
        ExecutionStrategy.DETERMINISTIC,
    )
    manifest = engine.close(run, list(checks))
    return run, manifest


def _app(tmp_path, monkeypatch, **kw):
    monkeypatch.setenv("EWCP_SEAL_KEY", SEAL.decode())
    return create_app(
        store_dir=tmp_path / "s",
        work_dir=tmp_path / "w",
        tenant_keys=KEYS,
        **kw,
    )


# ---------------------------------------------------------------------------
# (a) sealed manifest vs post-seal mutation of manifested fields
# ---------------------------------------------------------------------------


class TestManifestVsRunRow:
    def test_engine_cannot_reseal_a_verified_run(self, tmp_path):
        """FRESH (engine layer): close() requires CANDIDATE_COMPLETE —
        the kernel's own seal path can never write a second manifest on
        a run it already verified. The mutation surface is the store
        API, not the engine."""
        store = _store(tmp_path)
        run, _ = _seal_run(store)
        engine = WorkRunEngine(ExecutorRegistry(), store=store)
        engine._registry.register(
            ExecutionStrategy.DETERMINISTIC, _Completing()
        )
        with pytest.raises(KernelError):
            engine.close(run, [StateCheck("x", CheckResult.PASS)])

    def test_post_seal_manifest_row_replacement_rejected(
        self, tmp_path
    ):
        """FRESH — enforced by ``_save_manifest_row``: the row keyed by
        workrun_id holds exactly one manifest_hash forever. A second
        manifest for the same run is refused at write time, so the
        sealed permalink can never be swapped under consumers."""
        store = _store(tmp_path)
        _, m1 = _seal_run(store)
        m2 = VerificationManifest.create(
            m1.workrun_id,
            [StateCheck("different", CheckResult.PASS, detail="v2")],
            seal_key=SEAL,
        )
        assert m2.manifest_hash != m1.manifest_hash
        with pytest.raises(KernelError, match="refusing to replace"):
            store.save_manifest(m2)
        # the sealed truth stands — both read paths still resolve it
        assert store.load_manifest(m1.workrun_id).checks[0].name == "ok"
        assert (
            store.load_manifest_by_hash(m1.manifest_hash).workrun_id
            == m1.workrun_id
        )

    def test_same_hash_manifest_replay_is_idempotent(self, tmp_path):
        """FRESH — replay contract kept: a byte-identical rewrite is
        the seal commit's documented idempotent replay, not a
        mutation. The replay must carry the *same bytes* on every
        manifested column — same hash alone is not enough."""
        store = _store(tmp_path)
        _, m1 = _seal_run(store)
        store.save_manifest(m1)  # same row, same hash — replay
        assert (
            store.load_manifest(m1.workrun_id).manifest_hash
            == m1.manifest_hash
        )

    def test_reloaded_manifest_resave_is_byte_identical(self, tmp_path):
        """FRESH — the canonical round-trip a real replay performs:
        load_manifest() → save_manifest() must serialize to exactly
        the stored bytes, so the full-row guard never fires on a
        legitimate seal-commit replay."""
        store = _store(tmp_path)
        _, m1 = _seal_run(store)
        reloaded = store.load_manifest(m1.workrun_id)
        store.save_manifest(reloaded)  # reconstructed replay — allowed
        again = store.load_manifest(m1.workrun_id)
        assert again.manifest_hash == m1.manifest_hash
        assert again.seal == m1.seal
        assert again.checks == m1.checks
        assert again.deliverables == m1.deliverables
        assert again.key_id == m1.key_id

    def test_same_hash_mutated_checks_rejected(self, tmp_path):
        """FRESH — council gap closed: manifest_hash is caller-supplied
        on the dataclass, so a rewrite can keep the stored hash while
        carrying DIFFERENT checks_json (checks are hash-covered, but
        the store never recomputed the hash — it trusted the field).
        Full-record compare: any drift on a manifested column is a
        tamper attempt → fail closed."""
        store = _store(tmp_path)
        _, m1 = _seal_run(store)
        forged = VerificationManifest(
            workrun_id=m1.workrun_id,
            checks=(StateCheck("tampered", CheckResult.PASS),),
            manifest_hash=m1.manifest_hash,  # same hash, different row
            seal=m1.seal,
            deliverables=m1.deliverables,
            key_id=m1.key_id,
        )
        with pytest.raises(KernelError, match="byte-identical"):
            store.save_manifest(forged)
        assert (
            store.load_manifest(m1.workrun_id).checks[0].name == "ok"
        )

    def test_same_hash_mutated_seal_rejected(self, tmp_path):
        """FRESH — a same-hash rewrite carrying different seal bytes
        mutates the authenticity proof itself (re-attribute the HMAC
        to another key, or plant an invalid seal that flips
        /verify seal_ok to false under every consumer)."""
        store = _store(tmp_path)
        _, m1 = _seal_run(store)
        forged = VerificationManifest(
            workrun_id=m1.workrun_id,
            checks=m1.checks,
            manifest_hash=m1.manifest_hash,
            seal="0" * 64,  # not the stored seal
            deliverables=m1.deliverables,
            key_id=m1.key_id,
        )
        with pytest.raises(KernelError, match="byte-identical"):
            store.save_manifest(forged)
        assert store.load_manifest(m1.workrun_id).seal == m1.seal

    def test_same_hash_mutated_deliverable_name_rejected(
        self, tmp_path
    ):
        """FRESH — the sharpest same-hash mutation: the deliverable
        `name` field rides inside deliverables_json but is NOT covered
        by manifest_hash (hash binds id/kind/sha256 only). Renaming
        the sealed artifact name changed the stored record while every
        hash-based check still passed — silent drift, now refused."""
        store = _store(tmp_path)
        _, m1 = _seal_run(store)
        renamed = tuple(
            dict(d, name="tampered.json") for d in m1.deliverables
        )
        forged = VerificationManifest(
            workrun_id=m1.workrun_id,
            checks=m1.checks,
            manifest_hash=m1.manifest_hash,
            seal=m1.seal,
            deliverables=renamed,
            key_id=m1.key_id,
        )
        with pytest.raises(KernelError, match="byte-identical"):
            store.save_manifest(forged)
        assert (
            store.load_manifest(m1.workrun_id).deliverables
            == m1.deliverables
        )

    def test_same_hash_mutated_key_id_rejected(self, tmp_path):
        """FRESH — key_id is advisory (not hash-covered, not
        seal-bound) but still part of the sealed manifest record:
        re-stamping which key 'produced' the HMAC post-seal is record
        mutation → refuse, same rule as every manifested column."""
        store = _store(tmp_path)
        _, m1 = _seal_run(store)
        forged = VerificationManifest(
            workrun_id=m1.workrun_id,
            checks=m1.checks,
            manifest_hash=m1.manifest_hash,
            seal=m1.seal,
            deliverables=m1.deliverables,
            key_id="forged-key-id",  # stored: None
        )
        with pytest.raises(KernelError, match="byte-identical"):
            store.save_manifest(forged)
        assert store.load_manifest(m1.workrun_id).key_id == m1.key_id

    def test_post_seal_run_row_deliverable_drift_rejected(
        self, tmp_path
    ):
        """FRESH — enforced by ``_sealed_guard_run``: a deliverable
        appended to the sealed attempt post-seal is refused at the
        store boundary. The run row can no longer show outputs the
        manifest never sealed."""
        store = _store(tmp_path)
        run, manifest = _seal_run(store)
        loaded = store.load_run(run.workrun_id)
        forged = Deliverable(
            deliverable_id="d-late",
            kind="report",
            sha256="b" * 64,
            uri="out/late.json",
        )
        loaded.current_attempt.deliverables.append(forged)
        with pytest.raises(KernelError, match="manifest-bound"):
            store.save_run(loaded)
        # nothing persisted — both truths still agree on the sealed set
        reloaded = store.load_run(run.workrun_id)
        assert {d.deliverable_id for d in reloaded.deliverables} == {
            "d-1"
        }
        assert (
            store.load_manifest(run.workrun_id).manifest_hash
            == manifest.manifest_hash
        )

    def test_post_seal_run_row_status_flip_rejected(self, tmp_path):
        """FRESH — enforced by ``_sealed_guard_run``: the terminal
        guard now lives at the persistence layer too, not only on
        WorkRun._transition. A stored 'verified' verdict cannot be
        rewritten — the run row and the seal can never diverge."""
        store = _store(tmp_path)
        run, manifest = _seal_run(store)
        loaded = store.load_run(run.workrun_id)
        flipped = replace(loaded, _status=TaskStatus.FAILED)
        with pytest.raises(KernelError, match="sealed"):
            store.save_run(flipped)
        assert (
            store.load_run(run.workrun_id).status is TaskStatus.VERIFIED
        )
        assert (
            store.load_manifest_by_hash(
                manifest.manifest_hash
            ).checks[0].result
            is CheckResult.PASS
        )

    def test_post_seal_attempt_lineage_growth_rejected(self, tmp_path):
        """FRESH — a second attempt appended post-seal is refused:
        lineage growth would move 'the candidate under review' off the
        sealed attempt while the manifest still binds the first."""
        store = _store(tmp_path)
        run, _ = _seal_run(store)
        loaded = store.load_run(run.workrun_id)
        loaded.attempts.append(
            type(loaded.current_attempt)(
                attempt_id="att-late",
                seq=2,
            )
        )
        with pytest.raises(KernelError, match="lineage"):
            store.save_run(loaded)

    def test_post_seal_identical_resave_still_allowed(self, tmp_path):
        """STALE-SAFE bookkeeping preserved: a loaded run re-saved
        unchanged (the seal commit's replay path, context-patch saves)
        must keep working — the guard fires only on manifested-field
        drift, never on an identical write."""
        store = _store(tmp_path)
        run, _ = _seal_run(store)
        loaded = store.load_run(run.workrun_id)
        store.save_run(loaded)  # identical re-save — allowed
        loaded.task = replace(
            loaded.task,
            context={**loaded.task.context, "late_note": "x"},
        )
        store.save_run(loaded)  # unmanifested field — allowed
        assert (
            store.load_run(run.workrun_id).task.context["late_note"]
            == "x"
        )

    def test_post_seal_unmanifested_context_mutation_persists(
        self, tmp_path
    ):
        """PIN — by-design residual: task.context is NOT bound by
        manifest_hash (checks + deliverables only). A post-seal context
        patch (decide set_context, mark_invalid) legitimately persists —
        the seal still verifies, so manifested truth stays FRESH while
        unmanifested fields stay mutable."""
        store = _store(tmp_path)
        run, manifest = _seal_run(store)
        loaded = store.load_run(run.workrun_id)
        loaded.task = replace(
            loaded.task,
            context={**loaded.task.context, "late_note": "x"},
        )
        store.save_run(loaded)
        assert (
            store.load_run(run.workrun_id).task.context["late_note"]
            == "x"
        )
        assert (
            store.load_manifest_by_hash(
                manifest.manifest_hash
            ).manifest_hash
            == manifest.manifest_hash
        )


# ---------------------------------------------------------------------------
# (b) late writes after consumers read — freshness signals
# ---------------------------------------------------------------------------


class TestFreshnessSignals:
    def test_single_run_view_has_no_freshness_field_but_list_does(
        self, tmp_path, monkeypatch
    ):
        """PIN — asymmetry: GET /workruns (list projection, A6-07)
        carries `last_event_at`, the kernel's freshness bound. The
        single-run GET /workruns/{id} exposes no updated_at / version /
        last_event_at — a consumer polling one run cannot detect a
        post-seal mutation without diffing the whole body."""
        app = _app(tmp_path, monkeypatch)
        store = SqliteStore(tmp_path / "s" / "runs.db")
        run, _ = _seal_run(store)
        store.close()
        c = TestClient(app)
        one = c.get(
            f"/workruns/{run.workrun_id}",
            headers={"X-Ewcp-Api-Key": "k-a"},
        )
        assert one.status_code == 200
        for field in ("updated_at", "last_event_at", "version"):
            assert field not in one.json()
        rows = c.get(
            "/workruns",
            params={"tenant_id": "tenant-a"},
            headers={"X-Ewcp-Api-Key": "k-a"},
        ).json()
        (row,) = [r for r in rows if r["workrun_id"] == run.workrun_id]
        assert row["last_event_at"] > 0

    def test_post_seal_decision_moves_latest_decision_view(
        self, tmp_path, monkeypatch
    ):
        """PIN — STALE-SILENT for the decision view: decisions keep
        appending after seal (audit spine). The run view's `decision`
        block shows the LATEST decided row — a post-seal decision
        replaces what consumers see, while the sealed human_approval
        check still binds the seal-time decision via evidence_hash
        (that attestation stays FRESH)."""
        app = _app(tmp_path, monkeypatch)
        store = SqliteStore(tmp_path / "s" / "runs.db")
        run, _ = _seal_run(store)
        store.save_decision(
            HumanDecision(
                workrun_id=run.workrun_id,
                prompt="duyệt?",
                options=("approve", "reject"),
            ).decide(by="user:a", answer="approve")
        )
        store.close()
        c = TestClient(app)
        first = c.get(
            f"/workruns/{run.workrun_id}",
            headers={"X-Ewcp-Api-Key": "k-a"},
        ).json()
        assert first["decision"]["answer"] == "approve"
        # a late-arriving decision lands on the audit spine post-seal
        store = SqliteStore(tmp_path / "s" / "runs.db")
        store.save_decision(
            HumanDecision(
                workrun_id=run.workrun_id,
                prompt="muộn",
                options=("flag", "ok"),
            ).decide(by="user:b", answer="flag")
        )
        store.close()
        second = c.get(
            f"/workruns/{run.workrun_id}",
            headers={"X-Ewcp-Api-Key": "k-a"},
        ).json()
        assert second["decision"]["answer"] == "flag"
        assert second["decision"]["decided_by"] == "user:b"
        # the manifest itself still attests the seal-time checks —
        # only the view moved, with no version signal on the read
        m = c.get(
            f"/workruns/{run.workrun_id}/manifest",
            headers={"X-Ewcp-Api-Key": "k-a"},
        ).json()
        assert all(
            chk["result"] == "pass" for chk in m["checks"]
        )


# ---------------------------------------------------------------------------
# (c) purged run — honest degradation
# ---------------------------------------------------------------------------


class TestPurgedRun:
    def _purge_fixture(self, tmp_path, monkeypatch):
        app = _app(tmp_path, monkeypatch)
        store = SqliteStore(tmp_path / "s" / "runs.db")
        run, manifest = _seal_run(store)
        store.delete_run(run.workrun_id)
        store.close()
        return app, run, manifest

    def test_public_permalink_still_resolves_after_purge(
        self, tmp_path, monkeypatch
    ):
        """FRESH — audit carve-out by design (A7a-8): the sealed
        manifest survives delete_run, so the PUBLIC permalink keeps
        attesting the seal after the run's content is gone."""
        app, run, manifest = self._purge_fixture(tmp_path, monkeypatch)
        c = TestClient(app)
        r = c.get(f"/verify/{manifest.manifest_hash}")
        assert r.status_code == 200
        body = r.json()
        assert body["workrun_id"] == run.workrun_id
        assert body["seal_ok"] is True

    def test_full_manifest_denied_after_purge(
        self, tmp_path, monkeypatch
    ):
        """STALE-SAFE (honest deny): ?full=1 needs the manifest's owner
        tenant — resolved through the workruns row, which purge removed.
        Owner unverifiable → 403 rather than trusting an unprovable
        tenant. Previously measured; pinned here."""
        app, _, manifest = self._purge_fixture(tmp_path, monkeypatch)
        c = TestClient(app)
        r = c.get(
            f"/verify/{manifest.manifest_hash}",
            params={"full": "1"},
            headers={"X-Ewcp-Api-Key": "k-a"},
        )
        assert r.status_code == 403

    def test_purged_run_reads_as_absent_not_purged(
        self, tmp_path, monkeypatch
    ):
        """PIN — honest but indistinguishable: GET /workruns/{id} on a
        purged run is the same 404 'unknown workrun' as a run that never
        existed. A 'purged' state is derivable (the manifest row names
        the wid) but the API does not surface it."""
        app, run, manifest = self._purge_fixture(
            tmp_path, monkeypatch
        )
        c = TestClient(app)
        purged = c.get(
            f"/workruns/{run.workrun_id}",
            headers={"X-Ewcp-Api-Key": "k-a"},
        )
        never = c.get(
            "/workruns/wr-never-existed",
            headers={"X-Ewcp-Api-Key": "k-a"},
        )
        assert purged.status_code == 404
        assert never.status_code == 404
        # same error shape — nothing marks the row as purged vs absent
        assert purged.json()["detail"].startswith("unknown workrun")
        assert never.json()["detail"].startswith("unknown workrun")
        # the manifest endpoint hides behind the same 404 — the row
        # survives but is only reachable through the hash permalink
        mr = c.get(
            f"/workruns/{run.workrun_id}/manifest",
            headers={"X-Ewcp-Api-Key": "k-a"},
        )
        assert mr.status_code == 404
