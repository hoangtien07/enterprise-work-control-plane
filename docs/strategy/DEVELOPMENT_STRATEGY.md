# Development Strategy — EWCP (post-council 2026-10)

> **[THESIS V2 — 2026-10-13]** Founder pivot: EWCP = Enterprise AI
> Workspace — user intent → enterprise context → genuinely useful
> completed work. Workspace = default lane; governed verification =
> protected lane, giữ nguyên. Thesis canonical:
> `docs/strategy/PRODUCT_THESIS_V2.md`; scope của "Verify end-state":
> `docs/adr/0008-verify-end-state-scope.md`. Toàn bộ phần kernel/
> governed-lane của file này [HISTORICAL-context/governed-lane content]
> — vẫn binding cho lane đó, không còn là product framing.

> Đây là doc chỉ đường cho session mới. Đọc file này + `AGENTS.md` +
> `docs/brain/` là đủ context để develop. Chiến lược này là output đã
> thống nhất của council 2026-10 (`docs/reviews/council-2026-10/`).

## 0. Context — dự án này là gì

EWCP (Enterprise Work Control Plane): Enterprise AI Workspace — user
giao intent, workspace thực thi trong enterprise context thành completed
useful work. Governed outcomes đo được là **protected lane** bên trong
(invariants + contracts giữ nguyên). Thesis canonical V2:
`docs/strategy/PRODUCT_THESIS_V2.md`; nền ontology:
`docs/strategy/REBUILD_THESIS_V1.md` (TaskRequest root, TaskMode dial,
7 lớp L0–L6, pull-based substrate).

**Constraints của founder (recorded, không phải đề xuất):**
- Data lưu tại doanh nghiệp (on-prem/customer-side) — moat cố ý → mọi
  thành phần chạy được trong môi trường khách, không external service bắt
  buộc.
- Multi-provider LLM API, tối ưu $/verified-outcome (M16) — scope:
  governed lane; workspace-level metric = cost per accepted useful work
  (CpAO, Batch 11).
- Không áp lực market → scope discipline bằng gate evidence thay vì
  constraint sheet (G0 đã waived — `CONSTRAINT_SHEET.md`).

**Repo cha** `hoangtien07/agent-runtime-lab` = evidence archive: corpus
nghiên cứu ~900 nguồn, spec 001, ADR 0001. Citation trail: `docs/EVIDENCE_MAP.md`.

## 1. Doc map — session mới đọc gì

| Thứ tự | File | Để biết |
|---|---|---|
| 1 | `AGENTS.md` | 10 invariants, workflow rules |
| 2 | file này | trạng thái, roadmap, don't-build |
| 3 | `docs/NEXT.md` | work queue hiện tại — chỗ bắt đầu |
| 4 | `docs/brain/00_EPISTEMIC_RULES.md` | cite-or-label, falsifier, anti-sycophancy |
| 5 | `docs/brain/02_MENTAL_MODELS.md` | 16 mô hình nhân-quả (required — v1 chết vì thiếu cái này) |
| 6 | `docs/brain/03_DECISION_ATLAS.md` | FROZEN/DEFERRED/OPEN |
| 7 | `docs/strategy/REBUILD_THESIS_V1.md` | thesis gốc mọi FROZEN row cite |
| 8 | `docs/reviews/council-2026-10/` | tại sao roadmap là thế này |
| tra khi cần | `docs/brain/01,04,05`, `beliefs.md`, `GATE_CONTRACT`, `docs/dev/HOWTO.md` | |

## 2. Trạng thái hiện tại — M-0 scaffold (trung thực)

**Có thật (enforced bởi tests):** ontology TaskRequest/TaskMode;
ExecutionStrategy seam (FOUNDATION_AGENT unregistered → fail loud);
CapabilityGateway deny-on-missing-grant/expiry; VerificationManifest hash
canonical; deterministic Step executor; BudgetGuard skeleton.

**Known-unenforced ở M-0** (council verified — đừng đọc doc như đã enforce):
- `WorkRun.status` public mutable; executor return value có thể gán
  `VERIFIED` trực tiếp; `close(run,[])` seal rỗng → 3 đường bypass
  verification (C1–C3).
- Gateway opt-in per step (`requires=None` → không check); grant tự mint
  được, không bind workrun; `KeyedWriteLocks` không nơi nào gọi (M-E/F/I).
- Evidence tiers (Receipt/Bundle/Manifest) là types chưa wire vào
  lifecycle; `Deliverable` unused (M-G).
- Không persistence — mọi thứ in-memory; `AWAITING_APPROVAL` unreachable
  (M-H).
- `BudgetGuard` charge sau-spend, missing usage → $0 fail-open (C4).
- `task.mode` không được đọc bởi execution path (M-L).
- Invariants 4 (AutonomyRecommendation) và 6 (model-output-as-choice)
  chưa có code lẫn test — "claimed, not codified".

