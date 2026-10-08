# Founder decisions — 2026-10-01 (grill session sau council)

Quyết định của founder Phạm Hoàng Tiến, ghi theo phiên grill
Q1–Q11 (`SYNTHESIS.md` §5 + 1 câu thêm). Mỗi mục: quyết định +
hệ quả. Thay đổi các mục này = decision mới, sửa ở đây.

## Kernel semantics (áp dụng ngay ở M-0.5)

- **Q3 — `VERIFIED` là TERMINAL & monotonic.** Không retry sau seal;
  làm lại → `WorkRun` mới. Retry nội bộ chỉ trước `seal()`.
  Hệ quả: `start_attempt()` sau VERIFIED → raise; FAILED/CANCELLED
  sticky; pinning test bắt buộc.
- **Q8 — Budget fail-closed.** `spent >= cap` → deny trước call
  (không phải post-spend report). Provider không trả usage → deny
  (không charge estimate trần). Luôn record spend vào ledger persisted.
- **Q9 — Grant policy.** `wildcard "*"` chỉ hợp lệ cho verbs read-only
  (không bao giờ cho side-effecting); `expires_at = inf` cấm; issuer
  duy nhất = kernel-side GrantIssuer mint theo TaskMode + bind
  `workrun_id` — executor/step/user code không tự mint.

## Product shape

- **Q2 — Invoice-recon là outcome wedge đầu** (validator nội sinh:
  tổng/đối soát verify được không cần người chấm). Odoo chỉ là spike
  S5 song song, không phải outcome đầu.
- **Q4 — `tenant_id` là field explicit trên `TaskRequest`** — partition
  key cho keyed locks, grant scoping, audit; không giấu trong context.
- **Q5 — Deployment = managed deploy + handover.** Founder team deploy
  hộ khách vào infra của khách (cloud hoặc on-prem), bàn giao sau khi
  cấu hình xong; **business data do khách quản lý** — không rời tenant.
  **Nhưng**: correction/telemetry data (Q&A hỏi đáp, HumanDecision,
  ValidationResult) **được egress về founder** để cải thiện sản phẩm —
  đây là data flywheel (beliefs BELIEF-020/021).
  Hệ quả kiến trúc: cần `DataExportPolicy` seam — telemetry egress là
  capability có consent flag per tenant + anonymization trước khi egress;
  business data không bao giờ đi cùng đường này. Nợ: consent/UX + 
  privacy review khi có tenant thật đầu tiên.
- **Q6 — HumanDecision channel**: seam pluggable; V1 deliverer =
  in-app/console + email. **Slack cấm** — thị trường VN không dùng
  (founder). Không implement Slack deliverer.
- **Q7 — RISKY_SUPPLIER**: ship M-1 với `UNVERIFIED_SOURCE` tier —
  ghi nợ rõ trong manifest, không fake verify. Re-grade khi có feed
  TCT verify được.

## Dữ liệu & quy trình

- **Q11 — Invoice-recon data THẬT** từ nhiều nguồn qua người làm kế
  toán của founder (không synthetic). Validator đầu tiên là thật.
  Nghĩa vụ: sample phải **ẩn danh** trước khi vào repo/fixtures
  (theo AGENTS.md — không commit dữ liệu khách thật).
- **Q1 — Lab PRs #46–51 đã merge** vào `dev` (2026-10-01). Citation
  trail trong `docs/brain/` + `EVIDENCE_MAP.md` giờ verifiable thật —
  các entry `repo@branch` resolve tới `agent-runtime-lab@dev`.
- **Q10 — Brain có meta-metric**: mỗi lần touch `docs/brain/` phải
  audit ≥1 falsifier kích hoạt hoặc mâu thuẫn bị bắt, ghi vào PR
  (counter trong PR description). Mục tiêu chống inventory-v2 (T22).

## Founder answers 2026-10-02 (trả lời batch câu hỏi M-0.5 → M-1)

Verbatim founder (ruasky): "1. Clone features tôi đang hiểu là phải
code lại từ đầu. Tại sao không phải là chọn repo base? / 2. Data test
trong đính kèm / 3. Làm invoice trước rồi build sản phẩm cụ thể mới
tích hợp thêm tính năng cho vbse / 4. Cứ làm đi không hỏi /
5. M1 thiết kế"

- **Q12-resolved (base strategy)**: clone features = copy pattern đã
  proven implement trên kiến trúc riêng + commodity components qua
  library — không adopt/fork base repo. Founder đã hiểu khác niệm này
  (code lại từ đầu ≠ clone features); giải thích đã gửi, không còn
  tranh luận. Kernel + governed layer vẫn custom.
