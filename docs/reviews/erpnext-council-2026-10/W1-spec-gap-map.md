# W1 — Spec × Reality Gap Map (ERPNext edition)

**Ngày:** 2026-10-08 · **Vai trò:** spec×reality gap analyst
**Spec audited:** `1.txt` — "Product Specification — Enterprise AI Workspace ×
Odoo Ecosystem" (664 dòng), nhưng **business foundation đã đổi sang ERPNext**
theo quyết định founder + blueprint `ERPNext_EWCP_Implementation_Blueprint_2026.md`
(CONDITIONAL ADOPT).

**Revisions đã đo:**

| Repo | Ref/SHA | Vai trò |
|---|---|---|
| `hoangtien07/enterprise-work-control-plane` | `main` @ `70bdeea` (810 tests collected, `pytest --collect-only -q`) | kernel — governed capability server |
| `hoangtien07/ewcp-product` | `main` @ `53df22bd` = upstream tip = `product/vnext` base | DeerFlow harness (vanilla) |
| `hoangtien07/ewcp-product` | `product/vnext` @ `9ba92e0f` | dev-line + `docs/vnext/MIGRATION_AUDIT.md` |
| `hoangtien07/erpnext` | `version-16`/`release/erp-v16.x` @ `7474d9e7` (cùng SHA) | ERPNext v16 vendor mirror — **0 delta** |

**Quy ước cite:** `kernel:` = `src/ewcp/` repo-relative; `vnext:` =
`ewcp-product@53df22bd`; `audit:` = `ewcp-product@product/vnext:
docs/vnext/MIGRATION_AUDIT.md`; `council:` =
`docs/reviews/vnext-council-2026-10/README.md`. Claim không có nguồn
được gắn `[suy luận]`/`[giả định]`/`[không đo được]`/`[vendor claim]`.

---

## 0. Verdict tóm tắt

1. **Spec ít bị ảnh hưởng bởi Odoo→ERPNext hơn tưởng tượng** — 80% requirement
   là ERP-agnostic (workspace, lifecycle, hybrid, verification, cost). Phần
   Odoo-specific (§2 differentiation, §3 constraints, §6 integration) cần
   re-verify: **3/5 claim của spec về Odoo constraint đổi hoặc mất khi chuyển
   ERPNext** — chi tiết §2.
2. **Spec không biết ta đã có gì:** MCP shim (kernel *là* một MCP server),
   scheduler+email intake, ModelBroker virtual-key $-cap + egress check,
   sealed manifest + public `/verify`, idempotency keys, 4 deterministic
   packs — spec §5/§7/§8 viết như thể đây là work mới. Ngược lại spec cũng
   **không biết ta chưa có**: ERP connector nào, business-write path, và —
   quan trọng nhất — **một "Product API & Product State" layer** mà §10 vẽ ra
   hiện không có chủ sở hữu rõ ràng trong Option A+ đã duyệt.
3. **Mâu thuẫn thật chỉ có một**: spec §10 đọc hẹp thì "kernel = deterministic
   capabilities only" xung đột với Option A+ "kernel-as-capability-server"
   (kernel giữ cả contract/seal/verify/decisions/budget). Đọc rộng thì
   reconcile được — nên sửa spec cho khớp A+, không phải đổi A+ (§3).
4. **Finding mới quan trọng (ERPNext-side):** ERPNext v16 **không có native
   AI agent nào trong core** — khác hẳn Odoo 19 (Ask AI/AI Agents native).
   Thay vào đó có community app **Frappe Assistant Core** (MCP server cho
   ERPNext, 24 tools, trong-quyền-người-dùng, BYO-LLM). Đây vừa là *đối thủ
   thay thế gần nhất* của EWCP tầng rẻ, vừa là *connector substrate có sẵn*
   để tái dùng thay vì build integration layer từ zero (§2.4, §5 Q-W1.2).

---

## 1. Have / Partial / Missing — map theo requirement lớn của spec

Cột "Home" = nơi capability *nên sống* theo Option A+ đã duyệt:
**K** = kernel repo, **V** = vNext (upstream DeerFlow native), **E** = ERPNext,
**New** = chưa có ở đâu cả.

### §3.1 Unified AI Workspace

| Requirement | Have/Partial/Missing | Home | Evidence |
|---|---|---|---|
| Chat hỏi đáp, phân tích | **Have** (V) | V | DeerFlow chat UI + streaming (`vnext:backend/docs/STREAMING.md`) |
| Upload/quản lý files | **Have** (V) | V | `vnext:backend/app/gateway/routers/uploads.py` (POST `/api/threads/{id}/uploads` `:388`, list `:484`, delete `:496`); `docs/FILE_UPLOAD.md` |
| Giao nhiệm vụ nhiều bước | **Have** (V) | V | LangGraph runtime + subagents (`backend/AGENTS.md`); goal continuation `client.py:get_goal` (max_continuations) |
| Nghiên cứu web, đọc file, gọi tools | **Have** (V) | V | `packages/harness/deerflow/community/` (search/fetch/scrape, browser_automation), `tools/builtins/` |
| Quan sát plan/tiến độ/lỗi | **Have** (V) | V | `docs/RUN_EVENT_STREAM.md:55-60` (message/trace/outputs/error/middleware/context/subagent) |
| Tiếp tục sau khi ngắt kết nối | **Have** (V) | V | LangGraph checkpoints + `docs/checkpoint-retention-contract.md`; run lease recovery (`backend/AGENTS.md` run_ownership) |
| Sửa deliverable/đổi phương án | **Partial** | K+V | Kernel: `EXCLUDE_RERUN` option (`kernel:models.py:244,257`) + deliverable lineage v1/v2 (`models.py:97,139-142`). Upstream: re-prompt trong thread. Chưa có "artifact revision workflow" thống nhất |
| Kết quả dạng doc/report/table/UI | **Partial** | V+K | XLSX sealed ở kernel (4 pack `export/xlsx.py`); DOCX/PPTX/PDF qua sandbox code-gen (không sealed); structured business views = fork components `frontend/src/ewcp/components/` (PORT pending, audit §2b) |
| Chia sẻ project/kết quả theo quyền | **Partial** | V+K | Upstream `routers/projects.py`, per-user isolation; `/verify/{hash}` là public-by-design (`kernel:app.py:3166`) — signed-share-token chưa có (audit Phase 3 D13) |
| Không bắt user chọn bot/workflow/pack | **Have** (K lane) | K | Intent router auto-route: `kernel:runtime/router.py:156 route_intent` (keyword `:51` + LLM `:78`); spec 005 general lane |

