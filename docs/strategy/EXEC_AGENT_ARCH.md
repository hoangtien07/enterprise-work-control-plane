# EXEC_AGENT_ARCH — Kiến trúc mục tiêu: control plane + general execution agent

> Status: STRATEGY DOC (target architecture). Không phải spec implement —
> mọi thay đổi ontology/invariant đề xuất ở đây phải qua ADR riêng trước
> khi code (AGENTS.md #10). Doc này là nguồn để viết các ADR đó.
>
> Inputs: `docs/reviews/exec-agent-council-2026-10/01-repo-review.md` +
> `02-frontier-agent-research.md` (council 2026-10), `DEVELOPMENT_STRATEGY.md`,
> `docs/brain/03_DECISION_ATLAS.md`, code verify trên
> `enterprise-work-control-plane@f845b12` và `ewcp-product@ewcp/main`.
> Mọi claim về code hiện trạng đều cite file:line. [suy luận]/[giả định]
> được gắn nhãn rõ.

## 0. Founder decisions binding doc này (Q33–Q36, 2026-10-05)

| # | Decision | Hệ quả kiến trúc |
|---|---|---|
| Q33 | EWCP build **general-purpose execution agent**; outcome packs là **fast-path**, general agent là **fallback** khi router không map pack | Coverage boundary không còn là registry; Execution Router có 3 nhánh (pack / agent / clarify). G4 gate ("có task class thật cần FOUNDATION_AGENT") theo founder là **đã pass** |
| Q34 | **Reuse deer-flow harness đã fork** (LangGraph super-agent trong ewcp-product, kernel mount in-process qua `ewcp_packs`) | Không tự build agent loop; harness = mua, control plane = giữ. Ranh giới repo ở §1.2 |
| Q35 | Sandbox = **subprocess + workspace dir + network policy + resource limits** | P0 implementation = deer-flow `LocalSandboxProvider` (subprocess bash + `path_mappings` + `env_policy` + timeouts). Không E2B/managed SaaS ở P0 — vi phạm constraint "chạy được trong môi trường khách" |
| Q36 | Adopt **AcceptanceContract** per-run cho task ngoài pack ("tham khảo frontier") | ADR-E1 ở §2.1; OutcomeSpec trở thành prebuilt contract + specialized executor |

Council verdict file 01 ("KEEP control plane, REOPEN execution
architecture") được **ACCEPT toàn phần về direction**; verdict từng đề
xuất cụ thể ở §5.

## 1. Layer map — control-plane ↔ harness ↔ environment

### 1.1 Sơ đồ

```
┌──────────── CONTROL PLANE ── repo: enterprise-work-control-plane ──────────┐
│ INTAKE   TaskRequest · TaskMode · IdempotencyKey · tenant auth (X-Api-Key) │
│ ROUTE    route_intent: pack fast-path | general-agent fallback | clarify   │
│ KERNEL   WorkRun · Attempt · HumanDecision · OutcomeRegistry               │
│          AcceptanceContract (MỚI) · ExecutionStrategy seam · TaskStatus    │
│ GOVERN   CapabilityGateway · GrantIssuer · BudgetGuard · LLMGateway        │
│          VerificationManifest (sealed) · EvidenceBundle · FileCAS          │
│ PERSIST  SqliteStore (workruns/attempts/manifests/ledger/decisions/…)      │
│ SURFACE  ewcp.api.app (ASGI) · /api/ewcp/* · MCP inbound · /verify/{hash}  │
└──────────────────────────────┬─────────────────────────────────────────────┘
                               │ W1 in-process ASGI mount (đã có)
                               │ W2 ExecutionContext + executor dispatch
┌──────────── HARNESS ── repo: ewcp-product (deer-flow fork) ────────────────┐
│ AGENT    lead_agent (LangGraph, ~1.3k LoC) + ~45 middlewares              │
│          (skills/summarization/loop-detect/token-budget/tool-policy…)      │
│          · subagents · task_tool · clarification_tool                     │
│ DISCOVER tool_search · describe_skill · SkillCatalog                      │
│          → projection của kernel CapabilityCatalog (MỚI, §4)              │
│ STATE    RunManager · checkpointer · journal · context_compaction · goal  │
│ BRIDGE   extensions/ewcp-packs: mount kernel + fast-path middleware (MỚI) │
│          + governed tool surface (invoke_outcome_pack, governed fs)       │
└──────────────────────────────┬─────────────────────────────────────────────┘
                               │ W3 sandbox tools (bash/files) qua Sandbox iface
                               │    — mọi side effect ngoài sandbox qua W4
┌──────────── ENVIRONMENT ── repo: ewcp-product (sandbox providers) ─────────┐
│ P0 = LocalSandboxProvider: subprocess bash + workspace dir                │
│      (path_mappings /mnt/user-data/{workspace,uploads,outputs})           │
│      + env_policy (scrub secret-named env) + timeouts + bounded capture   │
│      + network/egress policy (MỚI — đối chiếu DataExportPolicy kernel)    │
│ workspace = per-WorkRun dir do kernel cấp; workspace ≠ deliverable        │
│ Deferred: AioSandboxProvider (self-hostable Docker — optional);          │
│           E2BSandboxProvider — loại khỏi P0, managed SaaS vi phạm        │
│           founder constraint data-residency khi chạy managed [suy luận]   │
└───────────────────────────────────────────────────────────────────────────┘
```

### 1.2 Ranh giới repo — cái gì ở đâu

Nguyên tắc: **kernel repo sở hữu authority, fork repo sở hữu actuation**.
Kernel không import `deerflow`; fork không mint grant, không seal
manifest, không implement business verification.

| Thành phần | Repo | Trạng thái |
|---|---|---|
| TaskRequest / WorkRun / Attempt / HumanDecision ontology | kernel | Có (`kernel/models.py`) |
| Evidence tiers + VerificationManifest + seal | kernel | Có (`kernel/evidence.py`) |
| CapabilityGateway / GrantIssuer / KeyedWriteLocks | kernel | Có (`kernel/gateway.py`) — contract sửa ở ADR-E4 |
| BudgetGuard / LLMGateway / Provider catalog | kernel | Có phần (`runtime/llm_gateway.py`) — hard-cap fix ở §5.1 #8, multi-provider ở §5.1 #9 |
| OutcomeSpec + packs + validators | kernel | Có (`kernel/outcome.py`, `outcomes/*`) — contract-ize ở ADR-E1 |
| Execution Router (pack map + fallback quyết định) | kernel | Có (`runtime/router.py`) — đổi triết lý ở §5.2-B |
| AcceptanceContract + ValidatorRegistry | kernel | **MỚI** — ADR-E1 |
| ExecutionContext + AttemptStatus + INTERRUPTED | kernel | **MỚI** — ADR-E2/E3/E4 |
| ExecutionContext issue (mint) | kernel | **MỚI** — kernel phát, executor chỉ carry |
| CapabilityCatalog + `/capabilities` surface | kernel | **MỚI** — §4 |
| lead_agent / middlewares / subagents / tools / skills | fork (upstream) | Có (`backend/packages/harness/deerflow/*`) — **không sửa ngoài boxed dirs** (PA-A discipline, `UPSTREAM_TOUCH.md` ≤8 file) |
| Sandbox providers (Local/AIO/E2B) + env_policy | fork (upstream) | Có (`deerflow/sandbox/*`) — P0 = Local |
| RunManager / checkpointer / journal / compaction | fork (upstream) | Có (`deerflow/runtime/*`) — reuse cho checkpoint resume, không rebuild |
| `extensions/ewcp-packs` bridge | fork (boxed) | Có mount; **mở rộng**: fast-path middleware + governed tools + FOUNDATION_AGENT adapter |
| `/ewcp` frontend pane | fork (boxed) | Có (`frontend/src/ewcp`) |

Điểm dễ nhầm: `FOUNDATION_AGENT` executor **đăng ký ở fork** (adapter trong
`ewcp_packs` gọi `ExecutorRegistry.register` lúc plugin init) — kernel chỉ
giữ enum + dispatch seam (`kernel/strategy.py`); đúng invariant 8
(abstraction pulled by ≥1 real implementation). Kernel cần thêm entry
point nhỏ cho phép caller truyền extra executors vào `create_app` — seam
change, ghi PR description, không cần ADR.

### 1.3 Wire contracts

| # | Hướng | Contract | Hiện trạng |
|---|---|---|---|
| W1 | fork → kernel (control plane) | In-process ASGI mount: `EwcpKernelService` lazy-import `ewcp.api.app.create_app(store_dir, work_dir)` dưới `~/.deer-flow/ewcp`; `httpx.ASGITransport`; router `/api/ewcp/{path}` forward mọi method; header allowlist `{content-type, accept, x-ewcp-api-key, idempotency-key}`; `/api/ewcp/_status` báo `kernel_loaded/kernel_error` | **Có** — `ewcp_packs/plugin.py`. Không HTTP hop, deploy 1 proc |
| W2 | kernel → harness (dispatch) | `ExecutionStrategy.FOUNDATION_AGENT` → adapter (trong ewcp_packs) → harness run (RunManager/thread run). Mang `ExecutionContext` + completion callback → candidate | **Thiếu** — FOUNDATION_AGENT chưa register (`UnregisteredStrategy` today). Cần linkage `thread_id ↔ workrun_id` (Q19-resolved đã dự kiến linkage table chung sqlite) |
| W3 | harness → kernel (route) | Fast-path middleware trước lead_agent: intent → `route_intent` → outcome pack → POST `/tasks` qua W1; không map → general agent lane (lead_agent) | **Thiếu** — mount hiện chỉ forward `/api/ewcp/*`; chưa có middleware phân luồng |
| W4 | harness → kernel (capability invoke) | Agent tool call `invoke_outcome_pack` / governed fs / MCP → `CapabilityGateway.check(grant, verb, resource, ctx)` fail-closed → execute → observation. Grant chỉ kernel mint, bind `ctx.workrun_id` (+ `ctx.attempt_id` khi per-attempt) | **Thiếu** — cần tool bridge trong ewcp_packs + grant binding fix (§5.1 #1) |
| W5 | harness → kernel (model egress) | Mọi paid model call của general lane qua `LLMGateway` (virtual key per WorkRun + `BudgetGuard`). deer-flow `models/` factory gọi provider trực tiếp → cần adapter LangChain-compatible bọc `ModelClient.complete()`; in-process nên không cần HTTP | **Thiếu** — bắt buộc bởi invariant 7; nếu không, general lane phá invariant ngay commit đầu |
| W6 | kernel → environment (workspace) | Kernel cấp workspace root per WorkRun (`work_dir/<workrun_id>`); ewcp_packs tạo `PathMapping` mount vào sandbox; deliverable candidates là file trong `out/` → FileCAS → sha256 bind vào manifest | **Thiếu** — LocalSandbox hiện map theo user/thread, chưa theo WorkRun |
| W7 | kernel ← môi trường ngoài (residency) | `DataEgressPolicy` per tenant/provider/classification — gom `policy/export.py` (telemetry) + model-context egress (Q16 waiver hiện chỉ phủ router intent text) | **Thiếu** — §5.1 #11 |

## 2. Ontology changes — ADR candidates (AGENTS.md rule 10)

Rule 10 yêu cầu ADR cho: ontology root (TaskRequest/TaskMode), schema
VerificationManifest, Capability Gateway contract, ExecutionStrategy seam.
Cả 4 thay đổi dưới đây đều chạm các bucket đó → mỗi cái một ADR file riêng
khi implement (`docs/adr/`); ở đây chỉ ghi proposed schema + blast radius
+ migration.

### 2.1 ADR-E1 — AcceptanceContract type

**Bucket rule-10:** VerificationManifest schema (manifest bind contract)
+ ExecutionStrategy seam (contract là input của verify step).

```python
@dataclass(frozen=True)
class ContractCheck:
    name: str                     # check name trong manifest
    validator_ref: str            # key trong ValidatorRegistry — KHÔNG phải code
    params: dict                  # typed args (schema-validated), conform invariant-6 mới

@dataclass(frozen=True)
class ArtifactReq:
    role: str                     # "report" | "workbook" | ...
    kind: str                     # file kind / mime
    min_count: int = 1

@dataclass(frozen=True)
class AcceptanceContract:
    contract_id: str              # "ac:<sha256-canonical-8>" hoặc "outcome:<type>:v<N>"
    version: str                  # "acceptance/v1"
    required_checks: tuple[str, ...]
    checks: tuple[ContractCheck, ...]
    required_artifacts: tuple[ArtifactReq, ...]
    approval_required: bool = True
    budget_cap_usd: Decimal | None = None
```

Điểm cốt lõi: **kernel tự invoke validators** qua `ValidatorRegistry`
(registered callables kernel-side), caller không đưa `StateCheck` đã dựng
— sửa lỗi honor-system ở §5.1 #6. `close(run)` nhận contract từ run
(contract bind vào WorkRun lúc intake/approval), không nhận checks từ
caller.

`OutcomeSpec` trở thành: prebuilt `AcceptanceContract` + specialized
executor + route metadata. `spec.build_checks` → registered validator
fragment (validator refs + params); `required_checks` derive từ contract.

**Blast radius:** `kernel/{models,evidence,run,outcome}.py` (type mới,
`close()` signature, manifest gains `contract_id`+`contract_hash`),
`persistence.py` (workruns +`contract_json`, manifests +`contract_id`),
`api/app.py` (`/decisions`, outcome run path, acceptance-mint endpoint
cho general lane), `cli.py`, `outcomes/*/spec.py` (build_checks →
contract), ~10 test files (`test_evidence_*`, `test_kernel_hardening`,
`test_persistence`, `test_invoice_recon_e2e`).

**Migration:** manifest schema version (`manifest_version` trong canonical
JSON): v1 manifests (không contract) vẫn verify được qua `/verify/{hash}`;
v2 bind `contract_hash`. Contract của governed run mint lúc submit (từ
spec); của general run mint lúc intake approval — planner (LLM) đề xuất
contract bằng cách chọn validator refs + params từ registry (model output
= lựa chọn trong tập index — conform invariant-6, không tự viết
validator), human/policy duyệt → immutable per WorkRun; đổi = supersede
(đúng supersede-stale pattern hiện có).

### 2.2 ADR-E2 — AttemptStatus riêng

**Bucket rule-10:** ontology (WorkRun/Attempt lifecycle).

```python
class AttemptStatus(Enum):
    RUNNING = "running"
    AWAITING_INPUT = "awaiting_input"
    CANDIDATE = "candidate"          # executor signaled done — candidate completion
    INTERRUPTED = "interrupted"      # recoverable pause (crash / checkpoint stop)
    FAILED = "failed"
    CANCELLED = "cancelled"
    # VERIFIED không tồn tại: verification là verdict ở WorkRun level,
    # attempt không bao giờ được verify.
```

`Attempt` đồng thời sở hữu: `receipt` (riêng, không overwrite),
`deliverable_ids`, `checkpoint_ref` (ref vào harness checkpointer cho
FOUNDATION_AGENT), `status` chỉ transition trong kernel (`_attempt_transition`,
không public-mutable).

**Blast radius:** `kernel/models.py` (enum + Attempt fields), `kernel/run.py`
(transitions ở run.py:84/98/136/150 dùng AttemptStatus; `resume()` không
còn `deliverables.clear()`), `persistence.py` (`attempts` table + cột
`receipt_json`, `deliverables_json`, `checkpoint_ref` — additive, nullable),
`api/app.py` (run_view serialize attempts), tests.

**Migration:** giá trị cũ map 1-1 (`candidate_complete`→`candidate`,
`failed`→`failed`, `running`→`interrupted` nếu load sau crash); loader
đọc `attempts.status` vào `AttemptStatus` thay vì `TaskStatus`
(persistence.py:377 hiện ép `TaskStatus(st)` — chính là chỗ bug propagate).

### 2.3 ADR-E3 — TaskStatus.INTERRUPTED

**Bucket rule-10:** ontology root (TaskStatus của TaskRequest/WorkRun).

Thêm `TaskStatus.INTERRUPTED`, **non-terminal** — phân biệt với FAILED
(terminal) và AWAITING_INPUT (chờ user, không phải infra).
`TERMINAL` không đổi = {VERIFIED, FAILED, CANCELLED}.

`reconcile_interrupted()` đổi semantics theo strategy resumability:
executor declares `resumable: bool` — deterministic packs `False` (rerun
rẻ + side-effect step không idempotent-guaranteed → giữ FAILED như hiện
nay), FOUNDATION_AGENT `True` (crash → INTERRUPTED + `checkpoint_ref`,
`resume()` khôi phục từ harness checkpointer thay vì attempt mới trắng).

**Blast radius:** `kernel/models.py` (enum member), `kernel/run.py`
(`reconcile_interrupted`, `resume()` cho phép từ INTERRUPTED),
`persistence.py` (`interrupted_runs()` hiện = status='running' lúc query;
mở rộng: RUNNING-at-crash ∪ persisted-INTERRUPTED), `api/app.py` run_view
+ status filter, UI badge (fork `frontend/src/ewcp`), tests
(`test_kernel_hardening` có reconcile coverage).

**Migration:** không destructive — enum mới chỉ thêm member; FAILED rows
cũ giữ FAILED (record trung thực của lịch sử).

### 2.4 ADR-E4 — ExecutionContext identity

**Bucket rule-10:** Capability Gateway contract (grant binding) +
ExecutionStrategy seam (Executor signature).

```python
@dataclass(frozen=True)
class ExecutionContext:
    """Identity tuple mọi executor/tool/gateway call phải mang.
    Authority bind WorkRun+Attempt — không bao giờ bind TaskRequest."""
    workrun_id: str
    attempt_id: str
    tenant_id: str
    task_id: str
    strategy: ExecutionStrategy
    workspace_root: str            # kernel cấp (W6)
    budget_key: str                # virtual key → BudgetGuard
    grant_id: str                  # grant set đang active (attenuated subset)
```

- Mint **chỉ bởi kernel** tại `run.start_attempt()`; executor signature
  đổi `execute(task, complete)` → `execute(ctx, task, complete)`
  (`kernel/strategy.py:37`).
- `gateway.check(grant, verb, resource, ctx)`: `grant.workrun_id ==
  ctx.workrun_id` (+ attempt scope khi grant per-attempt). Per-attempt
  attenuation = child grant ⊆ parent scopes, `GrantIssuer.issue` mint
  trong kernel — caller không tự mint (sửa luôn self-mint hole).
- Sửa trực tiếp lỗi §5.1 #1: grant hiện bind `task.task_id`
  (`app.py:1103-1104` + `deterministic.py:41-44`) → replayable qua mọi
  WorkRun cùng task.

**Blast radius:** lớn nhất trong 4 ADR — `Executor` protocol,
`DeterministicExecutor` + mọi `Step`, `app.py` (`_grant`, `_engine_for`,
`_sync_execute/_sync_resume`), `gateway.check` signature, `mcp/server.py`,
toàn bộ test chạm executor/gateway (`test_gateway*`, `test_kernel_hardening`,
`test_deterministic*`, e2e).

**Migration:** kernel-internal seam — không có external consumer ngoài
ewcp_packs (của ta). Một PR đổi contract + executor tất cả callsite; giữ
compat shim `ctx=None → derive` chỉ trong transition window nếu cần
[suy luận: với 4 executor callsites + fork adapter, đổi thẳng trong 1 PR
sạch hơn shim].

### 2.5 Thứ tự ADR

**E4 → E2 + E3 → E1.** Lý do: E4 định nghĩa identity mà grant/contract/
checkpoint đều bind vào — làm trước thì E1/E2/E3 viết vào schema đúng
ngay; E2/E3 mechanical sau E4; E1 (lớn nhất về semantics — manifest v2)
làm cuối khi lineage đã sạch.

## 3. Invariant #6 — đề xuất rewrite đầy đủ

**Hiện tại (AGENTS.md):**

```
6. **Model output là lựa chọn, không phải code.** Output LLM = lựa chọn
   trong tập đã index hoặc JSON conform schema cứng — không bao giờ thành
   code/SQL/selector/path được thực thi.
```

**Vấn đề:** đúng cho governed lane (pack) nhưng cấm luôn general lane —
không có cách nào agent chạy code/tool trong form hiện tại. Review đề
xuất (file 01 §invariant) + Q35 làm nền.

**Đề xuất text mới:**

```
6. **Model-originated execution chỉ trong môi trường ràng buộc.** Code,
   command, selector, path do model sinh MAY execute only inside a
   constrained execution environment (sandbox: subprocess + workspace
   dir + network policy + resource limits). Chúng MUST NOT: (a) execute
   trực tiếp trong control-plane/kernel process; (b) có authority ngầm
   theo cấu trúc — grant, policy, validator, acceptance decision không
   bao giờ là model artifact; (c) gây side effect ra ngoài sandbox mà
   không qua Capability Gateway check (fail-closed, keyed-serialized).
   Governed lane giữ nguyên: model output = lựa chọn trong tập index
   hoặc JSON conform schema cứng.
```

Giữ nguyên phần "lựa chọn trong tập index" cho **mọi quyết định governed**
(router output, contract params, DecisionOption.action) — chỉ mở đường
execute cho **actuation trong sandbox**. Falsifier đo được: bất kỳ test
nào chứng minh một model-generated command chạy trong kernel process,
hoặc một side effect không qua `gateway.check` → violation. Phải có test
codify (workflow rule "invariants có test trước khi implement").

**Blast radius:** AGENTS.md text + conformance test mới; không đổi code
hiện có (invariant mới chặt hơn ở chỗ nó quy định *cả cách* execute, rộng
hơn ở chỗ cho phép execute có điều kiện).

## 4. Pack-as-capability — OutcomeSpec trong CapabilityCatalog

Mục tiêu: 3 pack hiện có không bị vứt — chúng trở thành **high-trust
capabilities** mà general agent discover + invoke được như bất kỳ tool
nào, nhưng kết quả mang SEALED trust thay vì UNVERIFIED.

```python
class CapabilityKind(Enum):
    OUTCOME_PACK = "outcome_pack"
    TOOL = "tool"                  # sandbox tools: bash/read_file/write_file/…
    SKILL = "skill"
    MCP_TOOL = "mcp_tool"
    ENVIRONMENT_OP = "environment_op"

@dataclass(frozen=True)
class CapabilityDescriptor:
    capability_id: str             # "outcome:invoice_recon" | "tool:bash" | …
    kind: CapabilityKind
    summary: str                   # indexable text (tool_search corpus)
    inputs: tuple[InputReq, ...]   # reuse OutcomeSpec.requires_inputs
    outputs: tuple[str, ...]       # artifact roles + "verification_manifest"
    trust_ceiling: str             # "sealed" | "candidate" | "unverified"
    required_scopes: tuple[tuple[str, str], ...]  # (verb, resource) invoke cần
    cost_hint: str | None          # "deterministic, llm-free" | "llm-steps" | …
```

- `OutcomeRegistry.capabilities()` → projection: mỗi `OutcomeSpec` sinh
  một descriptor (kind=OUTCOME_PACK, summary=description+route metadata,
  trust=sealed). Catalog kernel-side (kernel sở hữu registry + trust
  semantics), expose `GET /capabilities` hoặc in-process call.
- Fork-side: `ewcp_packs` project catalog vào discovery surface hiện có
  của harness (`tool_search` / `describe_skill` tương đương — progressive
  disclosure: index chỉ id+summary, detail lazy khi agent có invoke
  intent). **Không build corpus search riêng** — reuse harness's.
- Invoke contract: agent gọi `invoke_outcome_pack(outcome_type, inputs)`
  → ewcp_packs dịch workspace paths → `POST /tasks` qua W1 với
  `idempotency_key = sha256(workrun_id, capability_id, attempt_seq)` →
  trả `{run_view, manifest_hash, deliverable_refs}`. Agent nhận về làm
  **verified evidence** (mang `evidence_hash`) — cách pack value compound
  vào run tổng quát.
- Router vẫn giữ fast-path: cùng một registry, hai entry point
  (intent→pack direct ở edge, in-run discovery ở agent). Không duplicate
  pack knowledge trong prompt — metadata pack chỉ vào context qua catalog
  projection.
- Trust rule: output của pack invoke trong general run vẫn là
  **candidate của run đó** — sealed manifest của pack run chứng minh
  artifact pack; run tổng quát tự có AcceptanceContract riêng (không
  inherit seal — prevent evidence laundering: unverified work không thể
  mượn seal của sub-run).

## 5. ACCEPT/REJECT — từng đề xuất của file 01

### 5.1 Bảng lỗi code (12 hàng — đã verify trên code thật)

| # | Đề xuất file 01 | Verdict | Evidence + lý do |
|---|---|---|---|
| 1 | Capability authority gắn sai identity (grant bind `task.task_id`, cần ExecutionContext) | **ACCEPT** | `runtime/deterministic.py:41-44` gọi `gateway.check(..., workrun_id=task.task_id)`; `api/app.py:1103-1104` mint `workrun_id=task.task_id`. Consistent nội bộ nhưng sai semantics: grant replayable qua mọi WorkRun của cùng task; không per-attempt attenuate/revoke được. Fix = ADR-E4 |
| 2 | Attempt dùng chung `TaskStatus` → có thể VERIFIED | **ACCEPT** (còn tệ hơn mô tả) | `kernel/models.py:70` `Attempt.status: TaskStatus` là **public mutable field** — không chỉ "về type có thể VERIFIED", thực tế `attempt.status = VERIFIED` hợp lệ hoàn toàn; `persistence.py:377` load thẳng `TaskStatus(st)` vào Attempt → bug propagate qua storage. Fix = ADR-E2 |
| 3 | `resume()` phá lineage (`deliverables.clear()`) | **ACCEPT** | `kernel/run.py:127` — xóa trắng deliverables attempt trước; review chỉ đúng điểm đau: sau 3 corrections chỉ còn artifact cuối. Fix: deliverables thuộc Attempt/DeliverableVersion (ADR-E2) |
| 4 | `run.receipt` overwrite per attempt | **ACCEPT** | `run.py:77,130` gán `run.receipt = receipt`; `persistence.py` `workruns.receipt_json` là **một cột**; `attempts` table `(workrun_id, seq, attempt_id, status)` không có cột receipt → receipt cũ mất cả ở memory lẫn DB. Fix = Attempt own receipt (ADR-E2) |
| 5 | Restart = terminal FAILED; cần INTERRUPTED + checkpoint resume | **ACCEPT** (là design gap, không phải bug) | `run.py:206-244` + `persistence.interrupted_runs()` — honest-by-design cho deterministic MVP (side effects không biết trạng thái → FAILED là trung thực); sai cho long-horizon agent. Fix = ADR-E3 + resumability theo strategy |
| 6 | `close()` honor-system — caller tự dựng StateCheck | **ACCEPT, sửa mức độ** | Contract-level: đúng — `run.py:170` nhận `checks` từ caller; `cli.py:66` **đã minh họa lỗ hổng**: `engine.close(run, [StateCheck("cli_smoke", PASS)])` seal được manifest với check tự bịa (GOVERNED_WORKFLOW path). Nhưng production caller (`app.py:1633-1649`) chạy `spec.build_checks` — pack-owned code đo thật (re-hash file on-disk, recompute totals — `invoice_recon/spec.py:333-360`). Severity thấp hơn review nói ở hiện trạng, đúng ở direction. Fix = ValidatorRegistry kernel-invoked (ADR-E1) |
| 7 | `DecisionIn.decided_by` tự khai từ body | **ACCEPT** | `api/app.py:131-132,1481,1596` — `decided_by: str` verbatim từ body. Tenant key auth chỉ xác thực **tenant**, actor trong tenant self-declared; `_approval_check` bind string đó vào sealed manifest → manifest "chứng minh" một danh tính không ai xác thực. Fix: actor derive từ authenticated principal |
| 8 | Budget hard cap không hard (precheck không reserve) | **ACCEPT** (còn tệ hơn mô tả) | `runtime/llm_gateway.py:30-45`: precheck chỉ `spent >= cap` → một call overshoot tùy ý. Tệ hơn: `charge()` raise **trước khi append** → over-cap spend vừa incurred vừa **không record** vào ledger. Fix: reserve worst-case trước call, reconcile sau; over-cap vẫn record spend |
| 9 | Multi-provider chỉ là seam (1 ModelClient + 1 price scalar) | **ACCEPT** | `llm_gateway.py:67-75` — một `ModelClient` Protocol + một `price_per_1k_tokens_usd`. Founder constraint là multi-provider cost-optimal → cần Provider/Model catalog (input/output/cache pricing + health routing). Giữ seam nhẹ ngày-1 đúng invariant 8, nhưng general lane kéo thật |
| 10 | HMAC seal khó verify độc lập | **ACCEPT là debt, REJECT làm ngay** | `evidence.py:126-131` HMAC-SHA256 server-secret + `/verify/{hash}` endpoint tồn tại. Reviewer tự ghi "sau MVP". On-prem deploy làm symmetric key *dễ hơn* SaaS [suy luận]; portability chỉ đau khi evidence phải verify off-cluster. Roadmap: key-id header + rotation doc; asymmetric/DSSE khi có nhu cầu portability thật |
| 11 | Data residency thiếu contract (model-context egress) | **ACCEPT** | `policy/export.py` = telemetry allowlist only. `runtime/gemini_client.py` gửi message content tới provider; Q16 waiver chỉ phủ **router intent text**. General lane sẽ egress file/tool outputs tới model API — vượt waiver. Fix = `DataEgressPolicy` per tenant/provider/classification (W7) |
| 12 | `HumanDecision` stringly typed | **ACCEPT** | `models.py:214` `kind: str` + `DecisionOption.action: str` — closed vocabulary chỉ nằm trong comment. Fix rẻ: typed enums + schema version |

### 5.2 Strategic proposals

| # | Đề xuất | Verdict | Lý do |
|---|---|---|---|
| A | KEEP list (control plane, kernel ontology, evidence tiers, gateway, prevention>proof…) | **ACCEPT toàn bộ** | Trùng FROZEN-E/FROZEN-A trong decision atlas; verify pass ở §5.1 cho thấy chính những thứ KEEP đang là chỗ đúng |
| B | Router đổi triết lý: pack fast-path + general-agent fallback (clarify chỉ cho input gathering trong run) | **ACCEPT** | Đúng Q33. `runtime/router.py` hiện dead-end ở clarify khi unmatched → fallback = FOUNDATION_AGENT lane với goal + acceptance hint, không phải clarify vô hạn |
| C | Invariant #6 rewrite (execute trong constrained env + gateway) | **ACCEPT** | §3 — text đầy đủ đã viết; giữ strictness cho governed lane |
| D | 6 missing primitives | **ACCEPT 6/6, điều chỉnh cách có được** | Harness = **reuse fork** (Q34), không build; workspace/sandbox = LocalSandbox + W6; capability discovery = catalog projection §4 (reuse `tool_search`/`describe_skill`, không build corpus riêng); externalized task state = reuse harness `checkpointer`/`journal`/`ThreadState` — kernel chỉ cần `checkpoint_ref` + projection, **không rebuild Goal/Plan/KnownFacts** [tránh trap: abstraction pushed down]; AcceptanceContract = ADR-E1 |
| E | G4 redefinition (gate đã pass, FOUNDATION_AGENT lên vertical slice) | **ACCEPT** | Founder chốt Q33 = gate evidence. Cập nhật atlas: G4 → PASSED với trigger "task class ngoài 3 packs tồn tại + founder direction" |
| F | Roadmap: freeze pack #4 → FOUNDATION_AGENT slice → WorkRun lineage → Workspace+Sandbox+Catalog → routing → long-horizon | **ACCEPT với reorder** | Thứ tự đề xuất: (1) lineage/identity trước (ADR-E4+E2+E3 — rẻ, là prerequisite cho mọi thứ sau); (2) FOUNDATION_AGENT vertical slice qua harness (không build loop); (3) workspace+sandbox+catalog; (4) router fallback; (5) long-horizon (journal/compaction đã có sẵn trong harness — chỉ wire). Review đặt slice trước lineage — **REJECT thứ tự đó**: agent chạy dài trên lineage sai sẽ tạo evidence không tin được [suy luận] |
| G | Target architecture diagram (file 01) | **ACCEPT, refine thành §1** | Giữ phân tách product/kernel vs harness vs environment; doc này thêm ranh giới repo cụ thể + wire contracts mà review chưa chỉ rõ (W1–W7) |
| H | "OutcomeSpec chỉ là prebuilt AcceptanceContract + specialized executor" | **ACCEPT** | Đúng direction của ADR-E1 — giữ route/pipeline metadata ngoài contract |
| I | Don't-build list mở rộng | **ACCEPT** + thêm | Giữ của review + thêm: không build ReAct/agent loop riêng (mua harness), không E2B/managed sandbox ở P0 (residency), không dual model-path (mọi paid call qua W5 — nếu không invariant 7 phá ngay) |

## 6. Không build (cập nhật)

Kế thừa don't-build của DEVELOPMENT_STRATEGY + review, thêm:

- **Không build agent loop/middleware riêng** trong kernel repo —
  FOUNDATION_AGENT adapter gọi deer-flow RunManager, không reimplement.
- **Không build corpus discovery riêng** — catalog projection vào
  `tool_search`/`describe_skill` hiện có.
- **Không E2B/managed sandbox P0** — residency constraint; AIO
  (self-hostable Docker) = option sau khi có yêu cầu isolation mạnh hơn.
- **Không dual authority**: fork không mint grant/seal/verify; kernel
  không gọi model SDK trực tiếp, không execute code.
- **Không nâng cấp seal asymmetric / Provider catalog / full
  DataEgressPolicy** trước khi general lane có traffic thật — ghi debt
  (§5.1 #9/#10/#11), không block slice.

## 7. Thứ tự landing đề xuất (sau khi founder duyệt doc này)

1. **ADR-E4 + E2 + E3** (ExecutionContext, AttemptStatus, INTERRUPTED) —
   lineage/identity sạch trước; fix §5.1 #1–#5 trong cùng đợt refactor.
2. **FOUNDATION_AGENT vertical slice**: ewcp_packs registers executor →
   lead_agent chạy task free-form trong workspace sandbox; tool surface
   hẹp (fs + bash + invoke_outcome_pack); W5 model adapter qua
   LLMGateway. Một task end-to-end với candidate → verify → manifest.
3. **W3 fast-path middleware + W6 workspace binding**.
4. **ADR-E1 AcceptanceContract** + ValidatorRegistry; manifest v2;
   `close()` kernel-invoked.
5. Router fallback chính thức + `/capabilities` public surface.
6. Long-horizon: checkpoint resume (INTERRUPTED→RUNNING), journal
   projection, compaction policy — wire vào harness primitives sẵn có.
7. Debt queue: approval identity (§5.1 #7), budget reserve (#8),
   provider catalog (#9), seal key-id (#10), DataEgressPolicy (#11),
   DecisionOption enums (#12).

Gate cho bước 2 hoàn tất: một task ngoài-pack chạy xong qua general lane
với sealed manifest — **không** đếm demo-thread chạy trong harness mà
không qua kernel.
