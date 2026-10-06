# Spec 005 — Foundation Agent slice: general-agent fallback + AcceptanceContract per-run

Status: DRAFT — vertical slice đầu tiên của execution architecture mới.
Parent docs: `docs/reviews/exec-agent-council-2026-10/01-repo-review.md`
(G4 verdict: KEEP control plane, REOPEN execution architecture — 6 primitive
thiếu), `02-frontier-agent-research.md` (harness/environment/product split,
DONE definition), `docs/strategy/DEVELOPMENT_STRATEGY.md` (roadmap).
Founder chốt (session prompt, 2026-10-06): general agent fallback **reuse
deer-flow harness** trong `ewcp-product` (`backend/packages/harness/` +
`backend/app/gateway/` + `extensions/ewcp-packs/`), sandbox =
subprocess + workspace + netpolicy + rlimits, AcceptanceContract per-run.

Spec này đủ chi tiết để một worker code không cần hỏi thêm. Mọi tham chiếu
code ghi kèm file + ký hiệu thật; claim ngoài repo gắn nhãn
[suy luận]/[giả định] theo AGENTS.md.

## 0. TL;DR — quyết định đã chốt trong spec này

| # | Chủ đề | Quyết định |
|---|--------|-----------|
| D1 | Lane mới | `outcome_type="general"` (tên reserved, mode GOVERNED_OUTCOME). Không thêm TaskMode. |
| D2 | Harness entry | `DeerFlowClient` embedded, sync, trong cùng process gateway (kernel đã mount in-process qua `EwcpKernelService`). Không đi qua HTTP gateway run API. |
| D3 | Thread ↔ run | `thread_id = "ewcp-" + workrun_id`; `user_id = "ewcp-" + tenant_id`. 1 WorkRun = 1 deer-flow thread; mỗi attempt = 1 turn `client.stream()`. |
| D4 | Kernel↔agent protocol | File protocol trong `ewcp/` control dir của workspace: `outbox/*.json` (model→kernel), `inbox/*.json` (kernel→model), `state.json`, `contract.json`. Không custom tool injection trong v1. |
| D5 | Sandbox | `EwcpSandboxProvider` (subclass `LocalSandboxProvider`) — EWCP thread → `unshare -Urn` netns deny-all + `ulimit` wrapper + env whitelist; thread thường → delegate LocalSandbox nguyên trạng. |
| D6 | Network policy | v1 = **hard deny-all** qua `unshare --user --map-root-user --net` (đã probe trên VM: unprivileged userns bật). Khi userns không khả dụng → soft mode: egress proxy env injection + allowlist rỗng, gắn cờ `sandbox_net="soft"` trong run view. Không iptables (cần NET_ADMIN), không chỉ-env-only khi hard path tồn tại. |
| D7 | CapabilityCatalog | Registry in-process (`CapabilityRegistry`, mirror OutcomeRegistry pattern) → materialize thành `ewcp/catalog.json` (metadata) + `ewcp/capabilities/<name>.md` (lazy doc). Progressive disclosure = filesystem, không tool mới. |
| D8 | AcceptanceContract | Agent đề xuất qua `outbox` envelope → kernel validate schema cứng → `HumanDecision(kind="contract_approval")` → human approve → kernel bind `contract_hash` → execute. Kernel validator verify (không honor-system). |
| D9 | Manifest binding | Contract file harvest thành deliverable `kind="contract"` + binding check `acceptance_contract_bound` có `evidence_hash=contract_hash` → `manifest_hash` cover cả hai. Schema manifest không đổi. |
| D10 | Grants | Lane general mint grant cố định `{(exec|write, workspace), (read, *), (invoke, capability)}` bound `workrun_id` (sửa luôn lỗi grant gắn `task.task_id` council đã flag — lane mới grant đúng run id). |
| D11 | Pack invoke | `invoke_capability` envelope định nghĩa đủ schema nhưng **disabled trong v1** — kernel trả typed error `invoke_deferred`; agent gợi ý user chạy governed lane. Sub-run governed nested = slice 2. **Done M-EA2**: sub-run governed spawn in-process qua `CapabilityInvoker` (`foundation/invoke.py`), dedup sha256 payload, inbox `{status,run_view,manifest_hash?,deliverable_refs}`. |

## 1. Demo task (golden path — task KHÔNG có pack)

### 1.1. Kịch bản

Intent (tiếng Việt tự do, không match pack nào):

> "Trong workspace có 30 file tôi vừa gửi: 28 file xlsx báo cáo chi nhánh
> tháng 9, 1 master workbook tổng hợp, và 1 CSV tổng chi. Đọc hết, tìm các
> dòng chi nhánh không khớp với master, sửa master workbook cho khớp, xuất
> báo cáo mismatch và file master đã sửa."

Fixture (buildable bởi worker, không cần data khách): `28` file
`branch-<NN>.xlsx` (sheet `rows`: `sku, qty, amount`), `master.xlsx`
(sheet `consolidated`: `branch, sku, qty, amount` — cố ý 3 dòng lệch),
`totals.csv` (`branch,total`). Worker generate bằng script trong
`tests/fixtures/general_demo/` (deterministic seed, ghi sha256 của
generator output vào fixture README — theo evidence rule).

### 1.2. Luồng expected

1. `POST /tasks` (multipart, 30 file) → router trả `outcome_type=None`
   → **fallback lane**: `TaskRequest(mode=GOVERNED_OUTCOME,
   outcome_type="general")`.
2. Attempt 1 (PLAN): agent đọc `catalog.json` + liệt kê `uploads/`,
   viết `state.json` (goal/plan) + `outbox/001-propose_contract.json`.
   Kernel drain → validate → post `HumanDecision(kind="contract_approval")`
   → run `AWAITING_INPUT`.
3. User thấy contract draft (UI render `decision.prompt` — VN text có sẵn)
   → chọn `approve_contract` → run resume.
4. Attempt 2 (EXECUTE): agent chạy bash/python trong sandbox
   (`cwd=/mnt/user-data/workspace`, net deny-all, rlimits), đọc 28 file,
   tìm 3 mismatch, ghi `outputs/corrected-master.xlsx` +
   `outputs/mismatch-report.md`, cập nhật `state.json`, ghi
   `outbox/002-declare_done.json` với 2 deliverable paths → kernel harvest
   → `CANDIDATE_COMPLETE`.
5. User `approve` (decision endpoint hiện có) → kernel checks engine
   evaluate contract → `engine.close(run, checks)` → manifest sealed →
   `VERIFIED`.
6. `GET /verify/{manifest_hash}` trả manifest; `POST /verify` upload
   lại `corrected-master.xlsx` sửa 1 byte → FAIL (đã có sẵn, không đổi).

### 1.3. Contract agent sẽ đề xuất (ví dụ)