### §3.2 Execution Lifecycle (Intent→…→Accept)

| Requirement | Have/Partial/Missing | Evidence |
|---|---|---|
| Runtime completion ≠ deliverable ≠ verification ≠ acceptance | **Have** (K) | 9-state machine `kernel:models.py:30-42`: `CANDIDATE_COMPLETE` (attempt nói xong) ≠ `VERIFIED` (sealed manifest) ≠ terminal acceptance; `spec.py:37` hard-code `human_approval`; `HumanDecision` `models.py:317` |
| Repair/self-correct trong quyền được cấp | **Partial** | Kernel: retry = new Attempt, `EXCLUDE_RERUN` re-run; upstream: LangGraph error handling + loop detection. "Repair loop" chủ động (verify-fail → tự sửa → re-verify) chưa được wire end-to-end [suy luận — cần trace path] |

### §4.1 General-Purpose Agent

| Requirement | Have/Partial/Missing | Evidence |
|---|---|---|
| Planning/replanning, reasoning, tool use | **Have** (V) | LangGraph lead agent (`backend/AGENTS.md`), plan_mode doc |
| Shell/code trong sandbox | **Have** (V) — kernel cũng có | Upstream sandbox providers (local/AIO/E2B); kernel `sandbox/` 1.263 LOC (netns deny-all, userns+chroot jail, rlimits, EgressProxy) cho governed sub-runs |
| File r/w/edit | **Have** (V) | `sandbox/tools.py` bash/ls/read/write/str_replace |
| Browser/web tools | **Have** (V) | `community/browser_automation` + web search/fetch/scrape |
| MCP tools + external connectors | **Have** (V) | `routers/mcp.py`, `mcp_tasks` (durable MCP task runtime), `extensions_config.json` |
| Skills + subagent delegation | **Have** (V) | `routers/skills.py`, `skills/public/`, `subagents/` |
| Context compaction + continuity | **Have** (V) | `docs/summarization.md`, `MEMORY_*` docs, checkpoints |
| Clarification/interrupt/resume/cancel | **Have** (V) | `ask_clarification` builtin, `RUN_INTERACTION_POLICY.md`, thread_runs resume/cancel |
| Streaming execution state | **Have** (V) | SSE `thread_runs.py` + `RUN_EVENT_STREAM.md` |
| Error recovery | **Partial** | LangGraph retries + loop detection (`docs/LOOP_DETECTION.md`); governed repair semantics ở kernel |

> **Bẫy ngược chiều:** spec nói "không tự xây lại model/tool loop, planner,
> memory framework, sandbox framework" — đúng Option A+: toàn bộ
> `foundation/executor.py` (585 LOC), `port.py`, `prompts.py` (SOUL ~10.7k
> token/call overhead — W1 §2) là chính cái "framework tự chế" spec nói đừng
> xây. Audit §2a đã verdict DROP cho chúng. **Spec đồng thuận với DROP.**

### §4.2 Hybrid Execution (bắt buộc theo spec)

| Requirement | Have/Partial/Missing | Evidence |
|---|---|---|
| General execution | **Have** (V) | Vanilla lane |
| Deterministic execution | **Have** (K) | `kernel:runtime/deterministic.py:30 DeterministicExecutor`; 4 packs `outcomes/` 8.232 LOC |
| Agent gọi deterministic capability giữa run | **Have** (K lane) / **Missing** (V lane) | `invoke_capability` envelope → governed sub-run: `kernel:foundation/invoke.py:169 CapabilityInvoker`, wired tại `executor.py:293,481`; idempotency `invoke.py:98-124,286`. Trên vNext chưa có — Phase 3/5 của audit (kernel mcp/server.py + invoke là 2 surface sẵn có) |

### §4.3 Execution Policy / Autonomy tiers

| Requirement | Have/Partial/Missing | Evidence |
|---|---|---|
| Quyền action ≠ quyền tool | **Have** (K) | `kernel:gateway.py:109 CapabilityGateway` fail-closed, `CapabilityGrant` `:45` bound workrun+attempt+tenant, wildcard `*` chặn non-read (audit §2a) |
| Policy theo principal/tenant/company/resource/action/context | **Partial** | Kernel: tenant scope đầy đủ (grants/locks/ledger/idempotency theo `tenant_id` `models.py:72`). "Company" scope = ERPNext-side (§2.3); principal = `decided_by` authenticated `models.py:332`. Chưa có resource×action×data-tier matrix unified |
| Autonomy theo rủi ro (4 tiers) | **Partial** | Kernel: `TaskMode` dial (`models.py:22-27`) + KeyedWriteLocks `gateway.py:182` + egress fail-closed `policy/egress.py:43`. Nhưng: 2 human gate hard-code cho general lane (`spec.py:37`, `checks/engine.py:326 _v_human_approval`) — tier theo TaskMode chưa enforce (council §3 P1: "enforcement path cho invariant-4 đang thiếu"). Upstream: Guardrails middleware pre-tool-call (`docs/GUARDRAILS.md`) — policy hook có sẵn nhưng chưa wire EWCP policy vào |

### §5 Enterprise Capability Ecosystem

