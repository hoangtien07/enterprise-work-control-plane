# EWCP Kernel — Lifecycle & Durability (kernel architect review)

> Nhánh review: `devin/1790931539-m1-intake` @ `cebe22d` (M-1 intake đã có FastAPI).
> Baseline: `pytest -q` = **118 passed** trên nhánh này (venv thiếu fastapi/openpyxl/pypdf —
> đã cài bổ sung để chạy; blueprint initialize cần cập nhật deps).
> Mọi defect cite `file:symbol`/`file:line`. Phần suy ra gắn [suy luận], phần chưa có
> bằng chứng gắn [giả định].

## 0. Verdict

Ontology đúng (TaskRequest root, TaskMode dial, evidence tiers — FROZEN-E hợp lệ).
Hardening M-0.5 thật, không phải "claimed unwired": executor-return sanitize, sealed-empty
reject, grant binding, budget fail-closed đều có pinning tests.

**Nhưng mảng lifecycle & durability — chính brief này — còn 5 lỗ hổng cấu trúc**, trong đó
có 1 acceptance criterion M-0.5 được tuyên bố đã đạt nhưng code **không** đạt:

1. **"Kill giữa run → WorkRun recoverable" là KHÔNG đúng.** `_persist` chỉ chạy ở
   terminal paths (`run.py:89,101` sau execute/throw, `run.py:132` trong close). Crash
   giữa `executor.execute` → **không row nào tồn tại** — run chưa từng tồn tại trong
   store; chỉ còn file input mồ côi trong `work_dir`. Không có test nào pin crash-mid-run
   (grep `kill|orphan|reconcil` trong tests = 0 hit liên quan).
   → Acceptance `DEVELOPMENT_STRATEGY.md:105` chưa được hiện thực.
2. **`AWAITING_APPROVAL` là dead state.** Enum tồn tại (`models.py:33`), 0 đường
   transition đi vào (grep toàn repo = 1 hit khai báo). Durable wait hiện là "run nằm
   yên ở CANDIDATE_COMPLETE" — persist được, nhưng không có request→pending→expire.
   `DecisionStatus.EXPIRED` (`models.py:134`) cũng dead — không `expires_at`, không
   sweeper → M8 "timeout mặc định từ chối" chưa hiện thực.
3. **Run bị reject = zombie vĩnh viễn.** `app.py:294-296` giữ CANDIDATE_COMPLETE sau
   reject; `app.py:277-283` cấm decision thứ 2; không có path nào cho run ra FAILED hay
   attempt mới → run kẹt forever. `test_decision_reject_does_not_verify` pin hành vi này
   như thiết kế hiện tại — thiết kế đúng ở "không approve unchanged", thiếu ở "không có
   lối thoát".
4. **Cross-tenant read hole.** `load_run`/`load_manifest`/`list_decisions`/`get_deliverable`
   nhận `workrun_id` trần, không tenant filter (`persistence.py:243`, `app.py:233-261`).
   Ai đoán/lấy được `workrun_id` tenant khác đọc được run + manifest + tải deliverable.
   `list_runs` partition đúng — nhưng direct fetch thì không.
5. **Grant bound vào `task_id`, không phải `workrun_id`.** `app.py:158-159` issue với
   `workrun_id=task.task_id`; `deterministic.py:43` check cùng `task.task_id`. Field
   gọi là workrun_id nhưng giá trị là task_id — hai WorkRun cùng một TaskRequest (retry
   = new WorkRun theo Q3) **share cùng grant identity**: grant của WorkRun cũ pass được
   check cho WorkRun mới [suy luận — vì binding string bằng nhau]. Và grant mint nằm ở
   API layer, không phải kernel/attempt issue như Q9 định hướng.

