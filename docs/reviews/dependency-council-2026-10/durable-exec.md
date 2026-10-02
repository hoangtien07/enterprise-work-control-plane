# Durable Execution & Persistence — Library Scout (EWCP cụm 3)

**Scope:** persist-before-dispatch, `reconcile_on_boot`, AttemptStatus + retry, decision-timeout sweeper, `run_events` journal, job scheduling nói chung.
**Baseline:** `src/ewcp/kernel/persistence.py` (SqliteStore + FileCAS, ~464 LOC), `src/ewcp/kernel/run.py`, council `docs/reviews/kernel-council-2026-10/README.md` cụm 3 + `core-arch.md` §c.

## 0. Verdict nhanh

1. **Premise council đã lạc hậu một phần.** Kernel-council cắt "DE engine (Temporal/DBOS/Restate)" vì "cần Postgres/service riêng" (`core-arch.md` §c, `redteam.md` defer list). Đúng với Temporal/Restate — **nhưng sai với DBOS Python hiện tại**: `dbos` (MIT) mặc định dùng **SQLite** làm system database, Postgres chỉ "recommended for production" (docs.dbos.dev/python/tutorials/database-connection). DBOS là durable-execution engine **embed-trong-process** duy nhất vượt footprint zero-service của EWCP → xứng đáng một spike có kiểm soát (S3), không xứng đáng adopt mù.
2. **Phần moat vẫn custom.** `run_events` journal + lifecycle semantics (AttemptStatus, sticky-terminal, decision default-deny) là domain-logic nhỏ (~150-200 LOC) mà không lib nào map đúng: lib "đúng shape" thì sai license (pymerkle GPL-3.0), lib "đúng license" thì sai shape (eventsourcing = full event-sourcing đã bị cắt) hoặc sai footprint (immudb = gRPC server riêng). Tự viết 150 LOC domain-specific **không phải** vẽ lại bánh xe; vẽ lại bánh xe là tự implement replay engine, queue claiming, durable timer — phần đó nếu cần thì adopt DBOS.
3. **Sweeper chỉ cần interval loop.** Decision expiry là idempotent check trên `expires_at` đã persist — crash của sweeper chỉ trì hoãn, không mất correctness. Cron-durable (APScheduler persistent jobstore / DBOS schedule) pull vào khi số scheduled jobs >2-3.
4. **Upgrade path Postgres = seam, không phải dependency.** `RunStore` Protocol + DDL dialect-agnostic; procrastinate/pgqueuer (MIT, `SKIP LOCKED`) chờ sẵn ở phase Postgres.

## 1. Survey theo footprint

### 1a. Embed-trong-process (pip install, không service riêng)

| Candidate | License | Storage | Durable semantics thật | Maturity | Verdict |
|---|---|---|---|---|---|
| **DBOS** (`dbos`, dbos-transact-py) | **MIT** | **SQLite mặc định**, Postgres prod; system DB `dbos.*` | Workflow replay-resume sau process death; step outputs recorded → skip khi replay; durable queues persisted vào sysdb (FIFO, worker/global concurrency, rate limit); `@DBOS.scheduled`/create_schedule cron **persisted trong DB** + backfill missed fires | Trẻ: repo từ 2024-07, ~1.5k★, v2.x đang active [vendor claim: production users]; team từ industry durable-exec (founders ex-Michael Stonebraker project) | **Spike-worthy adopt** — xem §2.1 |
| **APScheduler 3.x** | MIT | SQLAlchemyJobStore → SQLite/Postgres/MySQL | Persist **schedule/job metadata**, KHÔNG persist execution state; misfire/coalesce khi restart; job đang chạy khi kill → mất | Rất mature (10+ năm, standard scheduler) | Adopt khi cần cron durable; không giải persist-before-dispatch |
| APScheduler 4.x | MIT | datastores async PG/SQLite/Mongo | Cải thiện model nhưng **vẫn alpha** (4.0.0a4) | — | Chưa pin |
| **huey / SqliteHuey** | MIT | sqlite3 stdlib, fsync option | Queue persisted + retry/backoff — **nhưng at-most-once**: task bị kill mid-execution "is lost" (docs huey guide) | Mature, nhỏ gọn | **Reject**: fail kill -9 acceptance |
| **eventsourcing** (pyeventsourcing) | **BSD-3** | SQLite + Postgres modules | Full event-sourcing: state = fold(events); snapshotting, projections, notification log | Mature (2015→, v9.5.x releasing 2026) | Giữ sẵn nếu journal→full ES; giờ over-shape (council §c đã cắt full ES) |
| **Burr** (apache incubating) | Apache-2.0 | persisters SQLite/Postgres/Redis | State-machine persistence + resume cho *app state graph* | Apache incubating, active | Sai shape: app-as-state-graph ≠ run/attempt/seal lifecycle; pattern ref only |
| Celery | BSD-3 | **broker Redis/RabbitMQ bắt buộc** | at-least-once chỉ với `acks_late`; không durable workflow | Rất mature | Reject: broker + không workflow semantics |
| arq / taskiq / saq | MIT | **Redis** | fast queue, không crash-resume | mature-ish | Reject: Redis = service mới |
| Dramatiq | **LGPL-3.0** | broker Redis/RabbitMQ | at-least-once qua ack | mature | Reject: license flag + broker |