| Requirement | Have/Partial/Missing | Evidence |
|---|---|---|
| Skill (knowledge/templates) | **Have** (V) | `skills/public/` + install/toggle qua API; kernel `capability/materialize.py` |
| Capability (IO contract+policy+validation) | **Have** (K) | `kernel:outcome.py:217 OutcomeSpec` + `InputReq :66` + `CheckContext :179` + registry `:247`; `capability/registry.py:19-77` |
| Role Pack | **Missing** | Không có packaging layer nào gộp skills+caps+validators+templates theo vai trò. Kernel registry flat; upstream có skill packs (`integrations/` Lark pack). **Spec §5 không định nghĩa format — cần design** |
| Versioning/per-tenant enable/creds isolation/lifecycle | **Partial** (V) | `deerflow extensions install/upgrade/enable/disable/remove` CLI lifecycle có sẵn; per-user MCP/skill config có; **per-tenant** (org-level) enable/disable chưa có |
| "Tận dụng DeerFlow extensions/Skills/MCP trước khi registry tùy biến" | **Have** — và đã tận dụng | Kernel *là* MCP server (`mcp/server.py:421-423` 3 tools); extension model upstream = chỗ Role Pack nên móc vào [suy luận] |

### §6 ERP Integration (Odoo → ERPNext — re-verify đầy đủ ở §2)

| Requirement | Have/Partial/Missing | Evidence |
|---|---|---|
| Adapter layer, không đụng DB trực tiếp | **Missing** (design-only) | Blueprint §4 vẽ `ERP Integration Gateway` + `erp-ewcp-bridge` app — chưa có code. Fork `hoangtien07/erpnext` là mirror sạch (0 delta trên `version-16`/`release/erp-v16.x`) |
| Identity mapping user↔ERP + service accounts | **Missing** design/impl | Frappe hỗ trợ sẵn substrate (§2.1); EWCP-side mapping chưa có |
| Governed business actions (proposal→policy→approval→exec→read-back→audit) | **Partial** | Mọi mảnh governance trừ "exec lên ERP" đã có: contract+decision+idempotency+audit. ERP write = Missing |
| Approval bind payload/target; UNKNOWN sau timeout → reconcile trước retry | **Partial/Missing** | `CONTRACT_APPROVAL` binds contract (`models.py:267`); payload-hash-binding cho external write chưa có (contract bind criteria, chưa bind exact ERP payload); UNKNOWN-state machinery **Missing** — `UNKNOWN` hiện chỉ là DocType classify (`outcomes/.../classify.py:20`), không phải external-write state |
| "Open in EWCP"/"Open in ERP" buttons | **Missing** | Cả hai chiều |
| Multi-company scope mapping | **Missing** (EWCP-side) | ERPNext User Permissions support sẵn (§2.3) |

### §7 Work Products, Verification, Business Experience

| Requirement | Have/Partial/Missing | Evidence |
|---|---|---|
| Deliverables XLSX/DOCX/PPTX/PDF/code/structured | **Partial** | Sealed: XLSX only (openpyxl `pyproject.toml:10`). Unsealed: mọi loại qua upstream sandbox + artifacts router |
| Verification tiers (structural→deterministic→reconciliation→policy→LLM→human) | **Have** (K) — 5/6 tầng | `checks/engine.py` 7 validators (`_v_file_exists :131`, `_v_row_count :168`, `_v_totals_reconcile :192`, `_v_formula_check :281`, `_v_human_approval :326`, `_v_pack_checks_pass :339`); seal HMAC `evidence.py:135`; VerificationManifest `:59`. Tầng "source-data reconciliation" = pack-internal (`invoice_recon` đối chiếu file-vs-file), chưa có ERP-as-source |
| Interactive business views (recon grid, exception inspector, approval forms…) | **Partial** | Fork components có sẵn (manifest-card, decision-card, verify-view, unverified-badge, share-verify-link, pack-gallery, studio-card — audit §2b PORT); ERP-specific views (invoice viewer, proposed-changes diff) Missing |
| Reuse DeerFlow frontend, không build UI runtime mới | **Have** | Aligned — audit PORT verdicts |

### §8 AI Model & Cost Engineering

| Requirement | Have/Partial/Missing | Evidence |
|---|---|---|
| Model independence / provider-independent | **Have** (V) / **Partial** (K) | Upstream `models/factory.py`: claude/codex/openai/vllm/ollama/mindie/deepseek/mimo/minimax/stepfun + reflection install hints. Kernel `ModelBroker` nhận 1 `ModelClient` (`model_broker.py:62-66`) — impl duy nhất `gemini_client.py`; provider-switch ở kernel = inject client khác (seam có, provider count=1) |
| Cost-aware routing + escalation | **Partial** | Kernel: per-run cap + virtual key + ledger; **routing theo $/quality và escalation chưa có**. Upstream: `request_admission` rate limiter, no $ routing |
| Progressive skill/context loading | **Have** (V) | Skills lazy-load; summarization middleware |
| Prompt caching | **Have** (V) — provider-specific | `claude_provider.py _apply_prompt_caching` (4-breakpoint, strip-on-replay). Chỉ Claude; spec đã nói "khi provider hỗ trợ" ✓ |
| Tool output filtering/summarization | **Have** (V) | `ToolOutputBudgetMiddleware`, PII redaction (models/AGENTS.md) |
| Deterministic thay LLM | **Have** (K) | Packs = chính là điều này; `DeterministicExecutor` |
| Selective subagents (không mặc định) | **Have** (V) | Subagents opt-in; `subagent_batches` |
| Async/batch inference | **Missing** | Không thấy Batch-API integration đâu [đã grep `batch` trong models/ — chỉ subagent_batches]; spec cho phép — optimization sau |
| Reuse intermediate artifacts | **Partial** | Upstream artifacts/checkpoints persist; kernel FileCAS `persistence.py:1339` content-addressed |
| Retry budgets, loop detection, early term | **Have** (V+K) | `docs/LOOP_DETECTION.md` run-scoped; `scheduler.recursion_limit` (default 1000); kernel BudgetGuard |
| Per-user/per-tenant/per-WorkRun budgets | **Partial** | Kernel: per-WorkRun (`model_broker.py:114-118` cap+spent load). Per-user/per-tenant **aggregate** budgets Missing |
| Cost-per-accepted-outcome metric | **Partial** | Data đủ để tính (SpendEntry ledger `models.py:216` + sealed manifests + decisions); metric chưa được compute/surface — `/metrics/summary` `app.py:1751` + `metric_events` `persistence.py:112` ở mức intake/telemetry |
| Budget fields (estimated/max/actual/ledger/exhaustion/escalation) | **Partial** | cap_usd+spent+ledger có; **estimated budget, max-authorized ≠ cap, "permission to request escalation" Missing** |
| Reservation/pre-check + output limits + reconciliation | **Have** (K) | `BudgetGuard` `llm_gateway.py:22`; pre-check deny + output bound `model_broker.py:165-178` |