Thêm 3 defect nhỏ hơn nhưng thuộc scope brief: `registry.register(DETERMINISTIC, executor)`
bên trong POST handler (`app.py:219`) — shared registry mutate per-request → concurrent
intakes race, request A có thể dispatch executor của request B; `SqliteStore` composite
reads (`load_run` = 2 queries, `persistence.py:243-266`) không nằm trong lock/txn trên
connection dùng chung → đọc thấy intermediate state của write txn khi FastAPI threadpool
concurrent [suy luận từ cấu trúc; sqlite3.threadsafety=3 chỉ serialize statement-level];
`DeterministicExecutor` check `gateway.check` trần (`deterministic.py:38-44`), không
`write_guard` → keyed serialization (invariant 5) chưa chạm deterministic write-path —
vẫn opt-in.

## (a) IR tối thiểu của kernel — đủ/thiếu gì

### Inventory hiện tại + verdict

| Entity | File | Verdict |
|---|---|---|
| TaskRequest | models.py:45 | **Đủ.** tenant_id có (Q4). Không đụng. |
| WorkRun | models.py:73 | **Đủ shape.** Status private + terminal sticky đúng. Defect: `WorkRunEngine._runs` là in-memory list song song với store (`run.py:43,88,100`) → hai source of truth; recover() không nạp lại `_runs`. |
| Attempt | models.py:63 | **THIẾU SỨC — cần upgrade, không phải thêm.** Thiếu: `started_at/ended_at/error_class/strategy`; status share `TaskStatus` → attempt có thể mang `VERIFIED`/`AWAITING_APPROVAL` là run-level concepts (council D12 chưa fix); engine không có API tạo attempt #2 (`run()` luôn tạo WorkRun mới, `run.py:58-59`); `start_attempt` cho phép attempt mới khi đang RUNNING (D9 chưa fix — chỉ guard TERMINAL, `models.py:95`). |
| ExecutionReceipt | evidence.py:18 | **Sai cardinality.** `run.receipt` single slot (`models.py:86`) — attempt #2 sẽ overwrite/mất receipt attempt #1. Phải per-attempt (1:1) hoặc nằm trong Attempt. |
| Deliverable | models.py:121 | Đủ shape; thiếu `attempt_id` (deliverable của attempt nào) và bảng riêng — hiện JSON column trong workruns. |
| HumanDecision | models.py:152 | Có entity đúng hướng, **thiếu lifecycle**: không `requested_at/expires_at`; PENDING không bao giờ được tạo (API tạo thẳng DECIDED, `app.py:285-292`); EXPIRED dead; `decided_by` là free string. |
| VerificationManifest | evidence.py:56 | Đủ cho M-1; thiếu `verified_by`/principal và `spec_version` bind — manifest không chứng minh được nó seal theo version nào của contract. |
| SpendEntry | models.py:137 | Đủ; ledger persisted. |
| CapabilityGrant | gateway.py:44 | Đủ shape; issuance không được ghi lại (xem thiếu entity). |

### Entity còn thiếu (theo thứ tự giá trị)

1. **`RunEvent` — journal có type, ordered, persisted.** Đây là gap lớn nhất, không chỉ
   cho durability mà cho moat evidence: `ExecutionReceipt.events` hiện là `list[dict]`
   untyped, per-run, lưu dạng JSON blob trong 1 column (`persistence.py:147-159`). Không
   có record có cấu trúc của *kernel-observed transitions*: `attempt_started`,
   `step_finished`, `grant_issued`, `decision_requested/decided/expired`,
   `check_evaluated`, `sealed`, `crashed`. Audit hỏi "run này đã giữ quyền gì, ai duyệt,
   events theo thứ tự nào" hiện không trả lời được từ store.
   **Đề xuất:** table `run_events(workrun_id, seq, ts, kind, actor, payload_json)`,
   `PRIMARY KEY (workrun_id, seq)`; ghi **cùng transaction** với mọi state transition.
   Receipt trở thành *projection* của events thuộc một attempt — không còn là nguồn.
2. **`AttemptStatus` enum riêng** `{STARTED, RUNNING, CANDIDATE_COMPLETE, FAILED,
   CANCELLED, CRASHED}` — không VERIFIED/AWAITING (run-level). Cộng fields:
   `strategy, started_at, finished_at, error_class, lease_expires_at` (xem (b)).