Mức này chấp nhận được cho scaffold, **không** chấp nhận được khi có
outcome đầu tiên — đó là lý do M-0.5 tồn tại.

## 3. Roadmap

### M-0.5 — kernel hardening + first runnable outcome

**Build (thứ tự):**
1. Kernel hardening — fix C1–C4 + M-B/C/K trước mọi outcome work:
   - `seal()` reject checks rỗng; `close()` yêu cầu mode governed +
     checks từ outcome contract (không phải list tự do).
   - Executor return không được là `VERIFIED`; FAILED/CANCELLED sticky
     (không bị candidate signal nuốt); executor throw → run FAILED +
     persist.
   - `WorkRun.status` encapsulate hoặc document trust-boundary rõ ràng
     (founder chọn — tạm: private + transition methods).
   - `BudgetGuard`: pre-check trước call; missing usage → deny; luôn
     record spend kể cả over-cap; ledger persisted.
   - Canonicalize resource trước `fnmatch` (reject `..`), `VERIFIED`
     terminal (hoặc founder quyết Q3).
2. `OutcomeRegistry` tối thiểu (`src/ewcp/outcomes/registry.py`):
   `key → contract {validators, deliverable_roles, required_checks}`;
   `outcome_type` validate tại intake/engine boundary; import-boundary
   test (kernel không import `ewcp.outcomes.*`).
3. Persistence: SQLite entities (WorkRun/Attempt/manifest/budget ledger/
   HumanDecision) + filesystem CAS cho artifact bytes (pattern: lab
   `blob_store.py`, sha256 2-level). `DATABASE_URL` là seam — Postgres
   pull-based, không chọn trước.
4. `ewcp.outcomes.invoice_recon` **sub-scope** (spec 001 đã chốt — port
   spec vào `docs/specs/`, không rewrite): canonical input = OCP template
   Excel + bảng kê cổng thuế; recon match theo bậc khóa →
   `reconciliation.xlsx` + `exceptions_report`. Bỏ qua zip XML NĐ123 và
   RISKY_SUPPLIER (ghi nợ, spec tự cho phép).
5. Executor emits `ExecutionReceipt` + `deliverable_ids` → bundle;
   `StateCheck` gains `validator_ref` + artifact/state hashes bind vào
   canonical manifest hash.
6. CLI mỏng `ewcp run --outcome invoice-recon@1 --input ...`.

**Acceptance (falsifiable):**
- `ewcp run` trên fixture ẩn danh exit 0 → xlsx + sealed manifest trên
  disk; manifest hash bind input file hashes + validator refs.
- Fail tests bắt buộc: `close(run,[])` raise; outcome_type không-đăng-ký
  raise; executor throw → FAILED persisted; `VERIFIED` không re-open
  được (hoặc documented semantics nếu founder chọn khác).
- Kill process giữa run → WorkRun recoverable từ SQLite.
- `pytest -q` green + ≥2 validators có mutation test bắt được output sai.

### M-1 — spec 001 đầy đủ + intake

- Zip XML NĐ123 parser, MISA export parser; RISKY_SUPPLIER ship với
  `UNVERIFIED_SOURCE` tier + ghi nợ rõ trong manifest (founder Q7 —
  không fake verify; re-grade khi có feed TCT).
- FastAPI thin app: `POST /workruns` (multipart) → `GET /workruns/{id}`
  → manifest + deliverable download. Spec 001 AC6: "end-to-end qua
  Product API, không bypass". CLI là wrapper của cùng service function.
- Tenancy: `tenant_id` field explicit trên `TaskRequest` (founder Q4 —
  partition key locks/grants/audit). Map: Org = công ty DVKT, tenant =
  doanh nghiệp (key=MST), WorkRun = kỳ YYYY-MM.
- Correction capture vào EvidenceBundle (mỗi sửa của kế toán = record) —
  moat data M10, rẻ khi build sớm.
- `DataExportPolicy` seam: correction/telemetry egress về founder có
  consent flag per tenant + anonymize trước egress; business data
  không bao giờ đi đường này (founder Q5 — managed deploy + handover,
  data khách quản lý, flywheel giữ).
- HumanDecision minimal typed contract nếu spec cần approver trên
  manifest; channel seam với deliverers V1 = in-app/console + email
  (founder Q6 — Slack cấm, VN không dùng). Council2 refine: **email là
  kênh file-ingest chính** (kế toán sống ở email+Excel); Zalo Bot DM
  optional notify sau spike S8, thin adapter tự viết — OpenClaw
  DEFERRED (atlas).

**Acceptance:** 6 AC của spec 001 pass nguyên văn; 1 concierge run trên
doanh nghiệp thật (fixture ẩn danh + bằng chứng ẩn danh theo AGENTS.md);
`decision_authority` implemented hoặc ghi nợ rõ.

