# EWCP — Demo product scope + LLM egress architect

**Ngày:** 2026-10-02 · **Phạm vi:** nhánh `devin/1790931539-m1-intake` (M-1 intake, commit `cebe22d`)
**Vai trò:** chuyên gia scope demo + chính sách LLM egress — trả lời 4 mục (a)–(d) + câu hỏi gốc của founder *"chiến lược ban đầu demo như này có ổn không?"*

---

## 0. Verdict nhanh

**Đổi hướng 2026-10-02 là khả thi và đúng chỗ — với 3 điều kiện cứng:**

1. **Demo cloud ≠ production residency.** Hosted demo phải được positioning là *môi trường đánh giá*, còn production vẫn managed-deploy + handover (Q5) — nếu không ta tự phá moat "data lưu tại doanh nghiệp" đã record trong `CONSTRAINT_SHEET.md`/`AGENTS.md` ngay trước khách regulated đầu tiên (VBSE — CTCK, xem §5).
2. **3 thứ hiện chưa có phải vào demo MVP, không defer được:** auth/tenant isolation (hiện `tenant_id` là form field do caller tự khai — ai cũng list/download được data tenant khác), UI tối thiểu (hiện chỉ có HTTP API, non-IT không dùng được), retention/deletion (hiện không có gì xóa được).
3. **Cloudflare Workers $5 KHÔNG phải VM để host API này.** Workers chỉ chạy JS/Wasm — app là Python/FastAPI + SQLite + filesystem. Sandbox SDK (có trên Workers Paid) là công cụ đúng cho *untrusted-code execution* (kỷ nguyên FOUNDATION_AGENT, G4), không phải host demo. Chi tiết §4.

Nếu founder chấp nhận 3 điều trên thì "ship sản phẩm hoàn thiện trước" = đơn giản là **hoàn thiện một demo lát cắt đủ mỏng trên cloud rẻ**, không phải đổi thesis.

---

## 1. (a) Demo surface tối thiểu cho non-IT — gap list theo invoice_recon

### 1.1. Journey mục tiêu (kế toán công ty DVKT)

```
đăng nhập tenant → upload zip hóa đơn + bảng kê/sổ mua vào → chọn kỳ
→ chạy đối soát (progress) → xem exceptions inline → duyệt/từ chối
→ download reconciliation.xlsx → xem sealed manifest ("bằng chứng")
```

### 1.2. API hiện có (đã đọc `src/ewcp/api/app.py`)

| Endpoint | Trạng thái |
|---|---|
| `POST /outcomes/invoice_recon/run` (multipart: tenant_id, mst_doanh_nghiep, ky, invoices_zip, books) | Có — **đồng bộ**, pipeline chạy trong request |
| `GET /workruns?tenant_id=` | Có — **không auth**, tenant_id do caller tự khai |
| `GET /workruns/{id}` | Có — status + deliverable list |
| `GET /workruns/{id}/deliverables/{did}` | Có — FileResponse, có check path-boundary |
| `POST /workruns/{id}/decisions` (approve/reject/request_changes) | Có — approve → build_checks + seal manifest |
| `GET /workruns/{id}/manifest` | Có — manifest_hash + checks + validator_ref |

Kết luận: **spine governed đã đủ cho journey** — upload → recon → xlsx → approve → manifest. Thiếu toàn bộ phần *con người chạm vào* và phần *vận hành hosted*.

### 1.3. Gap list cụ thể (P0 = không demo được / breach ngay; P1 = demo xấu; P2 = nâng sau)

