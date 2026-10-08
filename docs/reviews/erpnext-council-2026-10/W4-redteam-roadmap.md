# W4 — Red-team spec + Unified Sequencing Roadmap

**Ngày:** 2026-10-08 · **Vai trò:** red-team + sequencing strategist
**Đối tượng:** spec `1.txt` (665 dòng, "Enterprise AI Work Platform", gốc Odoo —
foundation đã đổi sang ERPNext) + `ERPNext_EWCP_Implementation_Blueprint_2026.md`
+ toàn bộ council artifacts trước (vnext-council, erpnext-council W1/W2, audit
`docs/vnext/MIGRATION_AUDIT.md`).

**Revisions đã kiểm chứng trong session này:**

| Artifact | Ref/SHA | Ghi chú |
|---|---|---|
| kernel `enterprise-work-control-plane` | `main` @ `91fe653` | 810 tests collect được; P0 protocol-edge đã merge (PR #92) |
| `ewcp-product` | `origin/product/vnext` (= upstream tip `53df22bd` + audit doc) | dev-line, MIGRATION_AUDIT merged |
| `hoangtien07/erpnext` | `version-16`/`release/erp-v16.x` @ `7474d9e7` | mirror sạch, 0 delta |
| ERPNext deploy session | `devin-710328a0...` (waiting_for_user) | **G0 xong: image `enterprise-suite-erp:v16.50.0-1` 8.64GB build-verify OK; app skeleton + platform-deploy parked ở `suite/g0-bootstrap-*`; CHƯA có site chạy, chờ founder tạo 2 repo** |
| vNext Phase 1 session | `devin-7f08bf6c...` (running) | vanilla baseline bring-up + CI — đang chạy song song |

Quy ước cite như W1: `kernel:` = `src/ewcp/`; `vnext:` = ewcp-product@`53df22bd`;
`audit:` = `docs/vnext/MIGRATION_AUDIT.md`; `bp:` = blueprint; `spec:` = `1.txt`.
Claim không verify được gắn `[suy luận]`/`[giả định]`/`[không đo được]`.

---

## 0. Verdict tóm tắt

1. **Spec đúng hướng nhưng mỏng ở đúng chỗ quan trọng nhất: moat.** "Seal/verify
   + VN packs + self-host" hiện chỉ đủ dày trên **một** trục — governed execution
   với artifact kiểm chứng được — và trục đó có điều kiện sống (§1.1). Self-host
   và "VN packs" mỗi cái riêng lẻ không đủ: FAC + ERPNext + BYO-LLM đã cho ~80%
   của "chat với ERP self-host" miễn phí.
2. **Stage ordering của spec đúng ở mức thô, sai ở dependency thật:** governed
   ERP write không thể đứng trước Product Core (audit Phase 3) — và spec Stage 4
   (pilot) thực tế bị gate bởi **track ERP 24 tuần của blueprint** chứ không phải
   build EWCP (§1.2). Thứ tự đúng là: vanilla baseline → product core → **ERP
   read** → hybrid + governed write → UX polish → pilot.
3. **Unit economics §8 đo được — nhưng chưa có instrument.** Kernel lane đủ data
   (ledger+manifest+decision), vNext lane có usage record nhưng không có budget
   enforcement và không có "accepted outcome" denominator. Metric North Star là
   work mới ~1–1.5 session (§1.3).
4. **Một vi phạm non-goal thật** đã được audit phán DROP trước khi spec viết:
   `foundation/*` = custom agent loop (spec §15 "không viết lại agent loop").
   Spec xác nhận DROP — không phải conflict. Một watch-item mới: blueprint repo
   topology 7 repos có nguy cơ "microservice đồ sộ" phía ERP (§1.4).
5. **Rủi ro lớn nhất spec không nhắc: VN statutory compliance + residency của
   khách regulated (VBSE/CTCK)** — hai cái này gate cả foundation choice (bp §6
   no-go) lẫn deployment model (bp §7). Q29/Q30 (VBSE khách đầu? sao kê NH thật?)
   vẫn mở trong `EXEC_AGENT_ROADMAP.md:329` (Q31/Q32 đã moot — prompt ghi
   "Q29-32" là lệch nhẹ) (§1.5).

---

## 1. Attack the spec

### 1.1 Moat check — "seal/verify + VN packs + self-host" có đủ không?

**Không gian thi đấu** (re-verify trên ERPNext sau W1 §2.3, W2 §5):

| Đối thủ | Hình dạng | Overlap EWCP | Khoảng trống EWCP còn |
|---|---|---|---|
| Claudeforce (SF×Anthropic) | Claude reasoning + enterprise harness MCP, 37 skills | workspace + skills + connectors | Salesforce-locked, SaaS-only; không governed-verify công khai |
| Agentforce | in-CRM agents | in-ERP scope | hệ SF; không cross-system |
| ChatGPT Work / Cowork | general workspace + deliverables | GP-01 | không ERP-native, không seal |
| CopilotKit/n8n AI | embed toolkit / workflow+AI | tooling | không verification layer |
| **MISA AVA** (VN) | in-app AI cho AMIS kế toán (đối chiếu sao kê, hạch toán, tờ khai) | domain VN trùng pack #5 dự kiến | trong-hệ-MISA; không cross-system; không third-party seal |
| **Frappe Assistant Core** (FAC) | MCP server in-ERPNext, 24 tools, trong-quyền-user, BYO-LLM | GP-02 gần miễn phí | không governed write/contract/seal/verify [suy luận từ feature list — chưa audit code] |
| **Frappe Flow** (`frappe/flow_client`, AGPL) | official in-Desk agent: DocType-aware, respects perms, tools/RAG/triggers | "native AI của ERP" mà spec §2 lo — ở ERPNext nó đến từ chính vendor nhưng **unreleased** | phạm vi in-ERP; không cross-system/deliverable/acceptance [vendor claim + README] |
| `friday` (Friday-Labs) | governed agentic framework trên Frappe v16 | governance-oriented, cộng đồng | traction nhỏ [giả định — cần audit nếu nghiêm túc] |

**Từng thành phần moat:**

- **Seal/verify (HMAC manifest + `/verify/{hash}` public)** — `kernel:evidence.py:135`,
  `app.py:3166`. Thật sự hiếm trong đám trên. **Nhưng:** HMAC symmetric — bên thứ
  ba verify được "manifest này do kernel ký" chỉ khi tin giữ seal key; verify
  xuyên-tổ-chức (auditor check output của supplier) cần asymmetric/DSSE —
  **đang DEFERRED trong atlas** (`EXEC_AGENT_ROADMAP.md:316`). Tức "third-party
  verifiable" hôm nay = *intra-enterprise* verifiable (khách tự giữ key → tự
  verify), chưa phải inter-org attestation. [verified code; extension = suy luận]