### §9 Enterprise Requirements

| Requirement | Have/Partial/Missing | Evidence |
|---|---|---|
| Auth + enterprise identity (SSO) | **Have** (V) / **Partial** (K) | Upstream: session+OIDC+CSRF, `docs/AUTH_DESIGN.md` — non-goal ghi rõ: **chưa có fine-grained RBAC**, login rate-limit không global. Kernel: `EWCP_REQUIRE_AUTH` + tenant keys (`app.py:225`) |
| Tenant isolation | **Partial** | Kernel: `tenant_id` partition grants/locks/ledger/audit (`models.py:72`) — logical, 1 SQLite chung. Upstream: per-user isolation files/memory/repos. **Org-level tenant isolation + cross-tenant negative tests = Missing** (blueprint §7: "separate DB alone is not a full isolation boundary") |
| Project/workspace authorization | **Partial** | Upstream per-user; role-based project sharing chưa verify |
| ERP multi-company mapping | **Missing** | §2.3 — substrate ERPNext có, mapping layer chưa |
| Secret management | **Partial** | Kernel env-only (SEAL_KEY, TENANT_KEYS); upstream `managed_models` Fernet store + credential_loader. Chưa có vault/KMS story |
| Model data-egress policy | **Have** (K) / **Missing** (V) | `policy/egress.py:43 DataEgressPolicy` fail-closed per-tenant, enforced mọi governed call `model_broker.py:164`. **General lane upstream không có egress gate nào tương đương** — gap thật cho "data ở doanh nghiệp" constraint |
| Sandbox isolation + net controls + quotas | **Have** (K) / **Partial** (V) | Kernel `sandbox/` netns deny-all + jail + rlimits + EgressProxy allowlist. Upstream local sandbox tự khai "not a security boundary"; AIO restricted mode có ICC-disabled sidecar |
| Immutable accepted artifacts | **Have** (K) | HMAC seal `evidence.py:135` + sha256 `Deliverable :204` + FileCAS `:1339` + public `/verify/{manifest_hash}` `app.py:3166` |
| Auditable actions + human decisions | **Have** (K) | `HumanDecision` frozen + `decided_by` authenticated principal `models.py:317-334` + evidence bundle + `metric_events` |
| Durable execution + recovery | **Have** | Kernel SqliteStore + INTERRUPTED resumable (`models.py:39-42`); upstream checkpoints + lease recovery |
| Backup/restore/retention/deletion | **Partial** | Kernel: retention sweep `app.py:250-308,528` + DELETE `/workruns/{id}` `:2263`. Upstream: checkpoint-retention-contract + trash router. **Backup/restore drill chưa có** |
| Versioned config + reproducible deploy | **Partial** | Upstream version lockstep 4-source + docker/helm; kernel `fly.toml`+`pyproject`. ERPNext side: blueprint pinned-SHA `apps.json` (design) |
| Telemetry có kiểm soát | **Have** (K) / Partial (V) | `metric_events` `persistence.py:112-125` + `/metrics/summary`; upstream Langfuse opt-in |
| "Dữ liệu khách không tự động về vendor" | **Architectural claim — cần audit** | Self-hosted posture giúp; nhưng chưa có egress audit *khách-quan* chứng minh không telemetry nào leak (third-party deps, crash reporters). [giả định — cần đo trên deploy thật] |

### §11 Evaluation & Product Quality

| Requirement | Have/Partial/Missing | Evidence |
|---|---|---|
| Verified task success, accepted deliverable rate, first-pass, repair success | **Partial** | Kernel: state machine + manifests cho phép đo; W1 baseline n=5 (`council:§1`) — corpus nhỏ, chưa holdout |
| Cost per accepted outcome | **Partial** — data có, metric chưa | §8 ở trên |
| Human interventions, tool failure rate, isolation violations, side-effect correctness | **Partial** | `metric_events` schema generic (tenant+kind+ts); taxonomy chưa chuẩn hóa |
| Benchmark: known+novel+office+research+ERP r/w+hybrid+failures | **Missing** | W1 corpus = 5 task domain-hep; Solver Lab design có (`audit:§6`) nhưng chưa chạy; ERP tasks chưa thể có khi chưa có connector |
| Same-model comparisons + holdout + confidence + failure taxonomy + reproducible traces | **Partial** | Evidence bundles (`app.py:3100-3110` evidence + zip) = trace substrate; harness bên upstream `scripts/benchmark/` (contract nghiêm: pin dataset SHA, synthetic fixtures…); cụ thể product-eval harness chưa có |

### §12 Product Alpha (9 items)