```json
{
  "type": "propose_contract",
  "id": "001-propose_contract",
  "payload": {
    "criteria": [
      {"id": "c1", "kind": "file_exists", "params": {"path": "outputs/corrected-master.xlsx"}},
      {"id": "c2", "kind": "file_opens",  "params": {"path": "outputs/corrected-master.xlsx", "kind": "xlsx"}},
      {"id": "c3", "kind": "totals_reconcile", "params": {
        "file": "outputs/corrected-master.xlsx", "sheet": "consolidated",
        "column": "amount", "group_by": "branch",
        "expected_file": "uploads/totals.csv", "expected_column": "total",
        "tolerance": 0.01}},
      {"id": "c4", "kind": "file_exists", "params": {"path": "outputs/mismatch-report.md"}},
      {"id": "c5", "kind": "human_approval", "params": {}}
    ]
  }
}
```

## 2. Execution path end-to-end

### 2.1. Call graph (kernel → extension → harness)

```
POST /tasks (multipart intent + files)
└─ api/app.py create_task()                          [src/ewcp/api/app.py:1826]
   ├─ route_intent(intent, outcomes, llm=..., guard=...)   [runtime/router.py]
   │    └─ RouterResult(outcome_type=None)          — LLM/keyword không match
   ├─ _record_clarify(tenant, intent, via)          — GIỮ: demand telemetry
   │    [app.py:477; store.save_clarify_intake đã có — persistence.py:878]
   ├─ NEW: nếu foundation_port is None (kernel standalone)
   │    → trả {"status": "clarify", ..., "assist_available": false} (như cũ)
   ├─ NEW: foundation_port có →
   │    uploads = await _collect_uploads(request)   — reuse
   │    ctx = {"thread_id": "", "intent": intent, "router_via": routed.via,
   │           "general": {"phase": "plan"}}
   │    task = TaskRequest(mode=GOVERNED_OUTCOME, outcome_type="general",
   │                        tenant_id=tenant, context=ctx)
   │    (bỏ qua _validate_context — general spec context_schema=())
   │    run = WorkRun(task) + idempotency claim     — reuse nguyên vẹn
   │    _write_uploads(task.task_id, uploads)       — reuse → work/<tid>/input/
   │    run, _ = run_in_threadpool(_sync_execute_general, task, run.workrun_id)
   │    _post_run_decisions(run, pipeline=None)     — see §2.4
   │    return run view (status AWAITING_INPUT sau PLAN attempt)
   │
   └─ _sync_execute_general(task, workrun_id)        [NEW, cạnh _sync_execute]
        pipeline = None  (general lane không có pipeline)
        req_engine = _engine_for_general(task)     — NEW, không qua _pipeline_for
        req_engine.run(task, ExecutionStrategy.FOUNDATION_AGENT,
                       workrun_id=workrun_id)
          └─ WorkRunEngine.run()                    [kernel/run.py]
             ├─ task.mode == GOVERNED_OUTCOME
             │    → _require_outcome("general")     — PATCH: trả
             │      GeneralOutcomeView thay vì registry lookup (§2.3)
             ├─ run.start_attempt() → executor = _registry.dispatch(FOUNDATION_AGENT)
             │    → FoundationAgentExecutor.execute(task, candidate_complete)
             │       [src/ewcp/foundation/executor.py — NEW]
             │       └─ DeerFlowPort.turn(...)      [src/ewcp/foundation/port.py]
             │            └─ ewcp_packs.DeerFlowPortImpl (product repo)
             │                 └─ DeerFlowClient.stream(message, thread_id)
             │                      [harness deerflow/client.py]
             └─ status sanitize + _persist(run)
```

Thứ tự lần lượt trong executor (mỗi attempt = 1 turn):

- **Attempt 1 — PLAN** (`store.load_approved_contract(run_id)` absent →
  phase=plan): stage inputs (`ws.stage_inputs`, §3), materialize catalog (§5),
  gọi `port.turn(plan_prompt)` → drain outbox (§2.5) → nếu có
  `propose_contract` hợp lệ: lưu contract draft + post
  `HumanDecision(kind="contract_approval")` → `return TaskStatus.AWAITING_INPUT`.
  Nếu agent không propose hợp lệ trong attempt 1 → kernel auto-draft contract
  tối thiểu (`file_exists` cho mọi path agent đã khai trong deliverables
  preview, cộng `human_approval`) và vẫn post decision — **không có contract
  approved thì không execute** (fail-closed).
- **Attempt ≥2 — EXECUTE**: `port.turn(execute_prompt)` → drain outbox:
  `declare_done` → harvest deliverables → `candidate_complete(deliverables)`
  → `return CANDIDATE_COMPLETE`. `ask_human` → `HumanDecision(kind=...)`
  → `AWAITING_INPUT`. Hết turn mà không `declare_done` → nếu
  `state.json` có `blockers` → `AWAITING_INPUT` + decision generic;
  nếu không → một continuation attempt nữa (resume prompt "tiếp tục"),
  tối đa `max_attempts`.
- **Resume paths hiện có** (`supply_inputs`, `decide` với `await_input`)
  → `_sync_resume_general(run)` = `_sync_resume` nhưng bỏ `_pipeline_for`
  và dùng strategy FOUNDATION_AGENT; trước turn mới kernel re-stage
  inputs vào workspace uploads (§3).

### 2.2. Reserved outcome_type + registry guard

- `src/ewcp/kernel/outcome.py`: thêm `GENERAL_OUTCOME_TYPE = "general"`.
- `OutcomeRegistry.register` raise `KernelError` nếu `spec.outcome_type`
  ∈ `{GENERAL_OUTCOME_TYPE}` hoặc bắt đầu bằng `"__"` — pack không bao giờ
  chiếm lane general.
- `WorkRunEngine._require_outcome` (run.py:269): khi
  `outcome_type == GENERAL_OUTCOME_TYPE` → bỏ registry lookup, trả
  `build_general_spec(self._store, workrun_id)` (§2.3). Hai call site:
  `run()` line 68 (boundary check — spec trả `required_checks=()` khi chưa
  có contract) và `close()` line 183 (spec đọc contract persisted →
  `required_checks` = required criterion ids).

### 2.3. GeneralOutcomeView — spec tổng hợp per-run

`src/ewcp/foundation/spec.py`:

```python
def build_general_spec(store, workrun_id) -> OutcomeSpec:
    contract = store.load_approved_contract(workrun_id)  # None nếu chưa bind
    return OutcomeSpec(
        outcome_type=GENERAL_OUTCOME_TYPE,
        description="general agent task — per-run contract",
        requires_inputs=(),
        route=None,                       # không router-match bao giờ
        required_context=(),
        context_schema=(),
        intent_template="",
        pipeline_factory=None,            # FOUNDATION_AGENT executor không dùng
        ask_back=None,                    # ask-back tự xử lý qua outbox drain
        exclusion_context=None,
        reset_context_keys=(),
        correction_prompt="Contract/run bị yêu cầu sửa — mô tả lại phần cần đổi.",
        build_checks=lambda canonicals, result, deliverables, ctx:
            CHECKS_ENGINE.evaluate(contract, ctx),   # §8
        summarize=lambda _p: {
            "contract_hash": contract.contract_hash if contract else None,
            "thread_id": f"ewcp-{workrun_id}",
        },
        result_basename="general-result",
        required_checks=tuple(
            c.id for c in (contract.criteria if contract else ()) if c.required
        ),
    )
```

