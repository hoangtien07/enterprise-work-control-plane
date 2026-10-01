# Council section: kernel-architect (self-review, 2026-10-01)

> NOTE: section này do orchestrating session viết thay (child session
> kernel-architect bị wedged bởi session-cap 429). Self-review có bias —
> đọc với mức tin giảm; nếu một review độc lập chạy sau, nó thay thế file
> này. Mọi defect cite file+symbol.

## Verdict kiến trúc

Kernel M-0 đúng hướng về **ontology** (TaskRequest root, TaskMode dial,
evidence tiers, seam nhẹ ExecutionStrategy) nhưng **enforcement chưa
đúng**: nhiều invariants chỉ là convention opt-in — code có thể bypass
mà không vi phạm API contract. Đây đúng là lỗi mà thesis v1 tuyên bố
tránh ("prevention > proof") — kernel hiện tại *trình bày* prevention
nhưng chưa *ép* prevention.

## Defects (theo severity)

### CRITICAL

**D1 — Termination bypass qua executor return value**
`run.py:WorkRunEngine.run` gán `run.status = status` từ giá trị executor
trả về. Executor trả `TaskStatus.VERIFIED` → run đóng VERIFIED mà không
cần manifest nào. Vi phạm trực tiếp invariant 3 (verify end-state) và
M15 (termination 2 tầng — model-decided vs harness-decided).
Fix: executor chỉ được trả {OK, FAILED, BLOCKED}; VERIFIED/FAILED quyết
định terminal là độc quyền của kernel — engine map executor-status vào
*attempt*, không vào run terminal.

**D2 — Empty-checks seal**
`evidence.py:VerificationManifest.seal(checks=[])` → tuple rỗng không
có FAIL → hash hợp lệ → `close()` VERIFIED mà không verify gì.
`run.py:WorkRunEngine.close` nhận checks do CALLER tự ý truyền — không
bind vào registry validators, không ai chứng nhận checks được tạo bởi
đâu.
Fix: seal yêu cầu ≥1 check; `close()` lấy validator set từ L1 registry
theo `task.outcome_type`, không nhận checks tự do; manifest ghi
`verified_by` principal.

### MAJOR

**D3 — Capability check là opt-in**
`deterministic.py` chỉ gọi `gateway.check` khi `step.requires is not
None`. Step quên khai báo → side-effect chạy không qua cổng.
Prevention>proof bị đảo: từ "mọi action qua gateway" thành "step nào
tự nhớ khai báo thì qua gateway".
Fix: Action model tường minh — step khai báo effects (`Effect(verb,
resource_pattern)`) và kernel wrap mọi effect call qua gateway; hoặc
minimum: requires=None trên GOVERNED mode → deny mặc định.

**D4 — Keyed serialization chỉ là advisory**
`gateway.py:KeyedWriteLocks` tồn tại nhưng không nơi nào trong write
path dùng nó — caller phải tự nhớ `lock_for()`. Invariant 5 không được
enforce.
Fix: gateway/route `write(verb, resource)` tự lấy `lock_for(conflict_key
(resource))` — caller không chọn được.

**D5 — Evidence tiers là types, không phải lifecycle**
`run()` không tạo ExecutionReceipt hay EvidenceBundle; `close()` chỉ
nhận checks. Không có trace attempt→receipt→bundle→manifest. Khi cần
audit sẽ phải retrofit sâu.
Fix (nhẹ, M-0 vẫn hợp lệ): engine tự tạo `ExecutionReceipt(attempt_id)`
và append events; `close()` yêu cầu bundle tồn tại trước khi seal.

**D6 — Không có persistence seam**
WorkRun in-memory. M8 (durable wait cho approval) không thể hiện thực
sau này mà không phá API. Đúng là substrate DE được DEFER — nhưng một
`RunStore` port tối thiểu (get/put WorkRun) ngăn retrofit đau.
Fix: thêm `RunStore` Protocol + `InMemoryRunStore` (không chọn SQLite/
Postgres sớm — chỉ seam).

**D7 — Grant lifecycle sai chủ**
`DeterministicExecutor(grant=...)` — grant gắn vào *executor*, dùng
chung mọi task/run. Grant phải là lease per-WorkRun do kernel phát hành
(trường `workrun_id` trên CapabilityGrant đang là dead field — không ai
kiểm).
Fix: engine issue grant vào attempt; gateway verify
`grant.workrun_id == run.workrun_id`.

**D8 — BudgetGuard là post-hoc**
`llm_gateway.py:BudgetGuard.charge` trừ tiền SAU khi call xong — call
vượt cap vẫn đã tốn tiền thật. Với model đắt, overshoot ý nghĩa.
Fix: `estimate()` pre-flight (declared max_tokens → worst-case charge)
hoặc tối thiểu ghi rõ limitation + hard-stop trước call kế tiếp.

### MINOR

**D9** — `run.start_attempt()` cho phép attempt mới khi đang RUNNING;
không budget/step cap → termination tầng-2 (harness-decided) thiếu hẳn.
**D10** — `TaskRequest.context` là mutable dict trong frozen dataclass —
hash/mutation leak.
**D11** — `GOVERNED_WORKFLOW` không có `workflow_id` — mode tồn tại nhưng
không tham chiếu workflow nào.
**D12** — Attempt/WorkRun share `TaskStatus` gồm cả VERIFIED — attempt
không nên có được VERIFIED (verification là run-level).
**D13** — `CapabilityGrant` cho phép `("*", "*")` không cảnh báo —
wildcard-all nên cần policy flag tường minh.
**D14** — Thiếu principal/identity trên grant và manifest (ai approve,
ai verify) — enterprise audit invariant từ corpus
(enterprise-binding-internals.md: agent identity = table stakes).
**D15** — `expired` vs `not-scoped` đều thành một CapabilityDenied —
audit không phân biệt được "hết hạn" và "không có quyền".

## M-1 nên build theo thứ tự

1. Fix D1 + D2 (kernel không bypass được) — tests trước.
2. `RunStore` port + receipt/bundle wiring (D5, D6).
3. Registry L1 tối thiểu: `outcome_type → validator set`, close() bind
   validators từ registry (không từ caller).
4. Gateway Action model + per-WorkRun lease (D3, D4, D7).
5. Khi đó mới xứng đáng thêm outcome type đầu tiên + intake surface.

## KHÔNG nên build sớm

- FoundationPort / FOUNDATION_AGENT adapter (G4, pull-based).
- Durable execution engine (Temporal/DBOS) — G3, sau khi cảm được pain
  từ spike S3.
- Multi-tenant/authn-identity stack — cần khi >1 tenant thật.
- LLM judge infrastructure — sau spike S7.
- Approval UI — trước đó chỉ cần typed HumanDecision contract.

## Open questions cho founder

- VerificationManifest có cần ký (attestation: validator nào chạy, key
  nào) ngay M-1 không, hay defer đến khi có adversarial actor thật?
  [suy luận: M-1 có thể chỉ hash; ký khi có multi-party]
- Conflict-key granularity: per-record (`invoice/INV-1`) hay
  per-aggregate (`invoice/customer-42`)? Ảnh hưởng throughput vs safety.