3. **`ActorRef`/`Principal` `{kind: human|system|validator, id}`** — dùng cho
   `decided_by`, grant issuer, `manifest.verified_by`. Enterprise audit tối thiểu
   (council D14 — vẫn mở). `decided_by: str` free-text hiện không phân biệt được người/
   hệ thống/validator.
4. **Grant issuance record** — grant mint xong bay vào hư không; không gì chứng minh
   WorkRun X từng giữ scope Y. Không cần table riêng: một `grant_issued` RunEvent chứa
   scopes + expiry là đủ (journal trả lời luôn).
5. **`OutcomeSpec` v2 (executable contract)** — hiện `required_checks` là name-set
   (`outcome.py:17-23`): `close()` chỉ enforce *tên* check có mặt (`run.py:116-122`),
   **giá trị check vẫn do caller truyền** → caller fabricate `StateCheck("totals_match",
   PASS)` vẫn seal được [đây là phần D2 council fix còn dở]. Cần:
   `validators: dict[name, callable(ctx) -> StateCheck]`, `spec_version`,
   `required_scopes(ctx) -> set[(verb,resource)]`, `deliverable_roles`,
   `on_reject: Literal["fail","retry"]`. Registry bind *hàm*, không chỉ tên.
6. **`CorrectionRecord`** — khi M-1 correction capture land (strategy §3 M-1): mỗi sửa
   của kế toán = record vào EvidenceBundle. Chưa cần bây giờ; nhưng journal + bundle
   phải có chỗ chứa nó từ đầu (event kind `correction_recorded`).

## (b) Lifecycle model đề xuất

### State machine (run-level)

```
RECEIVED ──start_attempt──▶ RUNNING ──executor returns──▶ CANDIDATE_COMPLETE
   │                          │                              │      │
   │                          ├─throw/return FAILED────────▶ FAILED │
   │                          │ (sticky)                     │      │
   │                          └─return CANCELLED──────────▶ CANCELLED
   │                                                          │
   │                          ┌── request_decision ◀──────────┤      │
   │                          ▼                               │      │
   │                    AWAITING_APPROVAL ──decided=approve──▶│ close()
   │                          │                               │      │
   │                          ├─decided=reject──▶ FAILED("rejected")  │
   │                          │     hoặc new attempt nếu spec.on_reject=retry
   │                          └─expires_at hit──▶ FAILED("decision_expired") [M8]
   │                                                          ▼
   └────── (pre-seal retry: start_attempt từ CANDIDATE_COMPLETE) → RUNNING (attempt n+1)
                                                            VERIFIED (terminal)
```

Giữ nguyên: VERIFIED/FAILED/CANCELLED terminal & monotonic (Q3); VERIFIED chỉ từ
CANDIDATE_COMPLETE qua seal; EXPLORATORY không close được. **Thêm:**
- `AWAITING_APPROVAL` chỉ vào khi có ≥1 decision PENDING, và ra khi decision resolve/
  expire — không còn dead state. CANDIDATE_COMPLETE→AWAITING_APPROVAL→CANDIDATE_COMPLETE
  là transition hợp lệ duy nhất quay lui.
- Reject: không để zombie — `spec.on_reject` quyết (mặc định `fail`). Retry = attempt mới
  trên cùng run (pre-seal, Q3 cho phép), hoặc run FAILED → new WorkRun nếu outcome yêu
  cầu fresh.

### Attempt semantics (rules)

1. **Tối đa 1 live attempt per run.** `start_attempt` raise nếu tồn tại attempt status
   ∈ {STARTED, RUNNING} (fix D9). Attempt #2 chỉ tạo từ `CANDIDATE_COMPLETE` hoặc sau
   khi attempt trước CRASHED/FAILED.