| # | Item | Trạng thái |
|---|---|---|
| 1 | Unified Claude-like workspace | **Have** (V) — DeerFlow UI đã là Claude-like |
| 2 | General file/code/research execution | **Have** (V) |
| 3 | Persistent task/run history | **Have** (V+K) |
| 4 | ERP connector read có phân quyền | **Missing** — blocker Alpha thật; §2.4 có shortcut candidate (FAC) |
| 5 | ≥1 deterministic capability trong general agent | **Have** trên legacy lane (`invoke_capability`); **Missing** trên vNext — Phase 5 audit |
| 6 | Office deliverables + business validation | **Partial** — XLSX+checks sealed; DOCX/PPTX unsealed |
| 7 | Review, correction, controlled ERP write proposal | **Partial** — review/correction có; ERP write Missing |
| 8 | Usage/cost dashboard | **Partial** — ledger+metrics backend có; dashboard UI Missing |
| 9 | Repeatable deploy + backup + security testing | **Partial** — compose/helm có; backup drill + security test Missing |

**Golden paths:** GP-01 (general work) = upstream-native ✓. GP-02/GP-03 chặn
ở ERP connector + source-reconciliation + write proposal — Missing đúng như
spec tự nhận.

---

## 2. Odoo→ERPNext claim deltas — re-verify

Mỗi assertion Odoo-dependent trong spec, trạng thái trên ERPNext/Frappe.
Sources: docs.frappe.io chính thức + community evidence (ghi rõ reliability).

### 2.1 API surface

| Spec claim (Odoo) | ERPNext equivalent | Verdict |
|---|---|---|
| "Odoo 19 có JSON-2 API với API keys và phân quyền theo user" (§3) | Frappe REST: `/api/resource/{doctype}` CRUD + `/api/method/{whitelisted}` RPC + `/api/v2/document` (Frappe v15+); auth = `token api_key:api_secret` **per-user**, roles checked against that user; OAuth2 Bearer cũng có | **CONFIRM tương đương, hơn ở chỗ mọi DocType là REST resource** — "it is the API" (docs.frappe.io/framework/user/en/api/rest; token auth docs). API key gen per-user yêu cầu System Manager — service account pattern native |
| "Mỗi API call là một transaction riêng; multi-step gom thành method phía Odoo" (§3) | **Y hệt**: POST/PUT commit khi request success, exception → rollback (docs.frappe.io/framework/user/en/api/database "Database transaction model"). Multi-step atomic = `@frappe.whitelist()` server method trong custom app = blueprint's `erp-ewcp-bridge` | **CONFIRM — constraint giữ nguyên**, solution shape giống (server-side method), tên khác |
| "Odoo Online giới hạn External API theo gói Custom → phải tính licensing" (§3) | **KHÔNG TỒN TẠI**: ERPNext GPLv3 + Frappe MIT, full API trên self-host lẫn Frappe Cloud; không tier-gating API (blueprint §1-2 + docs.frappe.io/legal) | **Constraint MẤT — TCO/complexity giảm thật**. Nhưng spec claim về Odoo nên giữ trong doc lịch sử — không còn là design input |
| "Ưu tiên JSON-2 API" (§6) | Ưu tiên REST `/api/resource`+`/api/method`; `/api/v2/document` là surface mới hơn — version-aware adapter vẫn đúng (v15 vs v16 khác nhau) | **CONFIRM pattern, đổi tên API** |

### 2.2 Permissions / identity / multi-company

| Spec claim | ERPNext | Verdict |
|---|---|---|
| "Odoo permissions, record rules, multi-company security" (§2.1) | ERPNext: role-based perms + **Permission Levels** (field-level) + **User Permissions** (record-level qua link fields, vd chỉ 1 Territory/Customer) + `has_permission` hooks + permission query conditions. Company restriction = User Permissions on Company doctype | **CONFIRM tương đương** (docs.frappe.io/erpnext/permissions + /user-permissions — ghi rõ "access data belonging to one Company"). Multi-company mapping khả thi; khác biệt: ERPNext user-perm rules are per-user rows — mapping table EWCP-side vẫn phải build |
| "User-delegated credentials hoặc service accounts; không dùng admin chung" (§6.1) | Native: API key/secret per user (mọi request ghi nhận user đó); service-account = dedicated System User; OAuth2 cho delegated flow | **CONFIRM substrate sẵn**. Lưu ý: key-gen cần System Manager → provisioning flow phải có bước admin |
| "Governed write: approval bind payload; UNKNOWN+reconcile" (§6.2) | ERPNext `docstatus` (draft/submitted/cancelled) → default write = Draft, submit = separate governed step (blueprint §5 đã encode: "Draft PO, no submit by default"). Reconcile read-back qua REST bình thường | **CONFIRM pattern khả thi**; `docstatus` là lợi thế vs Odoo (write-draft vs write-submit tách tự nhiên hơn). Idempotency phải tự implement (idempotency-key field trên bridge DocType hoặc naming-series check) [giả định — chưa có design] |

### 2.3 Phát hiện lớn: "ERP cũng có AI" — frame của spec §2 SAI trên ERPNext

Spec §2 dựng differentiation trên "Odoo 19 đã có Ask AI/AI Agents/Topics/
Tools/Sources/AI fields native trong ERP UI". **Trên ERPNext v16 claim này
không đúng:**

