# Dependency / Clone Council — 2026-10

**Câu hỏi của founder** (2026-10-02, verbatim): *"Cái tôi cần là sự ổn
định và độ trưởng thành, không vẽ lại bánh xe, được phép copy thoải mái…
tự code làm sao đảm bảo không có lỗi? không có ai sẽ đóng góp cho dự án
private của chúng ta"* + *"phần định giá sản phẩm cũng không phải chưa có
sẵn trong opensource"* + *"council chuyên gia để tìm kiếm đủ data để kết
luận phần đầu chúng ta cần clone những repo hoặc kết hợp những gì"*.

**Council**: 2 wave — (1) 3 scouts map mọi component EWCP sang mature-OSS
coverage (`durable-exec`, `edge-stack`, `adopt-audit`); (2) 3 fork scouts
đánh giá repo làm product base (`platform-fork`, `agentbase-fork`,
`erp-domain`) + `combine-architect` tổng hợp + fact-check chéo. Mọi
license verify trên file LICENSE thật; LOC đo trên nhánh.

## Verdict: **B — KERNEL-THIN + DEPS** (không fork platform nào làm base)

Founder đúng ở nguyên tắc và ở commodity layer — và council trả lời
thẳng, không defensive: sau khi verify license + đo LOC + check từng
primitive trên ~30 repo, **không có repo OSS nào chứa phần governed-layer
để clone**. Đây là fact thị trường, không phải niềm tin: mọi vendor mở
framework nhưng giữ đúng phần đó lại bán tiền (CrewAI → AMP closed;
LangGraph → Platform closed; OpenHands → Cloud closed; Suna → ELv2;
AutoGPT → PolyForm Shield; Activepieces/Kestra/Windmill → audit+authz+
tenant trong EE).

Phần founder đúng **hoàn toàn**: product *surface* (UI, approval UX,
sandbox, agent loop, connectors, doc-extract, fuzzy-match, LLM gateway,
SSO) đều có OSS mature — và council giao nhiệm vụ adopt hết, không tự
viết. Phần founder sai **một nửa**: verify-end-state + sealed evidence +
per-run grants + VN-domain (NĐ123/MISA/TT200/TCT) trống trên toàn OSS —
đó là moat, và đó là chỗ *bắt buộc* custom (~1.2k LOC kernel + ~0.5k LOC
boundary code). "Tự viết" ở đây không phải NIH — là phần không ai mở.

### Bảng tóm tắt adopt / adapt / custom

| Layer | Verdict | Evidence |
|---|---|---|
| Approval gate | **COPY PATTERN** — ~11 platform có sẵn; clone semantics (Windmill suspend+N-of-M, Kestra Pause.onResume, StackStorm core.ask, Temporal Signal, Airflow HITLOperator, Camunda userTask) | platform-fork §"approval" |
| Tamper-evident sealed evidence | **CUSTOM** — không platform nào có, kể cả EE trả phí; audit log chỉ là mutable DB rows | platform-fork + agentbase-fork |
| Per-run scoped grant + virtual LLM key/budget per run | **CUSTOM** — credential model mọi platform là connection-level global | agentbase-fork matrix |
| Durable execution | **DEP khi falsifier** — DBOS (MIT, SQLite default) spike-gated S3; Temporal/Hatchet (MIT) chỉ tại G3; APScheduler v3 khi >2-3 jobs | durable-exec §0 |
| run_events journal + reconcile | **CUSTOM ~150+80 LOC** — không lib đúng shape+license+footprint | durable-exec §2 |
| LLM gateway | **DEP M-2** — LiteLLM (MIT ngoài enterprise/); kernel BudgetGuard vẫn enforcement thật (proxy budget fail-open khi không Postgres) | edge-stack §1 |
| Demo edge (UI/rate-limit/upload caps/TLS) | **DEP + thin custom** — Gradio/slowapi/defusedxml/itsdangerous/Caddy; ~160 LOC boundary custom | edge-stack §2-4 |
| Invoice ingest | **ADOPT+CLONE** — invoice2data (MIT) template-per-issuer; Odoo l10n_vn data+semantics (LGPL); docling/PaddleOCR pull-based | adopt-audit + erp-domain |
| Fuzzy recon tier-2 | **DEP pull** — splink (MIT); recordlinkage chỉ ≥0.16 (trước đó GPL) | adopt-audit |
| VN e-invoice domain | **CUSTOM** — OSS gần như trống; TCT tracuu không API chính thức; MISA Open API vendor-gated | erp-domain §4 |
| Agent runtime (sau) | **HYBRID mở** — OpenHands software-agent-sdk (MIT) làm executor substrate adapter tại G4, không làm base | agentbase-fork + combine §2C |
| ERP module path | **DECISION của founder** — Odoo CE (LGPL, module proprietary hợp pháp) chỉ nếu pivot installed base; ERPNext GPL-derivative cần luật sư | erp-domain + combine §2C |