2. **`engine.retry(run)` là API chính thức** (engine-side, không phải caller tự gọi
   `run.start_attempt()`): tạo attempt seq+1, persist attempt row trước dispatch, mint
   grant mới, tạo receipt mới. WorkRun giữ `attempts` history + receipt per attempt.
3. **Grant per-attempt, kernel-minted.** Engine mint từ `spec.required_scopes(ctx)`
   khi start attempt — bind `(workrun_id, attempt_seq)` trong token; TTL ngắn (vd.
   timeout của attempt) + renew khi retry; `grant_issued` event vào journal. Bỏ
   `DeterministicExecutor(grant=...)` constructor arg — grant đi qua execute ctx.
   Fix luôn conflation task_id/workrun_id ở §0.5.
4. **Crash recovery của attempt đang chạy.** Hai nửa:
   - **Record sớm:** insert workruns+attempts+`attempt_started` event **trước**
     dispatch (không phải persist cuối) → crash mid-run để lại RUNNING run có
     attempt RUNNING, không mất vết.
   - **Reconcile khi boot:** engine startup quét attempts ∈ {STARTED,RUNNING} với
     lease hết hạn/không có owner → `CRASHED` + event. Single-process deploy ⇒ mọi
     RUNNING attempt tại boot là orphan theo định nghĩa — reconciler trivially đúng.
     Multi-process sau này ⇒ lease heartbeat (`lease_expires_at` trên Attempt, gia
     hạn mỗi step) trước khi mark CRASHED [suy luận — defer heartbeat tới khi có
     multi-worker thật].
   - **Policy sau crash:** `spec.on_crash: fail|retry`. Retry chỉ an toàn khi steps
     idempotent → cần step-level idempotency (xem dưới). Mặc định `fail` — crash
     evidence nằm trong journal, không cần đoán.
5. **Step idempotency keys (tiền thân resume).** Journal ghi `step_started/step_finished`
   với `idempotency_key` (deterministic: `f"{workrun_id}:{attempt.seq}:{step.name}"`
   hoặc pack-declared). Retry/resume có thể skip step đã finished — cho invoice_recon
   hiện tại gần như free (CAS dedup + out_dir per run_id, `pipeline.py:63`); giá trị
   thật khi có external writes (S5). Đây là "durable execution nghèo" — đủ để S3 spike
   đo, không phải replay engine.
6. **Decision expiry (M8 hoàn chỉnh).** `request_decision(prompt, options, ttl_s)` →
   PENDING + `expires_at`; sweeper (thread nhẹ hoặc lazy-check khi load) expire →
   `DecisionStatus.EXPIRED` + run → FAILED("decision_expired") — default-deny có
   răng, không chỉ trên giấy.
7. **`complete()` signal chỉ nhận khi attempt còn sống** — signal sau khi attempt
   CRASHED/FAILED phải no-op + event `late_signal` (edge case retry race).

## (c) Durability: SqliteStore vs event-sourcing vs durable-execution engine

**Khuyến nghị: SQLite entities + append-only `run_events` journal — "event-sourced lite",
không full ES, không DE engine.** Lập luận:

| Phương án | Được | Mất | Verdict |
|---|---|---|---|
| **A. SQLite thuần (hiện tại)** | Đơn giản, đã có, on-prem zero-service | Crash mid-run mất hết; không audit trail ordered; attempt-level invisible | Giữ phần entity store, **không đủ một mình** |
| **B. Full event-sourcing** (state = replay của log) | Audit tuyệt đối; time-travel; receipt/bundle là projection thật | Event schema versioning + replay determinism + migration cost; over-engineered ở 1 outcome/tenant ít | **Không** — trap T3 (abstraction pushed); journal cho 80% lợi ích ở 20% cost |
| **C. DE engine** (Temporal/DBOS/Restate) | Resume/durable-timer chuẩn công nghiệp; industry map xếp durable execution là wave 2025 (`01_INDUSTRY_MAP.md:18`) | Temporal cần server cluster riêng + code determinism; DBOS/Restate cần Postgres — **đục thẳng constraint "chạy được trong môi trường khách, không external service bắt buộc"** (`AGENTS.md:19-21`); atlas DEFERRED→G3 (`03_DECISION_ATLAS.md:33`) | **Không bây giờ** — quyết lại tại G3 với S3 spike data; journal + reconciler là đúng 80% nhu cầu durable-wait/resume |
| **D. SQLite snapshot + journal (đề xuất)** | Crash forensics; audit ordered (grants/decisions/checks); resume qua step-markers; zero service mới; migration nhẹ (add 1 table + protocol methods) | Không replay được state (không cần — executor không phải deterministic-replay code) | **Chọn** |