- **Invoice-first → VBSE sau**: build invoice_recon outcome pack trước;
  tính năng VBSE (đối soát back-office, báo cáo) tích hợp sau khi sản
  phẩm cụ thể chạy được — không làm VBSE ngay.
- **VBSE = autonomous**: "cứ làm đi không hỏi" cho VBSE work items.
- **M-1 được duyệt**: DataExportPolicy thiết kế ở M-1 (không chốt trước).
- **Data test = batch PDF thật** (đính kèm `108190571640 Ningbo.zip`):
  11 file = hóa đơn GTGT PDF (bản thể hiện HĐĐT), debit note, CI/PKL
  ngoại tệ, HAWB manifest, tờ khai HQ, hồ sơ thanh toán — **không có
  XML**. Hệ quả: spec 001 ingest phải thêm path PDF text-layer (đã
  amend); OCR scan vẫn non-goal. Đã ẩn danh →
  `fixtures/recon/real_anonymized/`.

## Founder answers 2026-10-02 (batch 2 — demo pivot + code strategy)

Verbatim founder: "1. data khách thật lên cloud vendor giai đoạn đầu
không phải data nhạy cảm / 2. hãy tìm chiến lược code phù hợp, không để
AI tự vẽ tính năng. Cái tôi cần là sự ổn định và độ trưởng thành, không
vẽ lại bánh xe, được phép copy thoải mái…" + "bỏ qua các skill độc hại,
bỏ qua zalo bot, phần định giá sản phẩm cũng không phải chưa có sẵn
trong opensource… council chuyên gia để tìm kiếm đủ data để kết luận
phần đầu chúng ta cần clone những repo hoặc kết hợp những gì".

- **Q5-amend-2 — non-sensitive data lên cloud được phép giai đoạn đầu.**
  Data khách thật KHÔNG nhạy cảm (theo đánh giá founder) được phép lên
  cloud vendor ở giai đoạn đầu; data nhạy cảm vẫn giữ boundary "không
  rời tenant" của Q5. Phân loại sensitive/non-sensitive = quyết định
  của founder per tenant, ghi ở `DataExportPolicy`/tenant config.
- **Q12-amend-2 — maturity-first.** Founder siết thêm: ưu tiên ổn định
  + độ trưởng thành; copy OSS thoải mái trong phạm vi license; feature
  mới phải map về spec/decision, không AI tự vẽ. Hệ quả: rule R1–R5
  trong `docs/strategy/DEPENDENCY_STRATEGY.md` là binding.
- **Q13 — clone-council verdict = KERNEL-THIN + DEPS** (không fork
  platform nào làm base). Sau verify ~30 repo: governed-layer
  (verify-end-state + sealed evidence + per-run grants + VN-domain)
  không repo OSS nào mở — mọi vendor giữ closed/EE; commodity adopt
  deps. OpenClaw = reference patterns only (founder bỏ qua skill-độc-hại
  và Zalo bot — hai lý do đó không còn là reject-drivers; reject đứng
  trên stack/ontology/CVEs). Chi tiết:
  `docs/reviews/dependency-council-2026-10/`.
- **Mở — C2 Odoo-module path**: chỉ kích hoạt nếu founder chủ động
  pivot installed base sang DN-dùng-Odoo (LGPL cho phép module
  proprietary). Không chọn mặc định.
- **Mở — DBOS spike S3**: durable-exec dep candidate (MIT, SQLite
  default) — cần spike kill-9 recovery trước adopt; nếu không spike,
  cụm 3 kernel-council build custom.

## Trạng thái

Tất cả 11 câu: QUYẾT ĐỊNH. Batch 2026-10-02: 5 mục đầu QUYẾT ĐỊNH;
batch 2: Q5-amend-2 + Q12-amend-2 + Q13 QUYẾT ĐỊNH, C2 + DBOS-spike
MỞ (chờ founder). Mục còn mở nằm trong `docs/NEXT.md` (execution
queue), không nằm ở đây.

## Batch 3 — demo phase (founder, 2026-10-02)