| # | Gap | Mức | Ghi chú kỹ thuật |
|---|---|---|---|
| 1 | **Auth + tenant isolation** | P0 | `GET /workruns?tenant_id=X` tin caller — hosted demo hiện trạng = leak chéo tenant (hóa đơn thật của công ty khác). Tối thiểu: API key/token per tenant, server-side tenant resolution, isolation test. Đây là moat-safety, không phải "web dashboard" bị cấm — xem xung đột §6. |
| 2 | **UI tối thiểu** | P0 | Không có gì ngoài HTTP API. Cần: trang upload (multi-file, không bắt user tự zip), danh sách run, chi tiết run (status + summary), nút download xlsx/exceptions, nút duyệt + ô nhập tên người duyệt (`decided_by` bắt buộc để vào manifest), trang manifest. Thin SPA hoặc server-rendered — không cần framework nặng. |
| 3 | **Async execution + progress** | P0 | Run đồng bộ trong POST; spec cho phép "vài nghìn hóa đơn / vài phút" (`docs/specs/001` §Mục tiêu) → request sẽ timeout/trắng màn hình. Cần: POST → 202 + workrun_id, executor chạy background, UI poll `GET /workruns/{id}`. |
| 4 | **Surface ingest_errors + skipped** | P0 | `pipeline.ingest_errors`/`skipped` không có trong `_run_view` — user phải biết "10 file đọc được, 1 bị bỏ vì PDF scan không có text-layer" (non-goal OCR đã chốt trong spec). Hiện nó im lặng → user tưởng recon thiếu file. |
| 5 | **Xem exceptions inline trước khi duyệt** | P0 | Approve hiện là POST mù — kế toán phải *đọc* exceptions_report trước khi bấm duyệt, nếu không seal là nghi thức rỗng (manifest ghi `decided_by` — UX phải cho người đó xem trước). Expose exceptions JSON inline trong run view. |
| 6 | **Consent + deletion + retention TTL** | P0 | Không có endpoint xóa, không có consent flow — bắt buộc cho hosted demo, xem §4 (d). |
| 7 | **Template download + hướng dẫn input** | P1 | User cần template `books.csv` + hướng dẫn export MISA (parser đã alias-header MISA — `ingest/books.py`); hiện 400/422 là tiếng Anh máy móc. |
| 8 | **Hiển thị manifest như "bằng chứng"** | P1 | Sealed manifest + manifest_hash + validator_ref + decided_by *chính là thứ bán* — phải render human-readable, không chỉ JSON. Đây là demo piece khác biệt nhất của moat. |
| 9 | **Per-exception correction capture** | P1 | Q5/M-1 đã quyết: mỗi sửa của kế toán = record vào EvidenceBundle (flywheel). Hiện 1 decision/run, không có per-row correction → không capture được moat-data. Có thể demo v1 bỏ qua nhưng **phải ghi nợ** — đây là thứ duy nhất trong list nuôi moat, không chỉ là UX. |
| 10 | **Lỗi tiếng Việt + validation input** | P1 | Zip sai format, file quá lớn, kỳ sai định dạng → message tiếng Việt có hành động gợi ý (non-IT user). |
| 11 | **Email deliverer cho HumanDecision** | P2 | Q6 đã chốt in-app + email; demo single-session in-app đủ, email để sau. |
| 12 | **Multi-user/IAM, org dashboard** | — | KHÔNG build (don't-build list giữ nguyên); demo = 1 login/tenant code per công ty, không IAM. |

**Ước lượng:** gaps 1–6 là lõi demo — khoảng 1 session build cho backend items (3,4,5,6 phần backend) + 1 session cho thin UI (2,7,8,10) [suy luận từ độ phức tạp API hiện có, không phải đo].

### 1.4. Demo data cho hosted demo

Ưu tiên: `fixtures/recon/real_anonymized/` (batch PDF thật đã ẩn danh — script `scripts/anonymize_real_docs.py` có leak-check) làm *guided demo* mặc định; upload-data-thật là luồng phụ có cổng consent (§4). Không bao giờ seed data thật chưa ẩn danh vào demo dùng chung — vi phạm AGENTS.md "không commit dữ liệu khách thật".

---

## 2. (b) LLMDataPolicy — thiết kế thực dụng

Founder: *"AI llms sẽ cho phép kết nối multi provider"* → data egress ra provider ngoài **được phép**, vấn đề là *kiểm soát cái gì đi, đi đâu, ai cho phép*. Thiết kế này kế thừa đúng 2 seam đã có: `DataExportPolicy` (fail-closed consent, `src/ewcp/policy/export.py`) và `LLMGateway`+`BudgetGuard` (`src/ewcp/runtime/llm_gateway.py`).

### 2.1. Model

```python
class LLMTier(Enum):
    OFF = "off"            # cấm mọi paid call — deterministic only
    REDACTED = "redacted"  # chỉ payload đã scrub/pseudonymize được phép ra provider
    FULL = "full"          # business data được phép tới provider trong allowlist
```

- **Policy record:** `{(tenant_id, outcome_type) → tier}` + `granted_by` + `granted_at` — persisted cùng tenant record (SQLite hiện có).
- **Default:** `OFF` cho tenant mới và mọi outcome_type chưa khai — fail-closed, giống `DataExportPolicy.consent` default `False`.
- **Ai quyết:** *tenant admin* (bên khách) tại onboarding bằng consent record có audit — KHÔNG phải founder/agent tự nâng. Đúng nguyên tắc "performance ≠ authority" và precedent atlas OPEN row "quyền ghi ERP = per-tenant policy". Founder chỉ đề xuất default khi setup.
- **Enforce ở LLMGateway (prevention > proof, invariant 2):** `complete()` check tier *trước* khi gọi client: `OFF` → raise `PolicyDenied`; `REDACTED` → payload phải đi qua RedactionPipeline trước (gateway tự scrub, caller không tự scrub); `FULL` → provider phải nằm trong allowlist của tenant (registry `model → provider → {trains_on_data, zdr, region}`).

### 2.2. Allowlist provider cho tier FULL (fact đã verify)

| Provider/API tier | Train trên data của mình? | Ghi chú |
|---|---|---|
| OpenAI API | Không (default); ZDR opt-in có cho org đủ điều kiện | openai.com/business-data |
| Anthropic API / Claude for Work | Không (default, trong commercial terms) | vẫn retention cho abuse-monitoring — "không train" ≠ "không lưu" |
| Gemini API **paid** (Cloud billing on) | Không | **Free tier CÓ dùng data để improve** — cấm free key trong tier FULL (ai.google.dev/gemini-api/terms) |
| Vertex AI / Bedrock / Azure OpenAI | Không (enterprise terms); có region pinning | residency-friendly nhất |
| OpenRouter | Opt-in (cho 1% discount nếu cho phép); ZDR per-request có | transit qua aggregator Mỹ — xem §3 |

Hệ quả: tier FULL allowlist = provider có *contractual no-train* (ít nhất) + ưu tiên có ZDR/region. Cấm free-tier key bằng cấu hình — provider metadata, không phải honor system.

### 2.3. Redaction engine: rule-based VN trước, Presidio sau (pull-based)

**Khuyến nghị: KHÔNG dùng Presidio ở V1.** Lý do:

1. **Cấu trúc input của ta là structured fields, không phải free text.** LLM_STEP đầu (suggest định khoản, M-2) theo invariant 6 chỉ nhận *candidate set đã index* + trường tối thiểu — lớp redaction mạnh nhất là **field-allowlist per outcome contract** (chỉ gửi field step cần), không phải scrub text. Thiết kế prompt tối thiểu làm redaction gần như không cần [suy luận từ invariant 6 + spec outcome].
2. **Repo đã có engine rule-based VN:** `scripts/anonymize_real_docs.py` — regex/deterministic cho MST, tên công ty, tên người, số tiền, số chứng từ, điện thoại, bank account + **leak-check** (token thật còn sót → fail). Cùng pattern: substitution map giữ trong boundary (gitignored map file), không bao giờ egress. Port nó thành `ewcp.policy.redact` với recognizer per VN-entity:
   - MST: 10 hoặc 13 số (dạng `xxxxxxxxxx-yyy`), có checksum theo TT32/NĐ123 [format rule — kiểm chứng trên fixture thật];
   - số/ký hiệu hóa đơn (vd `1C25TAA`, `AA/25E`);
   - tiền VND (đã có `_MONEY_TOKEN` + labeled-subtotal regexes);
   - CCCD/CMND (12/9 số), SĐT VN, email, số TK ngân hàng, tên người theo context-label.
3. **Presidio default chỉ English:** tài liệu chính thức — "In its default configuration, it contains recognizers and models for English"; ngôn ngữ khác phải tự adapt NlpEngine + viết recognizer + context words (microsoft.github.io/presidio/analyzer/languages). Cho tiếng Việt ta vẫn phải viết phần VN-specific bằng tay → trả giá dependency (spaCy/Stanza/transformers vi model) cho phần ta tự build anyway. Pull khi có *free-text* thật (ghi chú correction của kế toán) cần person-name NER — đó là trigger, không phải ngày-1 [áp dụng M9: interface kéo từ implementation].
4. **Pseudonymization đảo ngược được, giữ trong boundary:** map `token → real` nằm trong tenant storage (không egress), để kết quả LLM trả về re-map lại tên thật. Pattern y hệt `anonymize_real_docs_maps.py` — evidence trong repo.

**Tóm:** tier REDACTED = field-allowlist (lớp 1, by-construction) + VN rule-recognizers (lớp 2, cho text tự do) + pseudonym map tenant-side (lớp 3, reversible). Mỗi lớp test được độc lập, audit được — "prove nothing leaks" là moat, nên chọn cơ chế *chứng minh được* (allowlist) hơn cơ chế *hy vọng bắt hết* (regex/NLP).

---

## 3. (c) Multi-provider routing — LiteLLM tự host vs SDK trực tiếp vs OpenRouter

### 3.1. So sánh (fact đã verify)

| | **SDK trực tiếp** | **LiteLLM tự host** | **OpenRouter** |
|---|---|---|---|
| $ | list price provider, 0 fee | proxy OSS free; **cần Postgres** để budget chạy (docs cảnh báo: `max_budget` không DB = không fire); enterprise SSO/audit trả phí | không markup inference; **5.5% phí nạp credit** (min $0.80; Business 8%) |
| Ops | thấp nhất — key trong env, bill theo từng provider | +1 service + Postgres + config; có Admin UI, virtual keys, spend tracking, fallback, lowest-cost routing | thấp nhất — 1 key → 500+ model |
| Virtual key | tự build (kernel đã có khung — §3.2) | native: key/user/team với `max_budget`, `budget_duration`, tpm/rpm | key có credit-limit; **không per-WorkRun** |
| Residency | = provider chọn (Vertex/Bedrock/Azure có region) | proxy chạy trong boundary tenant — tốt nhất cho Q5 | **transit qua aggregator US**; EU/US in-region chỉ Business plan+; VN không pin được |
| Routing cost | tự build (S6 sẽ đo) | `lowest-cost` strategy + fallback có sẵn | data-policy-based routing (Standard+), ZDR per-request |
| Fit | **default demo + production** | pull khi managed-deploy cần nhiều key cho nhiều app/user trong 1 tenant | **chỉ cho founder-side evals** (S6 $/verified-outcome, backtest trên fixture) — không cho business data tenant |

### 3.2. "Virtual-key per WorkRun" hiện có — extend thế nào

Strategy M-2 yêu cầu "persisted budget ledger + virtual key per WorkRun + pre-flight estimate". Hiện có: `BudgetGuard(workrun_id, cap)` + `SpendEntry` persisted qua `store.save_spend` + `precheck()` deny trước call. Thiếu 3 mảnh:

1. **Key identity thật:** mint `vk-<workrun_id>` lúc tạo run — key này *bind* credential provider server-side (executor/step không bao giờ thấy raw provider key — secret-broker pattern của thesis §4/L3). Đây là cái làm "LLM qua gateway" enforce được, không chỉ convention.
2. **Pre-flight estimate:** estimate tokens × model-price registry trước call — hiện chỉ có post-charge.
3. **Model→price registry** cho multi-provider (M-2 điều kiện 4) — bảng giá versioned trong repo config, không hardcode.

**Quyết định khuyến nghị:**
- **Demo + V1: SDK trực tiếp sau kernel gateway** — `ModelClient` protocol đã là LiteLLM-compatible signature (`llm_gateway.py` docstring). BudgetGuard + ledger + vk-key đủ "virtual-key per WorkRun" ở tầng kernel. Không thêm proxy khi chưa có ≥2 consumer ép nó (M9, trap T8).
- **LiteLLM self-host: PULL khi** managed-deploy vào tenant thật cần: nhiều key cho nhiều app/user trong 1 tenant, spend dashboard, fallback cross-provider, lowest-cost routing — lúc đó nó chạy *trong boundary khách* (residency đẹp, đúng Q5). Nó không thay kernel gateway — BudgetGuard vẫn là audit ledger của ta; LiteLLM key per WorkRun chỉ mirror cap.
- **OpenRouter: giới hạn founder-side** — bench/backtest/$-experiments trên fixture ẩn danh (S6) vì tiện; cấm làm path của tenant business data (US transit, no VN residency, Business-plan-gated region routing).
- **Atlas note:** "Model routing/cost policy" đang DEFERRED tới S6 — LLMDataPolicy (§2) là *governance* nên build sớm được; **routing-optimization thì chưa build** (đừng code lowest-cost router trước khi S6 đo được $/verified-outcome).

---

## 4. (d) Demo data boundary — không tự bắn vào moat "governed"

### 4.1. Hai mode demo, tách bạch ngay trong UX

| Mode | Đối tượng | Data | Boundary |
|---|---|---|---|
| **Hosted eval demo** | DVKT/SME thường, prospect volume | (i) fixture `real_anonymized` guided — zero-risk; (ii) upload riêng có cổng | consent + isolation + TTL + LLM OFF/REDACTED |
| **Managed-deploy demo** | Regulated (VBSE — CTCK) | data thật trong infra khách | Q5 giữ nguyên: founder deploy hộ, data không rời tenant |

VBSE = CTCP Chứng khoán VietinBank (vbse.vn; HOSE: CTS) — regulated securities company. Luồng phù hợp duy nhất cho họ là mode 2 (hoặc hosted demo trên data ẩn danh). Điều này giữ nguyên promise moat thay vì mâu thuẫn nó.

### 4.2. Boundary tối thiểu cho hosted eval demo (checklist implement)

1. **Consent record persisted per tenant** trước upload đầu: mục đích = đánh giá sản phẩm, retention, deletion-on-request, "không dùng để train model". `DataExportPolicy.consent` default `False` đã fail-closed đúng chuẩn — giữ.
2. **Tenant isolation + auth** (gap #1 §1) — precondition của mọi thứ khác.
3. **Retention + deletion:** TTL sweep (vd ≤30 ngày) + `DELETE /workruns/{id}` xóa input dir + CAS blobs + deliverables + DB rows (hiện **không có gì xóa được** — build cùng UI). Manifest hash + telemetry ẩn danh được giữ (hash không phải PII).
4. **LLM tier default OFF** cho demo tenant (recon là deterministic anyway) — data khách **không bao giờ chạm provider** trong demo; bật REDACTED chỉ khi tenant chủ động xin thử suggest.
5. **Anonymize-on-upload (option):** reuse redaction engine §2 — upload có thể chọn "ẩn danh MST/tên/số tiền trước khi xử lý" → giảm phạm vi PII ngay tại intake.
6. **Vận hành:** HTTPS, encryption-at-rest trên disk demo, không log nội dung file/PII (AGENTS.md đã chuẩn — extend rõ ràng sang invoice data), backup policy nêu rõ.
7. **Thông báo vị trí xử lý:** nêu region hosting trong consent text; nếu host ngoài VN → ghi rõ.

### 4.3. Nghĩa vụ pháp lý VN — cụ thể đã verify

- **NĐ 13/2023/NĐ-CP (PDPD):** chuyển *dữ liệu cá nhân* ra nước ngoài → phải lập **Hồ sơ đánh giá tác động chuyển dữ liệu cá nhân ra nước ngoài** (Mẫu Đ25-DLCN-04) và thông báo/nộp **Cục An ninh mạng — Bộ Công an trong 60 ngày** kể từ ngày chuyển (baovedlcn.gov.vn — mẫu 06a tổ chức). Hóa đơn/chứng từ chủ yếu là business data nhưng **có PII** (tên đại diện, địa chỉ, SĐT, có thể CCCD/số TK) → nếu demo nhận upload thật và host/LLM đi ra nước ngoài, nghĩa vụ này **phát sinh thật**. Cách né hợp lệ: anonymize-on-upload (4.2-5) + host region gần VN + không cho LLM chạm raw data. **[giả định — cần counsel VN xác nhận trước khi nhận data thật]**
- **CTCK (VBSE):** ngành chứng khoán có yêu cầu ATTT riêng (TT 09/2020/TT-BTC và văn bản hợp nhất 37/VBHN-BTC về giao dịch chứng khoán điện tử — hệ thống trading tách biệt vật lý, máy chủ chuyên dụng, 2FA). Phạm vi của ta là *back-office đối soát*, không phải core trading → yêu cầu nặng nhất áp cho trading system, nhưng VBSE sẽ có internal policy + PDPD — **mode managed-deploy là đường duy nhất thực tế** với họ [suy luận từ phạm vi TT + thực tế procurement regulated].

### 4.4. Về ý tưởng "Cloudflare Workers $5 làm sandbox"

Research thực tế (developers.cloudflare.com — đã verify trực tiếp):

- **Workers Paid $5/tháng:** JS/Wasm only — **không chạy Python**. CPU 30s→5min/request, 128MB, 10M requests + 30M CPU-ms/tháng kèm.
- **Containers trên Paid:** 25 GiB-h mem + 375 vCPU-min + 200GB-h disk/tháng kèm, sau đó tính theo giây — *có thể* chạy Docker Python, nhưng scale-to-zero + ephemeral disk **không hợp** kiến trúc hiện tại (SQLite + `var/work` trên disk → phải port sang D1/R2/Durable Objects = rework đáng kể) và cold-start cho batch vài nghìn hóa đơn.
- **Sandbox SDK** (`@cloudflare/sandbox`, có trên Workers Paid): isolated container cho *untrusted code*, mỗi sandbox = 1 container, process trong sandbox có quyền root + network reach — docs khuyến nghị credential để ngoài sandbox, outbound qua Worker handler. **Đúng mục đích "máy ảo chạy code không tin"** — nhưng demo recon của ta là deterministic Python đã kiểm soát, không cần untrusted-code sandbox. Nó thuộc backlog G4 (FOUNDATION_AGENT/LLM-generated code), không phải host demo.
- **Workers for Platforms $25/tháng:** multi-tenant user-Workers — không liên quan demo này.
- **Data Localization Suite/Regional Services:** **Enterprise-only** — trên plan $5 không pin được region; Worker chạy global. → claim "sandbox trên CF cho residency" là sai tầng [vendor docs].
- **Đề xuất thay thế cho host demo:** 1 container VPS/Fly.io/Render/Oracle-free-tier hoặc **VPS VN** (residency story đẹp hơn cho khách VN) chạy đúng `uvicorn` app hiện có — rẻ, không rework, SQLite+FS giữ nguyên. CF tối đa làm front-door/static UI nếu muốn.

---

## 5. Xung đột với decisions đã record — cần founder ghi vào DECISIONS_2026-10

| # | Decision cũ | Đổi hướng mới | Xử lý đề xuất |
|---|---|---|---|
| 1 | "Data lưu tại doanh nghiệp — on-prem là điểm mạnh, mọi thành phần chạy được trong môi trường khách" | Hosted cloud demo | KHÔNG xung đột nếu định vị demo = eval-only; production vẫn managed-deploy (Q5). Founder cần ghi: *demo cloud được phép cho mục đích đánh giá; residency promise chỉ áp cho production.* |
| 2 | Don't-build: "web dashboard/multi-user auth" đến hết M-2 | Demo non-IT cần thin UI + tenant auth | Amend: thin single-tenant demo UI + tenant-token auth được phép (đó là *boundary safety*, không phải dashboard IAM). |
| 3 | Q5 telemetry egress có consent | LLM egress multi-provider | Mới — không có trong DECISIONS; cần ghi LLMDataPolicy tiers + default OFF + provider allowlist. |
| 4 | M-2 gate: LLM_STEP chỉ sau 5 điều kiện | "AI llms multi-provider" | Giữ gate — được *phép* egress ≠ được *ship* LLM_STEP sớm. Policy code trước, LLM_STEP vẫn sau backtest. |
| 5 | Sandbox/substrate | CF Workers $5 | Ghi nhận research này: Sandbox SDK → backlog untrusted-code (G4); không dùng làm host demo. |

---

## 6. Risks

1. **Auth/tenant isolation absent** — hosted demo hiện trạng cho phép cross-tenant read → P0, phải trong demo MVP (không defer được như "multi-user auth").
2. **Demo cloud làm loãng moat residency** nếu pitch không tách bạch eval-vs-production — rủi ro narrative với đúng khách regulated (VBSE).
3. **CF Workers $5 không phải VM Python** — nếu plan demo host quanh Workers sẽ đi đường vòng rework (Containers + D1/R2) hoặc chọn sai công cụ.
4. **NĐ13/2023 PDPD** — hosted demo nhận upload thật + host/egress ra nước ngoài → nghĩa vụ hồ sơ đánh giá tác động 60 ngày; anonymize-on-upload + region gần VN giảm phạm vi nhưng cần counsel xác nhận.
5. **OpenRouter tiện cho evals nhưng transit US** — cấm làm path tenant data; chỉ founder-side.
6. **Routing-cost optimization sớm** — atlas DEFERRED tới S6; build lowest-cost router trước evidence = trap T8 (infra trước quyết định).
7. **Correction capture (gap #9)** nếu bỏ qua trong demo v1 = mất đúng nguồn moat-data đầu tiên — ít nhất phải ghi nợ + decide có chủ đích.

## 7. Nguồn chính (đã truy cập 2026-10-02)

- Cloudflare: developers.cloudflare.com/workers/platform/{pricing,limits}, /sandbox/, /sandbox/concepts/security/, /containers/platform/pricing/, /cloudflare-for-platforms/workers-for-platforms/reference/pricing/, /data-localization/ (DLS Enterprise-only)
- LiteLLM: docs.litellm.ai/docs/proxy/virtual_keys, /docs/proxy/docker_quick_start, /docs/routing, /docs/enterprise
- OpenRouter: openrouter.ai/docs/faq, /pricing, /docs/guides/features/zdr, /docs/guides/privacy/{data-collection,provider-logging}
- Provider data-use: openai.com/business-data; ai.google.dev/gemini-api/terms + /docs/zdr; Anthropic commercial terms (qua deai.org summary — [vendor claim] mức terms)
- Presidio: microsoft.github.io/presidio/analyzer/languages/
- VN legal: baovedlcn.gov.vn (NĐ13/2023 hồ sơ chuyển DLCN ra nước ngoài, 60 ngày); vbpl.vn + luatvietnam.vn (37/VBHN-BTC giao dịch CK điện tử); vbse.vn + vietstock.vn (VBSE = CTCP CK VietinBank, HOSE: CTS)
- Repo: `src/ewcp/api/app.py`, `src/ewcp/runtime/llm_gateway.py`, `src/ewcp/policy/export.py`, `scripts/anonymize_real_docs.py`, `docs/specs/001-mvp0-invoice-recon.md`, `docs/strategy/*`, `docs/reviews/council-2026-10/*`