- ERPNext v16 core: chỉ "small native helpers" (field-level grammar/text
  generation). **Không có built-in AI agent framework, không Ask-AI
  equivalent, không agent runtime.** [cratorlabs.ai blog 2026-04:
  "ERPNext has no native AI layer as of v16... no built-in LLM hook, no
  copilot extension point, no agent runtime" — community source, không
  phải tài liệu chính thức; cross-check mith.tech 2026-07 đồng ý:
  "a fully built-in LLM engine as a core Frappe feature is not something
  Frappe has officially confirmed for v16"]
- Thay vào đó **ecosystem app**: **Frappe Assistant Core** (FAC,
  `github.com/buildswithpaul/Frappe_Assistant_Core`) — MCP server bên trong
  ERPNext, 24 built-in tools (CRUD/search/reports/workflows/analytics/file),
  chạy **trong quyền user**, mọi call logged, BYO-LLM, free; + FAC Chat
  widget (SaaS opt-in). Raven (Frappe team-chat) có AI agents tạo
  documents/đọc receipt. changAI = NL reporting. n8n AI steps.

**Hệ quả 2 chiều (attack-both-sides):**

- *Ủng hộ EWCP:* differentiation với "native AI của ERP" trên ERPNext còn
  **dễ hơn** spec tưởng — không có Odoo-AI-equivalent trong core để đua
  feature. Moat thật = governed execution (contract+seal+verify+budget) mà
  FAC/Raven không có [suy luận từ feature list — FAC = chat-over-data, không
  verification/approval-bound-write/deliverable pipeline].
- *Chống EWCP:* **FAC là đối thủ trực tiếp ở tầng rẻ** — "Claude/ChatGPT
  nói chuyện với ERPNext qua MCP trong quyền user" giải quyết GP-02-lite
  (hỏi dữ liệu bán hàng) gần như miễn phí, không cần EWCP. Và FAC cũng là
  **shortcut build**: connector substrate (doc CRUD/search/workflow qua MCP
  trong-quyền-user + audit log) đã ai build sẵn — nghiêm túc cân nhắc
  reuse/evaluate FAC thay vì viết `erp-ewcp-bridge` MCP layer từ zero.
  Rủi ro reuse: community app đơn-maintainer, audit chất lượng/permission-
  enforcement/version-compat cần thiết trước khi phụ thuộc [giả định — cần
  code review FAC trước khi quyết].
- *Câu hỏi mở:* spec muốn "AI tận dụng logic nghiệp vụ và quyền hạn có sẵn
  của ERP" — FAC enforce ERPNext permissions đúng vậy, nhưng **governance
  của EWCP (contract/seal/verify/$-cap) sẽ không bao phủ được call đi qua
  FAC** nếu FAC là transport — phải bọc FAC sau CapabilityGateway hoặc
  replicate [suy luận].

### 2.4 Deployment/licensing (spec §3 constraint #3 + §14 commercial)

- Odoo: Community LGPL free vs Enterprise per-user cost; Online tier gating.
  ERPNext: **no per-user fee**, GPLv3 core/MIT framework, Frappe Cloud =
  hosting not licensing. Blueprint §10 TCO model đã tính (ERPNext 149.8k vs
  Odoo CE 168.8k vs EE 333k — scenario assumptions, không phải quote).
- **"Self-hosted ≠ offline"** (spec §9): giữ nguyên ý — áp dụng cho mọi ERP
  + mọi cloud LLM call. Không đổi.

### 2.5 Còn chưa verify được [không đo được]

- Frappe v16 exact Python/Node patch constraints (blueprint ghi "3.14+/24+,
  verify upstream patch constraints") — check khi build.
- FAC production maturity, security posture, update cadence — cần repo audit.
- Raven agents' actual quality [vendor/community claim].
- Vietnam compliance (TT99/TT133, e-invoice Decree 254) — blueprint §6 covers;
  ngoài scope report này nhưng **là no-go gate** của foundation choice.

---

## 3. Mâu thuẫn spec ↔ Option A+ (đã duyệt)

### 3.1 "Product API & Product State" layer — ai sở hữu?

Spec §10 logical architecture:

```
EWCP Web Experience → Product API & Product State → Agent Execution &
Capability Access → [DeerFlow | EWCP Business Capabilities] → Verified
Results → Deliverables/Review/Audit
```

Hai cách đọc:

- **Đọc A (reconcile với A+):** "Product API & Product State" là *logical
  boundary*, không phải deployable mới — spec tự ghi "Logical boundaries
  không yêu cầu tách microservices ngay từ đầu" (§10). Theo A+: product
  state = upstream thread/run stores (V-side, runtime refs) **+** kernel
  stores (WorkRun/manifest/decision/ledger — governed state authority).
  Product API = upstream Gateway API + thin adapter + kernel HTTP API
  (M2M). Tức "Product API & Product State" = **hợp của hai surface hiện có**,
  không phải service thứ ba. → spec và A+ không mâu thuẫn, chỉ cần viết lại
  diagram annotate.
- **Đọc B (đe dọa):** "Product API & Product State" = một EWCP product-core
  service mới giữa web và execution — đúng kiểu "second agent framework"
  mà council vừa phán là ontology sai (W3 R8: WorkRun=thread sai → sửa
  bằng ExecutionRun≠thread refs). Nếu build service này riêng = re-tạo
  dual-authority: product state và runtime state drift [suy luận từ W3].

**Đề xuất:** chốt đọc A và **amend spec §10** ghi explicit: *"Product API &
Product State được hiện thực bởi DeerFlow Gateway (runtime state authority)
+ kernel HTTP service (governed state authority); không xây product-core
service thứ ba trong giai đoạn đầu."* Tránh vẽ lại lỗi đã đau (pane /ewcp
song song chết vì dual authority — council W3 D11).

### 3.2 §10 "kernel cho deterministic business capabilities, không rebuild
thành prompts/skills" — đọc hẹp thì conflict

- **Đọc hẹp:** kernel = chỉ deterministic packs → contract/seal/verify/
  decisions/broker phải tìm nhà khác → **phá Option A+** (A+ = kernel giữ
  nguyên làm *capability server*: packs + seal + verify + contract-first +
  governed lifecycle + $-cap — audit §2a KEEP 21 modules, bao gồm
  `model_broker`, `schedule`, `email_ingest`, `mcp/server`).
- **Đọc rộng:** câu này = directive chống "rewrite packs thành prompts"
  (tức chống moat-loss mà W4 flag), không phải scope-limit kernel. Diagram
  ngay trên cũng đặt "EWCP Business Capabilities: Odoo/Validators/Domain
  Packs" làm box riêng biệt khỏi DeerFlow — khớp A+.
- **Verdict:** không phải conflict thật nhưng **chữ viết mập mờ, dễ bị đọc
  hẹp** bởi ai chưa đọc council. Recommend amend: *"EWCP Kernel = governed
  capability & verification server (deterministic domain packs +
  AcceptanceContract + seal/verify + governed WorkRun lifecycle + model
  governance); không rebuild thành prompts/skills."* — 1 câu khóa cả hai
  đọc.

### 3.3 Những chỗ spec *nới rộng* quyền hạn vNext phải cẩn thận

- Spec §4.1 muốn full-capability agent (browser, net, subagents) — trên
  general lane V đúng native. Nhưng spec §9 đồng thời muốn egress policy +
  tenant isolation + audit — **upstream lane hiện không có egress gate
  nào** (§9 table). Option A+ trả lời bằng "model policy layer" (audit
  Phase 5, W3 C4) — chưa build. **Đây là gap thật lớn nhất giữa spec và
  reality**, không phải conflict mô hình mà là thiếu enforcement trên
  lane mới.
- Spec §3.1 "Không bắt user chọn pack" — kernel router auto-route tốt trên
  governed intake; trên vNext, routing intent→capability là work Phase 5.

---

## 4. Surprises — hai chiều

### 4.1 Spec yêu cầu mà ta ĐÃ CÓ (spec viết như work mới)

| Spec yêu cầu | Đã có ở | Evidence |
|---|---|---|
| "MCP tools và external connectors" — kể cả capability gọi lại | Kernel **là** MCP server | `kernel:mcp/server.py:421-423` (ewcp_submit_task/get_run/verify), stdio serve `:537` |
| Scheduler (cron) cho governed runs | Kernel | `kernel:schedule.py:210 Scheduler` + `/schedules` API `app.py:2313-2411` |
| Email intake channel | Kernel | `kernel:email_ingest.py` + `POST /intake/email` `app.py:2754` (allowlist `email_ingest.py:135-161`, MIME parse `:88`) |
| Per-WorkRun budget cap + ledger | Kernel | `ModelBroker` virtual-key `vk-<wid>` `model_broker.py:96-121` + `BudgetGuard` `llm_gateway.py:22` + `SpendEntry` `models.py:216` |
| Data-egress policy per-tenant | Kernel | `policy/egress.py:43` fail-closed; check mọi governed call `model_broker.py:164` |
| Idempotency | Kernel | `idempotency_keys` table `persistence.py:105`; HTTP `idempotency-key` `app.py:2445-2464`; invoke-level dedup `invoke.py:98-124,286` |
| Artifact sealing + public verify permalink | Kernel | `compute_seal` `evidence.py:135`; `/verify/{manifest_hash}` `app.py:3166`; evidence.zip `:3110` |
| Retention/deletion | Kernel | `EWCP_RETENTION_DAYS` sweep `app.py:250-308`; DELETE workrun `:2263` |
| Hybrid: agent gọi deterministic capability | Kernel (legacy lane) | `invoke_capability` → governed sub-run `foundation/invoke.py:169`, `executor.py:481` |
| Deterministic-instead-of-LLM | Kernel | 4 packs (8.232 LOC): invoice_recon, three_way_match, congno_doi_chieu, dossier_check |
| Verification không tin LLM self-eval | Kernel | 7 deterministic checks + human gate `checks/engine.py:131-339` |
| Audit trail + decisions | Kernel | `HumanDecision` frozen `models.py:317`, decided_by authenticated `:332` |
| Resume sau crash | Kernel+V | `INTERRUPTED` resumable `models.py:39-42`; upstream lease recovery |
| 810-test harness | Kernel | `pytest --collect-only` = 810 tests |

### 4.2 Spec yêu cầu mà ta CHƯA CÓ (và một số spec thậm chí không biết là chưa có)

| Spec yêu cầu | Trạng thái thật | Ghi chú |
|---|---|---|
| **Bất kỳ ERP connectivity nào** | **Missing toàn bộ** | 4 packs đọc *files upload* (CSV/XLSX/XML/PDF), không đọc ERP API. "Reconcile Invoices" pack ≠ reconcile với ERPNext — là file-vs-file. Toàn bộ §6 = greenfield |
| Business write path (proposal→ERP exec→read-back) | Missing | Governance pieces (approval, contract, idempotency, audit) có; "exec lên ERP + UNKNOWN reconcile" chưa |
| Approval bind *exact payload hash* cho external write | Partial→Missing | CONTRACT_APPROVAL bind contract (criteria); bind ERP payload hash + expiry + revalidate-before-commit = design mới (blueprint §4 đã định nghĩa) |
| UNKNOWN-write state machinery | Missing | Kernel TaskStatus không có UNKNOWN-for-external-write; chỉ có cho doc-classify |
| Role Pack packaging | Missing | §5.3 — chưa có format/registry cho role-pack bundles |
| Per-tenant enable/disable packs + org-level isolation | Missing | Kernel tenant = partition key; upstream per-user; "org/company tenant" ở giữa chưa có chủ |
| Model escalation + cost-aware routing | Missing | Broker = single client + cap; escalation/cascading models chưa |
| Estimated budget + max-authorized + escalation-request | Missing | §8.4 field-level spec; hiện có cap+spent thôi |
| Per-user/per-tenant *aggregate* budgets | Missing | Chỉ per-WorkRun |
| Cost-per-accepted-outcome *computed metric* | Missing | Data đủ (ledger+manifests+decisions), chưa có aggregation/report |
| Batch/async inference | Missing | Spec cho phép, chưa có nhu cầu gấp |
| Usage/cost dashboard UI | Missing | Backend metrics có; UI chưa |
| Backup/restore drill | Missing | Retention có; restore-tested = chưa |
| Eval corpus ≥20 tasks + holdout + confidence | Missing | W1 n=5; Solver Lab designed, chưa chạy (`audit:§6`) |
| "Open in EWCP/ERPNext" buttons | Missing | Trivial sau khi có connector |
| Egress gate trên general lane | Missing | Kernel-only enforcement; vNext general lane = upstream, không có |
| Fine-grained RBAC | Missing | Upstream auth non-goal nói thẳng "chưa có fine-grained RBAC" (AUTH_DESIGN.md) |

### 4.3 Spec yêu cầu mà ta có NHIỀU HƠN spec tưởng (risk: over-build)

- Spec §7.2 "Giữ lại và phát triển EWCP VerificationManifest, evidence,
  artifact sealing và domain validators hiện có" — spec **biết** phần này.
  Nhưng phạm vi lớn hơn spec kể: kernel còn có scheduler, email ingest,
  MCP server, broker, sandbox primitives, egress/export policy — tổng
  ~13k LOC ngoài packs (audit §1 kernel inventory: 21.356 LOC trừ outcomes
  8.232). Nếu đọc spec máy móc "kernel = deterministic capabilities" (đọc
  hẹp §3.2) sẽ khiến người implement nghĩ phải *bỏ* ~13k LOC governance —
  **đúng sai lầm spec nên phòng**.
- Upstream vNext có nhiều hơn spec list ở §3/§4: projects, knowledge, IM
  channels (Feishu/Slack/Telegram/Discord/DingTalk), GitHub webhooks,
  scheduled tasks với lease recovery + durable queue, MCP durable task
  runtime, TUI — spec không cấm nhưng cũng không biết → surface "miễn phí"
  cần cố tình *không quảng bá* cho tới khi productized (scope discipline).

---

## 5. Gate questions cho founder

- **Q-W1.1 — spec §10 amendment:** duyệt đọc A (§3.1) + amend "kernel =
  governed capability & verification server" (§3.2)? Đề xuất: **CÓ** —
  khóa Option A+ vào spec trước khi ai implement theo đọc hẹp.
- **Q-W1.2 — ERP connector strategy:** build `erp-ewcp-bridge` theo
  blueprint, hay **evaluate Frappe Assistant Core làm transport** (reuse
  MCP server đã có, bọc sau CapabilityGateway)? Đề xuất: spike 0.5-1 sess
  audit FAC (permission enforcement, idempotency surface, maintenance
  health) trước khi chọn — vì nếu FAC đủ tốt, Phase 4 rẻ đi đáng kể; nếu
  không, blueprint path đứng. **Đây là câu hỏi mới do chuyển ERPNext sinh
  ra** — Odoo không có equivalent.
- **Q-W1.3 — egress/general-lane enforcement:** spec §9 muốn data-egress
  + tenant isolation ở mọi lane; hiện chỉ kernel lane có. Chấp nhận gap
  tới Phase 5 (model policy layer), hay alpha scope giới general lane ở
  task không-ERP? Đề xuất: tài liệu hóa giới hạn + gate "no ERP data
  vào general lane tới khi có egress hook" [đề xuất của analyst, founder
  chốt].
