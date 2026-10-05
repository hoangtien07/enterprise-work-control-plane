"""Scheduler v1 (P2a) — nhịp kế toán định kỳ.

A `Schedule` says: run outcome X for this tenant when `cron` next fires.
Firing routes through the normal intake lane (the injected `fire`
callback in the API layer) — a scheduled run carries no uploads, so a
pack with required inputs pauses AWAITING_INPUT (ask-back) exactly like
a manual intake. Governance is never bypassed.

Cron is a deliberately small 5-field subset (no dependency): numbers,
`*`, `*/n`, `a-b`, `a-b/n`, and comma lists. Standard Vixie semantics:
when both day-of-month and day-of-week are restricted, a day matches
either. Times are evaluated in the schedule's IANA `timezone` and
returned as epoch seconds.

Missed-window policy is catch-up ONCE: `Scheduler.tick` claims a due
schedule by advancing `next_run_at` to the first fire *after now*, so
downtime collapses into a single fire. Rerunning the same context N
times produces the same intake — burst catch-up only piles up
unanswered ask-back runs.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

# minute, hour, day-of-month, month, day-of-week (0 and 7 = Sunday)
_FIELD_RANGES = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))
# day scan bound — covers a Feb-29 schedule plus slack
_MAX_DAYS = 1500


class CronSpec(tuple):
    """Parsed cron: (minutes, hours, dom, months, dow) as frozensets."""

    __slots__ = ()

    def __new__(cls, fields):
        return super().__new__(cls, fields)

    @property
    def minutes(self):
        return self[0]

    @property
    def hours(self):
        return self[1]

    @property
    def dom(self):
        return self[2]

    @property
    def months(self):
        return self[3]

    @property
    def dow(self):
        return self[4]


def _parse_field(raw: str, lo: int, hi: int) -> frozenset[int]:
    """One cron field -> the set of matching values.

    Grammar: `*` | `*/n` | `a` | `a-b` | `a-b/n` | comma-joined items.
    Steps need a base (`*` or a range) — a bare `a/n` has no anchor and
    is rejected rather than guessed at."""
    if not raw:
        raise ValueError("empty cron field")
    values: set[int] = set()
    for item in raw.split(","):
        step = 1
        if "/" in item:
            item, _, step_s = item.partition("/")
            try:
                step = int(step_s)
            except ValueError:
                raise ValueError(f"bad step {step_s!r}") from None
            if step <= 0:
                raise ValueError(f"step must be >= 1 (got {step})")
        if item == "*":
            start, end = lo, hi
        elif "-" in item:
            a_s, _, b_s = item.partition("-")
            try:
                start, end = int(a_s), int(b_s)
            except ValueError:
                raise ValueError(f"bad range {item!r}") from None
            if start > end:
                raise ValueError(f"reversed range {item!r}")
        else:
            if step != 1:
                raise ValueError(
                    f"stepped item {item!r} needs a range or '*' base"
                )
            try:
                start = end = int(item)
            except ValueError:
                raise ValueError(f"bad value {item!r}") from None
        if start < lo or end > hi:
            raise ValueError(
                f"{item!r} out of range {lo}-{hi}"
            )
        values.update(range(start, end + 1, step))
    if not values:
        raise ValueError(f"cron field {raw!r} selects nothing")
    return frozenset(values)


def parse_cron(expr: str) -> CronSpec:
    """Parse a 5-field cron expression -> CronSpec; ValueError when
    malformed or out of range. `dow` 7 folds onto 0 (Sunday)."""
    fields = expr.split()
    if len(fields) != 5:
        raise ValueError(
            f"cron needs 5 fields (min hour dom mon dow), got {len(fields)}"
        )
    parsed = [
        _parse_field(f, lo, hi)
        for f, (lo, hi) in zip(fields, _FIELD_RANGES)
    ]
    parsed[4] = frozenset(0 if d == 7 else d for d in parsed[4])
    return CronSpec(parsed)


def _day_matches(d, spec: CronSpec) -> bool:
    if d.month not in spec.months:
        return False
    dom_ok = d.day in spec.dom
    # python weekday(): Mon=0..Sun=6; cron dow: Sun=0..Sat=6
    dow_ok = ((d.weekday() + 1) % 7) in spec.dow
    dom_restricted = spec.dom != frozenset(range(1, 32))
    dow_restricted = spec.dow != frozenset(range(0, 7))
    if dom_restricted and dow_restricted:
        # Vixie cron: both restricted -> a day matching EITHER fires
        return dom_ok or dow_ok
    return dom_ok and dow_ok


def next_fire(
    cron: str | CronSpec, after: float, timezone: str = "UTC"
) -> float:
    """First fire strictly after `after` (epoch s) — minute resolution.

    `after` lands anywhere inside a minute; the fire at that same
    minute boundary is already in the past and skipped. A cron that
    can't fire within ~4 years (e.g. Feb 31) raises ValueError. DST
    edge: a local time that never exists on a skipped hour resolves to
    zoneinfo's fold — the fire lands once, possibly shifted an hour.
    """
    spec = parse_cron(cron) if isinstance(cron, str) else cron
    tzinfo = ZoneInfo(timezone)
    # smallest acceptable candidate: next whole minute after `after`
    min_ts = (int(after) // 60 + 1) * 60
    day = datetime.fromtimestamp(after, tzinfo).date()
    minutes_of_day = sorted(
        h * 60 + m for h in spec.hours for m in spec.minutes
    )
    for i in range(_MAX_DAYS):
        d = day + timedelta(days=i)
        if not _day_matches(d, spec):
            continue
        for tod in minutes_of_day:
            cand = datetime(
                d.year, d.month, d.day,
                tod // 60, tod % 60,
                tzinfo=tzinfo,
            )
            ts = cand.timestamp()
            if ts >= min_ts:
                return ts
    raise ValueError(f"cron {cron!r} never fires within {_MAX_DAYS} days")


@dataclass(frozen=True)
class Schedule:
    """A tenant's recurring intent: when `cron` fires (in `timezone`),
    dispatch one governed TaskRequest for `outcome_type` bound with
    `context`.

    `input_bindings` is a pass-through hint for panes (e.g. which slot
    the tenant expects to resupply) — the kernel records it, v1 assigns
    it no execution semantics. `next_run_at` is maintained by the
    scheduler (recomputed after every claim); `last_run_at` /
    `last_workrun_id` record the most recent fire."""

    schedule_id: str
    tenant_id: str
    outcome_type: str
    cron: str
    context: dict = field(default_factory=dict)
    input_bindings: dict = field(default_factory=dict)
    enabled: bool = True
    timezone: str = "UTC"
    next_run_at: float | None = None
    last_run_at: float | None = None
    last_workrun_id: str | None = None
    # client's Idempotency-Key — durably names the schedule (unique per
    # tenant); None when created without one
    idem_key: str | None = None
    created_at: float = field(default_factory=time.time)


class Scheduler:
    """Due-schedule driver. `store` persists rows; `fire` is injected by
    the app layer (Schedule -> workrun_id) so the kernel never learns
    about pipelines, uploads, or HTTP.

    tick(now): claim every enabled schedule whose next_run_at <= now
    (compare-and-swap on the stored next_run_at, so racing ticks fire
    once), fire it, record last_workrun_id. The claim advances
    next_run_at to the first fire AFTER now — that's the catch-up-once
    missed-window policy. A fire that raises keeps the advanced
    next_run_at (a broken pack must not retry-storm every poll); the
    error is logged and the next occurrence fires normally."""

    def __init__(self, store, fire: Callable[[Schedule], str]) -> None:
        self._store = store
        self._fire = fire

    def tick(self, now: float | None = None) -> list[str]:
        """One pass over due schedules -> workrun ids of the runs fired."""
        now = time.time() if now is None else now
        fired: list[str] = []
        for s in self._store.due_schedules(now):
            try:
                new_next = next_fire(s.cron, now, s.timezone)
            except ValueError:
                # can never fire again (e.g. stored before a rule
                # change) — NULL next_run_at parks it permanently
                new_next = None
            if not self._store.claim_schedule_fire(
                s.schedule_id, s.next_run_at, new_next, now
            ):
                continue  # another tick claimed it first
            try:
                workrun_id = self._fire(s)
            except Exception:
                logger.exception(
                    "scheduled fire failed for %s", s.schedule_id
                )
                continue
            self._store.set_schedule_last_workrun(
                s.schedule_id, workrun_id
            )
            fired.append(workrun_id)
        return fired