### 1b. Single-binary service (vẫn là process riêng)

| Candidate | License | Footprint | Verdict |
|---|---|---|---|
| **Restate** server | **BSL-1.1** (Additional Use Grant cho phép production deploy invoke services của mình; cấm "Public Restate Platform Service"); SDK Python MIT (`restate_sdk`) | Single self-contained Rust binary, zero deps | Durable execution chuẩn + virtual objects + durable timers; **nhưng** (i) BSL = flag theo tiêu chí founder, (ii) vẫn là process riêng + HTTP endpoint gọi handler (= pushed invocation, ngược chiều với pull-model kernel), (iii) deploy on-prem khách phải vận hành thêm binary. **Defer → G3** |
| **Temporal** server | **MIT** | Prod = Frontend+History+Matching+Worker + Postgres/MySQL/Cassandra (+ES tùy chọn) — nặng nhất nhóm | Gold-standard DE nhưng vi phạm zero-service; `temporal server start-dev` (ex-Temporalite, SQLite single-process) chỉ là dev posture, không phải prod. Defer → G3 |
| Temporalite | (merged) | — | Đã archived, absorb vào temporal CLI |
| **Hatchet** | MIT | Postgres bắt buộc (+ RabbitMQ tùy chọn); `hatchet-lite` = single image dev/low-throughput | Vẫn cần PG → reject stage này |
| **Inngest** server | **SSPL→Apache-2.0** sau 3 năm (DOSP) | Single binary, SQLite bundled | License flag + server riêng → reject |
| **immudb** (+ immudb-py) | Apache-2.0 | gRPC server riêng | Tamper-evident DB — đúng vấn đề journal nhưng sai footprint + client ít duy trì (51★) → reject; hash-chain 30 LOC đủ |
| durabletask-python (MS) | MIT | Cần **Durable Task Scheduler** backend (container sidecar / Azure managed) | Low maturity (35★); backend vẫn là service → reject |

### 1c. Nặng / sai shape (reject thẳng)

| Candidate | License | Lý do reject |
|---|---|---|
| Temporal prod | MIT | Cluster + DB riêng |
| Prefect | Apache-2.0 | SQLite chỉ cho basic self-host; workers thật cần PG+Redis; flow/task model ≠ governed lifecycle |
| Dagster | Apache-2.0 | Data-asset orchestrator, sai domain |
| Procrastinate | MIT | Postgres 13+ bắt buộc — giữ cho Postgres-phase |
| pgqueuer | MIT | Postgres-only (`LISTEN/NOTIFY`, `SKIP LOCKED`) — giữ cho Postgres-phase |

## 2. Map repair items cụm 3 → candidate