- **Q-W1.4 — Role Pack format:** spec §5.3 mô tả Role Pack nhưng không
  định nghĩa format. Có nên định nghĩa nó là **DeerFlow extension package**
  (skills+caps+manifest) thay vì registry custom? Đề xuất: CÓ, khớp
  "Tận dụng extensions trước registry tùy biến" của chính spec §5.4 —
  viết spec cho format sau khi có 2 capabilities ERP đầu tiên (không thiết
  kế trên n=0).
- **Q-W1.5 — Alpha scope:** spec §12 Alpha yêu cầu "ERP connector read
  có phân quyền" + "controlled ERP write proposal". Đó là phần lớn nhất
  còn Missing. Giữ scope này hay Alpha giới ở read-only + GP-01/GP-02?
  [attack-both-sides: write-proposal là demo-value cao nhất nhưng kéo
  UNKNOWN/idempotency/payload-binding work; read-only rẻ hơn nhưng
  GP-03 không demo được]

---

## 6. Corrections & notes phát hiện khi verify

1. Spec §2's framing "Odoo cũng có AI Agents" mất nền trên ERPNext —
  differentiation story phải viết lại quanh **governed execution vs
  chat-over-data** (đối thủ gần nhất là FAC/Raven/n8n, không phải ERP
  vendor AI). Đây là thay đổi lớn nhất của re-verify.