### Rejects chủ chốt (license/architecture)

n8n (SUL — cấm bán lại), Windmill (AGPL), Inngest (SSPL), Airbyte (ELv2),
immudb (BSL 1.1), Akaunting (BSL), ERPNext (GPL-3), Suna (ELv2), AutoGPT
Platform (PolyForm Shield), Activepieces-fork (MIT core nhưng audit/
authz/platform trong `packages/ee` proprietary + ~1M LOC TS), StackStorm
(cadence ~1 release/2 năm + Mongo/RabbitMQ), Kestra (Java + EE-paywall
governance), Camunda 7 (EOL 2025-10), OpenClaw base (TS monolith +
CVE-2026-25253/ClawJacked + ClawHavoc 824+ malicious skills qua 2026-05 —
maturity của nó là attention-maturity, dự án ~10 tháng tuổi), OPA/Cedar
runtime nhúng (council đã cắt — borrow shape only), InvoiceNet (dead),
recordlinkage <0.16 (GPL).

### Fact-check quan trọng (combine-architect §4)

- Agentbase ghi "in-toto DSSE + Cedar PARC đã chốt" → **overstated**:
  kernel-council *defer* cả hai; cái chốt là manifest v1.1 additive +
  `format_version`.
- ClawHavoc xấu hơn con số cũ: 341/2857 → **824+/10.700** malicious
  skills (16/2), CSA ≥1.184 qua 2026-05.
- authentik = MIT OSS + `enterprise/` proprietary (không phải Apache);
  OpenHands SDK ~1k★ (tách 2025-08) — 86k★ là repo product.
- LiteLLM MIT chỉ ngoài `enterprise/` — SSO/virtual-key nâng cao là
  Commercial; kernel-side BudgetGuard vẫn là enforcement chính.

## Effort & đường đi (combine-architect §3)

Path B tới demo wedge ≈ **5–7 sessions**: 3 cụm repair kernel-council
(~3) + P0 demo-blocking gộp (~1) + thin UI + VPS bring-up (~1–2).
Fork-path tương đương ≈ 6–9 sessions + mất bản đồ defect 2 council đã
trả giá + nợ upstream-divergence vĩnh viễn — strict-worse.

Top risks: (1) "adopt sớm" trở thành fork-trap mới (kéo Temporal/DBOS/
OpenHands trước falsifier = phá zero-service); (2) license contamination
khi học pattern từ repo độc — rule: pattern từ AGPL/SUL/ELv2 = viết lại
từ spec, không paste code; (3) VN-domain trống OSS = moat nhưng cũng là
build-cost không né được (invoice2data + splink + Odoo-data donors bao
phủ phần generic).

## Pending founder confirmations

1. **C2 — Odoo-module path**: chỉ nếu founder chủ động pivot installed
   base sang DN-dùng-Odoo. Decision của founder, không phải kiến trúc.
2. **DBOS spike S3**: có duyệt spike kill-9 recovery trên executor thật
   trước khi adopt durable-exec dep không (nếu không → cụm 3 build
   custom journal+reconcile như durable-exec §2).
3. **ERPNext path** (nếu vẫn muốn): GPL-derivative của module hook
   erpnext là judgment call pháp lý chưa có case law VN — cần luật sư
   xác nhận. Conservative hiện tại: không đi đường này.

## Reports

- `durable-exec.md` — durable execution + persistence libs (DBOS,
  APScheduler, Procrastinate, eventsourcing…) per repair-cluster item
- `edge-stack.md` — LLM gateway (LiteLLM/Bifrost/Portkey/OpenRouter/
  SDK-direct), thin UI, authn, upload hardening, TLS
- `adopt-audit.md` — audit từng layer EWCP hiện có sang OSS
- `platform-fork.md` — 15+ workflow/automation platforms, approval-gate
  matrix, license/LOC/fork-cost
- `agentbase-fork.md` — agent runtimes + evidence-infra, primitive
  matrix, market pattern "governed = closed"
- `erp-domain.md` — ERP/doc-pipeline/VN-einvoice OSS, module-vs-standalone
- `combine-architect.md` — verdict + recommended_stack 15 mục có thứ tự
  + effort + fact-check chéo

Operational doc: `docs/strategy/DEPENDENCY_STRATEGY.md`.