| # | Repair item (kernel-council cụm 3) | Cover bởi lib? | Quyết |
|---|---|---|---|
| 1 | **Persist TRƯỚC dispatch + `reconcile_on_boot`** (acceptance đang FAIL — `run.py:89,101,132` chỉ persist terminal paths) | DBOS: enqueue→durable queue→recovery on launch = pattern này out-of-box. Custom: insert workrun+attempt+`attempt_started` **cùng transaction** trước dispatch + boot-scan attempts RUNNING→CRASHED (~80 LOC — pattern "transactional outbox", không cần lib) | **Hai đường đều viable → quyết bằng S3 spike**, không bằng council-cut hay founder-push |
| 2 | **AttemptStatus riêng + max 1 live attempt + `engine.retry()`** | Không — đây là domain semantics (attempt không mang VERIFIED/AWAITING_APPROVAL; retry = attempt n+1 pre-seal theo Q3; `spec.on_crash/on_reject`) | **Custom** (~60-80 LOC) |
| 3 | **Decision expiry: `expires_at` + sweeper → FAILED default-deny** | Interval loop đủ: expire-check idempotent, `expires_at` persisted, sweeper crash = delay không loss. Cron-durable chỉ cần khi có nhiều job: APScheduler SQLAlchemyJobStore (MIT, SQLite) hoặc `DBOS.create_schedule` nếu DBOS được adopt | **Custom loop now**; adopt scheduler khi ≥3 scheduled jobs (retention sweep, reconcile tick, sweeper, email reminders…) |
| 4 | **`run_events` journal append-only PK(workrun_id,seq)+`prev_hash`** | immudb = server riêng (reject); pymerkle = **GPL-3.0** (license reject); eventsourcing = full-ES đã cắt; hash-chain = sha256 + `prev_hash` column ~30 LOC | **Custom** — đây là forensic moat, phải kernel-owned; ghi **cùng TX** với mọi transition |
| 5 | **`charge()` record-then-raise + `unaccounted` journal** | Không — ledger semantics là kernel's | **Custom** (một event kind trong journal ở #4) |
| 6 | **Concurrency: WAL+busy_timeout, bỏ `_runs` dual-truth** | Config, không phải lib: `PRAGMA journal_mode=WAL; busy_timeout`; store = source of truth duy nhất | **Custom/config** |

### Note về DBOS adoption path (nếu spike pass)

- Wrap: `DeterministicExecutor.steps` → `@DBOS.step`; dispatch → `DBOS.enqueue_workflow` trên queue có `worker_concurrency`. DBOS system DB (SQLite file riêng hoặc cùng file) chứa queue+schedules+step outputs.
- **Kernel giữ ontology**: WorkRun/Attempt/Manifest/decisions/grants/ledger vẫn ở `SqliteStore` — DBOS chỉ là "how steps survive crash", kernel tables là "what the run means". Chấp nhận 2 stores có chủ đích (không phải dual-truth của `_runs` — `_runs` fail vì hai truth cho **cùng** fact; đây là hai fact khác nhau).
- Constraint thật khi adopt: workflow function phải replay-deterministic — mọi side-effect (file write, LLM call, email) phải nằm trong `@DBOS.step` để output được record; step external-effect vẫn là **at-least-once** (crash sau effect trước record → re-run) → vẫn cần idempotency-key pattern của council (§b.5). DBOS không xóa được invariant này.
- Falsifier giữ nguyên từ `kernel-council README`: nếu journal+reconciler không đủ → DE engine; giờ thêm falsifier ngược: nếu DBOS-on-SQLite chứng minh được kill -9 recovery + durable timer sạch → engine được kéo sớm hơn G3, journal vẫn tái dùng làm audit/history.

## 3. Verdict: adopt / custom / upgrade-path

### Adopt (đủ điều kiện → pull, không push sớm — invariant 8)

| Component | Lib | Lý do (1 dòng) |
|---|---|---|
| Durable execution substrate — **spike-gated** | **DBOS** (MIT) | In-process, SQLite-default, durable queues + persisted cron + recovery — duy nhất vượt footprint zero-service; trẻ nên chỉ adopt sau khi S3 đo kill -9 recovery trên executor thật |
| Scheduled jobs khi >2-3 job | **APScheduler 3.x** + SQLAlchemyJobStore (MIT) | Persist schedule trong SQLite, 10+ năm mature; KHÔNG dùng bản 4.x alpha |
| Postgres-phase queue | **Procrastinate** hoặc **pgqueuer** (MIT) | `SKIP LOCKED` queue chuẩn khi Postgres đã có sẵn — zero new infra |
| Full event-sourcing (chỉ khi falsifier journal bắn) | **eventsourcing** (BSD-3) | SQLite backend, 10 năm mature — adopt thay vì tự viết ES framework |
| DB layer khi Postgres thật | SQLAlchemy + Alembic (MIT) | Dialect seam + migration tool thay vì port tay `persistence.py` |

### Custom (giữ — nhỏ, domain-specific, là moat)

| Component | Vì sao không lib nào fit |
|---|---|
| `run_events` journal (append-only + prev_hash) | ~150 LOC; forensic moat; immudb=service, pymerkle=GPL, eventsourcing=over-shape |
| Persist-before-dispatch + `reconcile_on_boot` | Outbox pattern trong 1 TX — pattern, không cần lib (trừ khi DBOS pass spike) |
| AttemptStatus + retry + 1-live-attempt guard | Domain lifecycle semantics Q3 — không lib encode đúng |
| Decision sweeper | Interval loop + persisted `expires_at`; idempotent nên không cần durable cron ngay |
| Ledger `charge()` record-then-raise + `unaccounted` | Kernel semantics |