2. Spec §3 "Odoo Online External API gating" — constraint tan biến; giữ
  pattern "multi-step gom về server method" (Frappe whitelisted method
  = cùng hình).
3. Kernel hiện **lớn hơn** hầu hết mọi người nhớ: `src/ewcp` = 21.356 LOC
  @ `b99ebf0` (audit §8 correction #1 — W4 ghi 18.596 sai do cộng thiếu
  sandbox/runtime/workspace/policy/root). Con số này vẫn đứng @ `70bdeea`
  [cùng cấu trúc, không re-count file-đơn].
4. Fork `hoangtien07/erpnext`: `version-16` ≡ `release/erp-v16.x` =
  `7474d9e7` — mirror sạch, zero delta, đúng blueprint P0 "no core fork".
  `develop` = `d2072755` upstream mirror. Custom apps (erp-ewcp-bridge…)
  **chưa tồn tại** — blueprint §3 ghi "do not create until ownership
  agreed".
5. Spec §11 metric "Cost per Accepted Outcome" = North Star (§16) —
  **không được implement thành metric nào** trong kernel/upstream. Data
  đủ; aggregation = work mới nhỏ nhưng bắt buộc nếu North Star phải đo
  được [verdict analyst].

---

*Report DOCS-ONLY. Không code nào ngoài `docs/reviews/erpnext-council-2026-10/`
bị động vào. Session: `devin-3a66924615a44de2aae4f5eb228c934b`.*
