<!--
Council EWCP 2026-10 — section: product-strategist
Tác giả: child session devin-2649e30f2dcc4987acaee5c49f07ff8e (workflow ewcp-council-v1, chạy độc lập)
Structured output verbatim.
-->

# Product/Delivery Strategy — roadmap M-0 → M-2 (council review)

Vai: Product/Delivery Strategist. Câu hỏi được giao: build gì từ M-0 (kernel + tests, 20/20 pass đã verify)
để có artifact demo-able và bắt đầu tạo value, trong ràng buộc founder: data-at-enterprise on-prem,
multi-provider cost-optimal, không market pressure, 1 founder + agent sessions.

Nguồn cite: code repo này (`src/ewcp/...`), `AGENTS.md`, `docs/brain/*`, và evidence archive
`hoangtien07/agent-runtime-lab` (`docs/strategy/STRATEGY.md`, `docs/specs/001-mvp0-invoice-recon.md`,
`docs/adr/0001-executor-kind-llm-step.md`, `src/ocp/`). Mọi claim không cite được gắn nhãn
[suy luận]/[giả định].

## Verdict tóm tắt

- Smallest end-to-end outcome đã **được chốt từ trước**: invoice-recon deterministic
  (spec 001, trạng thái "ĐÃ CHỐT scope 2026-09-25"). Đừng re-litigate — port spec sang repo này.
- **Có** gắn outcome vào repo này sớm — nhưng ngoài kernel, qua L1 outcome registry.
  Kernel mà không có outcome nào = infrastructure không falsifiable (inverse của trap
  "infra trước nhu cầu"); moat theo M10 *là* domain validators + correction data, không phải kernel.
- Intake M-1: **FastAPI thin app** (precedent đã có: lab `src/ocp/api/app.py` 192 dòng, uvicorn),
  CLI là wrapper mỏng gần-như-miễn-phí. File-drop watcher defer.
- LLM_STEP đầu tiên chỉ hợp lệ sau khi có **persisted budget ledger + virtual key per WorkRun +
  outcome validator mutation-tested + backtest thắng baseline deterministic** — hiện `BudgetGuard`
  là in-memory và charge *sau* khi spend (over-cap call không được ghi nhận — xem defects).
- Evidence store: **SQLite + filesystem CAS** (đúng split của lab: `sqlite:///./ocp.db` +
  `BlobStore` sha256). On-prem constraint khiến đây là lựa chọn gần như bắt buộc — zero external
  services, single-file backup, chạy trong môi trường khách.

## 1. Smallest end-to-end outcome chạy được

Spec 001 (`docs/specs/001-mvp0-invoice-recon.md` trong lab) đã lock scope: ingest bảng kê cổng
thuế + sổ MISA/OCP-template → recon match theo bậc khóa → `reconciliation.xlsx` +
`exceptions_report` + manifest. Toàn bộ DETERMINISTIC, zero LLM, zero external dependency —
đây chính là artifact demo-able nhỏ nhất mà vẫn chứng minh được chuỗi giá trị "governed
outcome": file vào → outcome type → run → **manifest có hash input + validator version +
người duyệt**.

Vì sao không phải task khác: EXPLORATORY không produce governed artifact (không demo được
difference chính của product); Odoo governed-write (S5) cần ERP live → là gate spike kéo
capability schema, không phải product outcome đầu tiên [suy luận — từ atlas DEFERRED:
"Capability Gateway chi tiết … trigger: S5 đo được tập capability tối thiểu" và spec 001
là scope đã chốt duy nhất].