- **VN enterprise packs** — 4 pack `kernel:outcomes/` 8.232 LOC deterministic
  (invoice_recon/three_way_match/congno_doi_chieu/dossier_check). Giá trị thật
  nằm ở *rule accumulation* + fixture ẩn danh thật + kế toán trưởng ký được —
  **không nằm ở LOC** (copyable trong vài tuần bởi team có domain dev). Cộng dồn
  moat = validator + correction data + mapping TT99/TT133 — nhưng mapping
  statutory sống ở phía ERP (`erp-vietnam-app`, bp §6), **không phải** EWCP pack.
- **Self-host** — differentiator vs Claudeforce/Agentforce (SaaS-only), nhưng
  *không* phải moat: FAC + ERPNext self-host + BYO-LLM cho "agent hiểu ERP"
  đã free. Self-host là *requirement* của segment, không phải *edge*.

**Hypothesis testing — moat đủ khi và chỉ khi** (mỗi điều kiện kèm falsifier):

| # | Điều kiện | Falsifier / cách đo | Trạng thái |
|---|---|---|---|
| H1 | Buyer trả tiền cho deterministic+auditable (kế toán trưởng ký seal mà không tin model) | Persona test: kế toán trưởng engage approval+manifest vs chấp nhận "agent thường đúng" | Chưa đo — workspace-council 04 đã đặt persona gate này, chưa chạy |
| H2 | Có nhu cầu verify xuyên tổ chức (không tin vendor) | Nếu chỉ verify nội bộ → audit log thường đủ, seal là feature chứ không moat. Nếu có → cần DSSE | [không đo được] — pull khi có khách/auditor thật yêu cầu |
| H3 | Deterministic packs thắng agent-everything về correctness hoặc $/outcome trên domain corpus | Solver Lab arms (a)/(b)/(c) audit §6 — nếu agent match accuracy + seal rate → pack moat chỉ còn cost | **Đo được tuần này** — corpus + fixtures sẵn |
| H4 | Moat compound trước khi Frappe Flow GA | Theo dõi `flow_client` release cadence; nếu Flow GA với governed-write + verify-equivalent → moat window đóng | [không đo được — vendor timing] |
| H5 | Distribution: bán qua kênh ERPNext-implementation (services-led, bp §10) — AI là margin layer | Nếu phải bán AI standalone vs FAC/free → moat mỏng không cứu được unit economics | Giả định kinh doanh — founder chốt |