### M-2 — LLM_STEP + manifest v2

LLM_STEP hợp lệ khi **đủ 5 điều kiện** (đồng thời):
1. Backtest thắng deterministic baseline trên fixture (skill
   `run-backtest`) — metric ≥ ngưỡng, không "nghe hay".
2. Output = lựa chọn trong tập index (candidate set) hoặc strict JSON
   schema (invariant 6 + ADR 0001 capsule fields: `model_id`,
   `prompt_version`, `candidate_set_hash`, response schema).
3. Persisted budget ledger + virtual key per WorkRun + pre-flight
   estimate.
4. Model→price registry (đủ cho multi-provider cost-optimal).
5. Outcome validator đã qua mutation test.

Use case đầu: `suggest/` định khoản — chọn tài khoản từ candidate set.
Recon core giữ deterministic — nó là lớp evidence mọi thứ dựa vào.

**Acceptance:** suggest WorkRun end-to-end; call thứ 2 vượt cap →
`BudgetExceeded` và spend over-cap **đã ghi**; manifest chứng minh
selection ∈ `candidate_set_hash`; backtest report kèm lệnh reproduce;
cap survive restart.

### Gates (post-G0-waived, thứ tự)

| Gate | Exit | Sau đó được phép |
|---|---|---|
| M-0.5 | acceptance trên | outcome work tiếp |
| M-1 | spec 001 AC + concierge run | intake/more outcomes |
| M-2 | 5 điều kiện LLM_STEP | paid model calls |
| G2 | capability schema spec từ S5 | gateway v2 (attenuation, issuer) |
| G3 | ≥1 governed outcome end-to-end + constraint rõ (durability/pause/keyed) | chọn substrate (DEFERRED — KHÔNG quyết trước) |
| G4 | task class thật cần FOUNDATION_AGENT mà WORKFLOW không đủ | FoundationPort adapter + conformance harness port |

### Spike specs (mỗi spike: câu hỏi / artifact / falsifier / gate mở)

| Spike | Câu hỏi | Artifact bắt buộc | Falsifier đo | Mở |
|---|---|---|---|---|
| S5 Odoo governed-write | Capability tối thiểu cho draft→post qua approval? | Spike log + danh sách (verb, resource, scope) capability thật + idempotency gap đo được | Write phát sinh ngoài tập capability đã liệt kê → schema thiếu | G2 |
| S3 durability | In-process engine + SQLite đủ durable-wait không, hay cần DE engine? | Crash-test log (kill giữa approval wait) + resume evidence | Restart mất pending approval / duplicate side-effect | G3 input |
| S6 $/verified-outcome | Metric có khác $/raw-task đáng kể không? | Ledger + report trên ≥2 model tiers | M16 falsified: verified-cost ≈ raw-cost | routing policy |
| S4 injection threat-model | Prompt-injection surface nào qua intake file/API? | Threat model doc + ≥5 attack fixtures | Checklist tồn tại nhưng không attack nào lọt qua gateway → over-engineered | security posture |
| S7 judge-vs-deterministic | LLM judge khác deterministic check bao nhiêu trên domain? | So sánh số liệu trên fixture | Sai lệch <2% → không cần judge | manifest v2 |
| S2 loop-200-LoC (educational) | Tự viết agent loop ≤200 LoC rồi break nó | Loop + break log | — (educational, song song) | judgment |

Spike chạy khi có decision phụ thuộc (JIT — M12), không chạy cho đủ bộ.

## 4. Don't-build list (đến hết M-2 — council reviewed)

FoundationPort/FOUNDATION_AGENT executor · conformance harness (port tại
G4) · substrate engine (Temporal/LangGraph — G3) · WORKFLOW executor ·
Postgres/Redis/MinIO · multi-agent fan-out · web dashboard/multi-user auth
· Odoo productization (S5 là spike, không phải outcome) · OCR/auto-login
cổng thuế/ghi ngược MISA (non-goals nguyên văn spec 001) · model routing
phức tạp (sau S6).

## 5. Founder decisions — RESOLVED 2026-10-01

Toàn bộ Q1–Q11 đã chốt → `docs/strategy/DECISIONS_2026-10.md`
(VERIFIED terminal · budget fail-closed · grant kernel-issuer ·
invoice-recon wedge · tenant_id field · managed-deploy + handover +
telemetry egress có consent · channel in-app+email không Slack ·
RISKY_SUPPLIER=UNVERIFIED_SOURCE · lab PRs merged · brain meta-metric ·
invoice data thật).

**Quy tắc:** quyết định của founder (domain, deployment, policy, constraint)
— agent trình bày options + evidence, không tự chọn (rules 00 + atlas).
Decision mới → sửa DECISIONS_2026-10.md, không rải trong chat.
