"""P2a scheduler v1 — nhịp kế toán tháng.

`kernel.schedule` — 5-field cron `next_fire` (timezone-aware) +
`Scheduler.tick` (due -> claim -> fire through the normal intake lane,
catch-up once). API: POST/GET/DELETE /schedules, tenant-scoped,
Idempotency-Key create. A fired schedule builds a governed TaskRequest —
with no uploads it pauses AWAITING_INPUT (ask-back), never bypassing
governance.
"""
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.kernel.models import TaskRequest
from ewcp.kernel.outcome import OutcomeSpec
from ewcp.kernel.persistence import SqliteStore
from ewcp.kernel.schedule import (
    Schedule,
    next_fire,
    parse_cron,
)

FIX = Path(__file__).parent.parent / "fixtures" / "recon"


@pytest.fixture()
def store_dir(tmp_path):
    return tmp_path / "store"


@pytest.fixture()
def app(tmp_path):
    return create_app(
        store_dir=tmp_path / "store", work_dir=tmp_path / "work"
    )


@pytest.fixture()
def client(app):
    return TestClient(app)


def _create(client, **kw):
    body = {
        "tenant_id": "demo",
        "outcome_type": "invoice_recon",
        "cron": "0 9 5 * *",
        "context": {"mst_doanh_nghiep": "0300000001", "ky": "2025-10"},
    }
    body.update(kw)
    headers = body.pop("headers", {})
    return client.post("/schedules", json=body, headers=headers)


def _insert(store_dir, **kw) -> Schedule:
    """Direct store insert — for driving tick() at chosen times."""
    s = Schedule(
        schedule_id=kw.get("schedule_id", "sch-test1"),
        tenant_id=kw.get("tenant_id", "demo"),
        outcome_type=kw.get("outcome_type", "invoice_recon"),
        cron=kw.get("cron", "* * * * *"),
        context=kw.get(
            "context", {"mst_doanh_nghiep": "0300000001", "ky": "2025-10"}
        ),
        input_bindings=kw.get("input_bindings", {}),
        enabled=kw.get("enabled", True),
        timezone=kw.get("timezone", "UTC"),
        next_run_at=kw.get("next_run_at"),
        last_run_at=kw.get("last_run_at"),
    )
    SqliteStore(store_dir / "runs.db").insert_schedule(s)
    return s


# -- cron math (kernel.schedule.next_fire) --------------------------------------


def test_cron_parse_validates_field_count_and_range():
    assert parse_cron("0 9 5 * *") is not None
    for bad in (
        "",
        "* * * *",
        "* * * * * *",
        "61 * * * *",
        "* 24 * * *",
        "0 0 0 * *",
        "0 0 * 13 *",
        "0 0 * * 8",
        "0 0 * * x",
        "0 0 5-2 * *",
        "*/0 * * * *",
    ):
        with pytest.raises(ValueError):
            parse_cron(bad)