**Verdict:** moat **thin-but-real**, tập trung đúng một trục: governed execution +
verifiable artifacts. Điều kiện đủ = H1+H3 được đo sớm (Solver Lab + persona gate)
và H2 được trả giá khi có nhu cầu (DSSE = pull-trigger, không build trước). Nếu
H1/H3 fail → EWCP trở thành "FAC + extra steps" và câu hỏi đúng lúc đó là
services-led hay pivot — **không phải** cố thêm moat bằng feature.

**Attack ngược (vì sao verdict này có thể sai):** (a) có thể kế toán VN quan tâm
tốc độ/giá hơn auditability — H1 chưa đo; (b) FAC chưa audit code — nếu nó yếu
permission/idempotency thì khoảng trống còn rộng hơn; (c) "37 skills Claudeforce"
là vendor claim — moat so sánh giữa marketing và code đo được là asymmetric.

### 1.2 Stage ordering — spec §13 và §5 có đúng thứ tự?

Spec: Stage 1 solver quality → Stage 2 ERP+hybrid → Stage 3 UX → Stage 4 pilot.
Founder §5: "solver quality → hybrid ERP → UX → pilot… không đảo thành
marketplace/studio/role packs trước".

**Đúng ở mức thô:** solver-first + ecosystem-last khớp mọi council verdict và
chính sách "không build trên n=0" (W1 Q-W1.4).

**Sai/mập mờ ở dependency thật — 3 chỗ:**

1. **"Hybrid ERP" không thể đứng trước "unified UX" theo nghĩa governed.** Governed
   write (GP-03) cần: ExecutionRun model + kernel-as-service + approval surface +
   payload-hash binding — tức audit Phase 3 (product core) + Phase 5 (hybrid) +
   phần UX approval của Stage 3. Spec viết như ERP là bolt-on của Stage 2; trong
   Option A+ nó *gated* bởi product core. ⇒ Chia ERP thành **read-first** (rẻ,
   GP-02, demo được sớm) và **write-governed** (đắt, GP-03, sau product core).
2. **Benchmarks (Stage 1) đặt trước khi metric tồn tại.** North Star = Cost per
   Accepted Outcome (§16) nhưng denominator "accepted outcome" chỉ tồn tại trên
   governed lane (manifest+decision); general lane upstream **không có** khái niệm
   acceptance. Benchmark Stage 1 đo tokens/success chứ không đo North Star —
   metric phải vào Stage 1 (§1.3).
3. **Stage 4 bị gate bởi track ERP của blueprint, không phải EWCP.** Pilot với
   khách thật cần ERPNext site + CoA VN + UAT + e-invoice = blueprint G1–G3
   (tuần 3–12) + G4/G6 (tuần 13–16). Đây là critical path *dài hơn* mọi EWCP
   stage. Spec không nhắc — kế hoạch thống nhất ở §2 phải merge hai track.

**Và một điều spec bỏ sót trong §5:** "triển khai Odoo→ERPNext reference
environment song song ngay từ đầu" — đúng tư tưởng, **nhưng reference env hiện
chỉ là image đã build**, chưa có site + data. "ERP thật với dữ liệu mẫu" = G1
work, phần lớn là việc người (CoA VN, 20-flow UAT cần BA/accountant) — Devin làm
được phần skeleton/CI/contracts chứ không thay được nội dung kế toán.

### 1.3 Unit economics §8 — đo được không?

**"Cost per Accepted Outcome" = Total Attributable Execution Cost / Accepted
Outcomes** (spec §8.3, North Star §16).