Field list chính xác theo `OutcomeSpec` hiện hữu (kernel/outcome.py) —
worker đối chiếu `__post_init__` validation khi implement. Quan trọng:
đây là **duck-type bằng instance thật của OutcomeSpec** — `close()` và
`decide()` không cần biết run là general hay pack; mọi nhánh trong app.py
gọi `outcomes.get(run.task.outcome_type)` cho run general đều đổi qua
helper `_spec_view(run)` (§2.4).

### 2.4. Patch points trong `api/app.py`

| Site | Line ~ | Thay đổi |
|------|--------|----------|
| `create_task` clarify branch | 1892 | fallback → general lane (§2.1) |
| `_sync_execute_general`, `_sync_resume_general` | 891/917 | NEW: nhánh bỏ `_pipeline_for`, strategy FOUNDATION_AGENT |
| `_spec_view(run)` | NEW | `outcomes.get(t)` nếu `t != "general"` else `build_general_spec(store, run.workrun_id)` |
| `_post_run_decisions` | 941 | `spec = _spec_view(run)` thay `outcomes.get(...)` |
| `decide()` | 1494 | `spec = _spec_view(run)`; thêm action `"approve_contract"` (§7.4) — `DecisionOption.action` là closed kernel vocabulary, đây là extension có chủ đích: ghi trong PR + ADR strategy |
| `_engine_for(task, pipeline)` | 838 | giữ nguyên cho packs; NEW `_engine_for_general(task)` — `pipeline.steps()` không gọi được (không pipeline): `ExecutorRegistry().register(FOUNDATION_AGENT, FoundationAgentExecutor(deps, grant=_grant_general(run/task)))` + `WorkRunEngine(req_registry, outcomes=outcomes, store=store)` |
| `supply_inputs` | 2035 | nhánh `_sync_resume_general` khi `run.task.outcome_type=="general"`; sau resume kernel re-stage `input/` → `uploads/` |
| `_grant(task, steps)` | 1099 | giữ nguyên; NEW `_grant_general(run)` theo §10.4 (bound `run.workrun_id`) |
| `_run_view` | — | expose `run.context["general"]` nguyên trạng (đã cover — context serialize sẵn); gắn `sandbox_net` flag |

Email intake (`intake_email`, line ~2067) và `/outcomes/{type}/run`
(line 1171) **không** đổi trong v1 — email reuse router path nhưng
general fallback chỉ từ `POST /tasks` (giới hạn scope).

### 2.5. Outbox envelope — kênh model→kernel duy nhất

`{workspace}/ewcp/outbox/<NNN>-<type>.json`:

```json
{"id": "<NNN>-<type>", "type": "propose_contract|ask_human|invoke_capability|declare_done", "payload": {...}}
```

Kernel drain FIFO tại cuối mỗi turn (`foundation/outbox.py`):

- Schema validate từng envelope (jsonschema-lite hand-rolled, strict —
  invariant 6: model output = JSON conform schema cứng). Envelope hỏng →
  receipt event `{"type": "outbox_rejected", "id": ..., "reason": ...}` +
  ghi vào inbox `{"error": ...}` để model tự sửa turn sau.
- `declare_done.payload.deliverables`: `[{"path": "outputs/x.xlsx",
  "kind": "report"|"workbook"|"contract"|"other", "label": str}]` —
  path canonicalize + confine dưới `outputs/` (reject `..`, absolute —
  reuse `_canonical_resource` semantics từ kernel/gateway.py).
- `ask_human.payload`: `{kind: "missing_input"|"option_choice"|"anomaly_confirm",
  prompt: str, options?: [{id,label}], input_req?: {name,accept,label_vn}}` →
  kernel map sang `HumanDecision` tương ứng (options → `DecisionOption`
  action="await_input" cho missing_input; record-only cho xác nhận).
- `invoke_capability`: v1 trả `inbox/<id>.json = {"error": "invoke_deferred",
  "suggest": "pack <name> tồn tại — chạy governed lane"}` (D11).
  **M-EA2**: execution thật — spawn governed sub-run in-process (TaskRequest
  GOVERNED_OUTCOME, staged inputs từ workspace parent, idem-key
  sha256(parent,cap,seq,payload)); inbox nhận `{capability,status,run_view,
  manifest_hash?,deliverable_refs}` — pending (candidate/awaiting) = chờ
  người duyệt/nhập trên sub-run, escalate qua `ask_human`; invoke lại cùng
  payload = poll, không dup. Thiếu scope `(invoke,capability)` → deny
  fail-closed.
- Mọi request file sau khi xử lý move sang `ewcp/outbox/done/` (không xóa —
  audit trail trong workspace snapshot).

`FoundationPort` protocol (`src/ewcp/foundation/port.py`):

```python
@dataclass
class TurnResult:
    final_text: str
    usage: dict            # {"input_tokens": int, "output_tokens": int}
    stop_reason: str       # "end" | "timeout" | "error:<cls>"

class FoundationPort(Protocol):
    def turn(self, *, thread_id: str, user_id: str, message: str,
             workspace: Path, model: str | None,
             timeout_s: float) -> TurnResult: ...
    def upload_files(self, *, thread_id: str, user_id: str,
                     files: list[Path]) -> None: ...
    def abort(self, *, thread_id: str) -> None: ...
```

