# AGENTS.md — Quy tắc cho agent dev (Devin)

Enterprise Work Control Plane (EWCP): **Enterprise AI Workspace** —
user intent → enterprise context → genuinely useful completed work
(thesis V2, 2026-10-13: `docs/strategy/PRODUCT_THESIS_V2.md`).
Workspace = default lane; governed workflow verification, capability
authorization, tenant isolation, budgets, security controls = protected
lane, giữ nguyên. Old/new precedence: V2 + `docs/program/MASTER_EXECUTION_PLAN.md`
win over thesis v1 product framing; kernel/governed mechanics của v1
vẫn binding cho governed lane.

**3 prohibited regressions** (V2 — chi tiết PRODUCT_THESIS_V2 §3):
(1) không force pack/contract/approval/seal lên exploratory query
thường (GP-01); (2) không nới governed verification/authorization/
isolation/budgets; (3) không gọi workspace-lane close là "verified" —
không manifest rỗng, không evidence laundering.

Rebuild sạch theo `docs/strategy/` **trong
repo này** (thesis v1, beliefs, gate contract, constraint sheet — đã port
từ repo cha `hoangtien07/agent-runtime-lab`, vốn là evidence archive).
Chiến lược dev hiện hành: `docs/strategy/DEVELOPMENT_STRATEGY.md`;
work queue: `docs/NEXT.md`; citation map: `docs/EVIDENCE_MAP.md`.
Mọi session dev phải đọc file này trước khi code.

**Trước mọi quyết định/research**: đọc `docs/brain/` (knowledge map —
epistemic rules → industry map → mental models → decision atlas → traps →
glossary). Mọi claim cite nguồn hoặc gắn nhãn [suy luận]/[vendor
claim]/[giả định]. Đồng ý vì evidence — không thuận theo ý user
(`docs/brain/00_EPISTEMIC_RULES.md`).

## Recorded constraints (founder, 2026-10-01)

- **Data lưu tại doanh nghiệp** — on-prem/customer-side residency là điểm
  mạnh: không đưa dữ liệu khách ra SaaS bên thứ ba; mọi thành phần phải
  chạy được trong môi trường khách.
- **Multi-provider API tối ưu chi phí** — provider-agnostic LLM gateway,
  routing theo $/verified-outcome.
- Không áp lực market; scope discipline thay bằng gate evidence + traps
  checklist (`docs/brain/04_TRAPS.md`).

## Invariants — không được phá

1. **TaskRequest là root.** Outcome là một TaskMode
   (GOVERNED_OUTCOME), không phải universal root. Exploratory task không
   cần outcome type.
2. **Prevention > proof.** Mọi action đi qua Capability Gateway; không
   grant → deny (fail-closed). Permission không bao giờ enforce ở prompt.
3. **Verify end-state, không tin self-report.** Attempt tự kết thúc chỉ
   tạo *candidate completion*; WorkRun đóng chỉ qua VerificationManifest
   (state-check đo được).
4. **Performance ≠ authority.** Metric (pass^k, accuracy…) chỉ tạo
   AutonomyRecommendation → policy/human quyết. Không auto-grant.
5. **Writes keyed-serialized.** Serialize theo conflict-key per resource,
   không global mutex.
6. **Model output là lựa chọn, không phải code.** Output LLM = lựa chọn
   trong tập đã index hoặc JSON conform schema cứng — không bao giờ thành
   code/SQL/selector/path được thực thi.
7. **LLM qua gateway.** Mọi call model trả phí qua LLM gateway với
   virtual-key theo WorkRun + budget cap; không gọi SDK provider trực tiếp.
8. **Abstraction pulled, not pushed.** Interface nặng (FoundationPort…) chỉ
   tồn tại sau ≥1 implementation thật; seam nhẹ (enum/dispatch) ngày-1 là
   đủ. Không chọn substrate trước gate evidence.
9. **Không sửa test/validator/fixture để CI pass.** Nghi test sai → dừng,
   nêu trong PR.
10. **Thay đổi cần ADR** chỉ cho: ontology root (TaskRequest/TaskMode),
    schema VerificationManifest, Capability Gateway contract,
    ExecutionStrategy seam. Thay đổi khác ghi PR description.

*Scope note (ADR 0008):* invariant 3 binds **governed close**
(GOVERNED_OUTCOME, GOVERNED_WORKFLOW, và WorkRun có elected contract
đòi verification). EXPLORATORY + native general-lane executions không
bị force vào manifest — close qua ExecutionReceipt/EvidenceBundle +
acceptance signal, không nhãn VERIFIED.

## Evidence và dữ liệu

- Kết quả stub/fake adapter **không bao giờ** nhãn
  `EXPERIMENTALLY_VERIFIED` hay vào báo cáo decision-grade.
- Claim về độ chính xác kèm lệnh reproduce (script + dataset hash).
- Không commit dữ liệu khách thật; fixture phải ẩn danh trước khi vào repo.
- Secret chỉ từ env/secret store; không in ra log/test/PR. Log không in PII.

## Workflow bắt buộc

- Một PR = một concern; nhánh `devin/<ts>-<slug>` tách từ `main`; merge về
  `main`. Không push thẳng lên `main`, không force-push nhánh người khác.
- Tests-first: invariants trong AGENTS.md phải có test codify trước khi
  implement (xem `tests/`).
- Check trước PR: `.venv/bin/python -m pytest -q`. Khi có conformance
  harness: thêm `.venv/bin/python scripts/run_conformance.py`.
- Không migration trên môi trường không-local; không `git reset --hard`,
  `clean -fd`, hay xóa dữ liệu.

## Trạng thái enforcement ở M-0 (đọc để không hiểu nhầm)

Invariants ở trên là *chuẩn*, không phải tất cả đã enforce trong code.
Council 2026-10 (`docs/reviews/council-2026-10/`) verify: một số chỗ
đang "claimed, unwired" — status public mutable, gateway opt-in per
step, grants tự mint được, evidence tiers chưa có producer, không
persistence. Danh sách đầy đủ + lộ trình sửa: `docs/NEXT.md` và
`DEVELOPMENT_STRATEGY.md` §2. Khi viết code mới, giả định mức enforce
tối thiểu — không kế thừa niềm tin từ doc.

## Definition of Done

- Acceptance criteria (spec hoặc test) pass, ghi lệnh chứng minh trong PR.
- Hành vi mới có test. Validator mới bắt buộc mutation test (bắt được
  output sai cố ý).
- PR description nêu rõ phần chưa test được + claim nào là [suy luận]/
  [giả định].