| Thành phần | Kernel lane | vNext general lane | Verdict |
|---|---|---|---|
| Model inference cost | **Có**: `SpendEntry` ledger per-WorkRun (`models.py:216`, `usd` `:226`, `virtual_key` `:230`), spend view `app.py:783-791`, BudgetGuard pre-check `llm_gateway.py:22` | **Partial**: upstream persist `RunRow` usage + console cost estimate (`vnext:backend/app/gateway/routers/console.py:49-112` — per-run `cost`, daily series, per-model, cache tokens) — **nhưng estimated, không enforce, không theo WorkRun** | Đo được 2 lane riêng lẻ; chưa unified |
| External tools/services | Chưa có kênh attribute | Chưa có | Gap |
| Sandbox CPU/RAM/runtime | rlimits có, metering $ = 0 | upstream sandbox tương tự | Gap (được phép defer — nhỏ ở quy mô hiện tại [giả định]) |
| Retries/failed attempts | Ledger ghi spend kể cả run fail ✓ | RunRow usage persist cả fail ✓ | Có substrate |
| Denominator "accepted outcome" | Có: sealed manifest + `HumanDecision` (`models.py:317`) | **Missing** — không có acceptance concept trên general lane | **Gap chính** |
| Allocated infra + human review time | Chưa có | Chưa có | Gap — spec đòi ở §8.3 TCO (defer được, phải ghi rõ là chưa đo) |

**Verdict:** measurable *in principle*, **không phải hôm nay**. Instrumentation
thiếu: (a) unified run-cost record cross-lane (model+tool+sandbox-time); (b)
accepted-outcome event trên general lane (deliverable được human accept); (c)
aggregation view per-tenant per-period. Kernel side có `metric_events`
(`persistence.py:112`) + `/metrics/summary` (`app.py:1752`) làm chỗ cắm — work
~1 sess kernel + hook ở model-policy-layer (audit Phase 5). **Không đo được
TCO/human-review-time** cho tới khi có pilot instrumentation — spec §8.3 phần
đó là aspiration, phải ghi là [chưa đo được].

**Attack ngược:** có thể nói North Star sớm không cần — "demo trước đo sau".
Counter: council đã học đắt rằng không đo = advocacy (W4 trước, scoring table);
và Q37 (contract-approval fatigue) đã đặt sẵn việc revisit bằng *data* ≥20 runs —
không có metric thì Q37 vĩnh viễn mở.

### 1.4 Non-goals §15 vs những gì đã build

