# W3 — Architecture-Fit Review: Spec §10 vs Option A+ đã merge

**Ngày:** 2026-10-08 · **Vai trò:** architecture-fit reviewer
**Đối tượng:** spec `1.txt` §10 (logical architecture) đối chiếu Option A+
"kernel-as-capability-server" (`council:` README §3) + `audit:`
MIGRATION_AUDIT (product/vnext) + ERPNext blueprint (CONDITIONAL ADOPT).

**Revisions đã đo:**

| Repo | Ref/SHA | Vai trò |
|---|---|---|
| `hoangtien07/enterprise-work-control-plane` | `main` @ `7b80db9` | kernel — 21.442 LOC `src/ewcp` (đo lại `find \| xargs wc -l`; audit ghi 21.356 @ `b99ebf0`, drift +86 do P0 fixes PR #92) |
| `hoangtien07/ewcp-product` | `product/vnext` @ `9ba92e0f` (= `53df22bd` + audit doc) | dev-line — upstream DeerFlow vanilla |
| `hoangtien07/ewcp-product` | `ewcp/main` @ `aade2ada` | legacy pane — read-only reference |

> Quy ước cite giữ nguyên W1: `kernel:` = `src/ewcp/` repo-relative;
> `vnext:` = ewcp-product@`53df22bd`; `fork:` = ewcp-product@`aade2ada`;
> `audit:` = `docs/vnext/MIGRATION_AUDIT.md`; `council:` =
> `docs/reviews/vnext-council-2026-10/README.md`; `W1:` =
> `W1-spec-gap-map.md` cùng thư mục. Claim không có nguồn gắn
> `[suy luận]`/`[giả định]`/`[không đo được]`/`[vendor claim]`.

---

## 0. Verdict tóm tắt

1. **Spec §10 = Option A+ vẽ bằng ngôn ngữ product — fit được, không cần
   đổi kiến trúc đã merge.** Box "Product API & Product State" phải được
   pin vào đọc **3 lớp**: (i) upstream Gateway = runtime+UX state
   authority (native); (ii) product extension package = ExecutionRun
   projection + join layer (adapter ~250–400 LOC, audit §3); (iii) kernel
   HTTP = governed-domain authority (M2M, boundary giữ nguyên). Đây chính
   là đọc A của W1 §3.1, hiện thực hóa = audit Phase 3(ii). **Không xây
   product-core service thứ ba** (đọc B của W1 = re-tạo dual-authority đã
   giết pane).
2. **Conflict thật duy nhất giữa spec và kernel hiện trạng:** §4.3
   autonomy-theo-rủi-ro vs kernel **all-or-nothing gating** — mọi governed
   run hiện bắt buộc ≥1 human approval để seal, general lane ≥2
   (`kernel:spec.py:37` hard-code `["acceptance_contract_bound",
   "human_approval"]`; `app.py:2244` `checks.append(_approval_check)` chỉ
   đi qua đường approve-decision). TaskMode dial tồn tại trong ontology
   (`models.py:22-27`) nhưng **unreachable qua API**: cả 5 intake
   call-site hard-code `GOVERNED_OUTCOME` (`app.py:1459,1714,2504,2582,
   2957`). Spec §4.3 biến P1-plan của council cũ thành requirement.
3. **§4.1 "ưu tiên native capabilities" vs lane bị cắt 6/8: conflict đã
   được giải bởi audit** (DROP toàn bộ adapter-profile machinery) — spec
   ratify quyết định đó. Conflict residual: §4.1 full-capability × §9
   egress — general lane upstream không có egress gate; mở capability mà
   không có model-policy + tool-egress layer = vi phạm §9 (giữ và siết
   Q-W1.3 của W1).
4. **Unified UX rẻ hơn tưởng tượng:** upstream workspace trên
   `product/vnext` đã có 6/7 surface của spec §3.3 (chats, projects,
   capabilities center, agents, scheduled-tasks, trash + seam
   `workspace/extensions/[namespace]/[surface_id]` → `PluginPage`). Pane
   `/ewcp` (3.224 LOC components + 260 LOC frame, self-contained) đang
   duplicate một mini-workbench — spec §3.1 khiến gallery-as-entry-point
   sai về kiến trúc bất kể chi phí. Phần chưa ai định giá: governed
   intake UX (slot-bound uploads + contract card) = build mới.
5. **Cost engineering: kernel cover ~30% spec §8** — phần *enforcement*
   khó nhất (reserve/charge/ledger/cap/egress) đã có; toàn bộ phần
   breadth (estimation, escalation, aggregate budgets, non-model
   attribution, CpAO metric, routing) Missing/Partial — map §4.
6. **Verification: 4.5/6 tier có machinery** — thiếu ERP-as-source
   reconciliation, LLM-judge kind, và policy-validation tier cho
   governed writes (đúng chỗ spec §6.2 sẽ cần).
7. **KEEP/PORT/DROP: không verdict nào đổi** — matrix ERP-agnostic. Cần
   4 amendments về *plan/doc* (§6): §5 Odoo→ERPNext rescope, exploratory
   handoff đảo chiều, pack-gallery demote, Phase 4 lớn hơn audit ghi.

---

## 1. Q1 — Layer placement: "Product API & Product State" là gì cụ thể?

Spec §10 vẽ `EWCP Web Experience → Product API & Product State → Agent
Execution & Capability Access → [DeerFlow Harness | EWCP Business
Capabilities] → Deliverables/Review/Audit`. Spec §2.2 chia ownership:
UX-state (conversations/projects/workspaces) + governed-state (WorkRun
lifecycle, deliverables, acceptance, approval, audit, usage accounting).
Hai nhóm này **không cùng một chủ sở hữu tự nhiên** — đó là điểm spec
để mở và implementer phải chốt.

### Phương án A — mở rộng `kernel:api/app.py` thành Product API

**Ủng hộ:** governed-state tables đã nằm đây
(`persistence.py:52-125`: workruns/attempts/manifests/ledger/decisions/
idempotency/metric_events); không thêm deployable; một authority cho
governed domain; spec §2.2 phần governance-flavored map ~1:1.

**Chống:**
- Kernel auth = tenant-key M2M (`_tenant_keys_from_env` `app.py:225`) —
  không có khái niệm user/session; spec §2.2 "conversations/projects/
  workspaces" là per-user state → gắn vào kernel = rebuild auth ở sai chỗ.
- `app.py` đã là monolith 3.454 LOC bị audit flag "kernel-internal
  monolith debt" (audit §2a, verdict KEEP kèm note "tách sau") — mở rộng
  = nuôi debt.
- Kernel theo A+ là *capability server* M2M; biến nó thành user-facing
  Product API re-couple release cadence của governed core với UX churn.
- Upstream đã sở hữu conversations/projects natively
  (`vnext:frontend/src/app/workspace/{chats,projects}`) — nhân đôi =
  dual-authority, đúng lỗi đã giết pane (`council:` W3 D11).

**Verdict: REJECT vai trò Product API.** Giữ kernel = governed-domain
authority *sau* Product API (M2M); endpoint mới chỉ thêm khi capability
cần (vd governed-write proposal lifecycle §6.2).

### Phương án B — product extension package mới trên `product/vnext`

**Ủng hộ:**
- User identity/auth sống trên upstream Gateway (session/OIDC/PAT suite —
  audit S-series + `AUTH_DESIGN.md`); Product API theo định nghĩa là
  per-user.
- `AgentRuns` là process-local capability bound per-user
  (`vnext:backend/packages/extension-api/deerflow_extension_api/
  agent_runs.py:30-84` — "bound by the host to one user", per-op
  permission recheck) → adapter **chỉ** sống được host-side.
- AGENTS.md upstream: extension-first evaluation.
- Audit Phase 3(ii) đã thiết kế đúng hình này: ExecutionRun/Artifact/
  VerificationRun model phía product, "runtime refs là fields, không phải
  naming convention".

**Chống:**
- Store mới cho ExecutionRun = dual-authority tái sinh thành
  dual-**store** — chỉ neutralize được nếu ExecutionRun giữ *references*
  (`runtime_thread_id`/`runtime_run_id`/kernel `workrun_id`) và KHÔNG
  copy status governed. Đây là design rule phải pin: ExecutionRun là
  projection, governed truth đọc live từ kernel.
- +1 package để version/test/deploy; version-skew product↔kernel (audit
  §7.2 đã list: contract test lockstep).
- AgentRuns chỉ bind `SESSION`/`AUTH_DISABLED` (`extension_agent_runs.py
  :51-61` per audit S1 — PAT bị loại) → scheduler/repair non-request runs
  cần system-identity path chưa có upstream [gap — audit §7.3 #1].

**Verdict: ACCEPT** — đây là "Product API & Product State" deployable,
scope = product-plane state (ExecutionRun projection, workspace/convo
parentage, artifact view-model) + M2M call xuống kernel.

### Phương án C — thuần DeerFlow native state

**Ủng hộ:** zero machinery mới; threads/checkpoints/artifacts/upload đã
durable upstream.

**Chống:** upstream state không express được governed semantics — không
manifest/seal/contract/decision-kind/spend-ledger; threads disposable-by-
design vs audit-grade retention spec §9; cap-per-run + idempotent-close
cần store keyed `workrun_id` upstream không có; spec §2.2 gán các mục đó
cho EWCP, không phải DeerFlow.

**Verdict: REJECT nếu là đáp án duy nhất.** Đúng cho runtime/conversation
slice (chat state, thread history) — governed slice không sống được ở đây.

### Chốt Q1

```
EWCP Web Experience (vNext frontend)
  → Product API & Product State =
      upstream Gateway API (runtime + UX-state authority, native)
      + extension package ewcp-vnext (ExecutionRun projection + join)   [B]
      + kernel HTTP API (governed authority — WorkRun/manifest/ledger/
        decisions/contract; M2M auth)                                    [A-thu hẹp]
  → Agent Execution & Capability Access = AgentRuns + run-events/SSE +
    uploads + model-policy hook (audit §3, 4 seam)
  → [DeerFlow harness | kernel capability server]
```

Risk đánh đổi cần nói thẳng: composite này = hai store join bằng refs —
failure mode là drift (ExecutionRun ≠ kernel workrun status). Pin rule:
**ExecutionRun không bao giờ store governed status** — chỉ refs + tối đa
cache-có-TTL; truth governed đọc live. [verdict reviewer]

---

## 2. Q2 — Conflict detection

### 2.1 §4.3 autonomy-theo-rủi-ro vs kernel all-or-nothing — CONFLICT THẬT

**Evidence (đo trên `7b80db9`):**

- General lane hard-code 2 required checks: `spec.py:37`
  `required = ["acceptance_contract_bound", "human_approval"]`.
- `_v_human_approval` (`engine.py:326-336`): FAIL seal nếu không có
  decision `kind="approval"`, `answer="approve"`, status DECIDED.
  (Lệch cite: W4 ghi `engine.py:300-311` — file đã drift sau merge;
  claim đúng, dòng sai.)
- Pack lane: `required_checks` không chứa `human_approval`
  (`invoice_recon/spec.py:379`, `three_way_match/spec.py:552-557`) — nhưng
  **đường seal duy nhất** vẫn đi qua human approve: `POST
  /workruns/{id}/decisions` answer=approve → `checks.append(
  _approval_check(decision))` → `engine.close` (`app.py:2244-2247`).
  Tức mọi governed run cần ≥1 human touch; general lane ≥2
  (contract_approval + approve). Khớp W4 §2.2 ("governance là
  all-or-nothing") và W1 §1 ("≥2 interventions/run").
- TaskMode dial tồn tại (`models.py:22-27` EXPLORATORY /
  GOVERNED_WORKFLOW / GOVERNED_OUTCOME) và có semantics
  (`run.py:222` EXPLORATORY cấm verify; `run.py:230` GOVERNED_OUTCOME
  enforce required_checks) — nhưng **5/5 intake call-site hard-code
  `GOVERNED_OUTCOME`** (`app.py:1459,1714,2504,2582,2957`): dial không
  reachable qua API. GrantIssuer-mint-theo-TaskMode là thiết kế đã ghi
  (`docs/strategy/DECISIONS_2026-10.md` Q9 `:18`) nhưng chưa wire.

**Đọc hai tầng — spec và kernel không cùng granularity:** spec §4.3 nói
per-*action* (read-only auto / local-write sandbox / external-write
policy±approval / high-impact mandatory+evidence); kernel gate là
per-*run*. Hai lớp có thể cộng tồn — CapabilityGateway đã có grant
grammar `(verb, resource_pattern)` (`gateway.py:45-68`, wildcard `*`
chặn non-read `:76`) là substrate cho per-action tier. Cái thiếu:
(i) TaskMode plumb tới intake; (ii) required_checks theo mode;
(iii) classifier map action→tier [suy luận — chưa có design].

**Attack-both-sides:**
- *Bênh kernel status quo:* uniform gate = fail-closed default, rẻ khi
  volume nhỏ, và đã chứng minh bắt được lỗi thật (vanilla lane ship số
  sai lặng lẽ — council §1 t2). Nới gate theo classifier chưa-verify =
  mở approval cho nhầm run.
- *Bênh spec:* gate phẳng phạt cả read-only governed query (2 human
  touch cho 1 report) — đúng anti-pattern spec §4.3 chỉ ra, và khóa
  invariant-4 autonomy dial vĩnh viễn nếu không có enforcement path.
- *Đề xuất:* **mode-driven gating trước** (deterministic, rẻ):
  GOVERNED_OUTCOME giữ 2 gate; GOVERNED_WORKFLOW = contract-checks seal
  không human_approval; EXPLORATORY = không seal. Risk-classifier
  (gate-theo-rủi-ro thật của spec) là bước sau — cần evidence trước khi
  tin nó phân loại đúng. Đây là enforcement path invariant-4 mà W4 §2.2
  đã chỉ; spec §4.3 chỉ nâng nó lên thành requirement, không thêm design.

### 2.2 §4.1 native capabilities vs lane gimp 6/8 — ĐÃ RESOLVE (kèm caveat)

Gimped set đo trên `fork:foundation_port.py`: `EWCP_TOOL_GROUPS=
("file:read","file:write","bash")` (`:~58-60`), `_DISABLED_BUILTIN_TOOLS=
{ask_clarification, view_image}` (`:~64`), `subagent_enabled=False`
(`:~150`), `include_mcp=False`, `include_conversation_reader=False`,
stamp `non_interactive`+`disable_clarification` (`:~120-160`),
`memory_enabled:false`, `net_mode=deny_all` (`kernel:port.py:72`).
W4 verify: 6/8 cái OFF không invariant nào đòi — design debt.

Audit đã verdict DROP toàn bộ machinery đó (`foundation/*` 1.677 LOC +
`workspace/primitive` 295 + `taskstate` 126); spec §4.1 ("Không tự xây
lại model/tool loop…") ratify — adapter profile tự chế chính là
"framework tự chế" spec cấm.

**Conflict residual thật** (W1 §3.3 đã flag, siết lại): §4.1 muốn full
capability, §9 muốn egress/tenant/audit — **upstream lane không có egress
gate** (`DataEgressPolicy` chỉ enforce trong `model_broker.complete`
`:164`, tức chỉ governed calls). Mở native tools (browser/MCP/net) trên
lane không có tool-egress = vi phạm §9; không mở = vi phạm §4.1. Chỗ đứng
duy nhất cho cả hai = model-policy layer + tool-level egress của audit
Phase 5 — **Phase 5 là spec-mandatory, không phải optional polish.**

---

## 3. Q3 — Unified UX feasibility

### Hiện trạng (đo)

- Pane `/ewcp` trên `fork:`: `app/ewcp/page.tsx` 260 LOC + `src/ewcp/`
  3.224 LOC (10 components: task-thread 623, studio-card 414, verify-view
  356, general-card 254, task-list 167, pack-gallery 140, decision-card
  121, manifest-card 112, share-verify-link 78, unverified-badge 32; +
  api/registry/labels/exploratory). Gallery-pack-centric: intake = chọn
  pack → upload slots → run card.
- Self-contained: dep duy nhất `@/core/threads` qua `exploratory.ts` —
  handoff **re-intake only, never promote** (verify trực tiếp: pane
  materialize thread upstream + prefill composer, user vẫn tự send; pane
  không chạy agent).
- Upstream `vnext:` workspace **đã có** spec §3.3 surfaces:

| spec §3.3 surface | Trên `53df22bd` |
|---|---|
| Chat / Home | `workspace/chats/[thread_id]` ✓ |
| Projects & Workspaces | `workspace/projects/[id]` ✓ |
| Active Tasks / Execution Timeline | thread run view + `scheduled-tasks` — Partial (ExecutionRun view = REPLACE của audit) |
| Files & Deliverables | `app/artifacts` + uploads API — Partial (sealed/integrity view = PORT) |
| Review / Approval | **Missing** — nhưng seam có: interrupt cards + `PluginPage` |
| Skills, Plugins & Capabilities | `workspace/capabilities` = CapabilityCenter 3 tabs (plugins/skills/extensions) ✓ |
| Admin/Models/Usage/Audit | models config có; usage/audit dashboard Missing |

- Seam mount governed views: `workspace/extensions/[namespace]/
  [surface_id]/page.tsx` → `PluginPage` — full-stack plugin surface
  contribution point, đúng chỗ cho manifest-card/decision-card/
  verify-view/unverified-badge (self-contained, PORT trong matrix).

### Cost analysis

- Audit đã định giá phần di chuyển: PORT 18 files ~2.5k LOC + REPLACE
  ~4.9k LOC; pane frame (260 LOC) + mini-workbench duplicate chết theo
  DROP. Tổng trong 9–13.5 sess của plan.
- **Chi phí chưa ai định giá:** governed intake UX mới — map
  files→`InputReq` slots + contract-approval card trong unified flow.
  Upstream có uploads + interrupts nhưng không có "slot contract" UI
  [Missing — estimate riêng ~0.5–1 sess, suy luận].
- Attack-both-sides:
  - *Ủng hộ unified:* pane duplicate một workbench thu nhỏ (task list +
    thread + composer + creds strip) — giữ nó = trả maintenance mãi cho
    UX song song và không hưởng cải tiến workspace upstream; spec §3.1
    "không bắt user chọn pack" khiến gallery-as-entry-point sai kiến
    trúc bất kể LOC.
  - *Chống unified:* (i) "agent tự chọn capability" đẩy gánh discover-
    ability sang `workspace/capabilities` — pack-gallery PORT đã nhắm
    đúng đó nhưng Role-Pack browse UX chưa có; (ii) chiều handoff
    **đảo**: trên vNext primary surface = workbench chat, governed
    execution là *escalation* (chat → governed run), ngược với
    pane→workbench handoff hiện tại — `exploratory.ts` encode chiều CŨ
    ("re-intake khi governed dead-ends"); cần chiều mới "promote thread
    → governed ExecutionRun" [design mới, nằm trong REPLACE].

**Verdict:** unified UX trên deer-flow frontend khả thi và rẻ hơn
maintenance-shape hiện tại; matrix PORT/REPLACE/DROP đã đúng — không cần
đổi verdict, cần 2 item mới (intake-UX build + promote-direction
handoff).

---

## 4. Q4 — Cost engineering fit (spec §8)

| Spec §8 | Reality | Gap |
|---|---|---|
| §8.1 model independence | Upstream `models/factory.py` multi-provider ✓; kernel `ModelBroker(client=…)` seam có nhưng impl duy nhất `gemini_client.py` | Routing theo capability/độ nhạy/độ trễ/quota/eval — **Missing** |
| §8.2 progressive loading, tool-output filtering | Upstream có (skills lazy-load, ToolOutputBudget, PII redaction) | — |
| §8.2 prompt caching | Upstream `claude_provider.py` 4-breakpoint — provider-specific, spec cho phép | — |
| §8.2 deterministic-instead-of-LLM | 4 packs + DeterministicExecutor ✓ | — |
| §8.2 selective subagents | Upstream opt-in ✓ | — |
| §8.2 async/batch inference | — | **Missing** (spec cho phép; không gấp) |
| §8.2 retry budgets/loop detect/early term | Upstream LOOP_DETECTION + recursion_limit; kernel BudgetGuard | — |
| §8.2 per-WorkRun budget | `vk-<wid>` + `cap_usd` + reserve/charge `llm_gateway.py:22-70` + ledger `SpendEntry` | per-user/per-tenant **aggregate** — Missing |
| §8.3 unit economics / CpAO | Data đủ (ledger + manifests + decisions) | **Metric chưa compute** — W1 §6.5; non-model attribution (sandbox CPU, tools, retries, infra) Missing — ledger chỉ meter LLM $ |
| §8.4 estimated budget / max-authorized / escalation | cap+spent+ledger có | **estimated budget, max-authorized ≠ cap, "permission to request escalation" — Missing** (field-level spec) |
| §8.4 hard enforcement = reservation/pre-check/output bound/reconcile | `BudgetGuard.reserve/charge` + `max_output_tokens` bound `model_broker.py:165-178` ✓ | — đúng chuẩn spec |
| §8 telemetry surface | `metric_events` (`persistence.py:112`) + `/metrics/summary` (`app.py:1751`) — intake/clarify/run-resolution | Telemetry hiện intake-focused, **không cost-focused**; dashboard UI Missing |

**Đọc tổng:** kernel có đúng phần khó nhất — *enforcement* core
(reservation + ledger + cap + egress fail-closed). Breadth của spec §8
(estimation, escalation, routing, attribution ngoài-model, batch, CpAO
metric, dashboard) ~toàn bộ Missing. Hai khoản đáng làm trước vì rẻ và
mở khóa North Star (§16): (i) CpAO aggregation trên data sẵn có;
(ii) estimated-budget + escalation fields (schema nhẹ trên
WorkRun/BudgetGuard). Routing/escalation theo quality là work lớn hơn —
nằm sau Solver Lab parity numbers.

---

## 5. Q5 — Verification stack (spec §7.2, 6 tier)

| Spec tier | Coverage | Evidence |
|---|---|---|
| 1. Structural validation | **Have** | `file_exists` `engine.py:131`, `file_opens` `:141`, `row_count` `:168` |
| 2. Deterministic calc/business | **Have** | `totals_reconcile` `:192`, `formula_check` `:281`, `pack_checks_pass` `:339`, pack-internal validators (dossier `checks.py` 541) |
| 3. Source-data reconciliation | **Partial** | Packs reconcile file-vs-file (invoice_recon XML↔books CSV). ERP-as-source tier **Missing** — chặn bởi connector, không phải engine (engine extend được: `VALIDATORS` dict `:410`) |
| 4. Policy & authorization | **Partial** | Prevention-side mạnh (grant scoping `gateway.py:45-68`, egress `policy/egress.py:43`, wildcard read-only `:76`). Verification-side chỉ có `acceptance_contract_bound` — **thiếu policy-validator** kiểu "write có khớp payload-hash đã duyệt" (spec §6.2 sẽ cần cho ERP write) |
| 5. LLM qualitative eval | **Missing** | Không có LLM-judge validator kind. Spec ghi "khi cần" → thêm criterion kind optional là đủ, rẻ |
| 6. Human acceptance | **Have** — nhưng mandatory, không risk-scaled | `human_approval` + `_approval_check` `app.py:2244`; xung đột §4.3 đã phân tích §2.1 |

Ngoài tier list: seal HMAC `VerificationManifest` (`evidence.py:135`) +
public `/verify/{hash}` (`app.py:3166`) = third-party verifiability —
moat theo Q43, vượt spec.

**Verdict:** stack hiện có là superset của khung spec ở tier 1-2-6;
gap thật = tier 3 (ERP source) + tier 4 (payload-binding validator) +
tier 5 (optional judge). Cả 3 đều là *thêm validator kind*, không phải
engine mới — fit tốt.

---

## 6. Q6 — KEEP/PORT/DROP có cần sửa khi spec là north-star?

**Không verdict nào đổi.** Matrix ERP-agnostic (kernel modules + fork
delta không cite Odoo); spec củng cố 3 verdict có sẵn:

- DROP `page.tsx`/pane — spec §3.1 "một giao diện thống nhất" là điều
  kiện chết của pane.
- DROP `foundation/*` + filesystem protocol — spec §4.1 "không tự xây
  lại model/tool loop" ratify.
- KEEP kernel full-scope (packs + seal + verify + broker + intake
  channels) — spec §10 "EWCP Kernel hiện có tiếp tục được khai thác" +
  §7.2 "giữ VerificationManifest/evidence/sealing/validators".

**4 amendments cần thiết (về plan/doc, không phải verdict):**

1. **Audit §5 Odoo → ERPNext rescope.** §5.3 open questions phần lớn đã
   được blueprint trả lời: edition = self-hosted ERPNext v16 pinned-SHA;
   deployment = frappe_docker custom image; read+write theo governed
   actions §4; câu "ERP-agnostic connector?" → blueprint §1 trả lời
   "Odoo adapter later when demand" = seam `ErpPort`-nhẹ có lý do tồn
   tại nhưng ERPNext-first. Mở mới: **đánh giá Frappe Assistant Core
   làm transport** (W1 Q-W1.2) — Odoo không có equivalent, audit §5
   viết trước khi biết.
2. **`exploratory.ts` REPLACE — semantics đảo chiều.** Handoff hiện
   tại = governed dead-end → re-intake vào chat. Trên vNext chiều đúng
   = chat → *promote* thành governed ExecutionRun khi task cần outcome.
   Verdict REPLACE đứng; thiết kế mới ngược hướng [cần design — escalation
   contract: intent+files → TaskRequest].
3. **`pack-gallery` PORT — demote scope.** Từ intake entry-point thành
   discovery/admin surface dưới `workspace/capabilities` (spec §3.1 cấm
   gallery-as-entry; capability *catalog* vẫn cần cho admin/discovery).
4. **Phase 4 lớn hơn audit ghi.** "Odoo integration ~1–3 sess" → ERPNext
   integration = `erp-ewcp-bridge` app (DocTypes + whitelisted methods +
   signed events per blueprint §3-4) + ERP Integration Gateway + governed
   write machinery: **payload-hash binding + UNKNOWN-state reconcile**
   (cả hai Missing toàn phần — W1 §1 §6 table). Estimate mới:
   ~3–5 sess [suy luận — blueprint scope lớn hơn "1 capability gọi API"].
5. **Model policy layer (Phase 5) = spec-mandatory** (§8+§9), không phải
   polish — ghi lại priority này trong plan.

---

## 7. Verdict + gate questions

**Verdict:** Spec §10 fit Option A+ với điều kiện pin "Product API &
Product State" = 3-layer composite (§1). Hai conflict thật: §4.3 vs
all-or-nothing gating (fix = TaskMode-plumbing + mode-driven required
checks — trước khi mơ risk-classifier) và §4.1×§9 (native capability chỉ
mở cùng lúc với model-policy+tool-egress layer). Unified UX khả thi, rẻ
hơn pane-parity maintenance. Gap lớn nhất không nằm ở architecture mà ở
cost breadth (§8), governed ERP write machinery (§6.2), và ERP-source
verification tier (§7.2) — tất cả đã nằm trong audit plan nhưng
under-ordered.

**Gate questions cho founder:**

- **Q-W3.1 — Pin 3-layer reading vào spec §10:** amend "Product API &
  Product State được hiện thực bởi DeerFlow Gateway + extension
  ExecutionRun-projection + kernel HTTP (governed authority); không
  product-core service thứ ba"? Đề xuất: **CÓ** — khóa đọc A của W1
  bằng chữ, chặn đọc B trước khi ai implement.
- **Q-W3.2 — Mode-driven approval policy:** founder chốt mapping
  TaskMode→gates. Đề xuất: GOVERNED_OUTCOME = 2 gate giữ;
  GOVERNED_WORKFLOW = contract-checks seal, không `human_approval`
  bắt buộc; EXPLORATORY = không seal (đã enforce `run.py:222`).
  Risk-classifier theo rủi-ro của spec §4.3 = phase sau, gated bằng
  evidence.
- **Q-W3.3 — Governed ERP write machinery đứng ở đâu:** payload-hash
  binding + UNKNOWN-write reconcile — kernel-side (audit-grade, reusable
  cho mọi external write) hay `erp-ewcp-bridge`-side (ERP-specific)?
  Đề xuất: **split** — kernel sở hữu approval-binding + UNKNOWN state
  machine (generic); bridge sở hữu ERP-side idempotency/commit/reconcile
  read-back. Cần founder duyệt vì nó đặt boundary mới trong kernel.
- **Q-W3.4 — Intake UX mới:** governed intake (slot uploads + contract
  card) không có equivalent upstream — build như extension surface
  (`PluginPage` seam) hay nhét vào chat flow (agent hỏi slot qua
  interrupt/`ask_clarification`)? Đề xuất: **chat-interrupt trước** —
  khớp unified UX + "không bắt user chọn pack"; extension surface sau
  khi có 2+ capabilities ERP thật (không thiết kế trên n=0 — cùng logic
  W1 Q-W1.4).

---

## 8. Phần không đo được

- Effort thật của governed-intake UX (chat-interrupt vs surface) —
  [suy luận ~0.5–1 sess; cần spike trên upstream interrupt contract].
- ExecutionRun projection drift risk — design-rule proposed chưa từng
  được implement; [giả định] refs-not-copies là đủ.
- Phase 4 ERPNext estimate ~3–5 sess — [suy luận từ blueprint scope;
  bridge app chưa tồn tại, không LOC để đo].
- `PluginPage` surface contribution contract có đủ cho manifest/decision
  cards — seam tồn tại đã verify (`vnext:` ls-tree + page.tsx đọc
  PluginPage), nhưng contribution contract chi tiết chưa đọc
  [không đo được — nằm trong Phase 3 spike].

---

*Report DOCS-ONLY. Không code nào ngoài
`docs/reviews/erpnext-council-2026-10/` bị động vào. Session:
`devin-f0592a0590de410a86c3d253d4227e47`.*