Cụ thể:
- `run_events` ghi trong **cùng transaction** với transition tương ứng (SQLite `with
  conn:` đã cho atomicity — dùng lại pattern `persistence.py:215`). Entity tables vẫn
  là current-state; journal là lịch sử — đọc hiện trạng không replay.
- Persist **trước dispatch** (`attempt_started` + run row RECEIVED→RUNNING) — đây là
  fix trực tiếp cho acceptance "kill giữa run recoverable" hiện đang fail.
- `RunStore` **Protocol seam** (thay `store: SqliteStore` concrete ở `run.py:38`):
  `save_run/load_run/list_runs/save_manifest/.../append_event/list_events`. Postgres
  kéo ra khi multi-tenant consolidation thật — `DATABASE_URL` seam đã ghi trong
  strategy (M-0.5 item 3), giữ nguyên định hướng nhưng làm nó thành Protocol thay vì
  concrete type.
- SQLite operability cho 1→N tenant: bật WAL (concurrent readers + single writer),
  `busy_timeout`; một DB chung có `tenant_id` column (đã partition đúng) **hoặc** một
  file DB per tenant (align CAS `root/<tenant>/`) — đề xuất per-tenant file khi managed
  deploy vì backup/handover per khách sạch hơn [suy luận — trade-off: nhiều file handle,
  nhưng N nhỏ ở MVP].
- Scale claim: SQLite single-writer đủ cho workload "vài nghìn hóa đơn/batch, vài
  phút/run" của spec 001 — nhưng đây là [giả định chưa đo]; **S3 spike phải đo**:
  throughput concurrent runs, kill-mid-run recovery rate, pending-decision survival
  qua restart, duplicate side-effect count. Falsifier của phương án D: S3 cho thấy
  journal+reconciler không đủ (mất side-effect kép, hoặc durable timer phức tạp vượt
  tự viết) → lúc đó DE engine thành justified và journal schema vẫn tái dùng được làm
  history table.
- Sửa 2 defect store hiện tại khi đụng: composite read atomicity (load_run 2-query nằm
  ngoài lock trên shared connection) — wrap đọc trong `self._lock` hoặc single query
  join; và bỏ `_runs` in-memory list của engine (store là source of truth duy nhất).

## (d) Ranh giới kernel ↔ domain pack ↔ API — contract chính xác

### Contract đề xuất

```
kernel (src/ewcp/kernel/) — export, không import gì ngoài kernel
├─ models: TaskRequest, WorkRun, Attempt, AttemptStatus, Deliverable,
│          HumanDecision(+expires_at), SpendEntry, ActorRef
├─ evidence: RunEvent, ExecutionReceipt(view), EvidenceBundle, StateCheck,
│            VerificationManifest(+verified_by,spec_version)
├─ gateway: CapabilityGrant, GrantIssuer, CapabilityGateway, KeyedWriteLocks
├─ outcome: OutcomeSpec v2 {type, version, required_checks,
│          validators{name→fn}, required_scopes(ctx), deliverable_roles,
│          on_reject, on_crash}, OutcomeRegistry
├─ strategy: ExecutionStrategy, Executor Protocol, ExecutorRegistry
├─ run: WorkRunEngine {run, retry, close, request_decision, decide,
│        recover, reconcile_on_boot}
└─ persistence: RunStore Protocol, SqliteStore, FileCAS

domain pack (src/ewcp/outcomes/<pack>/) — import kernel, không import api/runtime
  phải cung cấp:
    SPEC: OutcomeSpec v2
    steps/executor factory: build(task, ctx: RunContext) -> Executor
    validators: {check_name -> fn(ctx) -> StateCheck}   # kernel tự gọi lúc close
    required_scopes(ctx) -> {(verb, resource)}          # kernel mint grant
    RunContext: {workrun_id, task_id, tenant_id, work_dir, input_refs}
               — do caller/api persist, pack không tự suy ra từ URI

api (src/ewcp/api/) — transport only
    được: parse upload/JSON → file + TaskRequest; persist input + RunContext;
          map KernelError → HTTP; tenant-scoping mọi read
    không được: mint grant (kernel mint từ spec); build StateCheck bằng tay
          (kernel lấy validators từ registry); chứa domain strings ("recon-*")
```