- **Q14 — license gate tạm waived cho demo nội bộ.** Founder:
  "nếu đã opensource thì tạm bỏ qua lisence, triển khai demo để
  chứng minh dự án khả thi đã". Demo chạy nội bộ/trên infra riêng
  không cấu thành phát hành → rule R3 (AGPL/SSPL/SUL…) không chặn
  việc *chạy* component cho demo. **Giới hạn**: waiver chỉ áp cho
  giai đoạn demo; trước khi ship cho khách, mọi dependency/copy
  phải lại qua R3 — vùng ảnh hưởng ghi trong
  `DEPENDENCY_STRATEGY.md` (các hàng rejected-vì-license không tự
  động được un-reject; chỉ là không chặn demo).
- **Q15 — deploy demo public.** Demo cloud lên public URL (tenant
  api-key + caps + rate limit + delete, PR #11) để founder đưa
  khách thử. TLS ở layer infra. Đây là eval-demo; exit criteria
  "khách muốn data thật" → dedicated instance (PR #9 điều kiện 5).

## Batch 4 — demo request-agent (founder, 2026-10-02, spec 002)

- **Q16 — LLM egress demo-phase: cho phép 1 call cho intent-router.**
  Founder chốt router LLM ngay (thay keyword). Giới hạn cứng: egress
  chỉ gồm **intent text** user gõ — file bytes/document content
  không bao giờ rời boundary; provider = Gemini qua seam
  `LLMGateway` (budget cap + ledger entries, invariant 7 — không
  gọi SDK trực tiếp). Key ở repo-scope, deploy qua `fly secrets`,
  không commit. Mở rộng egress sang vai trò khác (summarizer,
  exception-advisor…) là decision mới — không nằm trong waiver này.
- **Q17 — ask-back đủ 3 loại**: missing_input + anomaly_confirm +
  option_choice (bỏ qua / sửa sổ / xử lý thủ công).
- **Q18 — audience demo = nhà đầu tư**: UI polish + storytelling;
  manifest/evidence hiển thị nổi bật (không giấu làm phụ lục).
- **Q19 — demo đủ 1 outcome** (invoice_recon): show vòng đời
  governed; outcome #2 (bank↔GL) chờ data sao kê thật.

## Batch 5 — product base (founder, 2026-10-04)

Verbatim founder: "Q24 PA-A" (trả lời ma trận
`docs/reviews/frontier-gates-2026-10/README.md` §4 — hinge của
`BASE_INTEGRATION_OPTIONS.md` Q19/Q24).

- **Q24-resolved — demo CÓ lane exploratory/creative.** Lane
  exploratory (artifacts chỉ mang ProvenanceRecord + badge
  UNVERIFIED) nằm trong scope demo. Điều kiện binding từ councils
  (frontier-gates §1–2): firewall ở action layer không chỉ nhãn —
  artifact exploratory không được promote thành verified bằng cách
  attach vào governed run; badge UNVERIFIED dominate mọi
  citation/provenance chrome; file ask-back xử lý theo workaround
  đã ghi trong BASE_INTEGRATION_OPTIONS §2.
- **Q19-resolved — base = PA-A deep-fork deer-flow.** Hệ quả Q24:
  lane exploratory mua rẻ hơn từ upstream. Fork deer-flow làm
  product repo; code custom gói trong boxed dirs
  (`backend/extensions/sources/ewcp-packs/` +
  `frontend/src/ewcp/`); touch-list upstream ≤8 file ghi
  `UPSTREAM_TOUCH.md`; sync theo upstream tags + contract tests;
  governed fast-path (intent∈outcomes → kernel in-process,
  lead_agent chỉ cho lane exploratory). Chi tiết điều kiện:
  `docs/strategy/BASE_INTEGRATION_OPTIONS.md` §2.
- **Q20-resolved (provisional) — kernel repo riêng.** Kernel +
  outcome packs + evidence giữ trong repo EWCP này (moat giữ
  cadence + boundary riêng); fork chỉ là distribution — mount
  kernel in-process qua package dependency. Provisional = founder
  chưa veto; đổi thành vendored-in-fork là decision mới nếu
  founder yêu cầu.
- **Q22/Q23/Q25-resolved — founder xác nhận ("oke", 2026-10-04)**:
  studio = màn hình nghiệp vụ đúc theo outcome pack (pane `/ewcp`
  trên fork = instance đầu); thứ tự pack đối soát → dossier_check,
  polish = validator depth không phải chrome; defer prosumer.
- **Merge directive (founder, 2026-10-04)**: "tự động merge" —
  stack PR #2–#22 được merge tự động theo thứ tự; stack collapse
  mid-merge được gom lại qua PR #23 (consolidated landing).
Tất cả 11 câu: QUYẾT ĐỊNH. Không còn blocker founder cho M-0.5.
Mục còn mở nằm trong `docs/NEXT.md` (execution queue), không nằm ở đây.

## Batch 6 — execution agent direction (founder, 2026-10-05)

Founder chốt direction sau council review
(`docs/reviews/exec-agent-council-2026-10/`). Target architecture doc:
`docs/strategy/EXEC_AGENT_ARCH.md`.

- **Q33 — EWCP = general-purpose execution agent.** Outcome packs là
  **fast-path**; general agent là **fallback** khi router không map pack.
  Hệ quả: Execution Router 3 nhánh (pack | agent | clarify); coverage
  boundary không còn là pack registry.
- **Q34 — reuse deer-flow harness đã fork.** LangGraph super-agent trong
  ewcp-product giữ vai trò general lane; kernel mount in-process qua
  `ewcp_packs`. Không tự build agent loop trong kernel repo.
- **Q35 — sandbox = subprocess + workspace dir + network policy +
  resource limits.** P0 = LocalSandboxProvider của fork; managed
  sandbox SaaS (E2B) loại khỏi P0 vì residency constraint.
- **Q36 — adopt AcceptanceContract per-run** cho task ngoài pack
  (interpretation founder: "tham khảo frontier"). OutcomeSpec trở thành
  prebuilt AcceptanceContract + specialized executor. Chi tiết schema +
  blast radius + migration: `EXEC_AGENT_ARCH.md` §2 (ADR-E1..E4).

## Batch 7 — ERPNext council gate answers (founder, 2026-10-08)

Founder trả lời 10 gate questions từ `docs/reviews/erpnext-council-2026-10/README.md`
§4. Hai câu deviate khỏi đề xuất council (GP-03 Alpha, Solver Lab).

### Spec/product scope

- **Q-W4.2 (DEVIATE) — GP-03 governed ERP write GIỮ trong Alpha** (không
  beta gate). Hệ quả: idempotency layer + UNKNOWN-reconcile +
  payload-hash binding nằm trong Alpha scope, kéo A5 vào critical path
  trước pilot (~+2-3 sess theo W4 estimate).
- **Q-W4.1 — thin-moat chấp nhận.** Moat = governed execution +
  verifiable artifacts (1 trục). DSSE asymmetric seal **defer** tới khi
  khách/auditor thật yêu cầu verify xuyên-org.
- **Q-W4.4 — residency CÓ đòi no-egress/local-inference** (khách đầu).
  Hệ quả: thêm local-model spike (ollama/vllm path) vào A5 + chọn
  dedicated-stack deployment tier trong blueprint.
- **A2 (DEVIATE) — Bỏ Solver Lab parity benchmark.** Packs giữ nguyên
  không cần evidence A/B vs vanilla. North-Star metric
  `/metrics/cost-per-accepted-outcome` vẫn build (đó là spec §11/§16
  North Star, độc lập corpus).

### ERP integration

- **Q-W2-1 — identity model HYBRID:** scoped service users theo
  capability-domain + delegated creds cho read-paths cần per-user
  ERP audit.
- **Q-W2-4 — write-surface discipline:** agent-facing writes CHỈ qua
  bridge whitelisted methods; doc-API chỉ reads + draft.
- **Q-W1.2/Q-W4.6 — FAC spike authorized:** audit Frappe Assistant Core
  0.5 sess trước khi build bridge-read (nếu đủ tốt → A4 rẻ đi).
- **Q-W1.3 — egress gate:** "no ERP data vào general lane tới khi có
  egress hook" + tài liệu hóa giới hạn ngay bây giờ.

### Kernel semantics

- **Q-W3.2 — mode→gate mapping:** GOVERNED_OUTCOME = 2 gate giữ;
  GOVERNED_WORKFLOW = contract-checks seal không human-approval;
  EXPLORATORY = không seal. Risk-classifier §4.3 = phase sau.
- **Q29/Q30 (carried) — VBSE vẫn là khách pilot đầu** nhưng chưa có
  sao kê ngân hàng thật → bank_recon pack (#5) build trên synthetic
  trước, swap data thật khi founder cung cấp.

### Mechanical defaults áp dụng (council đề xuất, founder không phản đối)

Spec §10 đọc-A + "kernel = governed capability & verification server";
3-layer composite pin (Gateway + extension projection + kernel HTTP);
governed-write split (kernel: approval-binding + UNKNOWN state machine;
bridge: ERP idempotency/commit/read-back); governed intake UX =
chat-interrupt trước, extension surface khi có ≥2 ERP capabilities;
thứ tự A4-read → A5-write; Role Pack = DeerFlow extension package;
bridge = in-process Frappe app; idempotency = unique-field + dup-catch
+ read-back.

## Batch 8 — External audit corrections (founder-forwarded, 2026-10-08)

Founder đưa external council audit (GO có điều kiện) yêu cầu nâng điều
kiện nghiệm thu. Adopted như roadmap amendments — chi tiết + evidence
verify ở `docs/strategy/EXECUTION_STRATEGY_VNEXT.md`:

1. Generality: Alpha bắt buộc ≥1 task non-pack tự giải quyết E2E;
   TaskMode policy tách khỏi per-action authorization.
2. Durability gate trong A3 (disconnect/restart/resume/dup-start/revoke);
   `AgentRun.status=success` + pending interrupt ≠ complete;
   `on_disconnect` override `cancel`→`continue` cho long-run lanes.
3. Data boundary kéo từ A5 lên A3: egress modes
   `local-only`/`approved-cloud`/`restricted` trên model+tool+sandbox.
4. Metric semantic fix (không rewrite CpAO): `verified_at`/`accepted_at`
   tách, acceptance event riêng, `cost_coverage`, tx-consistency test.
5. FAC giữ PARTIAL tới runtime permission tests (≥2 Company/≥2 user/
   negative); scope hẹp → whitelisted read methods.
6. Typed `invoke_capability` (schema + grants + correlation) trong A5;
   3-tool MCP shim không đếm là ecosystem.
7. Unified workspace — không ERP chatbot riêng.
8. Release gates giữ Batch 7 (GP-03 trong Alpha, không Solver Lab);
   regression tests bắt buộc cho thay đổi đụng tool-use/execution/
   verification/cost.

Methodology: áp superpowers workflow (plan doc `docs/plans/` → worker
session per task → per-task review → verification-before-completion) —
`EXECUTION_STRATEGY_VNEXT.md` §3.

## Batch 9 — Repository governance (founder-forwarded audit, 2026-10-08)

Adopted repo topology: **4 active + 1 vendor mirror** —
`ewcp-product` (base `product/vnext`) + `enterprise-work-control-plane`
(base `main`) + `erp-enterprise-app` + `erp-platform-deploy` (đang chờ
founder tạo) + `erpnext` mirror. `erp-ewcp-bridge` = module trong
`erp-enterprise-app`, KHÔNG repo riêng. `erp_app` (rỗng) → đổi tên hoặc
xóa. Không gộp kernel vào product; không dev trên `main`/`ewcp/main`
của product. Chi tiết + code ownership: `docs/architecture/REPOSITORY_MAP.md`.

## Batch 10 — Blocker resolutions (founder, 2026-10-08)

- **`erp-enterprise-app`:** founder đổi tên `erp_app` (rỗng) →
  `erp-enterprise-app` — giữ URL history. `erp-ewcp-bridge` là module
  trong repo này (Batch 9).
- **FAC runtime test env:** chờ G1 blueprint site — không build
  bridge-read cho tới khi có site ≥2 Company/≥2 user để chạy permission
  tests. Nếu G1 chậm → scope hẹp = whitelisted read methods thay FAC.
- **FAC user model:** hybrid — service-account scoped cho reads,
  delegated creds chỉ cho audit-critical paths.
- **A3 gate:** plan doc → founder review → spawn execution.

## Batch 11 — A2′ CpAO semantic fix (2026-10-08, issue #105)

- Seal emit `resolution="verified"`, KHÔNG "accepted" — verified ≠
  accepted. Acceptance = event riêng.
- `POST /workruns/{id}/accept` cho human acceptance; auto-accept chỉ qua
  policy flag `EWCP_AUTO_ACCEPT_VERIFIED` (default on ở no-key dev mode,
  off khi keyed) — keyed deployment phải opt-in vì acceptance của tenant
  không được tự động hóa âm thầm.
- Seal commit = 1 transaction (run + manifest + verified event); crash
  giữa tx = không có partial state.
- Migration rename legacy accepted→verified áp cho DB cũ, discriminator
  = detail chứa `"calls"` (seal-derived) vs `{actor,via}` (acceptance
  thật). SELECT-gated.
- DeerFlow-lane attribution contract: `docs/strategy/COST_ATTRIBUTION_PLAN.md`
  — virtual-key per execution_run_id, CpAO denominator vẫn chỉ governed.