| Non-goal spec | Ta có build không | Trạng thái |
|---|---|---|
| Phát triển lại ERP/Accounting engine | Không | ✓ |
| **Viết lại agent loop/LangGraph** | **CÓ — `foundation/executor.py` 585 + `port.py` 163 + `prompts.py` + `spec.py`** | Audit đã phán **DROP** — spec §15 xác nhận verdict; không phải conflict mới |
| Agent riêng cho mọi chức năng ERP | Chưa | Watch: Role Pack §5.3 phải là pack/extension, không phải agent-per-function |
| Microservice đồ sộ | Ngược lại — `app.py` monolith 3.454 LOC | **Watch mới**: blueprint topology §3 vẽ ~7 repo (deploy/app/vietnam/bridge/product/contracts/customer-config) — hợp lý cho services-led nhưng là coordination cost trước khi có khách; giữ ở "monorepo-ish tới khi customer #2" [suy luận] |
| Vector DB/RAG platform riêng | Không | ✓ |
| Workflow builder tổng quát | Không (studio cards = display surfaces, PORT) | ✓ |
| Office editing engine | Không | ✓ |
| Nhiều agent runtimes production | Hiện 2 (kernel executor + deer-flow) | Đang resolve qua DROP foundation/* |
| LLM cho việc deterministic | Kernel packs = deterministic ✓; intent router dùng LLM ~1.4k tok/run cho *classification* (router.py) — hợp tinh thần spec | ✓ (borderline ghi nhận) |

### 1.5 Missing risks spec không nhắc

| # | Risk | Vì sao vật chất | Nguồn |
|---|---|---|---|
| R1 | **Residency khách regulated (VBSE=CTCK, bank)**: nếu khách đầu đòi no-egress thật thì cloud-LLM default vỡ; deployment tier → dedicated stack + local inference | Founder target VBSE (DECISIONS §"VBSE"); upstream support vllm/ollama sẵn (W1 §8) nhưng quality drop chưa đo; bp §7 "higher security tenant" = dedicated stack. Q29/Q30 còn mở | `EXEC_AGENT_ROADMAP.md:329-332` (Q29/30 mở, Q31/32 moot); `DECISIONS_2026-10.md` Q5-amend-2 |
| R2 | **VN statutory compliance**: TT99/TT133 + e-invoice NĐ254/2026 (hiệu lực 2026-07-01) = no-go gate của foundation — spec hoàn toàn im lặng | Nếu UAT fail → blueprint §12 reopen Odoo → mọi ERP-side work rebase | `bp:` §1 no-go, §6, §12 |
| R3 | **ERPNext version matrix khách thật**: pin v16 (GA 2026-01, <1 tuổi); prospect có thể chạy v15/v14 hoặc Frappe Cloud | Adapter version-aware + contract-test per pinned SHA (W2 đã resolve phương án) nhưng upgrade cadence hàng năm là chi phí recurring | `bp:` §12 kill-switch #4 (>20 eng-days ×2) |
| R4 | **Multi-tenant ERPNext mapping**: site-per-customer; EWCP tenant↔site+credentials store chưa có design; kernel `tenant_id` chỉ là partition key | EWCP mọi grant/ledger/audit theo `tenant_id` (`models.py:72`) nhưng map sang per-site Frappe endpoint+key chưa có chủ | `bp:` §7; W1 §9 |
| R5 | **Frappe Flow timing** (§1.1) — official in-Desk agent, AGPL, unreleased | Moat-timing ≠ moat; nếu Flow GA trước khi EWCP compound validators+compliance → cạnh tranh trực tiếp in-ERP | W2 §5 |
| R6 | **GPL counsel** cho proprietary bridge/custom app trước khi bán | In-process app trong GPLv3 ERPNext có nguy cơ combined-work; bp §2 đã flag | `bp:` §2; deploy session đã chọn GPL-3.0 provisional |
| R7 | **Hai deployable + stack nặng**: EWCP + Frappe (MariaDB+Redis×3+workers+Node build) — ops footprint lớn cho SMB | Version-skew product↔kernel contract test; per-tenant ops cost | W2 §4 attack; audit §7.2 |
| R8 | **ERP sales cycle gate AI sale**: khách chưa có ERPNext → 24-tuần implementation trước khi AI workspace được mua | Hoặc nhắm installed-base ERPNext VN — cần census [không đo được] | `bp:` §9 roadmap |
| R9 | **Key-person**: toàn bộ data thật + UAT kế toán phụ thuộc kênh kế toán của founder | Single point of failure cho Q11/Q30 + G2 signoff | `DECISIONS_2026-10.md` Q11 |
| R10 | **AgentRuns unreleased** — vNext track tip | Revert upstream → fallback Option B (3–5 sess) | audit §7.1 |

---

## 2. Revised roadmap — unified sequencing

Merge: spec Stage 1–4 + audit Phase 0–6 + council P0–P4 + blueprint track ERP.
Convention: **[NOW]** làm được tuần này · **[ENV]** chờ ERPNext env (site+data)
· **[FOUNDER]** chờ founder answer. Cost ước theo Devin-session (≈1–2 tuần người,
calibrate từ M-EA0..EA6).

### Track A — EWCP product (kernel + vNext)

| Stage | Nội dung | Entry | Exit criteria | Cost | Kill criteria | Status |
|---|---|---|---|---|---|---|
| **A0 — spec amendments + gates** | Amend spec §10 (kernel = governed capability & verification server; "Product API & Product State" = logical boundary = upstream Gateway + kernel HTTP, không service thứ 3); chốt đọc A; batch gate questions | Council done | Amendments merged; founder answers Q-W4.* | ~0.5 | — | **[NOW]** |
| **A1 — vNext baseline + pin** | Vanilla `make dev` boot sạch; CI green; `UPSTREAM_SYNC` amendment (track tip tới khi tag ≥ #6190); Solver Lab harness skeleton | — (đang chạy, session `7f08bf6c`) | Vanilla lane e2e trên CI-env; baseline doc land | ~1 (phần lớn done in-flight) | AgentRuns bị revert → Option B | **[NOW — in flight]** |
| **A2 — Solver Lab + North Star instrument** | Corpus n≥20 (≥8 domain 4-pack + ≥4 general W1 + ≥4 governance questions); 2–3 arms; model pin mạnh hơn flash-lite; metric = unified ledger + accepted-outcome event + `/metrics/cost-per-accepted-outcome` | A1 | Baseline report có CI + failure taxonomy; metric endpoint trả số thật | ~1.5 | Governed arm không thắng vanilla trên domain corpus → founder gate: packs→bundles hay giữ | **[NOW]** |
| **A3 — Product Core port** (audit Phase 3) | Thin adapter ~250–400 LOC trên AgentRuns; ExecutionRun/Artifact model (runtime refs); kernel → HTTP service (gỡ in-process mount); `/verify` bọc signed-share-token + legacy redirect; surface rehome (manifest/decision/badge/gallery); `x-ewcp-api-key` → M2M | A1 (+A2 số sớm) | 1 governed pack e2e: intake product → kernel → sealed manifest → verify link trong workspace UI | ~3–4 | Seam spike fail → Option B (fix-in-place ewcp/main) | **[NOW — sau A1]** |
| **A4 — ERP read path** (GP-02) | `erp-ewcp-bridge` app: connection mgr per-site+token; scoped service user (+ delegated path nếu Q-W2-1); read capabilities expose qua kernel registry/MCP; source-reconciliation check; contract tests vs pinned SHA `7474d9e`; **FAC spike 0.5 sess trước khi build** (Q-W1.2) | A3; **ENV**: G1 site + CoA + sample data; FOUNDER: Q-W2-1/2 | Agent trả lời câu hỏi bán hàng/công nợ từ ERPNext thật, permission-scoped, có nguồn đối chiếu | ~1.5–2 (+0.5 spike) | FAC đủ tốt làm transport → skip bridge-read build | **[ENV]+[FOUNDER]** |
| **A5 — Hybrid + governed write** (GP-03) | `invoke_capability`/MCP-shim như tool trong general lane; model policy layer (per-run $-cap + egress hook trên vNext lane — đóng gap W1 §3.3); TaskMode-gated 2-gate; bridge atomic method + idempotency unique-field + payload-hash approval + UNKNOWN reconcile | A3 + A4; blueprint G5 contracts | Draft PO e2e: propose → approve payload-hash → bridge write draft → read-back → audit; 0 unauthorized/duplicate write trong test | ~3–4 | Idempotency/payload-binding phình scope >2× → cut scope giữ read-only | **[ENV]** |
| **A6 — Product experience** (audit Phase 6) | Business views (recon grid, exception inspector, proposed-changes diff, approval forms); usage/cost dashboard; onboarding; retire `/ewcp` pane sau parity sign-off | A3+A5 surfaces ổn | Spec §12 alpha items 1–8 | ~2 | — | sau A5 |
| **A7 — Alpha hardening** | Repeatable deploy; backup/restore drill (measured RPO/RTO); security tests (permission negative, replay, 409-concurrency — bp §11); docs | A6 | Alpha item 9 + bp §11 subset | ~1–2 | — | trước pilot |

### Track B — ERP foundation (parallel; Devin làm app/CI/contracts, người làm nội dung)

Blueprint §9 24-tuần (2 ERP eng + 1 integration eng + SRE p-t + BA/accountant + QA):

- **G0 [DONE]** — fork mirror + `release/erp-v16.x` + reproducible image build
  verified + app skeleton + contracts v0 parked (session 710328a0). **Blocker
  ngay bây giờ: founder tạo 2 repo `erp-enterprise-app` + `erp-platform-deploy`.**
- **G1 (wk 3–6)** — site + Selling/Buying/Stock/Accounting baseline + CoA VN +
  RBAC + 10 UAT cases. → **gates A4**.
- **G2–G3 (wk 7–12)** — TT99/TT133 mapping + e-invoice sandbox + accountant
  signoff. → **gates pilot** (no-go override point).
- **G4/G6 (wk 13–16)** — multi-site, backup/restore, benchmark, internal pilot.
- **G5 (wk 17–20)** — EWCP bridge + signed proposals + budget meter → **gates A5**.
- **G7–G9 (wk 21–24)** — hardening, customer template, DR drill.

### Track C — Founder-decided (không có việc Devin làm trước)

Q-W4.1–Q-W4.6 ở §5 + carried-over: Q-W1.1/1.2/1.3/1.5, Q-W2-1/2/3/4, Q29/Q30,
Q37 (đợi ≥20 runs — chính là A2 metric).

### Dependency đọc nhanh

```
A0 ─┐
A1 ─┼→ A2 ──→ (metric) ────────────────┐
    └→ A3 ──→ A4[ENV] ──→ A5[ENV] ──→ A6 ──→ A7 ──→ Pilot
B-G1 ────────────↗              ↖ B-G5
C-Q-W2.x ─────────↗             ↖ C-R1 residency quyết tier
```

**Điểm sửa so với spec §13:** ERP được tách read(A4)/write(A5); metric North Star
kéo vào A2; pilot (spec Stage 4) align với B-G2..G9 chứ không phải sau EWCP Stage 3.

---

## 3. Ba sprint đầu (nếu roadmap được duyệt)

| Sprint | Deliverable | Verify bằng | Cost |
|---|---|---|---|
| **S1 [NOW]** | (i) Spec-amendment PR (§10 đọc-A + kernel role); (ii) Solver Lab harness + corpus n≥20 build xong + chạy seed 5 task; (iii) **FAC audit spike** — review `buildswithpaul/Frappe_Assistant_Core`: permission enforcement, idempotency surface, maintenance health, GPL posture | Amendment merged; harness chạy cả 2 arms ≥5 seed; FAC audit doc `docs/reviews/` hoặc `docs/research/` land với verdict reuse/không | ~1 sess |
| **S2 [NOW]** | (i) Solver Lab full run n≥20, 2–3 arms, report + confidence + failure taxonomy; (ii) North-Star metric v1: unified cost record + accepted-outcome event + endpoint `/metrics/cost-per-accepted-outcome` (kernel lane trước, vNext hook theo model-policy spec) | Report có số cho H3 (packs parity question → founder); metric trả giá trị thật trên run thật; test: fake-run acceptance thay đổi denominator | ~1.5 sess |
| **S3 [NOW, sau A1]** | Phase 3a: AgentRuns thin adapter + ExecutionRun model minimal + kernel → HTTP service extraction; e2e: vNext thread → `invoke_capability` → pack run → sealed manifest → verify link render trong workspace | E2E demo + test suite; UPSTREAM_TOUCH vNext = 0–1; regression: kernel 810 tests vẫn xanh sau service-split | ~1.5–2 sess |

**S3′ (xen kẽ, chờ ENV):** review contracts v0 đã park (`suite/g0-bootstrap-platform`),
viết `erp-ewcp-bridge` spec: read endpoints, service-user provisioning,
`permission_query_conditions` Company hook, idempotency-field pattern. Cost ~0.5 —
docs-only, làm song song S3 mà không đụng env.

---

## 4. What NOT to build

Tổng hợp spec §15 + council/audit/atlas — **explicit**:

1. **Không rebuild ERP/accounting/stock engine** trong EWCP (spec §15; bp §4
   ownership).
2. **Không viết lại agent loop / planner / memory / sandbox framework** — và cụ
   thể: `foundation/executor.py|port.py|spec.py|prompts.py|taskstate.py|workspace/
   primitive.py` chết theo lane mới (audit DROP); không "giữ phòng khi".
3. **Không Product-core service thứ ba** — "Product API & Product State" là
   logical boundary (W1 §3.1 đọc A).
4. **Không agent-per-ERP-function; không Role Pack army** — Role Pack = DeerFlow
   extension format, thiết kế sau khi có ≥2 ERP capabilities thật (Q-W1.4).
5. **Không registry/marketplace/studio custom** trước khi capability ecosystem
   có content (spec §5.4 "tận dụng extensions trước registry tùy biến").
6. **Không vector DB / RAG platform / workflow builder / Office engine** (§15).
7. **Không packs→bundles port** trước Solver Lab parity (H3) — nếu packs thắng,
   chúng ở kernel mãi và đó là feature.
8. **Không multi-agent mặc định** — spec §3 (Anthropic 15× token warning) +
   kernel Q40 (OFF tới khi single-agent eval).
9. **Không batch-inference infra** — chưa có demand (W1 §8).
10. **Không asymmetric seal / DSSE** — pull khi H2 (inter-org verify) thật
    (atlas deferred; §1.1).
11. **Không pack #5 `bank_gl_recon`** — pull-trigger: sao kê NH thật (Q30) hoặc
    `demand_intents` ≥ ngưỡng (`EXEC_AGENT_ROADMAP.md:338`).
12. **Không doc-API writes trực tiếp lên ERPNext** — writes chỉ qua bridge
    whitelisted atomic methods (Q-W2-4); nếu không thì multi-doc atomicity +
    idempotency không enforce được.
13. **Không Slack/Zalo channel** (founder banned: Q6, S8 cancelled).
14. **Không Odoo connector bây giờ** — ERPNext đã chốt; Odoo = adapter sau khi có
    demand (bp §1).
15. **Không deploy `pwd.yml` / disposable dev compose cho production**; không
    fork ERPNext core cho day-1 features (bp P0).
16. **Không đưa ERP data vào general lane trước khi có egress hook** (W1 Q-W1.3)
    — lane vNext chưa có egress gate; rule interim: ERP data chỉ đi qua governed
    path.
17. **Không proprietary-license custom Frappe app trước counsel review** (bp §2 —
    R6).
18. **Không E2B/managed sandbox SaaS mặc định** cho tenant có residency
    constraint (Q35; atlas deferred).

---

## 5. Gate questions cho founder

| # | Câu hỏi | Block gì | Đề xuất |
|---|---|---|---|
| **Q-W4.1** | Moat = governed+verifiable-only được chấp nhận? Khi nào trả giá H2 (DSSE asymmetric seal)? | Roadmap posture | Chấp nhận thin-moat verdict; Solver Lab (H3) chạy S1–S2; DSSE **defer** tới khi khách/auditor thật yêu cầu verify xuyên-org |
| **Q-W4.2** | Alpha scope: giữ GP-03 (governed ERP write) trong Alpha, hay Alpha = GP-01 + GP-02-read? | Spec §12 item 7 | **Alpha = GP-01 + GP-02 read-only.** GP-03 kéo idempotency+UNKNOWN+payload-binding (phần đắt nhất còn lại) — làm nó thành beta gate, không phải alpha criterion |
| **Q-W4.3** | Chốt thứ tự A4-read → A5-write (tách spec Stage 2)? | Sequencing | Có — read đem demo value sớm và rẻ; write đợi product core + G5 contracts |
| **Q-W4.4** | Residency: khách đầu (VBSE?) có đòi no-egress/local-inference thật không? | A5 egress gate + bp §7 deployment tier + có kéo local-model eval vào sớm không | Nếu có → thêm spike local-model (ollama/vllm path upstream đã có) vào A5 và chọn dedicated-stack tier; nếu không → giữ cloud-LLM default + egress policy |
| **Q-W4.5** | Role Pack = DeerFlow extension package (manifest+skills+caps)? | §5.3 format | Có; viết spec khi có 2 ERP capabilities — không thiết kế trên n=0 |
| **Q-W4.6** | Authorize FAC spike (0.5 sess) trước khi build bridge-read? | A4 entry | Có — nếu FAC đủ tốt (perm enforcement + audit surface), Phase A4 rẻ đi đáng kể; bọc sau CapabilityGateway vì governance EWCP không bao phủ call qua FAC |

Carried-over (không lặp nội dung): Q-W1.1/1.2/1.3/1.5, Q-W2-1..4, Q29/Q30, Q37.

---

## Phụ lục — Evidence index

| Claim | Nguồn |
|---|---|
| 810 tests, kernel @ `91fe653` | `pytest --collect-only` session này |
| Kernel ledger/spend/virtual key | `src/ewcp/kernel/models.py:216,226,230`; `runtime/model_broker.py:96-179`; `api/app.py:783-791,1752` |
| metric_events | `src/ewcp/kernel/persistence.py:112` |
| vNext usage/cost record (không enforcement) | `vnext:backend/app/gateway/routers/console.py:49-112`; `thread_runs.py:579,1427` (`total_tokens`); `models/factory.py` (không budget) |
| Foundation DROP list | audit §2a (executor/port/spec/prompts/taskstate/workspace-primitive) |
| ERPNext deploy G0 done, apps parked | session `devin-710328a0ad7649be9e7475fcd29cb704` (build image verify + `suite/g0-bootstrap-*`) |
| ERPNext API/perm/idempotency findings | `docs/reviews/erpnext-council-2026-10/W2-erpnext-capability-audit.md` §1–6 |
| FAC / Flow / friday competitive layer | W1 §2.3–2.4; W2 §5 |
| 2 human-gate hard-code | `src/ewcp/foundation/spec.py:37`; `checks/engine.py:326` |
| Open founder Qs | `docs/strategy/EXEC_AGENT_ROADMAP.md:319-345` (Q29/30 mở, Q31/32 moot, Q37–41); `DECISIONS_2026-10.md` |
| Kill-switch / no-go foundation | `bp:` §1, §12 |

**Không đo được / cần thêm evidence:** FAC internals (perm enforcement, idem) —
cần code audit (S1); Frappe Flow GA timing [vendor timing]; ERPNext VN installed-
base census [không đo được]; local-model quality cho VN accounting tasks [chưa đo];
TCO/human-review-time trong pilot [chưa instrument].

*Report DOCS-ONLY. Không code nào ngoài `docs/reviews/erpnext-council-2026-10/`
bị động vào. Session: `devin-1453efed18b643d999c8ce5facd0ab08`.*