Implementation `DeerFlowPortImpl` sống ở **product repo**
(`extensions/ewcp-packs/ewcp_packs/foundation_port.py`): wrap
`DeerFlowClient` — `turn` = consume `client.stream(message, thread_id,
user_id=..., is_internal=True, non_interactive=True, disable_clarification=True)`
đến hết, gom text từ `messages-tuple` events, usage từ `end` event;
timeout → đóng generator (sync generator → `gen.close()` đủ, thread
consumed trong `run_in_threadpool`). [giả định] `non_interactive` được
harness honor cho internal caller (AGENTS backend: "non_interactive,
disable_clarification … honored only for internally-authenticated
callers") — worker verify khi wire `client.py:991` context kwargs.

Kernel config surface (`create_app` gain `foundation_port=None`,
`foundation_cfg: FoundationConfig | None = None`):

```python
@dataclass(frozen=True)
class FoundationConfig:
    model: str | None = None            # tên model trong gateway config
    max_attempts: int = 8
    turn_timeout_s: float = 600.0
    run_budget_s: float = 3600.0
    net_mode: str = "deny_all"          # "deny_all" | "allowlist" (v1 chỉ deny_all)
    net_allowlist: tuple[str, ...] = ()
    cmd_timeout_s: float = 120.0
    rlimits: dict = field(default_factory=lambda: {
        "cpu_s": 120, "as_bytes": 2 << 30, "fsize_bytes": 256 << 20,
        "nofile": 256, "nproc": 128})
    token_usd_per_mtok: float = 0.0     # ledger pricing — 0 = ghi tokens, không giá
```

## 3. Workspace primitive

### 3.1. Vị trí vật lý

Canonical workspace = **deer-flow thread user-data dir**:

```
{DEER_FLOW_HOME}/users/ewcp-{tenant_id}/threads/ewcp-{workrun_id}/user-data/
  workspace/          # /mnt/user-data/workspace  — mutable scratch (agent rw)
    ewcp/             # kernel control channel (kernel ghi, agent đọc/ghi theo contract)
      catalog.json            # capability index — kernel ghi mỗi attempt
      capabilities/<name>.md  # lazy docs — kernel ghi mỗi attempt
      state.json              # TaskState — AGENT ghi, kernel validate
      checkpoints/<seq>.json  # TaskState snapshot — kernel ghi ở mỗi attempt boundary
      contract.json           # contract approved — kernel ghi sau approve
      outbox/<NNN>-<type>.json    # model → kernel (agent ghi)
      outbox/done/            # đã xử lý (kernel move)
      inbox/<id>.json             # kernel → model (kernel ghi)
      plan_prompt.md          # message kernel gửi turn này (audit)
  uploads/            # /mnt/user-data/uploads — task inputs, kernel stage
  outputs/            # /mnt/user-data/outputs — candidate deliverables
```

Kernel-side (đã có sẵn):

```
{work_dir}/<task_id>/
  input/                    # uploads gốc (đã có — _write_uploads)
  out/<run_id>/             # DeliverableVersion — sealed copies (đã có pattern)
```

Rationale pin canonical vào deer-flow dir thay vì kernel dir: (a) tránh
symlink/bind-mount trong sandbox wrapper; (b) `LocalSandbox` path mappings
đã làm `/mnt/user-data/*` ↔ host dir này — reuse nguyên vẹn; (c) mọi
tool của harness (bash/ls/read/write) hoạt động đúng không cần chỉnh.
[suy luận] trade-off: workspace nằm ngoài `work/<task_id>/` nên retention
sweep hiện có không quét — spec ghi NOTE: cleanup thread dirs là job
riêng (slice 2), v1 document manual path.

### 3.2. `Workspace` facade (`src/ewcp/workspace/primitive.py`)

```python
@dataclass(frozen=True)
class Workspace:
    root: Path                    # user-data dir
    task_id: str; workrun_id: str
    @property ws(self) -> Path      # root/"workspace"
    @property ewcp(self) -> Path    # ws/"ewcp"
    @property uploads(self) -> Path # root/"uploads"
    @property outputs(self) -> Path # root/"outputs"
    def resolve(rel: str, *, under: Path) -> Path   # canonicalize + confine
    def stage_inputs(self, input_dir: Path) -> list[str]
    def harvest_outputs(self, declared: list[dict], out_dir: Path) -> list[Deliverable]
    def drain_outbox(self) -> list[Envelope]
    def write_inbox(self, id_: str, payload: dict) -> None
    def checkpoint(self, seq: int) -> None          # state.json → checkpoints/<seq>.json
    def read_state(self) -> TaskState               # validate schema §6
```

- `stage_inputs`: copy (hardlink khi cùng fs) `work/<task_id>/input/*` →
  `uploads/`; gọi lại ở mỗi resume để input mới nạp. Idempotent theo
  `{name: sha256}` manifest `ewcp/.inputs.json`.
- `harvest_outputs`: mỗi declared path → `resolve(under=outputs)` →
  sha256 → copy vào `work/<task_id>/out/<run_id>/<name>` →
  `Deliverable(deliverable_id=slug(path), sha256, kind, uri=str(out_path))`.
  `contract.json` auto-thêm `kind="contract"` (D9).
- `resolve`: `Path.resolve()` + `is_relative_to(under)` — reject symlink
  ra ngoài, `..`, absolute (cùng discipline `_canonical_resource`).

### 3.3. Mutable Workspace vs immutable DeliverableVersion

- Workspace mutable suốt run (agent rw `workspace/`+`outputs/`; kernel rw
  `ewcp/` trừ `state.json`/outbox là của agent).
- `DeliverableVersion` = bản copy trong `out/<run_id>/` tạo lúc
  `declare_done` — immutable (sha256-keyed, manifest seal). Agent ghi lại
  `outputs/` sau harvest **không** đổi bản sealed — `request_changes` →
  attempt mới → `resume()` clear `run.deliverables` (run.py hiện hữu) →
  harvest lại từ outputs hiện tại. Lineage: `attempt.seq` trong
  `deliverable_id` (`f"{slug}-a{seq}"`) khắc phục mất lineage council
  đã flag (resume clears deliverables — bản sealed cũ vẫn nằm trên disk
  theo `out/<run_id>/a<seq>-*/`).

## 4. Sandbox spec

### 4.1. Provider + mechanism

`EwcpSandboxProvider` (`src/ewcp/sandbox/provider.py`) subclass
`LocalSandboxProvider` (harness `sandbox/local/`): `get_sandbox(spec)` →
`EwcpSandbox` khi `spec.user` bắt đầu `"ewcp-"`, else delegate stock
`LocalSandbox` — interactive chat lane không bị ảnh hưởng (spec `local:…`
không match prefix).

`EwcpSandbox` subclass `LocalSandbox`, override `execute_command` /
`_run_posix_command` boundary: command wrap thành

```
[unshare?, --user --map-root-user --net]  /bin/sh  {bin}/ewcp-exec.sh  <command>
```

`ewcp-exec.sh` (kernel generate 1 lần tại `create_app` vào
`{work_dir}/_sandbox_bin/`, mode 0700 — ngoài mọi workspace, agent không
ghi được):

```sh
#!/bin/sh
ulimit -t "$EWCP_CPU_S" -v "$EWCP_AS_KB" -f "$EWCP_FSIZE_BLK" -u "$EWCP_NPROC" -n "$EWCP_NOFILE"
cd "$EWCP_WORKSPACE" || exit 125
exec /bin/sh -c "$1"
```

- `cwd` = `EWCP_WORKSPACE` = host path của `/mnt/user-data/workspace` —
  resolve qua `self.path_mappings["/mnt/user-data/workspace"]` (LocalSandbox
  đã map).
- Timeout: giữ `_run_posix_command` (process-group kill + `timeout`
  param); `EWCP_AGENT_CMD_TIMEOUT_S` default 120 thay
  `DEFAULT_COMMAND_TIMEOUT_SECONDS` cho ewcp threads.
- `unshare` chỉ thêm khi (a) `net_mode="deny_all"` VÀ (b) boot-probe
  `unshare -Urn true` pass (cache per-process). Probe fail → soft mode §4.3.

### 4.2. Env — whitelist (chặt hơn `build_sandbox_env` blacklist)

`src/ewcp/sandbox/env.py::build_ewcp_sandbox_env(extra=None)`:

- Whitelist: `PATH HOME LANG LC_ALL LC_CTYPE TZ TMPDIR` — nhưng
  `PATH=/usr/local/bin:/usr/bin:/bin` pin sẵn (không inherit) và
  **`HOME=$EWCP_WORKSPACE`**, **`TMPDIR=$EWCP_WORKSPACE/tmp`**: relative
  writes và `cd ~` của subprocess đều rơi vào workspace — mitigation rẻ
  cho việc không có fs jail (xem residual note dưới). Cộng `EWCP_*` nội bộ
  (EWCP_WORKSPACE, rlimit values), cộng `HTTP_PROXY/HTTPS_PROXY/NO_PROXY`
  chỉ trong soft-mode (§4.3).
- **Không** inherit `os.environ`; secret inject chỉ qua `extra` do kernel
  cấp per-capability (v1: luôn rỗng — ghi TODO slice 2).
- Tool-level `env` arg vẫn qua `_validate_extra_env` (LocalSandbox giữ) —
  model không set được env arbitrary mà thoát whitelist? Lưu ý: model
  truyền `env=` vào bash tool → merge vào sandbox env → **kernel chặn**:
  `execute_command(env=...)` của EwcpSandbox filter `env` qua whitelist
  `^[A-Z_][A-Z0-9_]*$` + reject mọi key ∈ {*_PROXY, PATH, HOME, LD_*,
  EWCP_*, *KEY*, *SECRET*, *TOKEN*, *PASS*} — model-set env chỉ được
  mang biến vô hại (vd `FOO=1`).

### 4.3. Network policy — cụ thể, không mơ hồ

v1: **`deny_all` là mode duy nhất hard-enforced**, implement bằng netns:

- `unshare --user --map-root-user --net` tạo netns rỗng (không lo,
  không DNS, không route — mọi socket ngoài fail ngay). Đã verify trên
  VM build environment: `unprivileged_userns_clone=1`,
  `max_user_namespaces=128106`, `unshare -Urn true` → exit 0.
- Tool của agent vẫn đủ xài cho demo task (đọc/ghi/xlsx) vì model call
  nằm ở **gateway process**, không trong sandbox subprocess — đây là
  khác biệt cốt lõi với chạy shell trực tiếp: network cần của AGENT là
  API call phía driver, không phải egress của subprocess.
- Soft mode (probe fail): spawn `EgressProxy` per-process (loopback-only,
  allowlist rỗng = deny tất cả CONNECT/forward) + inject
  `HTTP_PROXY=http://127.0.0.1:<port>`. Ghi rõ: env-based bypass được
  bởi subprocess quyết tâm (`env -i`, raw socket) → `run.context`
  gắn `sandbox_net="soft"` hiển thị trong run view + log WARN boot.
- `allowlist` mode: **reserved** trong config, v1 raise NotImplemented
  nếu set khác `deny_all` (egress proxy allowlist + unix-socket vào
  netns = slice 2; AIO/docker provider = ngoài slice).
- `is_host_bash_allowed` / `allow_host_bash`: không liên quan — cờ đó
  gate host bash khi không có sandbox provider; ta đăng ký provider.

### 4.4. rlimits + timeout (pinned defaults trong FoundationConfig.rlimits)

| Rlimit | Default | Lý do |
|--------|---------|-------|
| `cpu_s` (RLIMIT_CPU) | 120 | cmd timeout cap cùng cỡ |
| `as_bytes` (RLIMIT_AS) | 2 GiB | openpyxl/pandas fit; OOM sớm thay vì host swap |
| `fsize_bytes` (RLIMIT_FSIZE) | 256 MiB | output file cap |
| `nofile` | 256 | đủ cho 30 file + libs |
| `nproc` | 128 | chống fork bomb |
| wall timeout/cmd | `cmd_timeout_s`=120s | process-group kill (đã có) |
| turn timeout | `turn_timeout_s`=600s | adapter side |
| run budget | `run_budget_s`=3600s + `max_attempts`=8 | hard stop → FAILED |

### 4.5. Đăng ký

`config.yaml` (product deployment): `sandbox.use:
"ewcp.sandbox.provider:EwcpSandboxProvider"`. Kernel src đã nằm trên
`PYTHONPATH` trong deployment (extension mount kernel in-process —
`extensions/ewcp-packs`), nên provider class resolvable bằng
`resolve_class`. Kernel standalone: không cần (không agent lane).

## 5. CapabilityCatalog v1

### 5.1. Registry format (`src/ewcp/capability/registry.py`)

```python
@dataclass(frozen=True)
class CapabilityEntry:
    name: str                       # "xlsx-inspect", "pack:invoice-recon", "bash"
    kind: str                       # "tool" | "skill" | "pack" | "mcp"
    summary: str                    # 1 câu VN — hiện trong index
    when_to_use: str                # 1–2 câu routing hint
    inputs: dict | None             # schema hint (hoặc InputReq tuple của pack)
    outputs: str | None
    cost_hint: str                  # "low" | "medium" | "high"
    load_ref: str | None            # skill name / outcome_type / tool doc key
    source: str                     # "kernel" | "harness" | "ewcp-packs"

class CapabilityRegistry:
    def register(self, entry: CapabilityEntry) -> None      # dup name → KernelError
    def search(self, query: str) -> list[CapabilityEntry]   # keyword rank — nhỏ, không cần index
    def all(self) -> tuple[CapabilityEntry, ...]
```

Populate ở `create_app` khi foundation bật:

1. **Packs → capabilities tự động**: với mỗi `OutcomeSpec` trong
   `OutcomeRegistry`: `CapabilityEntry(name=f"pack:{s.outcome_type}",
   kind="pack", summary=s.description, when_to_use=("khi intent khớp "
   "ví dụ: " + ", ".join(s.route.example_intents[:2])), inputs=spec
   requires_inputs, cost_hint="medium", load_ref=s.outcome_type,
   source="kernel")`.
2. **Harness builtin tools**: static entries cho `bash, ls, glob, grep,
   read_file, write_file, str_replace, present_files` (kind="tool",
   source="harness") — mô tả ngắn lấy từ `tools.py` docstrings, hardcode
   trong `capability/builtin_docs.py` (tool list đã cố định cho lane này —
   §9 tắt MCP nên không cần dynamic discovery).
3. **Skills**: `SkillCatalog` của harness — v1 đăng ký entries metadata
   (`kind="skill"`, `load_ref`=skill name); agent đọc doc qua file
   `capabilities/skill-<name>.md` = nội dung SKILL.md copy khi
   materialize. [giả định] skill listing qua `client.list_skills()` hoặc
   catalog trực tiếp — worker chọn cái có sẵn trong embedded mode.

### 5.2. Progressive disclosure — metadata-first, lazy load

- `capability/materialize.py::materialize(ws, registry, run)` ghi
  `ewcp/catalog.json`: `[{name, kind, summary, cost_hint}]` — chỉ
  metadata (≤ ~2KB cho vài chục entries).
- `ewcp/capabilities/<name>.md`: full doc — pack entry render từ
  OutcomeSpec (description, requires_inputs, checks mẫu, câu ví dụ);
  tool entry = docstring + usage; skill = SKILL.md body.
- Plan prompt (§7.6) embed `catalog.json` inline + hướng dẫn "đọc
  `ewcp/capabilities/<name>.md` khi cần" — disclosure tầng 2 qua
  filesystem, không cần tool `capability_search` riêng v1 (tương đương
  `tool_search` pattern của harness nhưng rẻ hơn).
- Refresh: materialize chạy đầu mỗi attempt → catalog phản ánh packs
  mới đăng ký.

## 6. Long-horizon state v1 — TaskState

`{workspace}/ewcp/state.json` — **agent sở hữu** (ghi), kernel validate:

```json
{
  "goal": {"statement": "sửa master workbook khớp 28 chi nhánh", "contract_hash": null},
  "plan": [{"step": "đọc totals.csv làm baseline", "status": "done"},
           {"step": "scan 28 branch files", "status": "doing"}],
  "facts": [{"k": "n_branch_files", "v": "28", "src": "ls uploads"}],
  "open_questions": ["master.xlsx sheet 'consolidated' có 2 dòng trùng sku?"],
  "milestones": [{"id": "m1", "name": "mismatch list done", "done": false}],
  "blockers": [],
  "checkpoint_ptr": 3,
  "updated_at": "2026-10-06T01:00:00Z"
}
```

- `kernel/taskstate.py::TaskState` — dataclass + `from_json` strict
  (type-check từng field; unknown keys drop + receipt warn — parse
  fail → kernel coi như state rỗng, prompt turn sau nhắc "state.json
  hỏng — viết lại").
- `checkpoint_ptr` = số checkpoint hiện tại; kernel `ws.checkpoint(seq)`
  copy `state.json → checkpoints/<seq>.json` ở đầu mỗi attempt (seq =
  attempt.seq) — checkpoint ptr trong file là self-report, kernel ghi
  seq thật.
- **Projection cho model** (`foundation/prompts.py::state_projection`):
  render compact VN ≤ ~60 dòng: goal + plan với status + facts + open
  questions + blockers. Nhúng đầu message mỗi attempt EXECUTE. Đây là
  "externalized state" council yêu cầu — state sống trên disk, sống qua
  crash (process chết → `reconcile_interrupted` đánh FAILED; state.json
  vẫn đọc lại được khi retry task — retry là task mới v1).
- Quan hệ harness `ThreadState.goal` (GoalState): kernel **không** reuse
  — TaskState là EWCP-owned, schema cố định, kernel validate; harness
  goal loop tắt (không `set_goal` — goal do contract quyết).

## 7. AcceptanceContract

### 7.1. Schema (`src/ewcp/kernel/contract.py`)

```python
@dataclass(frozen=True)
class AcceptanceCriterion:
    id: str                          # "c1" — unique trong contract
    kind: str                        # registry key §7.2
    params: dict                     # per-kind, schema-validated
    required: bool = True
    label: str = ""                  # mô tả VN human-readable (agent viết)

@dataclass(frozen=True)
class AcceptanceContract:
    workrun_id: str
    version: int                     # 1,2,… — request_changes → v++
    criteria: tuple[AcceptanceCriterion, ...]
    proposed_by: str                 # "agent" | "kernel-fallback"
    approved_by: str | None          # decision_id của contract_approval
    contract_hash: str               # sha256 canonical-json (sorted keys, no whitespace)
```

`contract_hash` = sha256 của canonical JSON `{workrun_id, version,
criteria: [[id,kind,params-canonical,required], ...]}` — **không** chứa
approved_by/proposed_by (bind vào nội dung, không vào quyết định).

### 7.2. Criterion registry v1 (`src/ewcp/checks/engine.py`)

Mỗi kind → validator `(params, ctx: ContractEvalContext) -> StateCheck`;
`ContractEvalContext {workspace: Workspace, out_dir: Path, run, store}`:

| kind | params | Validator semantics (kernel-side, không honor-system) |
|------|--------|--------------------------------------------------------|
| `file_exists` | `{path}` | resolve under outputs/ hoặc workspace/ (param `base`, default outputs); exists && size>0 |
| `file_opens` | `{path, kind}` | kind=xlsx→`openpyxl.load_workbook`; csv→`csv.Sniffer`+read ≥1 row; zip→`zipfile.testzip`; md/txt→decode utf-8. FAIL nếu parse raise |
| `row_count` | `{path, sheet?, min?, max?, eq?}` | xlsx/csv → đếm data rows |
| `totals_reconcile` | `{file, sheet?, column, group_by?, expected_file?, expected_column?, expected?: number, tolerance}` | sum/aggregate column theo group, so với expected file/number trong tolerance |
| `formula_check` | `{file, sheet, cell, expect_op, expect_value, tolerance?}` | openpyxl đọc cached value ở cell + so `expect_op` (eq/gt/lt/gte/lte/approx) |
| `human_approval` | `{}` | satisfied khi decision approve trên run tồn tại (checked ở close-path, §8) |
| `pack_checks_pass` | `{capability, workrun_id?}` | ~~RESERVED v1~~ **M-EA2**: sub-run(s) mà run này invoke capability đó phải sealed (store VERIFIED + manifest); evidence_hash = manifest_hash |

Params chung qua canonicalize: mọi `path/file` → `ws.resolve` confine
(outputs hoặc uploads) — reject `..`/absolute ngoài workspace
(invariant 6 + gateway discipline).

### 7.3. Propose → approve flow

1. Agent ghi `outbox/<n>-propose_contract.json` (payload =
   `{criteria: [...]}` — schema strict; `id`/`workrun_id` kernel gán,
   model không tự khai workrun_id — strip nếu có).
2. Drain: parse → `AcceptanceContract.from_payload` validate (ids unique,
   kinds ∈ registry, params schema per kind) → `store.save_contract(draft)`
   (`acceptance_contracts` table — §10.2) → post

   ```python
   HumanDecision(
       workrun_id=..., kind="contract_approval",
       prompt="Agent đề xuất tiêu chí nghiệm thu:\n" + render_criteria_vn(contract),
       options=(
           DecisionOption("approve_contract", "Duyệt tiêu chí & chạy tiếp",
                          action="approve_contract"),
           DecisionOption("revise_contract", "Yêu cầu sửa tiêu chí",
                          action="await_input",
                          follow_up_prompt="Mô tả tiêu chí muốn sửa/thêm/bớt:"),
       ))
   ```

3. `decide()` dispatch thêm action `"approve_contract"`:
   `contract.approved_by=decision_id` → `store.save_contract` →
   `ws.write contract.json` (kernel-ghi, agent chỉ đọc) →
   `run_in_threadpool(_sync_resume_general, run)` → attempt EXECUTE.
   `revise_contract` → `await_input` path có sẵn (agent turn sau đọc
   `state.json` + note sửa trong resume prompt → propose lại → version++).
4. Không proposal sau attempt 1 → kernel auto-draft (§2.1) với label
   `proposed_by="kernel-fallback"`.

### 7.4. Ai verify — kernel, không honor-system

Checks engine chạy **chỉ** ở approve path (decide → `build_checks`) —
đọc file thật, mở file thật, đo số thật. Contract criteria render thành
`StateCheck(name=criterion.id, result=PASS|FAIL, detail=validator detail,
validator_ref="contract:v1:<kind>", evidence_hash=sha256(file đo))`.
Mọi `required` criterion FAIL → `engine.close` raise (required_checks
missing/… — thực tế close chỉ check presence; spec bổ sung: decide path
reject approve khi có required check FAIL — thêm 422 với danh sách FAIL,
giữ close() nguyên semantics vì app đã chặn). [suy luận] — worker đối
chiếu decide() approve semantics hiện hữu: nếu close() đã check
`result == PASS` cho required, bỏ guard app-side; ghi quyết định trong PR.

## 8. Verification flow

1. `declare_done` → harvest → `CANDIDATE_COMPLETE` → `_post_run_decisions`
   (spec view: `ask_back=None` → chỉ approval ask hiện hữu).
2. User `approve` → decide() → `spec.build_checks(canonicals=None,
   result=None, deliverables, ctx)` → `CHECKS_ENGINE.evaluate(contract, ctx)`:
   - mỗi criterion → 1 StateCheck (§7.4)
   - + binding check `StateCheck(name="acceptance_contract_bound",
     result=PASS, detail=f"contract v{version}", validator_ref="contract:v1",
     evidence_hash=contract_hash)`
   - + `_approval_check(decision)` hiện hữu (human_approval criterion
     assert check này tồn tại — validator human_approval = verify
     `decided.answer == approve_option` đã DECIDED)
3. `engine.close(run, checks)` → manifest seal (schema không đổi —
   `manifest_hash` canonical-binds checks+deliverables; contract nằm trong
   `evidence_hash` của binding check + file `contract.json` đã harvest
   làm deliverable `kind="contract"` → hash nằm trong deliverables list).
   ADR manifest schema: **không cần** (không đổi schema).
4. `GET /verify/{manifest_hash}` + `POST /verify`: không đổi — manifest
   liệt kê criteria checks + contract deliverable; khách tự verify
   hash lại được.

## 9. Out of scope — slice này KHÔNG làm

- Browser/computer-use tools; `view_image` tắt trong lane này.
- Multi-agent/subagent: `subagent_enabled=False`, `max_total_subagents=0`
  trong agent profile; `task`/`batch_task` tools không expose.
- MCP servers/tools trong general lane (`tool_search` deferred path tắt —
  không MCP để defer); kernel `mcp/server.py` giữ nguyên cho intake lane.
- Planner service riêng — planning nằm trong cùng agent loop + TaskState.
- ~~`invoke_capability` execution + `pack_checks_pass` criterion — slice 2~~
  **shipped M-EA2** (nested governed sub-run, `foundation/invoke.py`).
- `allowlist` net mode (egress proxy + unix-socket vào netns), AIO/docker
  sandbox provider, provisioner.
- Checkpoint-resume sau process crash (`reconcile_interrupted` vẫn FAILED
  đúng contract; TaskState nằm sẵn cho retry task mới).
- Email intake → general fallback; scheduled general runs.
- UI mới: run view hiện có render `context.general` + decisions; pane
  frontend polish = task riêng trên ewcp-product.
- Backgrounding attempt-1 (planning turn chạy sync trong request —
  `turn_timeout_s` 600 cap; nới qua worker queue là slice 2).
- ~~Virtual-key LLM budget routing qua LLMGateway~~ **shipped M-EA3**
  (`runtime/model_broker.py`): virtual key per WorkRun → `BudgetGuard`
  $-cap (precheck/reserve/deny-trước-call), ledger ghi spend có giá +
  `virtual_key`, `$` trong run view. DeerMem/memory vẫn out of scope.

## 10. Module map + persistence + grants

### 10.1. Kernel repo — files mới

```
src/ewcp/
  kernel/contract.py          AcceptanceContract/Criterion + canonical hash + schema
  kernel/taskstate.py         TaskState + projection render + validate
  checks/__init__.py
  checks/engine.py            ContractEvalContext + VALIDATORS registry + evaluate()
  capability/registry.py      CapabilityEntry + CapabilityRegistry (+pack auto-register)
  capability/materialize.py   catalog.json + capabilities/*.md writer
  workspace/__init__.py
  workspace/primitive.py      Workspace facade §3.2
  sandbox/provider.py         EwcpSandboxProvider + EwcpSandbox
  sandbox/env.py              build_ewcp_sandbox_env (whitelist)
  sandbox/netns.py            unshare probe + arg wrap
  sandbox/exec_wrapper.py     _EXEC_WRAPPER script content (sinh file lúc boot)
  foundation/port.py          FoundationPort + TurnResult + FoundationConfig
  foundation/executor.py      FoundationAgentExecutor (plan/execute phases, outbox drain)
  foundation/prompts.py       plan_prompt / execute_prompt / resume_prompt (VN)
  foundation/spec.py          build_general_spec (OutcomeSpec instance per-run)
  foundation/outbox.py        Envelope parse/drain/dispatch
api/app.py                    fallback branch, _spec_view, _engine_for strategy arg,
                              approve_contract action, _sync_{execute,resume}_general
```

Tests-first theo AGENTS.md §invariant-9 + §tests-first:

```
tests/test_contract.py        schema validate, canonical hash stable, dup id reject
tests/test_checks_engine.py   mỗi validator ≥1 pass + ≥1 fail + mutation
tests/test_taskstate.py       parse strict, projection render, unknown-key drop
tests/test_outbox.py          drain order, malformed reject, path confinement
tests/test_workspace.py       stage/harvest/resolve confinement, contract harvest
tests/test_executor_general.py port fake: plan→await→approve→execute→candidate
tests/test_app_general.py     intake fallback end-to-end (port stub), seal flow
tests/test_general_spec.py    required_checks từ contract, close() bind
tests/test_sandbox_env.py     whitelist, env-arg filter, proxy inject chỉ soft mode
tests/test_registry_guard.py  register("general") → raise
```

### 10.2. Persistence (`kernel/persistence.py`)

```sql
CREATE TABLE IF NOT EXISTS acceptance_contracts (
  workrun_id TEXT NOT NULL,
  version INTEGER NOT NULL,
  payload_json TEXT NOT NULL,          -- canonical contract json
  contract_hash TEXT NOT NULL,
  proposed_by TEXT NOT NULL,
  approved_by TEXT,                    -- decision_id
  created_at REAL NOT NULL,
  PRIMARY KEY (workrun_id, version)
);
```

`save_contract`, `load_contract(workrun_id, version=None→latest)`,
`load_approved_contract(workrun_id)`. Run view có thể attach
`contract` summary (criteria count + status) — optional v1.

### 10.3. Product repo (ewcp-product, nhánh ewcp/main) — companion PR

- `extensions/ewcp-packs/ewcp_packs/foundation_port.py`:
  `DeerFlowPortImpl(FoundationPort)` wrap `DeerFlowClient`.
- `extensions/ewcp-packs/ewcp_packs/plugin.py`: `EwcpKernelService`
  khởi tạo port + truyền `create_app(foundation_port=...,
  foundation_cfg=FoundationConfig.from_env())`.
- `config.yaml` deployment: `sandbox.use` → EwcpSandboxProvider;
  agent profile `ewcp-general` (agents config: subagents off, tools
  groups = filesystem+bash only, model từ config).
- Frontend: run view đã render context — optional pane polish defer.

### 10.4. Capability grants cho lane general

`_grant(task, steps)` hiện mint grant per-step requires. General lane
không có steps → `GeneralGrantPolicy` mint cố định:

```python
GrantIssuer().issue(                      # kernel/gateway.py — mint duy nhất
    workrun_id=run.workrun_id,
    ttl_s=3600,
    scopes={                              # (verb, resource_pattern)
        ("exec",   "workspace"),         # subprocess trong workspace
        ("write",  "workspace"),
        ("read",   "*"),                # wildcard chỉ hợp lệ cho read verbs
        ("invoke", "capability"),       # M-EA2: gates the invoke envelope
    },
)
```

Bound `run.workrun_id` (không `task.task_id` — fix council-flagged bug
cho lane mới; giữ grant cũ lane pack nguyên trạng, ghi follow-up NEXT.md).
`FoundationAgentExecutor` check `gateway.check(grant, "exec", "workspace",
workrun_id)` trước mỗi turn — fail-closed (grant không có → attempt FAILED
với receipt event). Sandbox enforces containment; grant là prevention
layer (invariant 2). Verb set giữ conventions `read`/`write` của packs
hiện hữu (`Step.requires` tuples); thêm `exec`/`invoke` cho lane này —
không phá grammar vì `_canonical_resource` chỉ cấu trúc hóa resource.

## 11. ADR + doc-touch inventory (AGENTS.md rule 10)

| Thay đổi | ADR cần? |
|----------|----------|
| Register `FOUNDATION_AGENT` executor (ExecutionStrategy seam) | **CÓ** — `docs/adr/` new ADR (worker đặt số tiếp theo; enum đã tồn tại nhưng đăng ký = seam change) |
| `outcome_type="general"` reserved + GOVERNED_OUTCOME reuse | Không — không đổi ontology root (TaskRequest/TaskMode nguyên); ghi trong PR |
| VerificationManifest schema | Không — unchanged |
| Capability Gateway contract | Không — same Grant/Gateway shape |
| AcceptanceContract model mới | Không (ontology mới nhưng không phải root/seam trong list) — ghi trong PR + EVIDENCE_MAP link |

Cập nhật `docs/NEXT.md` (tick slice-1 item + follow-ups: grant-task_id
bug lane cũ, workspace cleanup job, ~~invoke_deferred → real~~ (done M-EA2), allowlist
net mode) + `docs/EVIDENCE_MAP.md` link spec này + council verdict.

## 12. Acceptance criteria

- AC1: `POST /tasks` với intent không-pack + 30 fixture files → run
  tạo, attempt 1 PLAN hoàn tất ≤ `turn_timeout_s`, `contract_approval`
  decision pending + run `AWAITING_INPUT`. Không có `foundation_port`
  → behavior clarify y cũ (`assist_available:false`).
- AC2: `approve_contract` → execute attempt → `declare_done` →
  `CANDIDATE_COMPLETE` với ≥3 deliverables (2 declared + contract.json).
- AC3: `approve` → manifest sealed chứa ≥1 check per required criterion +
  `acceptance_contract_bound` với `evidence_hash=contract_hash`; run
  `VERIFIED`. `POST /verify` upload xlsx sửa 1 byte → FAIL đúng digest.
- AC4: `revise_contract` → AWAITING_INPUT + follow-up prompt; agent
  attempt sau propose v2 (version=2, hash khác) → approve v2 → seal v2.
- AC5: sandbox — trong execute turn, `bash` chạy `python -c "import
  urllib.request;urllib.request.urlopen('https://example.com')"` →
  fail (netns deny-all, probe-pass env) hoặc proxy-deny (soft mode);
  file tools (read/write/str_replace) reject path ngoài workspace;
  `env` không in secret host (AC6). Residual v1 — ghi rõ trong spec + PR:
  bash subprocess đọc/ghi host fs theo uid gateway được (không fs jail —
  LocalSandbox vốn "not a security boundary"); containment v1 = netns +
  rlimits + env whitelist + HOME/TMPDIR pin vào workspace; chroot/bwrap
  bind-mount jail = slice 2.
- AC6: env whitelist — `bash env` trong turn không in ra biến secret
  (`*_KEY`/`*_TOKEN*`) nào của host.
- AC7: `outcome_type="general"` không đăng ký được qua registry;
  `ExecutionStrategy.FOUNDATION_AGENT` unregistered khi kernel chạy
  standalone → dispatch raise `UnregisteredStrategy` (behavior hiện hữu).
- AC8: missing-input ask-back giữa execute turn: agent ghi `ask_human`
  → `AWAITING_INPUT` + decision `missing_input`; `supply_inputs` resume
  → file mới xuất hiện trong `uploads/` ở attempt kế.
- AC9: toàn bộ demo task (§1) xong < 5 phút trên dev box, không tương
  tác nào ngoài task thread UI + 2 approvals.
- AC10: tests §10.1 pass; mỗi validator có mutation test bắt được output
  sai cố ý (AGENTS.md DoD).

## 13. RESOLVED / ghi chú cho worker

- Thread id pattern `ewcp-{workrun_id}` — `validate_thread_id` của
  harness phải chấp nhận (alnum+dash ok). Nếu không → adapter hash
  fallback `ewcp{workrun_id.hex}`; ghi quyết định trong PR.
  [giả định — worker verify `deerflow/utils/thread_id.py`]
- `DeerFlowClient.stream` là sync generator — gọi trong
  `run_in_threadpool` (đã là pattern của `_sync_execute`); abort =
  đóng generator + `port.abort` (best-effort; harness không có kill
  mid-turn → turn timeout chỉ cắt phía kernel, in-flight tool call của
  turn đó chạy xong hoặc chết theo cmd timeout — chấp nhận v1).
- Store dir / DEER_FLOW_HOME: kernel `store_dir`/`work_dir` truyền sẵn
  khi `create_app` (EwcpKernelService đã truyền) — workspace root đọc
  từ deer-flow `config/paths.py` (base_dir) chứ **không** hardcode.
- Schema-validation: hand-rolled validators trong `checks/` +
  `contract.py` (repo không pin jsonschema — nếu có sẵn trong deps thì
  dùng, else hand-rolled; worker check `pyproject.toml`).
- Không dùng `_collect_uploads`'s required-input check cho general lane
  (spec.requires_inputs=() → mọi file chấp nhận qua `_collect_uploads`
  như slot-free uploads — worker đọc function đó để confirm upload
  naming cần slot key hay không; nếu cần slot key → dùng key
  `"files"` cố định). [giả định]
- Đồng bộ trong request: cả PLAN turn và EXECUTE turn chạy trong
  `run_in_threadpool` của endpoint hiện có — request timeout deployment
  (nginx/gateway) có thể cần ≥ turn_timeout_s; nếu vượt thì polling
  run-view vẫn tiếp tục (attempt chạy trong threadpool — response đã
  trả? KHÔNG: `_sync_execute` chạy trong request → long turn giữ request
  mở. Spec v1 chấp nhận + note deployment timeout cần ≥ 620s hoặc
  giảm `turn_timeout_s`; background queue = slice 2).