**Sub-scope cho M-0.5** (nhỏ hơn spec 001 để "make-it-run" nhanh): canonical input =
OCP template Excel + 1 export format (bảng kê cổng thuế); bỏ qua zip XML NĐ123 và
RISKY_SUPPLIER (spec tự ghi "format cổng cần xác minh khi có file thật" và "tra nguồn
công khai TCT — cần xác minh API/đầu vào"). Phần còn lại của spec 001 hoàn tất ở M-1.

## 2. Gắn outcome vào repo này: CÓ — nhưng ngoài kernel

Trap "domain logic phình" được chặn bằng cấu trúc, không bằng việc trì hoãn:

- Outcome code sống trong `src/ewcp/outcomes/<name>/` (module layout đã specced trong spec
  001: `ingest/`, `recon/`, `outcomes/`, `export/`, `fixtures/`). Kernel không được import
  outcome cụ thể — **codify bằng import-boundary test**.
- `L1 Registry` hiện chỉ tồn tại trong README layer stack — code chưa có. `outcome_type`
  trên `TaskRequest` chỉ check non-empty (`models.py:43-44`), accept mọi string tự do —
  xem defect D2. Phải có `OutcomeRegistry` tối thiểu (`key → contract: validators,
  deliverable roles, required checks`) trước khi outcome đầu tiên vào, nếu không
  "outcome qua registry" là convention không enforce được (lab AGENTS.md invariant 2
  đã bị drop khi port sang repo này — cần restore).
- Falsifier cho quyết định "gắn sớm": nếu sau M-1 kernel phải sửa để fit outcome thứ 2
  → seam outcome đoán sai, rút lại contract. Ghi falsifier này vào beliefs.

## 3. Intake surface tối thiểu cho M-1

Đánh giá theo "người dùng thường dùng được" vs "chỉ dev dùng được":

| Surface | Dev dùng được | Người thường dùng được | Cost | Verdict |
|---|---|---|---|---|
| CLI | có | không | ~0 (wrap service fn) | build, nhưng là phụ |
| FastAPI upload | có (curl/openapi) | có (1 form upload tĩnh) | ~1 session [suy luận] | **build — intake chính** |
| File drop (watched dir) | có | có trên máy khách | daemon + polling loop | defer — concierge dùng tay được |
| Web UI/dashboard | — | có | lớn | **không build** — manifest+xlsx đã là deliverable |

Lý do FastAPI chứ không phải CLI-only: spec 001 acceptance criterion 6 đã yêu cầu "một
WorkRun end-to-end qua Product API (không bypass)" — intake API là surface đã được commit
trong spec, hạ xuống CLI là regress khỏi spec. Precedent chi phí thấp đã chứng minh:
lab `src/ocp/api/app.py` ≈ 192 dòng cho toàn bộ lifecycle API. Thêm: concierge model
(STRATEGY GTM: "đối soát tháng này cho 5 khách, miễn phí") nghĩa là founder/agent vận
hành cho khách đợt đầu — nhưng kế toán vẫn cần nhìn/tải được kết quả và re-run, nên
"một HTTP endpoint + form upload tĩnh" là điểm dừng đúng, không hơn.

## 4. LLM gateway — LLM_STEP đầu tiên hợp lệ khi nào

LLM_STEP hợp lệ khi **đủ 5 điều kiện** (mỗi cái cite được):

1. Deterministic đã chạm trần đo được — backtest trên fixture cho thấy accuracy/coverage
   của code thuần < ngưỡng chấp nhận cho use case đó (skill `run-backtest` đã tồn tại
   làm gate go/no-go này). Dùng LLM vì "nghe hay" = trap research-as-deferral ngược.
2. Output = lựa chọn trong tập đã index hoặc JSON schema cứng (invariant 6, AGENTS.md);
   ADR 0001 định nghĩa sẵn contract: capsule ghi `model_id` resolved, `prompt_version`,
   `candidate_set_hash`, response schema — manifest chứng minh được model chỉ chọn trong
   tập hợp lệ.
3. **Budget bền**: `BudgetGuard` hiện là dataclass in-memory (`llm_gateway.py:18-31`) —
   restart mất spend, caller tự mint guard mới = cap mới. Cần persisted ledger keyed
   `workrun_id` + virtual key per WorkRun trước khi cho paid call đầu tiên. Kèm
   pre-flight estimate, vì `charge()` hiện là post-spend — một call đơn có thể vượt cap
   tùy ý và phần vượt **không được ghi** vào `spent_usd` (defect D6).
4. Provider registry: `LLMGateway(client, price_per_1k_tokens_usd)` nhận 1 giá cố định
   cho mọi model (`llm_gateway.py:44-46`) — chưa đủ cho constraint multi-provider
   cost-optimal; cần bảng model→price tối thiểu. Trust `resp.usage.total_tokens` từ
   provider là chấp nhận được cho billing ở mức này [suy luận], nhưng phải log vào ledger
   để đo $/verified-outcome (M16).
5. Validator của outcome đó đã qua **mutation test** (DoD trong AGENTS.md + skill
   `adversarial-validator`) — nếu không, LLM sai mà manifest vẫn pass.

Use-case đầu tiên theo spec đã chốt: `suggest/` định khoản — chọn tài khoản từ candidate
set (MVP-1 trong STRATEGY + ADR 0001). Đừng build LLM_STEP cho recon core — recon phải
giữ deterministic vì nó là lớp evidence mà mọi cái khác dựa vào.

## 5. Evidence store — SQLite + file CAS, không phải một-trong-hai

Câu hỏi "CAS file hay SQLite" là false dichotomy — lab đã dùng **cả hai, đúng vai**:
- Entities/state (`WorkRun`, `Attempt`, manifest, budget ledger, HumanDecision): SQLite
  qua SQLAlchemy (`sqlite:///./ocp.db`, `src/ocp/storage/db.py:10`). Zero-dependency,
  transactional, đủ cho scale design-partner (vài nghìn hóa đơn/kỳ × vài chục khách).
- Artifact bytes (input file, deliverable, evidence): filesystem content-addressed
  (`src/ocp/storage/blob_store.py` — sha256 → path 2-level, immutable, dedup tự nhiên).

On-prem constraint làm đây gần như bắt buộc, không chỉ tiện: mọi thành phần phải chạy
trong môi trường khách (AGENTS.md constraint 1) → Postgres/Redis/MinIO đều là external
service founder phải cài tại chỗ khách — friction lớn, lợi ích ~0 ở scale này [suy luận].
CAS file còn cho tamper-evidence tự nhiên khớp moat "manifest có chữ ký làm bằng chứng
quyết toán" (STRATEGY). Giữ `DATABASE_URL` làm seam (như lab) để Postgres là pull-based
option sau này — không chọn trước.

Hiện repo **không có persistence nào**: WorkRun/grant/manifest đều in-memory, restart
mất hết — `AWAITING_APPROVAL` tồn tại trong `TaskStatus` (`models.py:25`) nhưng không
gì produce nó, và M8 (durable wait) là bất khả thi cho tới khi có store. Đây là phần
việc lớn nhất của M-0.5.

## 6. Roadmap với acceptance criteria falsifiable

### M-0.5 — "make-it-run" (kernel → end-to-end runnable, stored)

Build:
1. Sửa các defect critical/major ở phần dưới **trước** khi thêm outcome (đặc biệt D1
   empty-checks seal, D2 registry, D3 executor-crash-discards-run).
2. `OutcomeRegistry` tối thiểu + `ewcp.outcomes.invoice_recon` (sub-scope §1: OCP
   template + bảng kê → recon → `reconciliation.xlsx` + exceptions).
3. Persistence: SQLite entities + FS CAS (port pattern `blob_store.py`), run/attempt/
   manifest/budget ledger là tables.
4. Executor emits `ExecutionReceipt` + `deliverable_ids` → `EvidenceBundle`; `close()`
   nhận bundle ref và required-checks của outcome contract, không nhận list tự do.
5. CLI mỏng `ewcp run --outcome invoice-recon@1 --input ... `.

Acceptance (falsifiable):
- `ewcp run` trên fixture ẩn danh exit 0 → `reconciliation.xlsx` + sealed manifest trên
  disk; manifest hash bind được input file hashes + validator refs (không chỉ
  name/result/detail như hiện tại, `evidence.py:64-68`).
- `pytest -q` green + ≥2 validators có mutation test FAIL đúng (DoD).
- Restart giữa run → WorkRun state recoverable từ SQLite (test: kill process, resume
  query). Hiện tại: không thể — không có store.
- Fail test bắt buộc: `close(run, [])` phải raise; `GOVERNED_OUTCOME` với
  outcome_type không-đăng-ký phải raise; executor throw → run FAILED persisted.

### M-1 — first real outcome + intake

Build:
1. Hoàn thiện spec 001 đúng scope đã chốt: zip XML NĐ123 parser, MISA export parser,
   `RISKY_SUPPLIER` nếu nguồn TCT xác minh được (không → ghi nợ, đúng non-goal style
   của spec).
2. FastAPI thin app: `POST /workruns` (multipart upload) → `GET /workruns/{id}` →
   `GET /workruns/{id}/manifest` + deliverable download. Multi-tenant map theo spec:
   Org = công ty DVKT, Project = doanh nghiệp (key=MST), WorkRun = kỳ YYYY-MM.
3. Correction capture vào EvidenceBundle (mỗi row kế toán sửa = record trong bundle) —
   đây là moat data (M10), rẻ khi build sớm, đắt khi retrofit.
4. HumanDecision minimal typed contract nếu spec cần approver trên manifest
   (spec 001 AC6 đã ghi "manifest có người duyệt").

Acceptance:
- 6 acceptance criteria của spec 001 pass nguyên văn (đọc file spec, không rewrite).
- Concierge run trên 1 doanh nghiệp thật (fixture ẩn danh commit kèm nguồn + bằng chứng
  ẩn danh per AGENTS.md Evidence section).
- `decision_authority` được implement hoặc ghi nợ rõ trong PR (spec tự cho phép).

### M-2 — LLM_STEP + verification manifest thật

Build:
1. `suggest/` định khoản: LLM chọn TK từ candidate set lấy từ hệ TK của khách
   (ADR 0001 contract fields vào capsule: model_id, prompt_version, candidate_set_hash,
   schema).
2. LLM gateway đủ điều kiện §4: persisted budget ledger + virtual key per WorkRun +
   model→price registry + pre-flight estimate.
3. Manifest v2: bind validator_ref + artifact/state hashes vào canonical (đã là defect
   D4 sửa ở M-0.5; M-2 chỉ mở rộng cho LLM fields).
4. Backtest gate (skill `run-backtest`): suggest chỉ ship nếu metric ≥ ngưỡng vs
   deterministic baseline trên fixture; không đạt → giữ deterministic, report fail
   đúng nghĩa (rule 8 epistemic).
5. $/verified-outcome instrumented per run (M16): ledger + manifest cho phép tính
   cost/outcome pass.

Acceptance:
- 1 suggest WorkRun end-to-end qua gateway; test: call thứ 2 vượt cap →
  `BudgetExceeded` và **spend đã ghi đúng vào ledger kể cả phần over-cap** (hiện
  code raise trước khi cộng → mất dấu tiền đã tiêu).
- Manifest chứng minh selection ∈ candidate_set_hash (reproduce được bằng re-hash).
- Backtest report có số accuracy/coverage vs baseline, kèm lệnh reproduce (AGENTS.md
  evidence rules).
- Budget cap survive restart (ledger là SQLite).

## 7. Defensible "không build" list (đến hết M-2)

| Không build | Vì (cite) |
|---|---|
| FoundationPort adapter / FOUNDATION_AGENT executor | DEFERRED đến G4: "có task class thật cần FOUNDATION_AGENT mà WORKFLOW không đủ" (atlas). `FOUNDATION_AGENT` cố ý unregistered (`strategy.py:48-55`) — đúng thiết kế. |
| Conformance harness port (`scripts/run_conformance.py`) | `conformance/README.md`: port khi adapter đầu tiên được kéo ở G4; `tests/` mang invariants đến đó. Trap 8: tournament infra trước nhu cầu. |
| Substrate (Temporal/LangGraph/custom DE engine) | DEFERRED đến G3: "≥1 governed outcome end-to-end + constraint rõ". Durable wait M-2 xử bằng SQLite + state machine là đủ [suy luận]. |
| WORKFLOW strategy executor | Chưa có multi-step orchestration thật cần — LLM_STEP đủ cho suggest; kéo ra khi ≥1 task cần n-step có nhánh. |
| Postgres/Redis/MinIO/broker | On-prem single-binary; external service = install burden tại chỗ khách. Seam `DATABASE_URL` giữ mở. |
| Multi-agent fan-out | Default KHÔNG (M4): coordination cost 4–15× token, thua trên sequential task. |
| Web dashboard/multi-user auth | Deliverable = xlsx + manifest + form upload; concierge phase không cần. `X-Org-Id` header kiểu lab đủ cho per-tenant tách. |
| Odoo governed-write productization | S5 là *spike* kéo capability schema (atlas DEFERRED), không phải outcome đầu. Domain product đầu = invoice-recon (spec 001 đã chốt). |
| OCR/auto-login cổng thuế/ghi ngược MISA | Non-goals nguyên văn của spec 001 — scope creep protection đã có sẵn, tôn trọng nó. |
| Model routing cost-policy phức tạp | DEFERRED "sau S6: $/verified-outcome trên ≥2 model tiers" — chưa có số thì routing theo gì? |

## 8. Risks (thật, không mịn)

- **R1 — Verification vẫn là caller-trusted.** Ngay cả sau khi sửa D1, kernel chỉ seal
  cái caller đưa vào. Tới khi có outcome contract ràng required-checks + artifact refs,
  "verified" là tín hiệu yếu hơn tên gọi. Giảm: M-0.5 phải bind checks vào outcome
  contract, không phải list tự do.
- **R2 — M-0.5 phình thành mini-ERP.** Ingest parser cho MISA/bảng kê/XML HĐĐT là
  format thật, sẽ gãy trên file thật. Spec đã chia thang: template OCP trước, format
  thật sau; nếu parser chiếm >50% effort của milestone → ship với template-only và ghi
  nợ. [giả định về effort — không có số đo]
- **R3 — Spec 001 cũ 5 ngày+ so với direction mới.** Memory/direction mới nhất của
  founder (session 80566f…) nói "enterprise/Odoo ERP first, VN accounting là validation
  domain", còn STRATEGY 2026-09-25 đặt kế toán VN làm mũi nhọn. Hai phát biểu này
  chưa được reconcile trong repo — invoice-recon vẫn là smallest governed outcome đúng
  cả hai hướng (nó là validation domain), nhưng nếu founder định Odoo-first thì thứ tự
  spike thay đổi. → open question, xem dưới.
- **R4 — Concierge kéo dài vô hạn.** Không market pressure + concierge = dễ ở mãi
  "founder chạy tay". Exit criterion cần đặt sẵn: khi design partner muốn tự re-run →
  đó là pull cho UI/intake tốt hơn, không build trước.
- **R5 — Ledger/budget fix sau LLM_STEP.** Nếu ai đó ship LLM_STEP trước khi ledger
  persisted, mất audit tiền — đây là invariant 7, không phải nice-to-have. Đặt
  code-level guard: `LLMGateway` reject WorkRun không có `workrun_id` hợp lệ trong
  ledger store.

## Phần đã falsify / attack paths đã thử

Đọc hết `src/ewcp/` (8 file), `tests/` (4 file), chạy `pytest -q` = 20 pass, và probe
runtime trên box:

1. `VerificationManifest.seal("wr-x", [])` → **sealed** (hash `65bbd7…`) — manifest
   không checks vẫn "verified". → defect D1 critical.
2. `engine.close(run_exploratory, [])` → run EXPLORATORY thành `VERIFIED` — mode không
   được kiểm tra. → D1.
3. Executor gọi `complete()` rồi return `FAILED` → run giữ `CANDIDATE_COMPLETE`,
   `close()` → `VERIFIED`. Terminal status của executor bị vứt (`run.py:34-35`). → D3.
4. `close()` không set `attempt.status` — run VERIFIED, attempt vẫn
   `CANDIDATE_COMPLETE`. → D8 (minor).
5. `TaskRequest(mode=GOVERNED_OUTCOME, outcome_type="bất-kỳ-string")` → accept — không
   có registry để check. → D2.
6. `BudgetGuard.charge` raise trước khi cộng → call vượt cap tiêu tiền nhưng không ghi
   vào `spent_usd`. → D6.
7. `CapabilityGrant` là frozen dataclass public — bất kỳ code nào tự mint scope đầy đủ;
   gateway chỉ check grant được đưa vào tay. → D5.
8. Invariants bị drop khi port: lab AGENTS.md invariant 1-2 (core không import outcome;
   outcome qua registry) không có trong AGENTS.md mới — registry boundary chỉ còn ở
   README layer diagram. → D2 + recommendation.

Không tìm thấy defect ở: `KeyedWriteLocks` serialization semantics đúng (test parallel
assertion có race-risk nhỏ — C:start phải lên lịch trong 50ms của A, flake hiếm
[suy luận]); `fnmatch` glob cho resource pattern đủ cho M-0 (nhưng `*` qua `/` —
"invoice/*" match cả "invoice/a/b", ghi minor); evidence tier data model đúng ý đồ
(tách receipt/bundle/manifest), chỉ chưa được wire vào executor.
