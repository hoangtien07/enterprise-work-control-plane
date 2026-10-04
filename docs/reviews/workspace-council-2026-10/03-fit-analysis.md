# FIT ANALYST — Spec "workspace + studio" của founder map lên moat/wedge/base thật của EWCP

**Ngày:** 2026-10-03 · **Phạm vi đọc:** nhánh `devin/1791052039-base-integration-options` (tip `16f2e3f` — trạng thái đầy đủ nhất; `main` mới chỉ có M-0 scaffold, toàn bộ specs/api/packs nằm trên các nhánh devin chưa merge). Đã đọc: AGENTS.md, strategy/*, specs 001+002, competitive-council (4 report), demo-council, dependency/kernel/repo-base councils, BASE_INTEGRATION_OPTIONS, kernel (`models/evidence/run/outcome/gateway/persistence`), `api/app.py`, `invoice_recon` pack, `policy/export.py`, `runtime/router.py`, fixtures.

**Spec mới của founder (verbatim từ task):** EWCP = workspace hoàn chỉnh cho người dùng thường non-code — chat front-door → mỗi nghiệp vụ mở một "studio" riêng (kiểu Gemini spawn apps). Evidence phân tầng: artifact sáng tạo = provenance nhẹ, business outcome = seal đầy đủ. Audience: wedge enterprise + breadth prosumer sau. Hybrid studios + governance workbench phía sau.

---

## 0. Verdict nhanh

- **Spec này TƯƠNG THÍCH với thesis v1** — "studio" map gần 1:1 vào `OutcomeSpec`/OutcomeRegistry, "chat front-door" = `POST /tasks` + router đã build, "tiered evidence" = evidence tiers `ExecutionReceipt → EvidenceBundle → VerificationManifest` đã có trong kernel. Spec **không** phải pivot; nó là *productization* của ontology đã chốt.
- **Nhưng spec tạo 1 lane mới không có trong code:** lane creative/exploratory (slides/docs, "provenance nhẹ") — `TaskMode.EXPLORATORY` tồn tại chỉ là enum + CLI default; **không có executor nào produce run exploratory** (grep toàn repo). Lane này = 100% work mới, và đây mới là thứ quyết định PA-A vs PA-B — không phải studio governed.
- **Ranking studio đầu:** `invoice_recon` (đã build — reference studio) → `dossier_check` (rẻ nhất/moat dày nhất — classify.py + data forwarder thật của founder) → `bank_gl_recon` (wow cao nhất nhưng bị chặn bởi data sao kê thật — Q19) → `three_way_match` → `payroll_bhxh` → `văn thư NĐ30`. `legal` deprioritize (CLEX đã chiếm + không có data advantage). `slides/docs` **không phải governed studio** — nó là exploratory lane.
- **Base:** spec làm PA-A (deep-fork deer-flow) *hấp dẫn hơn trước* vì lane exploratory giờ là requirement chứ không phải liability-phải-muzzle — nhưng spec cũng làm file-ask-back (gap đã verify của deer-flow) nằm trên golden path của MỌI studio. Nếu enterprise wedge ship trước (đúng chữ spec) → **PA-B vẫn thắng**; PA-A chỉ thắng nếu creative lane phải có ngay trong demo.
- **Sequence:** enterprise governed studios trước; prosumer = exploratory lane + self-approve + hosted SaaS — ship sau, reuse cùng kernel.

---

## 1. Studio nào tồn tại TRƯỚC — ranking có evidence

Tiêu chí: moat × data availability × engineering cost × demo value. "Moat" theo định nghĩa đã verify (competitive-map §3): sealed-evidence × infra-khách × VN-domain pack; studio nào càng cần validator VN + data thật + giải trình thì càng moat.

| # | Studio | Moat | Data sẵn? | Cost | Demo value | Evidence |
|---|--------|------|-----------|------|-----------|----------|
| 1 | **invoice_recon** (đã build) | Trung — Bizzi own JTBD nhưng không có seal/on-prem/cross-system | ✅ real_anonymized (10/11 PDF) + synthetic + golden + MISA export | **~0 — sunk** (pipeline+validators+manifest+verify đã chạy) | Cao — chứng minh full governed lifecycle cho investor | spec 001, `outcomes/invoice_recon/`, tests 513+380 dòng |
| 2 | **dossier_check** (forwarder hồ sơ chi hộ/quyết toán) | **Cao nhất trong list** — niche không ai phủ (Bizzi=AP, MISA=kế toán); founder là SME + có data thật → flywheel BELIEF-020 chạy không qua trung gian | ✅ **best-in-list**: batch `real_anonymized/` chính là 1 dossier thật (CI+PKL+HAWB+tờ khai HQ+debit+hóa đơn); `classify.py` đã phân loại 7/7 loại chứng từ của dossier | **Thấp** (~1 session [suy luận]): reuse ingest/pdf_parser/classify; thêm checklist completeness + cross-doc consistency (HAWB↔CI↔tờ khai, tiền↔debit, MST) — toàn deterministic | Cao với audience logistics; khoe "mở đúng studio" + validator golden-free | classify.py 8 loại, `_manifest.json`, DECISIONS data batch |
| 3 | **bank_gl_recon** | Trung — MISA AVA đã có trong-hệ-MISA; moat = cross-system + seal + multi-bank | ❌ **chặn**: Q19 ghi "chờ data sao kê thật"; format sao kê mỗi NH khác (VCB/TCB/MB adapters) | Trung — recon engine reuse, cần parser per-bank | **Cao nhất** (demo-council wow=5, pain phổ cập nhất) | demo-council `03-vn-domain-coverage` #1 |
| 4 | **three_way_match** | Trung — Bizzi có trong AP suite; moat mỏng nếu đánh trần | ✅ synthetic dễ; không cần data thật để build | Thấp–trung — match engine reuse | Cao ("bắt gian lận/sai tiền") | demo-council #6, wow 4 |
| 5 | **payroll_bhxh** | Cao — oracle chính thức (biểu thuế 2026, tỷ lệ BHXH 07/2025, mẫu D02-TS) = validator có nguồn ngoài | 🟡 synthetic + rules public; không cần data khách | **Trung–cao** — engine tính + biểu mẫu + edge cases phụ cấp/trừ | Rất cao (chuỗi end-to-end dài nhất: chấm công→lương→BHXH) | demo-council #5, wow 5 |
| 6 | **văn thư NĐ30** | Trung — "khác biệt VN" mạnh nhưng buyer=khu vực công, sales cycle dài | ✅ phụ lục NĐ30 public | **Thấp nhất** — validator format (font/lề/Quốc hiệu) gần như free | Trung — flavor "đúng chuẩn VN" | demo-council #12 |
| 7 | **legal (à la clex)** | **Thấp** — CLEX/CMC đã own: 460k văn bản + model 32B riêng + VLegal-Bench [vendor claim]; ta không có data/SME pháp lý | 🟡 corpus public có nhưng nặng | Cao (corpus+RAG+liability) | Trung (generic contract review ai cũng show) | competitive-map §2b; demo-council #8 (HĐLĐ checklist = bản thu hẹp khả thi duy nhất) |
| 8 | **slides/docs (creative)** | **Zero** vs Genspark/Canva — nhưng spec không đòi moat ở đây | n/a | Trung (docx/pptx gen + template) | Cao về breadth — nhưng đây là **EXPLORATORY lane**, không phải governed studio | spec founder; frontier audit §3 |

**Khuyến nghị thứ tự:** ship theo 1→2→(3 khi có sao kê)→4→5. `dossier_check` là câu trả lời sắc nhất cho "studio nào đầu tiên sau invoice": nó dùng **đúng domain founder đang làm** (forwarder), đúng data đã có, validator rẻ và deterministic — và nó chứng minh pattern "nghiệp vụ mới = 1 studio mới" rẻ hơn mọi lựa chọn khác. Rủi ro duy nhất: checklist semantics của dossier chi hộ phải do founder định nghĩa (OPEN — cần 1 phiên hỏi founder, giống spec 001).

**Lưu ý xung đột với demo-council ranking:** demo-council xếp bank_recon #1 nhưng đó là ranking *độ phủ demo* khi giả định data kiếm được; Q19 ghi data sao kê thật chưa có → bank_gl bị data-gate, không phải engineering-gate.

---

## 2. "Tiered evidence" — nghĩa cụ thể trong code

Spec "provenance nhẹ vs seal đầy đủ" **đã tồn tại** trong kernel — boundary = `TaskMode`:

```
EXPLORATORY     → ExecutionReceipt + Deliverable(sha256)     = "light provenance"
                       └ close() raise CandidateCompletionOnly — KHÔNG BAO GIỜ seal
GOVERNED_WORKFLOW → + EvidenceBundle (auditable artifacts)
GOVERNED_OUTCOME  → + required_checks từ OutcomeSpec → HumanDecision
                    → VerificationManifest.seal() → VERIFIED → /verify public
```

(`src/ewcp/kernel/models.py:22-44`, `evidence.py`, `run.py:155-184`, `outcome.py`. `close()` đã enforce: EXPLORATORY không verify được, checks rỗng raise, GOVERNED_OUTCOME thiếu contract check raise — đã harden hết trên nhánh này.)

### "Light provenance" nên là gì — cụ thể

Một `ProvenanceRecord` per deliverable (frozen dataclass, ~20 LOC mới):

```python
ProvenanceRecord(
    artifact_id: str,          # = deliverable_id
    sha256: str,               # CAS content hash — đã có
    produced_by: str,          # executor id + model_id + prompt_version (ADR-0001 capsule)
    inputs_hash: str,          # hash của input set
    workrun_id: str, task_id: str, tenant_id: str,
    tier: str = "unverified",  # hard-coded label
    created_at: float,
)
```

- Khác manifest ở chỗ: **không correctness claim** — chỉ "cái này được tạo ra lúc X bởi Y từ input Z, hash chống sửa". Tamper-evident nhưng không attested.
- Render: badge "UNVERIFIED / chưa niêm phong" trên artifact card — đây là lane-labeling điều kiện 3 của BASE_INTEGRATION_OPTIONS §2.
- Persist: cùng SqliteStore (thêm bảng `provenance` hoặc tái dùng manifests-table shape) + FileCAS giữ bytes — infra đã có.

### "Full seal" — giữ nguyên path hiện tại

`OutcomeSpec.required_checks` → `build_checks` per pack (validator_ref + evidence_hash bind vào canonical hash) → `HumanDecision` DECIDED (decided_by = người thật) → `VerificationManifest.seal` (canonical JSON → sha256) → `VERIFIED` terminal → `POST /verify` recompute công khai.

### Boundary enforcement + cái còn thiếu (honest gap list)

| # | Gap | Hiện trạng |
|---|-----|-----------|
| G1 | Không có per-artifact provenance type | `ExecutionReceipt` là per-attempt event log, không phải attestation per file. Cần `ProvenanceRecord` (trên). |
| G2 | Không executor nào chạy EXPLORATORY | enum + CLI default tồn tại; `POST /tasks` luôn tạo GOVERNED_OUTCOME. Lane creative = build mới toàn bộ. |
| G3 | Deliverable digests của governed run đã bind | OK — `deliverables_json` trong evidence export + `StateCheck.evidence_hash` + `/verify` re-compare. |
| G4 | UI phân biệt 2 tier | Chưa có — cần label rule: sealed-only-if `mode==GOVERNED_OUTCOME ∧ close() qua`. |
| G5 | Quy tắc chọn tier | **Theo claim, không theo loại file**: output nào assert trạng thái business (số liệu, tuân thủ) → GOVERNED_OUTCOME; output là draft con người sẽ sửa trước khi nó "nghĩa là gì" → provenance. Văn thư NĐ30 ngồi đúng trên ranh này: *kiểm thể thức văn bản có sẵn* = governed-check; *soạn văn bản mới* = creative → provenance. |

---

## 3. "Governance workbench phía sau" — ai thấy gì

"Behind" không có nghĩa "ẩn" — nghĩa là *không phải front-door*. Map vai trò:

| Tier | Ai thấy workbench | Nó là gì | Có chưa |
|------|-------------------|----------|---------|
| **Prosumer** | Không ai thấy workbench riêng. Approver = chính requester; approve/ask-back nằm trong thread; provenance = metadata trên artifact | Thread + badge UNVERIFIED. Không decision-inbox riêng | Thread view có (`GET /tasks/{id}`); badge chưa |
| **Enterprise — requester** | Vẫn xài studio surface (upload→run→kết quả) | Studio = front stage | Có (invoice studio) |
| **Enterprise — approver** (kế toán trưởng/controller) | **Đây là người thấy workbench** | Decision inbox cross-run (pending `HumanDecision(kind=approval)` per tenant) + manifest card + exceptions review + nút duyệt | Nửa: `store.list_pending_decisions(workrun)` per-run có; cross-run per-tenant query chưa; `decided_by` là free-text (cần principal authenticated — tenant authn binding ~100 LOC trong DEPENDENCY §3) |
| **Enterprise — admin/ops** | Thấy thêm | Grant policy, budget ledger (`ledger` table có), tenant config, `DataExportPolicy` consent flags | Ledger có; config/consent là seam chưa UI |
| **Kiểm toán/bên ngoài** | Trang public `/verify` — workbench không liên quan | verify-by-them | Có (`POST /verify`) |

**Câu trả lời ngắn:** workbench = surfaces mà red-team đã chứng minh *không base nào có* (decision inbox + manifest card + verify + xlsx preview — 0/4 trong deer-flow, `03-red-team-deerflow.md` §3). Prosumer không mất workbench — họ có phiên bản collapse của nó ngay trong thread. Enterprise mới có surface riêng, và chủ yếu cho approver ≠ requester.

---

## 4. Spec này có đổi quyết định PA-A vs PA-B không?

**Có — nó nới PA-A lên đáng kể, nhưng không lật PA-B nếu enterprise wedge ship trước.**

### Thứ spec đổi thật

. **Lane exploratory từ liability → requirement.** Red-team NO_GO gốc nói "phần deer-flow bán là phần ta phải cấm" (`03-red-team-deerflow.md` §0.2). Spec founder giờ *yêu cầu* lane không-sealed: creative artifacts = provenance nhẹ = chính xác lane super-agent của deer-flow làm sẵn (đổi từ "phải muzzle" thành "gắn nhãn UNVERIFIED" — điều kiện §2.3 đã viết sẵn). PA-A mua lane này ~free; PA-B phải tự build (~1–1.5 session thêm cho CopilotKit/AG-UI + executor exploratory, hoặc deer-flow-as-channel sau).
. **"Chat front-door → studio spawn" = đúng shape workbench của deer-flow** (chat + artifact panes). "Migrate theo version" có giá trị hơn khi front-door là product.

### Thứ spec KHÔNG đổi — và một cái nó làm tệ hơn cho PA-A

. **Mọi studio governed vẫn 100% custom** trong cả hai phương án (0/5 moat surfaces).
. **File ask-back = verified gap nằm trên golden path của mọi studio.** Spec đặt "upload file trong hội thoại" làm intake chính; `ask_clarification` của deer-flow không có file field (verified `ClarificationFormField.type` chỉ text/select/date...). Dưới spec studio, đây không còn là edge case — nó là flow chính. PA-A phải: patch upstream (phá điều kiện boxing "0 patch") hoặc 2-step workaround (degrade UX đúng chỗ demo).
. **Studio-spawn nên là deterministic routing** (invariant 6: model output = lựa chọn trong tập index). `route_intent` của ta (LLM→registry choice, fallback keyword→clarify) đã đúng chuẩn; lead_agent của deer-flow chủ động *chống* điều này (failure mode #2 spike: agent trả lời thay vì gọi tool).
. Dual-truth thread↔WorkRun + contract churn 0.2 + 3-proc deploy — nguyên.

### Verdict

- **Nếu demo trước mắt = enterprise governed studios** (đúng chữ "enterprise wedge … prosumer breadth later") → **PA-B giữ**. Lý do PA-A mất điểm mạnh nhất cũ (mua workbench maturity) vì các studio phải custom dù sao, còn file-ask-back gap giờ chặn golden path. Exploratory lane bổ sung sau = AG-UI/CopilotKit hoặc deer-flow-as-skin — không đóng cửa.
- **Nếu investor demo phải có cảm giác "Gemini spawn apps" NGAY** (creative lane trong scope demo) → PA-A trở nên hợp lý: mua lane-2 rẻ hơn build, chấp nhận file-gap workaround. Giá thật ≈ +1.5 session + variance so PA-B.
- **Câu hỏi chặn duy nhất cho founder:** creative/exploratory studio có nằm trong demo đầu không? (Đây là điểm hinge, không phải "base nào đẹp hơn".)

---

## 5. Prosumer vs enterprise — sequence

**Enterprise governed studios trước. Prosumer sau = exploratory lane + self-approve, trên cùng kernel.** Cơ sở: competitive-map §4 — prosumer/general head-to-head với ChatGPT Go 132k₫ là thua; wedge chỉ tồn tại ở người phải giải trình. Spec của founder tự nói "enterprise wedge + prosumer breadth later" — thứ tự này không tranh luận.

| Chiều | Enterprise (ship trước) | Prosumer (ship sau) |
|-------|------------------------|---------------------|
| Studios | Governed packs: invoice_recon → dossier_check → bank_gl → 3way → payroll | Exploratory lane (slides/docs/research) + self-run governed studios |
| Evidence | Full seal: required_checks + HumanDecision approver-khác-người-tạo + `/verify` public | Provenance-only; self-approve in-thread; không verify page |
| Approver | `decided_by` = principal authenticated ≠ requester; delegation; inbox cross-run | `decided_by` = chính tenant-user |
| Tenancy | `tenant_id` = org (nhiều user, cần RBAC mỏng) | `tenant_id` ≈ user (đã có field — partition key sẵn) |
| Deploy | Managed-deploy + handover vào infra khách (Q5); local-model option cho ngành siết NĐ53/TCCS | Hosted SaaS founder-run (non-sensitive cloud OK per Q5-amend-2) |
| LLM egress | Intent-text only (Q16), consent-gated telemetry (`DataExportPolicy` seam đã có) | Rộng hơn cho creative lane — nhưng vẫn qua `LLMGateway` + `BudgetGuard` (invariant 7) |
| Data flywheel | Corrections egress có consent (BELIEF-020) | Cùng seam; volume lớn hơn, giá trị/correction thấp hơn |
| Billing | Hợp đồng VND + VAT + triển khai (mua kiểu VN) | Seat/usage self-serve |

**Điểm sequence thực tế:** governed studios của enterprise tier CŨNG là content mà prosumer tier sẽ mở — kernel/registry/persistence dùng chung; prosumer thêm duy nhất lane exploratory + auth self-serve + billing. Nói cách khác: enterprise-first không "làm lại" gì cho prosumer sau.

---

## 6. Ba hard problem spec tạo ra mà không base nào solve

### HP1 — Ranh giới trung thực giữa 2 lane evidence, trong cùng một UI

Studio + creative artifact hiển thị cùng surface (thread, artifact pane). Nếu một slide deck UNVERIFIED trông giống reconciliation.xlsx đã seal → tự phá moat (fake-breadth ở artifact level — đúng trap demo-council cảnh báo). Cần: `ProvenanceRecord` type mới (G1 §2), label enforcement ở render layer, và **quy tắc chống escalate lặng** — một artifact exploratory không được "promote" thành verified bằng cách attach vào governed run sau (boundary hiện chưa có rule này). Không base nào có khái niệm "2 cấp evidence cùng hiển thị nhưng không được nhầm" — frontier chỉ có trace log.

### HP2 — "Studio" như một pluggable unit = registry thứ hai, chưa có spec

`OutcomeRegistry` hiện chỉ biết `outcome_type + required_checks + requires_inputs`. Studio cần thêm: intent→studio mapping (router target), UI surface identity, evidence tier declared, ask-back schema, deliverable roles, tenant-visible flag. Tức là `StudioSpec` bọc `OutcomeSpec` — ranh giới kernel-domain-agnostic phải giữ (kernel không import `ewcp.outcomes.*` — import-boundary test đã có). deer-flow/Dify-style "app marketplace" gần nhất nhưng (a) license Dify cấm model của ta, (b) apps của họ không mang verification contract — registry này là moat code, tự build.

### HP3 — Approver-model diverge: self vs role, tenant=user vs tenant=org

`HumanDecision.decided_by` hôm nay là free-text trong body POST — enterprise cần approver authenticated, khác requester, có delegation/expiry (Camunda userTask semantics trong DEPENDENCY §2), inbox cross-run; prosumer cần zero-friction self-approve. Cùng object, hai authz model. Tenant model tương tự: `tenant_id` partition key đã có nhưng "user bên trong tenant" chưa tồn tại — không có User entity. Mọi base verify đều thiếu approver workbench cho business user (Sierra/Decagon có nhưng cho CX-agent builder, không phải kế toán VN).

**Runner-up (ghi để founder biết, không tính vào 3):** (a) creative-lane cost governance — `BudgetGuard` thiết kế cho capped router calls, open-ended generation cần per-tier quota khác; (b) một codebase hai deploy shape (hosted prosumer + on-prem enterprise) — `DataExportPolicy` seam có nhưng residency split chưa design.

---

## 7. Evidence gaps còn mở (để đóng, không phải blocker)

- **dossier_check semantics**: checklist + consistency rules của hồ sơ chi hộ forwarder — chỉ founder định nghĩa được (1 phiên grill, giống spec 001). Đây là input duy nhất tôi không tự suy ra được.
- **bank_gl data gate**: sao kê thật chưa có (Q19) — studio #3 unblock = founder đưa 2–3 sao kê ẩn danh.
- **Lane exploratory executor**: shape nào (AG-UI + thin LLM executor vs deer-flow-as-channel) — phụ thuộc câu trả lời hinge ở §4.
- **Verify**: spec founder nói "each nghiệp vụ opens its own studio" — giả định của tôi là studio = governed pack surface; nếu founder ý là studio = generative app-UI tự sinh (Gemini-style dynamic UI), đó là bài toán khác hẳn (generative UI, không deterministic) và xung đột invariant 6 — cần founder xác nhận.