### Upgrade path SQLite → Postgres (design ngay, trả sau)

1. `RunStore` Protocol seam thay `store: SqliteStore` concrete (`run.py:38`) — council đã đề xuất, làm luôn khi đụng persistence.
2. DDL dialect-agnostic: tránh `AUTOINCREMENT` (Postgres `SERIAL`/`IDENTITY`), dùng TEXT/REAL/INTEGER chuẩn, timestamps ISO hoặc epoch REAL.
3. Tenant partition: `tenant_id` column đã có; per-tenant DB file khi managed-deploy (backup/handover per khách) — giữ FileCAS `root/<tenant>/`.
4. Khi Postgres land: queue qua procrastinate/pgqueuer; DBOS chỉ cần đổi `system_database_url` nếu đã adopt.

## 4. Trả lời thẳng directive của founder

> "được phép copy thoải mái… tự code làm sao đảm bảo không có lỗi?"

Đúng ở nguyên tắc — và kết quả đo được của survey này là: **trong footprint của EWCP (Python in-process, SQLite, zero-service) có đúng 1 candidate mature-enough là DBOS**, và nó trẻ (2 năm tuổi). Mọi candidate "mature hơn" (Temporal, Celery, Hatchet, Procrastinate) đều kéo theo service/DB bắt buộc → vi phạm constraint on-prem trước khi nó tới được độ mature cần dùng. Vậy trade thật là: **200 LOC custom domain-logic (journal+reconciler, có pinning tests) vs adopt một lib trẻ-nhưng-đúng-shape**. Council chọn option 1, founder đúng khi hỏi lại — và câu trả lời evidence-based là **spike S3 so sánh trực tiếp**, vì cả hai đường đều còn mở và chi phí sai nhánh nhỏ (journal schema tái dùng được trong cả hai).

## 5. Risks

- **DBOS maturity**: repo từ 2024-07; durable-queue-on-SQLite là path ít battle-tested nhất của họ (docs khuyên Postgres cho prod). Giải tỏa: spike đo kill -9 mid-step, crash-before-persist, restart-resume; giữ journal schema tái dùng.
- **Dual-store risk nếu adopt DBOS**: sysdb DBOS + kernel store tách — phải pin test "DBOS workflow hoàn thành nhưng kernel state chưa transition" (góc crash mới).
- **BSL/SSPL optics**: Restate (BSL-1.1) và Inngest (SSPL→Apache) dù usable-for-own-services vẫn là flag khi bán lại/on-prem cho khách regulated — chỉ cân lại ở G3 nếu DBOS/homemade đều fail.
- **APScheduler v4 alpha**: pin v3.x; v4 datastore API đổi.
- **Custom journal ≠ tự tin tuyệt đối**: append-only + prev_hash phải có mutation tests (insert-over-write bị deny, chain break detect) — "tự viết nhưng không verify" mới là bug founder sợ, không phải tự viết.
- **Durable timer phức tạp hóa**: nếu số scheduled jobs mọc (per-tenant reminders, escalation chains) interval-loop không còn đủ → pull APScheduler/DBOS-schedule sớm hơn kế hoạch.

## Nguồn cite (external facts)