### Vi phạm ranh giới hiện tại cần sửa

1. **API mint grant + tính scopes từ pipeline internals** (`app.py:157-166`) — scopes
   phải do pack khai báo qua `required_scopes`, kernel mint khi start attempt.
2. **API build checks bằng tay** (`app.py:304-310`: `build_checks(...)` + append
   `_approval_check`) → caller có thể seal manifest bằng check fabricate miễn đủ tên
   (kể cả ai đó viết endpoint khác quên gọi spec.build_checks). Fix: `engine.close(run)`
   **không nhận checks** — kernel tự invoke `spec.validators` trên RunContext; human
   approval là kernel check (`human_approval` → kernel, không phải `api:decision:v1`).
   GOVERNED_WORKFLOW hiện close với checks tự do (`run.py:116` chỉ check khi
   GOVERNED_OUTCOME) — cần quyết: workflow không có spec thì verify cái gì?
   [OPEN — đưa vào atlas: hoặc GOVERNED_WORKFLOW có WorkflowDefinition với
   required_checks riêng, hoặc close() chỉ cho GOVERNED_OUTCOME.]
3. **Cross-tenant reads** — mọi endpoint load-by-id phải check `run.task.tenant_id ==
   caller tenant` (tham số `tenant_id` trên mọi read path, hoặc `load_run(wr, tenant)`).
   Kernel enforce ở store level: `load_run(workrun_id, tenant_id)`.
4. **`_rebuild_pipeline` mò deliverable URI** (`app.py:144-151`) — pack layout lộ vào
   API; RunContext persist ở intake sẽ xóa đoạn guess này.
5. **Shared ExecutorRegistry race** (`app.py:219`) — register executor per-request vào
   registry chung. Fix nhẹ: dispatch nhận factory map `strategy -> fn(ctx)->Executor`
   hoặc ExecutorRegistry per-request (build executor từ ctx ngay tại dispatch).
6. **`_approval_check` ở API** (`app.py:90-114`) — binding decision→StateCheck là
   kernel evidence logic; move vào kernel (close tự bind DECIDED decisions của run).
7. **Kernel import direction** đã đúng và có test (`test_kernel_does_not_import_runtime`);
   giữ + mở rộng: pack cũng không được import `ewcp.api`/`ewcp.runtime` (thêm
   import-boundary test tương tự cho outcomes→kernel-only).

## (e) Thứ tự build M-1→M-3 cho phần lõi

### M-1 (hoàn thiện intake branch đang chạy — kernel trước, API sau)

