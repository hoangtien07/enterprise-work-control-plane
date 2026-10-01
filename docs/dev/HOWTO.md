# HOWTO — thao tác dev thường gặp

## Chạy dev

```bash
python -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/python -m pytest -q
```

## Thêm một deterministic Step

`Step` là protocol (`src/ewcp/runtime/deterministic.py`): có `name`,
`requires` (capability tuple hoặc `None`), `run()`.

- `requires=None` nghĩa là step **pure** — không side-effect, không
  capability check. Nếu step ghi file/gọi API/sủa state: phải declare
  `requires=(verb, resource)` — gateway check theo grant của executor.
- Compose: `DeterministicExecutor(steps=[...], gateway=..., grant=...)`
  rồi register vào `ExecutorRegistry` dưới `ExecutionStrategy.DETERMINISTIC`
  (hoặc strategy mới nếu có).

## Thêm một Executor / strategy

1. Implement `Executor` protocol (`src/ewcp/kernel/strategy.py`):
   `execute(task, complete) -> TaskStatus`. Gọi `complete()` khi xong —
   nó chỉ tạo *candidate completion*, KHÔNG đóng run.
2. `registry.register(ExecutionStrategy.X, executor)` — strategy mới thì
   thêm enum member (đây là seam ADR-scope, xem AGENTS.md #10).
3. Executor KHÔNG được return `VERIFIED` (post-hardening: raise); return
   FAILED/CANCELLED khi thất bại thật.

## Thêm một outcome type (từ M-0.5)

1. Code outcome sống trong `src/ewcp/outcomes/<name>/` — kernel KHÔNG
   được import outcome cụ thể (import-boundary test enforce).
2. Register vào `OutcomeRegistry`: `key → {validators, deliverable_roles,
   required_checks}`. `required_checks` là những `StateCheck` mà
   `close()` bắt buộc cho outcome đó.
3. Validators mới **bắt buộc mutation test** (bắt được output sai cố ý
   — AGENTS.md DoD; skill `adversarial-validator` trong lab repo).

## Viết StateCheck / validator

`StateCheck(name, result, detail)` hiện là declaration do caller cung
cấp. Từ M-0.5: kèm `validator_ref` (validator nào đo) + artifact/state
hashes — manifest hash bind những thứ đó, không chỉ name/result.

## PR flow

- Nhánh `devin/<ts>-<slug>` từ `main`, merge về `main`, một PR một
  concern. Không push thẳng `main`.
- Check trước PR: `.venv/bin/python -m pytest -q` (CI cũng chạy).
- Cần ADR chỉ khi đụng 4 thứ: ontology root (TaskRequest/TaskMode),
  schema VerificationManifest, Capability Gateway contract,
  ExecutionStrategy seam — format `docs/adr/` (template
  `0000-template.md`).
- Spec trước code cho task lớn: `docs/specs/NNN-*.md` + acceptance
  criteria đo được.

## Working agreements bổ sung

- Claim không cite được → gắn nhãn `[suy luận]`/`[vendor claim]`/
  `[giả định]` (rule 00-1). Citation dùng format `repo@branch:path`
  (xem `docs/EVIDENCE_MAP.md`).
- Belief update → `docs/strategy/beliefs.md` (có falsifier + confidence).
- Trap mới phát hiện → `docs/brain/04_TRAPS.md`.
