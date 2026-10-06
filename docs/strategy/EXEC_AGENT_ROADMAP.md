# EXEC_AGENT_ROADMAP — Lộ trình build general-purpose execution agent

> Status: ROADMAP DOC — sequencing plan cho exec-agent track. Binding
> khi founder duyệt; thay đổi milestone order/scope = decision mới, sửa
> ở đây + ghi `DECISIONS_2026-10.md` nếu là founder call.
>
> Inputs: `EXEC_AGENT_ARCH.md` (target architecture + wire W1–W7 +
> ADR-E1..E4), `docs/specs/005-foundation-agent-slice.md` (spec slice
> đầu — **merged**, chi tiết hóa arch), founder decisions Q33–Q36
> (`DECISIONS_2026-10.md` batch 6), `DEVELOPMENT_STRATEGY.md` §3
> (format milestone doc này kế thừa), code verify trên
> `main@92bbd39`.
>
> Đơn vị estimate: **1 Devin-session** = một work-block cỡ một PR lớn
> (tham chiếu: pack mới ~1–2 sessions, kernel hardening PR#3 ~1–2).
> Estimate là [suy luận] từ blast radius, không phải cam kết.

## 0. Direction đã chốt (không mở lại)

- **Q33** — EWCP = general-purpose execution agent; outcome packs =
  fast-path, general agent = fallback khi router không map pack.
- **Q34** — Harness = reuse deer-flow fork (ewcp-product); không tự
  build agent loop trong kernel repo.
- **Q35** — Sandbox = subprocess + workspace dir + network policy +
  resource limits; P0 = `LocalSandboxProvider`, không E2B.
- **Q36** — AcceptanceContract per-run cho task ngoài pack.

Đã diễn ra kể từ khi chốt direction (cập nhật để không lên lịch việc
đang chạy):

- **Spec 005 merged** (`docs/specs/005-foundation-agent-slice.md`):
  vertical slice gộp bridge + workspace + sandbox + catalog-v1 +
  intake fallback + AcceptanceContract + TaskState thành một khối
  build (D1–D11). Đây là implementation spec binding cho slice.
- **Kernel boundary work in-flight** (branch
  `devin/1791250196-kernel-boundary` + `docs/adr/0003`): ExecutionContext
  + AttemptStatus + per-attempt lineage + INTERRUPTED + decided_by
  principal + budget reservation — tức ADR-E4/E2/E3 + §5.1 #7/#8 của
  arch doc.

## 1. Sequencing logic — đối chiếu thứ tự gợi ý

Thứ tự gợi ý đầu vào: boundary fixes → harness bridge →
workspace+sandbox → capability catalog → router fallback →
AcceptanceContract+seal → task-state → checkpoint/resume → demo.

Điểm cần quyết trong thứ tự đó: **fallback trước hay contract trước?**
- Fallback không có contract chỉ sản xuất artifact UNVERIFIED — trùng
  lane exploratory đã có (Q24), không phải governed execution của Q33.
- Contract không có fallback = mechanism không có traffic.

Spec 005 giải quyết bằng cách **ship cả hai trong cùng slice**:
contract mint per-run (agent propose → human approve → kernel bind)
là cơ chế duy nhất để general run close, nên fallback không bao giờ
tồn tại không-contract. Roadmap giữ milestones rời để đo coverage
per-primitive, nhưng thực thi gom vào M-EA1 theo spec — không tách
slice ra làm lại (re-work đã-spec là anti-goal).

```
IN FLIGHT ──────────────────────────────────────────────
M-EA0 boundary ──┐
                 ├─→ M-EA1 slice (spec 005) ─┬─→ M-EA2 invoke
M-EA0 ADR/E3 ────┘                           ├─→ M-EA3 model-gov (W5)
POST-SLICE ──────────────────────────────────┼─→ M-EA4 durability
                                             ├─→ M-EA5 hardening
                                             └─→ M-EA6 demo e2e
```

## 2. Milestones

### Phase EA-A — Spine: lineage sạch + slice chạy governed

**Demo cuối phase** (≈ spec 005 §1 golden path): intent ngoài pack
("30 file xlsx chi nhánh — đối chiếu master, sửa, xuất báo cáo") →
attempt PLAN đề xuất contract → human approve → sandbox execute →
declare_done → approve → VERIFIED + sealed manifest + `/verify` link.
Lane này chạy hẳn qua kernel WorkRun — không đếm bare harness thread.

---

#### M-EA0 — Kernel boundary fixes — **IN FLIGHT**

Branch `devin/1791250196-kernel-boundary` đang chở: ADR 0003
(ExecutionContext + Attempt lineage), AttemptStatus enum, INTERRUPTED,
`decided_by` từ authenticated principal (fix §5.1 #7), budget
reserve-then-reconcile (fix #8).

**Scope giữ:** ExecutionContext identity (grant bind
`run.workrun_id`, không `task.task_id`), AttemptStatus riêng (attempt
không bao giờ VERIFIED), per-attempt receipt/deliverables,
INTERRUPTED non-terminal, principal-derived decided_by, budget
reservation.
**Estimate:** còn ~1 session (branch đã có phần lớn diff).
**Depends on:** — (đang chạy).
**DoD / acceptance:**
- Grant mint WorkRun A reject ở WorkRun B cùng task (replay fix).
- `attempt.status = VERIFIED` type-impossible; corrections giữ
  artifact của mọi attempt (lineage không clear).
- `decided_by` không nhận từ request body; over-cap spend vẫn ghi
  ledger (reserve → reconcile).
- Deterministic run crash → FAILED (unchanged); `pytest -q` green.
**Kill criteria:** conflict với spec-005 implementation trên cùng
`run.py`/`app.py` không resolve được → merge boundary trước, rebase
slice (boundary là đáy mọi lane).

---

#### M-EA1 — Foundation slice (spec 005) — **SPEC MERGED, build tiếp theo**

Một slice chở 6 primitive council gọi là thiếu — mỗi cái ở mức v1:

| Primitive | Spec 005 answer | Deferred sang post-slice |
|---|---|---|
| Harness bridge (W2) | `FoundationPort` + `DeerFlowPortImpl` embedded, `thread_id=ewcp-<workrun_id>` | background queue |
| Workspace + sandbox | `Workspace` facade + `EwcpSandboxProvider` (unshare `-Urn` netns deny-all + rlimits + env whitelist) | fs jail, allowlist net mode |
| Capability catalog | `CapabilityRegistry` → `catalog.json` + `capabilities/*.md` (filesystem disclosure) | invoke execution → M-EA2 |
| Router fallback | intake fallback khi `foundation_port` hiện diện; `assist_available` telemetry giữ | — |
| AcceptanceContract | agent propose → `contract_approval` HumanDecision → kernel checks engine → `kind="contract"` deliverable + binding check (manifest schema không đổi) | full ADR-E1 (manifest v2 + planner-mint từ ValidatorRegistry) → M-EA5 nếu cần |
| Task-state | `state.json` agent-owned + `checkpoints/<seq>` + projection render | resume từ checkpoint → M-EA4 |

**Không có trong slice** (spec §9 — anti-scope v1, khớp §3 dưới):
browser, subagents, MCP trong lane, invoke_capability execution,
LLMGateway $-cap (ghi gap rõ vs invariant 7 — token ledger có,
enforcement là `run_budget_s`/`max_attempts`), email→general,
checkpoint-resume, fs jail.

**Build:** theo spec §10 module map + §10.1 test list (tests-first);
companion PR trên ewcp-product (`foundation_port.py` + plugin config
+ `config.yaml` sandbox.use + agent profile `ewcp-general`).
**Estimate:** 3–4 sessions (kernel ~1.5k LoC mới + fork adapter +
e2e debug; spec đã đủ chi tiết để không cần hỏi).
**Depends on:** M-EA0 merge trước (cùng đụng `run.py`/`app.py`/
`persistence.py` — slice build trên lineage sạch).

**DoD / acceptance:** AC1–AC10 nguyên văn của spec §12 — gồm:
unmatched intent → WorkRun `outcome_type="general"`; contract
approve → execute → declare_done → CANDIDATE → approve → VERIFIED
manifest (binding check `acceptance_contract_bound`); sandbox netns
deny-all proof (urllib fail trong turn); env whitelist không leak
`*_KEY`/`*_TOKEN*`; revise_contract → v2 → seal v2; demo <5 phút.

**Kill criteria:**
- `DeerFlowClient` embedded không drive được không sửa upstream
  >8 file (UPSTREAM_TOUCH) → escalate — falsifier thật của Q34.
- `unshare` probe fail VÀ soft-mode proxy bị bypass trivially trong
  test → lane chỉ demo-tenant, hard-net là blocker cho traffic thật.
- Slice >6 sessions → cắt ngang: land intake→PLAN→contract→execute
  trước, revision-loop (revise→v2) vào follow-up.

---

### Phase EA-B — Lane hoàn chỉnh: packs là tools, model qua gateway

**Demo cuối phase:** general run tự `invoke_capability("invoice_recon")`
giữa run → sub-run governed sealed → parent kể evidence có hash; +
demo lane chịu $-cap thật (call thứ N vượt cap → deny + ledger ghi).

---

#### M-EA2 — Governed invoke: pack-as-capability execution

**Scope:** mở `invoke_capability` (spec D11 deferred `invoke_deferred`):
envelope → kernel spawn governed sub-run qua path `/tasks` hiện hữu
(in-process, idempotency `sha256(parent_workrun_id, capability,
attempt_seq)`) → trả `{run_view, manifest_hash, deliverable_refs}`.
Unreserve `pack_checks_pass` criterion (contract của parent có thể
require sub-run seal). Deeper discovery: nếu `catalog.json` files
không đủ, project vào `tool_search`/`describe_skill` của harness.
**Estimate:** 1–1.5 sessions.
**Depends on:** M-EA1.
**DoD:** mid-run invoke → sub-run sealed manifest; trust rule —
pack seal không promote artifact parent (parent contract tự verify);
invoke thiếu grant → deny; retry cùng idempotency key → không dup.
**Kill:** trust boundary leak (sub-run seal launder artifact parent)
→ giữ `invoke_deferred`, ship docs khuyên user chạy governed lane.

---

#### M-EA3 — Model governance: W5 LLMGateway path + $-cap

**Scope:** đóng gap invariant-7 spec đã ghi (general lane gọi model
qua deer-flow model path, không qua kernel LLMGateway): adapter
LangChain-compatible bọc `ModelClient.complete()` cấp cho agent
profile `ewcp-general`; virtual key per WorkRun; `BudgetGuard`
hard-cap (reserve/reconcile từ M-EA0); ledger ghi spend có giá.
Nếu adapter không khả thi không-sửa-upstream → option B:
kernel-side proxy `ModelClient` do `DeerFlowPortImpl` inject, hoặc
đổi sang harness config "model chỉ resolve qua gateway URL".
**Estimate:** 1–1.5 sessions.
**Depends on:** M-EA0 (budget reservation), M-EA1.
**DoD:** spy test 100% paid calls lane general qua gateway; over-cap
→ deny trước call + spend recorded; `$` xuất hiện trong run view.
**Kill:** không wrap được không phá boxed-dirs rule → escalate
founder chọn (a) accept gap có docs + turn caps only, (b) sửa
upstream có kiểm soát. KHÔNG ship traffic thật với gap mở —
invariant 7 là moat-claim, silent breach = debt âm thầm.

---

### Phase EA-C — Trust cho traffic thật: durability + residency

**Demo cuối phase:** kill -9 giữa execute turn → restart → run
INTERRUPTED → resume → VERIFIED; egress audit pass (sandbox không
mở socket ngoài allowlist; model egress chỉ đi provider được classify).

---

#### M-EA4 — Durability & horizon

**Scope:** (a) checkpoint-resume — process crash → INTERRUPTED
(M-EA0) → `resume()` khôi phục từ `checkpoints/<seq>` + harness
thread state, không attempt trắng; deterministic packs giữ
FAILED-on-crash (pinning test). (b) backgrounding — turn >
request timeout: run chạy ngoài request lifecycle (worker queue
in-process hoặc thread + status polling; deployment nginx timeout
không còn là cap — spec §13 note). (c) email-intake → general
fallback + scheduled general runs (reuse `kernel/schedule.py`).
**Estimate:** 1.5–2 sessions.
**Depends on:** M-EA0 (INTERRUPTED), M-EA1.
**DoD:** kill -9 mid-execute → resume → VERIFIED, không duplicate
side effect (idempotency + keyed locks); run 10-phút vượt request
timeout vẫn hoàn thành; email unmatched → general WorkRun.
**Kill:** resume corrupt/nondeterministic ≥2 test scenarios →
giữ honest FAILED + retry-as-new-task (spec v1 semantics), resume
defer thành debt ghi trigger.

---

#### M-EA5 — Residency & hardening cho tenant thật

**Scope:** fs jail cho sandbox (chroot/bwrap — spec §AC5 ghi residual:
LocalSandbox "not a security boundary", subprocess vẫn đọc host fs
theo uid gateway); `allowlist` net mode (egress proxy + allowlist
thay deny-all khi task cần fetch); `DataEgressPolicy` per-tenant
(Q38 answer → code); seal key-id + rotation doc; DecisionOption
typed enums; workspace retention/cleanup job (thread dirs ngoài
`work/` sweep hiện tại — spec §3.1 NOTE). Full ADR-E1 (manifest v2
`contract_id`/`contract_hash` fields + planner-mint contract từ
`ValidatorRegistry` cho pack checks) chỉ build nếu traffic cho thấy
`kind="contract"` deliverable binding không đủ — [suy luận: v1
binding đã đủ cho verify-side, manifest v2 là portability/nice-to-have].
**Estimate:** 1.5–2 sessions (mỗi item tách PR được).
**Depends on:** M-EA1; Q38 cho egress item.
**DoD:** fs-jail test (đọc `/etc` từ bash → deny); allowlist mode
chỉ mở host được liệt kê; DataEgressPolicy deny đúng classification;
retention job xóa thread dirs quá TTL.
**Kill:** item nào block bởi upstream → defer với trigger "first
real tenant"; không bundle với demo.

---

### Phase EA-D — Proof

#### M-EA6 — Demo e2e + re-evaluation gate

**Scope:** investor demo (Q18) full arc: unmatched VN business
intent → contract → sandbox → ask-back → VERIFIED → `/verify` link
shareable (public by design). Boundary audit: S4 checklist nâng cấp
cho agent lane (injection qua file → containment; UNVERIFIED không
leak seal surface). Debt triage còn lại (approval identity chi tiết,
provider catalog, attest/DSSE portability). `NEXT.md` rewrite: queue
= post-slice items + pack pull-triggers.
**Estimate:** 0.5–1 session.
**Depends on:** M-EA1 (tối thiểu); M-EA2/EA4 làm demo mạnh hơn
nhưng không bắt buộc.
**DoD:** demo script lạnh 3/3 lần clean state; không fail-open path
trong lane mới; `pytest -q` green.
**Kill:** ≥3 task candidates ngoài-pack không đóng VERIFIED →
thesis-level falsifier, escalate founder (không patch cho qua).
**Demo target (EA-D):** coverage (task bất kỳ) + governance
(contract + seal) + evidence (`/verify`); exit criteria theo Q15 —
"khách muốn data thật" → dedicated instance.

## 3. Tổng estimate

| Phase | Milestones | Sessions |
|---|---|---|
| EA-A spine | EA0 (đang chạy) + EA1 | 4–5 (còn ~3.5–4.5 chưa land) |
| EA-B lane đầy đủ | EA2 + EA3 | 2–3 |
| EA-C trust | EA4 + EA5 | 3–4 |
| EA-D proof | EA6 | 0.5–1 |
| **Tổng** | | **~8–11 sessions còn lại** |

Serial tối thiểu tới demo: EA0→EA1→EA6 ≈ 4–5. EA2/EA3/EA4/EA5
parallelizable sau EA1 (khác blast radius; EA5 items là PR rời).

## 4. Anti-scope — KHÔNG build trong track này

Kế thừa `DEVELOPMENT_STRATEGY.md` §4 + `EXEC_AGENT_ARCH.md` §6 +
spec 005 §9, siết cho exec-agent:

- **Browser / computer-use** mọi cấp độ (`view_image` tắt trong lane).
- **Multi-agent swarm / subagents** — `subagent_enabled=False`,
  `max_total_subagents=0`; `task`/`batch_task` tools không expose
  (xem Q40).
- **Temporal / durable-exec engine** (DBOS adopt) — durability =
  harness thread + TaskState checkpoints + kernel persistence
  (xem Q41).
- **Vector memory platform / DeerMem** — memory = workspace +
  state.json + compaction (spec 005 §9 ghi explicit).
- **Planner service** — planning trong agent loop + TaskState;
  contract proposal = lựa chọn-index, không service riêng.
- **Agent loop / middleware mới trong kernel repo** — adapter gọi
  DeerFlowClient, không reimplement (Q34).
- **Corpus/discovery search riêng** — catalog qua filesystem v1,
  `tool_search`/`describe_skill` nếu cần sâu hơn.
- **>0 outcome pack mới tới khi slice done** — freeze ở 4; packs
  sau pull bởi `demand_intents` + data thật (§6).
- **E2B / managed sandbox SaaS** — residency (Q35); AIO Docker =
  option sau khi có yêu cầu isolation mạnh hơn subprocess.
- **Dual model-path** — không paid-call nào ngoài LLMGateway sau
  M-EA3 (gap đã biết của slice phải đóng, không normalize).
- **FoundationPort-as-public-API / WORKFLOW executor / conformance
  port / Postgres / Redis / MinIO / A2A / policy DSL** — atlas
  DEFERRED, pull-trigger only.
- **Seal asymmetric/DSSE, provider catalog đầy đủ** — debt lane,
  trigger = portability/multi-provider need thật.

## 5. Gate questions cho founder (Q37+)

| # | Câu hỏi | Block | Đề xuất default |
|---|---|---|---|
| **Q37** | Contract-approval authority: spec 005 = human approve mọi run. Khi nào policy auto-approve được bật (low-risk contract classes)? | M-EA5 hardening, không block slice | Giữ human-approve mọi run; revisit khi có ≥20 runs không-sửa-contract (data, không đoán). |
| **Q38** | Model-context egress: Q16 waiver chỉ phủ router intent text; general lane gửi workspace/tool outputs tới model API. (a) Demo-tenant data classification? (b) Tenant thật: sensitive → refuse / redact / local model? | Demo OK qua Q5-amend-2 (non-sensitive); **block tenant thật + M-EA5** | Demo tenant = non-sensitive; tenant thật default refuse-egress trên data classified sensitive, local-model là follow-up option. |
| **Q39** | Run limits defaults: spec pin `max_attempts=8, turn=600s, run=3600s` + rlimits, `token_usd_per_mtok=0` (không $-cap tới M-EA3). Confirm hay siết? | M-EA1 config | Giữ defaults; thêm $-cap hard ở M-EA3. |
| **Q40** | Subagents (`task_tool`): spec tắt v1. Giữ OFF tới khi có single-agent eval, hay ON cho long tasks? | — (config flag) | OFF — review khuyên benchmark single-agent trước; eval sau khi lane có traffic. |
| **Q41** | DBOS spike (S3) đóng cho exec-agent scope? Durability = harness thread + checkpoints + reconcile→FAILED; kernel runs không cần DE engine tới khi có yêu cầu pause-đợi-ngày thật. | M-EA4 sequencing | Đóng S3 cho scope này; reopen nếu M-EA4 kill-test chứng minh không đủ hoặc approval-wait-ngày cần durable timer. |

Q29/Q30 (VBSE khách đầu? sao kê NH thật?) vẫn mở nhưng đổi vai trò:
không còn block pack #3–4 (đã ship) — giờ là pull-trigger của pack #5,
xem §6. Q31/Q32 moot (depth:breadth luân phiên thay bằng slice freeze;
perception giải quyết bởi general lane, không gallery).

## 6. Impact lên roadmap cũ

| Item cũ | Xử lý |
|---|---|
| **Pack #5 (`bank_gl_recon`/`settlement_recon`)** | DEFER hết EA6. Pull-trigger mới: (a) sao kê NH thật (Q30); (b) `demand_intents` telemetry ≥ ngưỡng; (c) — nuance mới — general lane làm recon ad-hoc 1 lần được rồi, pack-hóa chỉ khi volume lặp chứng minh validator đáng giá. Không build trước. |
| **Assist lane** (P4 + `assist_available` PR #72) | **Absorbed** — fallback lane của spec 005 chính là assist lane thật (câu hỏi ROUND2 "có thể không cần lane riêng" được trả lời: không cần, cần governed agent). Flag giữ làm telemetry → routed-fallback rate từ M-EA1. |
| **Gallery / proof-gallery** (P3) | Phần auto-render đã ship (ewcp-product #19). Proof-sharing fold vào M-EA6: `/verify/{hash}` là proof primitive — không build gallery riêng cho agent lane. Pane polish = task riêng trên fork, không block kernel. |
| **M-2 LLM_STEP** (suggest/định khoản, 5 điều kiện) | Re-evaluate sau slice: account-selection general lane làm ad-hoc được; nếu vẫn build governed step, 5-điều-kiện gate giữ nguyên. |
| **Spikes** | S3 DBOS → Q41 (đề xuất đóng). S4 injection → **kéo sớm vào M-EA1 acceptance**: agent lane = attack surface lớn hơn (model-originated commands trong sandbox). S6 $/verified-outcome → đo được khi lane có traffic + M-EA3 $-cap. S7 judge → chỉ khi contract validators cần judge. S5 Odoo → DEFERRED nguyên. S8 Zalo → cancelled (founder bỏ qua). S2 loop-200-LoC → optional song song. |
| **G3 substrate gate** | Thu hẹp: agent-lane substrate = deer-flow harness (Q34). G3 còn mở chỉ cho kernel durable-exec → gần như moot theo Q41. |
| **`docs/NEXT.md` items 17+** | Item 18 (S8) → cancelled. Item 19 concierge A/B → founder-executable, độc lập. Item 20 M-1 remnants → phần lớn shipped. Follow-ups spec §11 (grant-task_id lane cũ — M-EA0 đang fix; workspace cleanup; invoke_deferred→real; allowlist mode) map vào milestones trên. Queue mới = milestones đây; rewrite ở M-EA6. |
| **Depth items P2** (dossier fields, currency-aware…) | Phần shipped (PR #70); remainder pull-only khi pack work mở lại sau EA6. |

## 7. Risks chủ động theo dõi

- **Harness-reuse falsifier (Q34):** DeerFlowClient embedded không
  drive được không phá boxed-dirs → escalate, không âm thầm fork.
- **Invariant-7 gap window:** từ M-EA1 land tới M-EA3 close, lane
  general gọi model ngoài gateway — giới hạn: chỉ demo-tenant
  non-sensitive, không real traffic (flag trong PR, Q38).
- **Contract-approval fatigue:** human-approve mọi run có thể
  bottleneck UX — Q37 threshold theo data.
- **Resume giả:** checkpoint replay silent-corrupt → M-EA4 kill
  criteria cấm ship resume không pass kill-test.
- **Evidence laundering:** pack-seal không promote parent artifact —
  pinning test ở M-EA2.
- **Sandbox không phải security boundary** (spec AC5 residual):
  không fs jail v1 — ghi rõ trong PR + UI/run-view `sandbox_net`
  flag; chroot/bwrap ở M-EA5.