| # | Việc | Fix gì | DoD pin |
|---|---|---|---|
| 1 | `run_events` journal + persist-trước-dispatch + `reconcile_on_boot` | crash-mid-run mất vết (acceptance fail); audit trail | test: kill giữa execute (subprocess) → restart → run RUNNING + attempt CRASHED; journal ordered |
| 2 | Attempt upgrade: `AttemptStatus` riêng, fields, receipt per-attempt, `engine.retry`, 1-live-attempt guard | D9/D12; cardinality receipt; retry path | test: retry từ CANDIDATE → seq2 + receipt riêng; start_attempt khi RUNNING → raise |
| 3 | Grant per-attempt kernel-minted từ `required_scopes`; fix task_id binding; `grant_issued` event | §0.5; Q9 đúng nghĩa | test: grant wr-A reject ở wr-B cùng task; grant expiry per attempt |
| 4 | Decision lifecycle: `request_decision` → PENDING + AWAITING_APPROVAL + `expires_at` + sweeper + reject→FAILED/retry per spec | dead states, zombie runs, M8 | test: expire → run FAILED; reject → FAILED (default); no zombie |
| 5 | `OutcomeSpec` v2: validators callable + kernel-side `close()` không nhận checks + approval-check vào kernel + `spec_version` vào manifest | fabrication hole; boundary | test: close tự chạy validators; fake PASS check không inject được; manifest bind spec_version |
| 6 | Tenant-scoped reads + registry race + `_runs` removal + read atomicity + WAL | cross-tenant hole, race, dual truth | test: load_run sai tenant → deny; concurrent POSTs không swap pipeline |
| 7 | `RunContext` persisted (input_refs, work_dir) thay `_rebuild_pipeline` mò URI | boundary leak | test: restart → decide approve không cần pipeline in-memory |

### M-2 (LLM_STEP — đúng strategy 5-điều-kiện)

- Capsule fields trên Attempt/journal: `model_id, prompt_version, candidate_set_hash`
  (invariant 6) — journal kinds `llm_call_requested/completed` mang usage + cost.
- Virtual key per WorkRun→attempt; `BudgetGuard` per-attempt roll-up vào run ledger
  (ledger đã persisted — chỉ cần attempt scope trong SpendEntry).
- Step `idempotency_key` enforcement khi retry LLM_STEP (model call không idempotent →
  journal dedup key quyết định re-call hay reuse).
- Model→price registry (routing input cho S6).
- **Không** build manifest v2/judge — sau S5+S7 (atlas DEFERRED).

### M-3 (post-gates, chỉ phần lõi)

- Chạy S3 spike trên journal+reconciler → quyết G3: nếu đủ → giữ phương án D, substrate
  vẫn DEFERRED (kết quả tốt theo thesis kill-condition §"Foundation chưa được chọn");
  nếu không → DE engine có evidence, journal làm history cho nó.
- G2 gateway v2 (attenuation, issuer ngoài kernel) sau S5 capability schema.
- `CorrectionRecord` first-class khi invoice correction capture land.
- Multi-writer/multi-process lease heartbeat chỉ khi deployment thật cần >1 worker.

## Phản biện với thiết kế hiện có (không tâng bốc)

- **Persist-at-end là lựa chọn sai cơ bản cho durability claim** — store được bán như
  "recoverable sau restart" nhưng chỉ recover được run đã kết thúc. Đây là loại lỗi
  tệ nhất: test suite xanh nhưng promise đỏ.
- **`close(run, checks)` vẫn là honor-system** ở tầng giá trị check — registry bind
  tên chứ không bind hàm; một verifier "độc lập" mà input do caller cho vẫn là
  self-report có niêm phong. Invariant 3 mới thỏa một nửa.
- **Hai entity "đã có" thực ra là shell rỗng nửa chừng**: `AWAITING_APPROVAL` và
  `DecisionStatus.EXPIRED` tồn tại để doc nói "durable wait có thiết kế" nhưng không
  code path nào chạm. Pattern này đúng bệnh council chỉ ra ("claimed, unwired") —
  và nó tái xuất hiện ngay trong chính phần fix. Rule: không thêm enum/state không
  có producer.
- Điểm làm **đúng** đáng ghi nhận: executor-sanitize + terminal-sticky + grant binding
  + fail-closed budget đều có pinning tests chạy được (verify trực tiếp, 118 pass);
  `_rebuild_pipeline` tuy hack URI nhưng chứng tỏ durable-wait qua restart đã chạy được
  ở mức tối thiểu — journal sẽ formalize thứ đang chạy tay.