- DBOS: license MIT + SQLite default sysdb — https://pypi.org/project/dbos/ , https://github.com/dbos-inc/dbos-transact-py , https://docs.dbos.dev/python/tutorials/database-connection , queues persisted — https://docs.dbos.dev/python/tutorials/queue-tutorial , persisted cron + backfill — https://docs.dbos.dev/python/tutorials/scheduled-workflows
- Restate: BSL-1.1 + Additional Use Grant — https://github.com/restatedev/restate/blob/main/LICENSE ; single binary — https://docs.restate.dev/installation ; SDK MIT — https://pypi.org/project/restate-sdk/
- Temporal: server MIT — https://github.com/temporalio/temporal ; prod cần Postgres/MySQL/Cassandra + multi-service — https://docs.temporal.io/self-hosted-guide/deployment ; dev server SQLite single-process — https://docs.temporal.io/develop/run-a-development-server ; Temporalite archived/merged — https://github.com/temporalio/temporalite-archived/issues/202
- Hatchet: MIT; compose = Postgres(+RabbitMQ opt), hatchet-lite single image — https://docs.hatchet.run/self-hosting/docker-compose , https://docs.hatchet.run/self-hosting/hatchet-lite
- APScheduler: MIT — https://github.com/agronholm/apscheduler ; SQLAlchemyJobStore SQLite — https://apscheduler.readthedocs.io/en/latest/modules/jobstores/sqlalchemy.html ; v4 alpha — https://pypi.org/project/APScheduler/4.0.0a4/
- huey: at-most-once, task lost on abrupt shutdown — https://huey.readthedocs.io/en/latest/guide.html ; SqliteHuey — https://huey.readthedocs.io/en/stable/api.html
- eventsourcing: BSD-3, SQLite module — https://github.com/pyeventsourcing/eventsourcing , https://pypi.org/project/eventsourcing/
- Burr: Apache-2.0 incubating, persisters — https://github.com/dagWorks-Inc/burr
- pymerkle: GPL-3.0 — https://github.com/FoteinosMerg/pymerkle
- immudb-py: Apache-2.0, gRPC client cần server — https://github.com/codenotary/immudb-py , https://pypi.org/project/immudb-py/
- Celery: BSD-3, broker required — https://pypi.org/project/celery/ , https://github.com/celery/celery/blob/master/LICENSE
- Dramatiq: LGPL-3.0 — https://github.com/Bogdanp/dramatiq
- Procrastinate: MIT, Postgres 13+ — https://github.com/procrastinate-org/procrastinate
- pgqueuer: MIT, Postgres-only — https://pypi.org/project/pgqueuer/
- Prefect: Apache-2.0, SQLite basic / workers cần PG+Redis — https://github.com/PrefectHQ/prefect , https://docs.prefect.io/v3/how-to-guides/self-hosted/server-cli
- Dagster: Apache-2.0 — https://github.com/dagster-io/dagster
- Inngest: SSPL→Apache-2.0 DOSP — https://github.com/inngest/inngest , https://www.inngest.com/blog/inngest-1-0-announcing-self-hosting-support
- durabletask-python: MIT, cần Durable Task Scheduler backend — https://github.com/microsoft/durabletask-python , https://learn.microsoft.com/en-us/azure/durable-task/sdks/durable-task-overview

**Claims nội bộ** cite `src/ewcp/kernel/persistence.py`, `src/ewcp/kernel/run.py`, `src/ewcp/kernel/models.py`, `src/ewcp/api/app.py`, `docs/reviews/kernel-council-2026-10/{README,core-arch,redteam}.md`, `docs/strategy/DECISIONS_2026-10.md`.

    adopt_list: durable execution substrate (spike-gated) → DBOS (MIT) → in-process, SQLite-default system DB, durable queues + persisted cron + kill-9 recovery; duy nhất vượt footprint zero-service, nhưng trẻ (2024) nên adopt chỉ sau S3 spike, scheduled jobs khi >2-3 job → APScheduler 3.x + SQLAlchemyJobStore (MIT) → persist schedules trong SQLite, 10+ năm mature; pin v3, tránh v4 alpha, Postgres-phase queue → Procrastinate hoặc pgqueuer (MIT) → SKIP LOCKED/LISTEN-NOTIFY chuẩn, zero new infra khi Postgres đã có, full event-sourcing (chỉ khi journal falsifier bắn) → eventsourcing (BSD-3) → SQLite backend, mature từ 2015, DB seam khi Postgres thật → SQLAlchemy + Alembic (MIT) → dialect-agnostic + migrations thay vì port tay persistence.py
    custom_list: run_events journal append-only PK(workrun_id,seq)+prev_hash → ~150 LOC forensic moat; immudb=server riêng, pymerkle=GPL-3.0, eventsourcing=full-ES over-shape, persist-before-dispatch + reconcile_on_boot → outbox pattern trong cùng TX trước dispatch + boot-scan RUNNING→CRASHED (~80 LOC); chỉ delegate DBOS queue nếu spike pass, AttemptStatus riêng + engine.retry() + max-1-live-attempt → domain lifecycle semantics (Q3 pre-seal retry); không lib encode đúng, decision-timeout sweeper → interval loop + persisted expires_at; expiry check idempotent nên không cần durable cron ngay, charge() record-then-raise + unaccounted journal → kernel ledger semantics, gắn event kind trong run_events, concurrency fix → WAL+busy_timeout config + bỏ _runs dual-truth; config không phải lib