def test_next_fire_every_minute_is_strictly_after():
    t0 = 1_700_000_000.0  # 2023-11-14T22:13:20Z
    nxt = next_fire("* * * * *", t0)
    assert nxt > t0
    assert nxt % 60 == 0
    assert nxt == (int(t0) // 60 + 1) * 60


def test_next_fire_daily_at_fixed_time():
    # 07:30 UTC; after 10:00 UTC -> tomorrow 07:30
    t0 = 1_700_000_000.0  # 22:13 UTC
    nxt = next_fire("30 7 * * *", t0)
    import datetime as _dt

    d = _dt.datetime.fromtimestamp(nxt, _dt.timezone.utc)
    assert (d.hour, d.minute, d.second) == (7, 30, 0)
    assert d.date() == _dt.date(2023, 11, 15)


def test_next_fire_monthly_day5():
    # 09:00 on day 5 — after 2023-11-14 -> 2023-12-05 09:00 UTC
    import datetime as _dt

    nxt = next_fire("0 9 5 * *", 1_700_000_000.0)
    d = _dt.datetime.fromtimestamp(nxt, _dt.timezone.utc)
    assert (d.year, d.month, d.day, d.hour, d.minute) == (2023, 12, 5, 9, 0)


def test_next_fire_dom_dow_or_semantics():
    """Standard cron: restricted dom AND dow fire when EITHER matches —
    '0 0 13 * 5' = midnight on the 13th OR any Friday."""
    import datetime as _dt

    # after 2023-11-14 (Tue) -> next Friday is 2023-11-17, before the 13th
    nxt = next_fire("0 0 13 * 5", 1_700_000_000.0)
    d = _dt.datetime.fromtimestamp(nxt, _dt.timezone.utc)
    assert d.date() == _dt.date(2023, 11, 17)
    # and whichever match comes first wins: after Sat Dec 9 the next
    # fire is the 13th (dom), not Friday Dec 15 (dow)
    nxt2 = next_fire("0 0 13 * 5", _dt.datetime(2023, 12, 9).timestamp())
    d2 = _dt.datetime.fromtimestamp(nxt2, _dt.timezone.utc)
    assert d2.date() == _dt.date(2023, 12, 13)


def test_next_fire_lists_ranges_steps():
    import datetime as _dt

    # minutes x hours cross: 9:00/9:30/17:00/17:30 — after 10:00 -> 17:00
    t0 = _dt.datetime(2023, 11, 14, 10, 0).timestamp()
    nxt = next_fire("0,30 9,17 * * *", t0)
    d = _dt.datetime.fromtimestamp(nxt, _dt.timezone.utc)
    assert (d.hour, d.minute) == (17, 0)
    # stepped range: every 2h within 9-17 -> after 10:00 -> 11:00
    nxt2 = next_fire("0 9-17/2 * * *", t0)
    d2 = _dt.datetime.fromtimestamp(nxt2, _dt.timezone.utc)
    assert (d2.hour, d2.minute) == (11, 0)
    # weekday list: Mon-Fri only -> after Friday 20:00 -> Monday
    t_fri = _dt.datetime(2023, 11, 17, 20, 0).timestamp()
    d3 = _dt.datetime.fromtimestamp(
        next_fire("0 9 * * 1-5", t_fri), _dt.timezone.utc
    )
    assert d3.date() == _dt.date(2023, 11, 20)  # Monday


def test_next_fire_dow_zero_and_seven_are_sunday():
    import datetime as _dt

    t0 = _dt.datetime(2023, 11, 14, 0, 0).timestamp()  # Tuesday
    for expr in ("0 9 * * 0", "0 9 * * 7"):
        d = _dt.datetime.fromtimestamp(next_fire(expr, t0), _dt.timezone.utc)
        assert d.date() == _dt.date(2023, 11, 19)  # Sunday


def test_next_fire_timezone_shift():
    """'0 9 5 * *' in Asia/Saigon = 02:00 UTC — the epoch moves with tz."""
    import datetime as _dt

    nxt = next_fire("0 9 5 * *", 1_700_000_000.0, "Asia/Saigon")
    d = _dt.datetime.fromtimestamp(nxt, _dt.timezone.utc)
    assert (d.day, d.hour) == (5, 2)  # 09:00 ICT
    local = _dt.datetime.fromtimestamp(nxt, _dt.timezone(
        _dt.timedelta(hours=7)))
    assert (local.day, local.hour) == (5, 9)


def test_next_fire_never_firing_raises():
    with pytest.raises(ValueError):
        next_fire("0 0 31 2 *", 1_700_000_000.0)  # Feb 31


def test_next_fire_after_exact_fire_time_skips_to_next():
    import datetime as _dt

    at = _dt.datetime(2023, 12, 5, 9, 0).timestamp()
    d = _dt.datetime.fromtimestamp(
        next_fire("0 9 5 * *", at), _dt.timezone.utc
    )
    assert d.date() == _dt.date(2024, 1, 5)


# -- API: create / list / get / delete ------------------------------------------


def test_schedule_create_and_list(client, store_dir):
    r = _create(client)
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["outcome_type"] == "invoice_recon"
    assert s["cron"] == "0 9 5 * *"
    assert s["enabled"] is True
    assert s["timezone"] == "UTC"
    assert s["next_run_at"] > time.time()
    assert s["last_run_at"] is None
    assert s["context"]["ky"] == "2025-10"

    listed = client.get("/schedules", params={"tenant_id": "demo"})
    assert listed.status_code == 200
    assert [x["schedule_id"] for x in listed.json()] == [s["schedule_id"]]

    got = client.get(f"/schedules/{s['schedule_id']}",
                     params={"tenant_id": "demo"})
    assert got.status_code == 200
    assert got.json()["schedule_id"] == s["schedule_id"]

    # and it persisted
    row = SqliteStore(store_dir / "runs.db").load_schedule(s["schedule_id"])
    assert row.tenant_id == "demo"


def test_schedule_create_validates(client):
    # unknown outcome_type -> 422 naming the registry
    r = _create(client, outcome_type="no_such_pack")
    assert r.status_code == 422
    # unparseable cron
    assert _create(client, cron="every day").status_code == 422
    assert _create(client, cron="61 * * * *").status_code == 422
    # never-firing cron
    assert _create(client, cron="0 0 31 2 *").status_code == 422
    # bad timezone
    assert _create(client, timezone="Mars/Olympus").status_code == 422
    # missing required context fields (invoice_recon: mst_doanh_nghiep, ky)
    r = _create(client, context={})
    assert r.status_code == 422
    # uncoercible declared field type — echo pack covers typed schema
    # via context_schema; invoice_recon's required keys are strings
    r = _create(client, context={"mst_doanh_nghiep": "x", "ky": "2025-10"})
    assert r.status_code == 200


def test_schedule_context_schema_coercion(tmp_path):
    """Declared context_schema fields coerce + fill defaults on create —
    same _validate_context contract intake uses."""
    from tests.test_pack_contract import ECHO_SPEC

    app = create_app(
        store_dir=tmp_path / "s", work_dir=tmp_path / "w",
        extra_specs=[ECHO_SPEC],
    )
    c = TestClient(app)
    r = c.post("/schedules", json={
        "tenant_id": "demo",
        "outcome_type": "echo_check",
        "cron": "0 9 5 * *",
        "context": {"batch_no": "b-1", "min_docs": "3"},
    })
    assert r.status_code == 200, r.text
    ctx = r.json()["context"]
    assert ctx["min_docs"] == 3            # "3" -> int
    assert ctx["strict"] is False          # declared default filled
    # required field missing -> 422
    r2 = c.post("/schedules", json={
        "tenant_id": "demo",
        "outcome_type": "echo_check",
        "cron": "0 9 5 * *",
        "context": {},
    })
    assert r2.status_code == 422


def test_schedule_delete(client):
    s = _create(client).json()
    assert client.delete(
        f"/schedules/{s['schedule_id']}", params={"tenant_id": "demo"}
    ).status_code == 204
    assert client.get(
        "/schedules", params={"tenant_id": "demo"}
    ).json() == []
    # already gone -> 404
    assert client.delete(
        f"/schedules/{s['schedule_id']}", params={"tenant_id": "demo"}
    ).status_code == 404
    assert client.delete(
        "/schedules/sch-nope", params={"tenant_id": "demo"}
    ).status_code == 404


def test_schedule_idempotent_replay(client):
    h = {"Idempotency-Key": "sched-1"}
    r1 = _create(client, headers=h)
    assert r1.status_code == 200
    assert "idempotent-replay" not in r1.headers
    r2 = _create(client, cron="0 10 6 * *", headers=h)
    assert r2.headers.get("idempotent-replay") == "true"
    # replay returns the FIRST schedule — a new cron under the same key
    # is not a new resource
    assert r2.json()["schedule_id"] == r1.json()["schedule_id"]
    assert r2.json()["cron"] == "0 9 5 * *"
    assert len(client.get("/schedules", params={"tenant_id": "demo"})
               .json()) == 1


def test_schedule_idem_scoped_per_tenant(tmp_path):
    app = create_app(
        store_dir=tmp_path / "s", work_dir=tmp_path / "w",
        tenant_keys={"k-a": "tenant-a", "k-b": "tenant-b"},
    )
    c = TestClient(app)
    body = {
        "outcome_type": "invoice_recon",
        "cron": "0 9 5 * *",
        "context": {"mst_doanh_nghiep": "0300000001", "ky": "2025-10"},
    }
    r1 = c.post("/schedules", json=body,
                headers={"X-Api-Key": "k-a", "Idempotency-Key": "shared"})
    r2 = c.post("/schedules", json=body,
                headers={"X-Api-Key": "k-b", "Idempotency-Key": "shared"})
    assert r1.status_code == 200 and r2.status_code == 200
    assert "idempotent-replay" not in r2.headers
    assert r2.json()["schedule_id"] != r1.json()["schedule_id"]


def test_schedules_tenant_isolation(tmp_path):
    app = create_app(
        store_dir=tmp_path / "s", work_dir=tmp_path / "w",
        tenant_keys={"k-a": "tenant-a", "k-b": "tenant-b"},
    )
    c = TestClient(app)
    s = c.post("/schedules", json={
        "outcome_type": "invoice_recon",
        "cron": "0 9 5 * *",
        "context": {"mst_doanh_nghiep": "0300000001", "ky": "2025-10"},
    }, headers={"X-Api-Key": "k-a"}).json()
    sid = s["schedule_id"]

    # k-b cannot see a's schedule anywhere — existence hides behind 404
    assert c.get("/schedules", headers={"X-Api-Key": "k-b"}).json() == []
    assert c.get(f"/schedules/{sid}",
                 headers={"X-Api-Key": "k-b"}).status_code == 404
    assert c.delete(f"/schedules/{sid}",
                    headers={"X-Api-Key": "k-b"}).status_code == 404
    # no key at all -> 401 on every schedules endpoint
    assert c.get("/schedules").status_code == 401
    assert c.post("/schedules", json={"outcome_type": "x", "cron": "* * * * *"}
                  ).status_code == 401


def test_schedules_dev_mode_requires_tenant(client):
    r = client.post("/schedules", json={
        "outcome_type": "invoice_recon",
        "cron": "0 9 5 * *",
        "context": {"mst_doanh_nghiep": "0300000001", "ky": "2025-10"},
    })
    assert r.status_code == 422


# -- Scheduler.tick: due -> fire -> governed intake -----------------------------


def test_tick_due_fires_awaiting_input_intake(app, store_dir):
    """invoice_recon needs uploads; a fire with none pauses AWAITING_INPUT
    + missing_input — the nhắc nhịp use case."""
    _insert(store_dir, next_run_at=time.time() - 60)
    fired = app.state.scheduler.tick()
    assert len(fired) == 1

    store = SqliteStore(store_dir / "runs.db")
    [run] = store.list_runs("demo")
    assert fired[0] == run.workrun_id
    assert run.status.value == "awaiting_input"
    assert run.task.outcome_type == "invoice_recon"
    assert run.task.context["scheduled_by"] == "sch-test1"
    assert run.task.context["router_via"] == "schedule"
    assert run.task.context["ky"] == "2025-10"  # bound context
    assert run.task.intent == "Đối soát hóa đơn kỳ 2025-10"
    [q] = store.list_pending_decisions(run.workrun_id)
    assert q.kind == "missing_input"

    s = store.load_schedule("sch-test1")
    assert s.last_run_at is not None
    assert s.last_workrun_id == run.workrun_id
    assert s.next_run_at > time.time()  # advanced past now


def test_tick_not_due_and_disabled_no_fire(app, store_dir):
    _insert(store_dir, schedule_id="s-future",
            next_run_at=time.time() + 3600)
    _insert(store_dir, schedule_id="s-off", enabled=False,
            next_run_at=time.time() - 60)
    assert app.state.scheduler.tick() == []
    assert SqliteStore(store_dir / "runs.db").list_runs("demo") == []


def test_tick_catchup_once_no_burst(app, store_dir):
    """Missed-window policy = catch-up ONCE: a schedule days behind fires
    one run, not one per missed tick — identical re-intake adds noise,
    and unanswered ask-back runs pile up regardless."""
    _insert(store_dir, cron="* * * * *",
            next_run_at=time.time() - 3 * 86400)
    fired = app.state.scheduler.tick()
    assert len(fired) == 1
    # a second tick right away sees nothing new due
    assert app.state.scheduler.tick() == []
    runs = SqliteStore(store_dir / "runs.db").list_runs("demo")
    assert len(runs) == 1


def test_tick_claim_single_fire(app, store_dir):
    """The CAS claim is the arbiter: two ticks racing one due schedule
    produce one fire — the loser sees next_run_at already moved."""
    store = SqliteStore(store_dir / "runs.db")
    s = _insert(store_dir, next_run_at=time.time() - 60)
    now = time.time()
    nxt = next_fire(s.cron, now, s.timezone)
    assert store.claim_schedule_fire(
        "sch-test1", s.next_run_at, nxt, now
    ) is True
    # second claim with the stale expected value loses
    assert store.claim_schedule_fire(
        "sch-test1", s.next_run_at, nxt, now
    ) is False


def test_tick_records_intake_metric(app, store_dir):
    _insert(store_dir, next_run_at=time.time() - 60)
    app.state.scheduler.tick()
    store = SqliteStore(store_dir / "runs.db")
    ev = store.list_metric_events("demo", kind="intake")
    assert len(ev) == 1
    assert ev[0]["route_via"] == "schedule"
    assert ev[0]["outcome"] == "invoice_recon"


def test_tick_does_not_resolve_open_clarify(app, store_dir):
    """Boundary: a machine fire must not resolve a HUMAN's open clarify.
    _fire_schedule records its intake event directly (never
    _record_routed), so no 'clarify' resolution event may appear and
    the clarify stays open for the human to answer."""
    c = TestClient(app)
    resp = c.post(
        "/tasks",
        data={"intent": "hôm nay trời đẹp", "tenant_id": "demo"},
    )
    assert resp.json()["status"] == "clarify"

    _insert(store_dir, next_run_at=time.time() - 60)
    fired = app.state.scheduler.tick()
    assert len(fired) == 1

    store = SqliteStore(store_dir / "runs.db")
    # the fired intake is recorded, but nothing resolved the clarify
    ev = store.list_metric_events("demo", kind="intake")
    assert len(ev) == 2
    assert ev[0]["outcome"] is None  # the human's clarify intake
    assert ev[1]["route_via"] == "schedule"
    assert store.clarify_resolutions("demo") == {}
    assert store.open_clarify_intake("demo", 0) is not None


def test_tick_no_required_inputs_executes(tmp_path):
    """A pack with no required inputs can't ask back — the fire runs the
    governed pipeline end to end like a direct run."""
    from tests.test_pack_contract import _EchoStep

    class _NoInputPipeline:
        def __init__(self, out_parent, run_id=None):
            self.out_dir = Path(out_parent) / (run_id or "run")
            self.ingest_errors = []
            self.skipped = []
            self.result = None
            self.deliverables = ()

        def steps(self):
            return [_EchoStep("work", self._work)]

        def _work(self):
            self.out_dir.mkdir(parents=True, exist_ok=True)
            (self.out_dir / "done.json").write_text('{"ran": true}')
            self.result = {"ran": True}

        def ingest(self):
            pass

        def analyze(self):
            self.result = {"ran": True}

        def export(self):
            pass

        def canonicals(self):
            return {}

    spec = OutcomeSpec(
        outcome_type="no_input_check",
        description="chạy định kỳ không cần file",
        requires_inputs=(),
        pipeline_factory=(
            lambda task, run_input, out_parent, run_id=None:
            _NoInputPipeline(out_parent, run_id)
        ),
        result_basename="done.json",
    )
    app = create_app(
        store_dir=tmp_path / "s", work_dir=tmp_path / "w",
        extra_specs=[spec],
    )
    _insert(tmp_path / "s", outcome_type="no_input_check", context={},
            next_run_at=time.time() - 60)
    fired = app.state.scheduler.tick()
    assert len(fired) == 1
    store = SqliteStore(tmp_path / "s" / "runs.db")
    [run] = store.list_runs("demo")
    assert run.status.value == "candidate_complete"
    # ask-back chain ran — the run went through the same post-run lane
    assert app.state.pipelines.get(run.workrun_id) is not None


def test_tick_fire_tenant_comes_from_schedule(app, store_dir):
    _insert(store_dir, tenant_id="tenant-x",
            next_run_at=time.time() - 60)
    app.state.scheduler.tick()
    store = SqliteStore(store_dir / "runs.db")
    assert store.list_runs("demo") == []
    [run] = store.list_runs("tenant-x")
    assert run.task.tenant_id == "tenant-x"


def test_fire_roundtrip_via_api_created_schedule(client, app, store_dir):
    """A POSTed schedule (validated context + computed next_run_at) fires
    through tick once due — the whole path end to end."""
    s = _create(client).json()
    # push it past due in the store (as if the clock reached the 5th)
    store = SqliteStore(store_dir / "runs.db")
    due = s["next_run_at"]
    fired = app.state.scheduler.tick(due + 1)
    assert len(fired) == 1
    [run] = store.list_runs("demo")
    assert run.status.value == "awaiting_input"


# -- lifespan background loop ----------------------------------------------------


def test_lifespan_starts_scheduler_loop(tmp_path):
    """Boot runs one immediate tick (catch-up for downtime), then polls —
    verified via a tiny poll interval, not wall-clock minutes."""
    app = create_app(
        store_dir=tmp_path / "s", work_dir=tmp_path / "w",
        scheduler_poll_s=0.05,
    )
    _insert(tmp_path / "s", next_run_at=time.time() - 60)
    with TestClient(app):
        store = SqliteStore(tmp_path / "s" / "runs.db")
        for _ in range(100):
            if store.list_runs("demo"):
                break
            time.sleep(0.05)
        else:
            pytest.fail("scheduler loop did not fire the due schedule")
    [run] = store.list_runs("demo")
    assert run.status.value == "awaiting_input"


def test_lifespan_loop_disabled_when_poll_nonpositive(tmp_path):
    app = create_app(
        store_dir=tmp_path / "s", work_dir=tmp_path / "w",
        scheduler_poll_s=0,
    )
    _insert(tmp_path / "s", next_run_at=time.time() - 60)
    with TestClient(app):
        time.sleep(0.3)
    assert SqliteStore(tmp_path / "s" / "runs.db").list_runs("demo") == []
