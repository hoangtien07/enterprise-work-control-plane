<!--
Council EWCP 2026-10 — section: invariant-tester
Tác giả: child session devin-f4f116d897e542eeab8cb82b9a06a706 (workflow ewcp-council-v1, chạy độc lập)
Structured output verbatim; đã chạy adversarial PoC probes trên kernel.
-->

# Invariant-tester — Governance/Verification review

**Phạm vi:** 10 invariants trong `AGENTS.md` × `src/ewcp` (M-0 scaffold, commit `f0c23aa`) × `tests/` (20 tests).
**Phương pháp:** đọc docs/brain → src → tests; `pytest -q` = 20/20 pass (0.08s); viết 13 PoC bypass chạy trực tiếp trên public API; chạy mutation sweep 21 mutants (patch impl → pytest → restore; xóa `__pycache__` mỗi vòng để tránh stale bytecode).

**Verdict tổng:** test suite hiện tại chủ yếu là *happy-path smoke tests*, chưa codify được invariants. **12/13 PoC bypass thành công trên API hợp lệ hiện tại; 5/19 mutants chân thực sống sót toàn bộ suite.** Invariant 3 (verify end-state — trái tim của thesis) là chỗ yếu nhất: có **3 đường độc lập** để một WorkRun đạt `VERIFIED` mà không cần bất kỳ state-check đo được nào.

## 1. Coverage matrix: invariant → tests → gap

| # | Invariant | Tests cover | Đánh giá |
|---|---|---|---|
| 1 | TaskRequest là root | `test_ontology.py` (5) | Partial: enforce 1 chiều (GOVERNED_OUTCOME bắt buộc outcome_type) nhưng chiều ngược lại không — EXPLORATORY vẫn mang outcome_type silently (E4) |
| 2 | Prevention > proof | `test_gateway.py` (5) + `test_deterministic_budget.py` (2) | Partial: core deny-paths tốt, nhưng gateway là **opt-in per step** (`requires=None` → không check gì); Executor protocol không nhận gateway/grant; fnmatch traversal; wildcard resource `*` = root-per-verb |
| 3 | Verify end-state | `test_evidence_run.py` (3 trực tiếp + 1 determinism) | **Yếu nhất** — xem §2: executor return VERIFIED, close(checks=[]), status field public đều qua được |
| 4 | Performance ≠ authority | **0** | `AutonomyRecommendation` không tồn tại trong code (chỉ trong glossary) — invariant chưa codify |
| 5 | Writes keyed-serialized | `test_gateway.py` (2) | Demo-only: `KeyedWriteLocks` không được gateway/kernel gọi chỗ nào; `conflict_key()` là identity function; test serialization phụ thuộc thread scheduling (flaky — đã chứng minh) |
| 6 | Model output = lựa chọn | **0** | Không có seam nào: `LLMGateway.complete()` trả `dict` thô, không có allowed-set/schema param |
| 7 | LLM qua gateway + budget | `test_deterministic_budget.py` (1) | Weak: charge **post-hoc** (client gọi trước, charge sau); missing `usage` → charge 0 (fail-open); virtual-key per WorkRun chưa tồn tại |
| 8 | Abstraction pulled | `test_evidence_run.py` (1) | Adequate cho M-0: FOUNDATION_AGENT unregistered → loud fail |
| 9 | Không sửa test để CI pass | 0 | Process rule — không codify được bằng pytest |
| 10 | ADR scope | 0 | Process rule — không codify được bằng pytest |

Invariants 4, 6, 9, 10 không có test nào. Với 9/10 đó là đúng bản chất (process), còn 4 và 6 thì AGENTS.md yêu cầu "tests-first codify" mà cả type/validator cũng chưa có — coi như **gap đã biết**, không phải defect, nhưng nên nói rõ trong PR thay vì để doc ngầm hứa.

## 2. Bypass catalog — đã chạy PoC trên API hiện tại

| ID | Target | PoC (đã verify) | Kết quả |
|---|---|---|---|
| B1 | `run.py:33-35` | Executor `return TaskStatus.VERIFIED`, không gọi `complete()` → `engine.run` gán thẳng vào `run.status` | **VERIFIED, không manifest** — trust self-report qua *return value*, đúng thứ invariant 3 cấm |
| B2 | `evidence.py:61` + `run.py:45` | `engine.close(run, [])` trên GOVERNED_OUTCOME run | **Seal rỗng thành công → VERIFIED với 0 state-check** — `seal` chỉ reject FAIL, không reject rỗng |
| B3 | `models.py:62` | `run.status = TaskStatus.VERIFIED` — field public mutable | Status ghi trực tiếp được, kernel không phân biệt được "đóng qua manifest" vs "gán tay" |
| B12 | `run.py:41` | `run.status = CANDIDATE_COMPLETE` rồi `close(...)` | Fabricated candidate → VERIFIED. `close()` tin status field |
| B4 | `run.py:33-35` | Executor return `CANDIDATE_COMPLETE` mà không gọi `complete()` → close được | `complete()` signal là optional trên thực tế — return value đủ |
| E2 | `run.py:34` | Executor gọi `complete()` rồi `return FAILED` | Run ở `CANDIDATE_COMPLETE` (dòng `if ... is not` bảo vệ), **close() vẫn được** — báo FAILED bị nuốt |
| E3 | `models.py:65-72` | `start_attempt()` trên run đã VERIFIED | VERIFIED → RUNNING → VERIFIED lần 2 với checks khác, cùng `workrun_id`, 2 manifest khác nhau — status không monotonic, manifest đầu không terminal |
| B5 | `gateway.py:28` | Grant `workrun_id="wr-AAA"` dùng cho run khác | Field `workrun_id` **không được đọc ở đâu trong src/** — grant portable giữa runs, dead data |
| B6 | `gateway.py:34` | Grant `("write","invoice/*")` check `invoice/../../etc/passwd` | `fnmatch` `*` match cả `/` → scope `invoice/*` authorize traversal |
| E1 | `gateway.py:34` | Grant `("delete","*")` | Resource `*` = root cho verb đó; API không giới hạn độ rộng pattern. (Lưu ý: verb `("*","*")` KHÔNG match — `v == verb` exact, nên wildcard chỉ nguy hiểm ở chiều resource) |
| B7 | `deterministic.py:36` | Step `requires=None` ghi side-effect với `grant=None` | **Gateway không hề được gọi** — prevention là opt-in, không phải choke point |
| B13 | `gateway.py:46` | Truyền object tự chế `allows()->True` thay `CapabilityGrant` | Gateway tin duck-typed grant — không có issuer binding/signature [suy luận: chấp nhận được cho M-0 in-process, nhưng phải ghi nhận trust boundary] |
| E4 | `models.py:42-44` | `TaskRequest(mode=EXPLORATORY, outcome_type="x")` | Chấp nhận silently — comment nói "only for GOVERNED_* modes" nhưng không enforce |
| E6 | `llm_gateway.py:26` | `guard.charge(Decimal("-5"))` | Được chấp nhận → `spent_usd=-5`, headroom tăng. Không validate sign |
| E8 | `gateway.py:27` | `expires_at=float("inf")` | Grant vĩnh viễn — không có max-TTL [policy question] |

## 3. LLM gateway (invariant 7) — lỗi nghiêm trọng riêng

`llm_gateway.py:50-53`:

```python
resp = self._client.complete(model=model, messages=messages, **kwargs)  # trả tiền TRƯỚC
usage = resp.get("usage", {})
tokens = Decimal(usage.get("total_tokens", 0))                          # thiếu usage → 0
guard.charge(tokens * self._price / Decimal("1000"))                    # charge SAU
```

- **B8:** gọi vượt cap vẫn thực thi (client invoked, tiền đã tiêu) rồi mới `BudgetExceeded`. Cap không *prevent* — chỉ *detect* sau khi trả. Đúng nghịch lý với "prevention > proof".
- **B9:** provider trả response không `usage` → charge $0 → 1000 calls với cap $0.001 vẫn qua. Fail-open đúng chỗ phải fail-closed.
- BudgetGuard không thread-safe (check-then-act), `workrun_id` là nhãn chuỗi chứ không phải virtual-key, và caller tự truyền guard — không có gì bắt buộc route qua gateway.

## 4. Mutation sweep — test nào bắt được gì

21 mutations áp vào `src/`, mỗi cái chạy full pytest (pycache cleared mỗi vòng — phát hiện pyc stale invalidation trong phiên làm việc này, mtime granularity 1s).

**Killed (14/19 mutants chân thực):**
| Mutant | Bắt bởi |
|---|---|
| M1 `not grant.allows` → `grant.allows` (đảo allow/deny) | test_gateway ×4 |
| M2 verb check bỏ qua | test_grant_allows_only_scoped_action |
| M3 bỏ expiry check | test_expired_grant_denies |
| M5 swap args fnmatch | test_pattern_scope_matches |
| M6 `except Exception` → `except KeyError` | test_check_error_fails_closed |
| M7 bỏ candidate-gate trong close() | test_self_report_cannot_close_run |
| M8 close() không set VERIFIED | test_run_closes_only_via_manifest |
| M10 `is FAIL` → `is PASS` trong seal | test_manifest_wont_seal + 2 khác |
| M12 bỏ outcome_type required | test_governed_outcome_requires_outcome_type |
| M16 `+` → `-` trong charge | test_budget_guard_denies_over_cap |
| M17 global-mutex hóa locks | test_gateway lock tests ×2 |
| M18 bỏ gateway check trong executor | test_deterministic ×2 |
| M19 dispatch trả None thay raise | test_foundation_agent_unregistered |
| M20 `check` chỉ check `grant is None` | test_gateway ×3 |

**Survived — mutants sống sót toàn bộ suite (đây là những chỗ test KHÔNG codify semantics):**
| Mutant | Ý nghĩa |
|---|---|
| M4 `time.time() >= exp` → `>` | Boundary expiry không định nghĩa — grant đúng tại t=exp allow hay deny? |
| M9 bỏ `run.status = status` | **Toàn bộ return-value path của executor không có test nào** — chính là lỗ hổng B1/E2 |
| M11 hash bỏ `checks` khỏi canonical | Không có test nào assert hash thay đổi khi checks đổi — "determinism" test chỉ đo half-semantics |
| M13 `>` → `>=` trong charge | Cap-exact boundary không pin: spend == cap được phép hay không? |
| M14 pre-charge trước client call | Không test nào pin *thứ tự* charge-vs-call → bug B8 vô hình với suite |
| M15 missing usage → charge khổng lồ | Suite không test response thiếu `usage` → bug B9 vô hình |

Hai "fix-direction" sanity: thêm `raise VerificationFailed` khi `checks` rỗng (M21) và clamp executor-return VERIFIED→CANDIDATE_COMPLETE (M22) đều giữ suite xanh — nghĩa là các hardening đề xuất không conflict test hiện có.

## 5. Test cases nên thêm (code sketches)

```python
# Invariant 3 — pin return-value path (B1, M9)
def test_executor_returning_verified_does_not_verify():
    reg = ExecutorRegistry()
    reg.register(ExecutionStrategy.DETERMINISTIC, _ReturnsVerified())
    run = WorkRunEngine(reg).run(TaskRequest(intent="x"),
                                 ExecutionStrategy.DETERMINISTIC)
    assert run.status is not TaskStatus.VERIFIED  # hiện tại FAIL

def test_close_rejects_empty_check_list():  # B2
    run = _candidate_run()
    with pytest.raises(VerificationFailed):
        engine.close(run, [])

def test_failed_executor_report_is_not_swallowed():  # E2
    # complete() rồi return FAILED → run phải FAILED hoặc close() phải raise
    ...

def test_verified_is_terminal():  # E3
    run.status = TaskStatus.VERIFIED
    with pytest.raises(KernelError):
        run.start_attempt()
```

```python
# Invariant 7 — pin thứ tự charge (B8, M14)
def test_over_cap_call_never_reaches_client():
    spy = _SpyClient()
    guard = BudgetGuard("wr", cap_usd=Decimal("0"))
    with pytest.raises(BudgetExceeded):
        LLMGateway(spy, Decimal("1")).complete(guard, "m", [])
    assert spy.calls == 0  # hiện tại FAIL: client được gọi trước

def test_missing_usage_is_not_free():  # B9
    # client trả {} → phải raise (fail-closed), không phải charge 0
    ...

def test_charge_rejects_negative():  # E6
    with pytest.raises((ValueError, BudgetExceeded)):
        BudgetGuard("w", Decimal("1")).charge(Decimal("-1"))

def test_cap_exact_boundary():  # M13
    # pin semantics: spent + usd == cap → allow hay deny, chọn 1 và ghi test
    ...
```

```python
# Invariant 2 — pin scope semantics
def test_resource_pattern_does_not_match_dotdot():  # B6
    grant = _grant({("write", "invoice/*")})
    with pytest.raises(CapabilityDenied):
        CapabilityGateway().check(grant, "write", "invoice/../../etc/passwd")
    # cần normalize/canonicalize resource TRƯỚC khi fnmatch

def test_grant_bound_to_workrun():  # B5
    # grant.workrun_id phải được check, hoặc bỏ field nếu chưa dùng (dead data)
    ...
```

```python
# Hash integrity (M11)
def test_manifest_hash_binds_checks():
    m1 = VerificationManifest.seal("wr", [StateCheck("a", CheckResult.PASS)])
    m2 = VerificationManifest.seal("wr", [StateCheck("b", CheckResult.PASS)])
    assert m1.manifest_hash != m2.manifest_hash
```

## 6. Test-quality issues (không phải lỗ hổng bảo mật nhưng làm suite lệch)

- `test_gateway.py:57-79` — serialization test **schedule-dependent**: đã reproduce order `B:start,B:end,A:start,A:end` khi thread B thắng lock trước → assert `B:start > A:end` fail. Test giả định thứ tự acquire == thứ tự `start()` — không có guarantee. Fix: dùng barrier/Event ép A vào critical section trước.
- `test_evidence_run.py:31` — dòng chết `run = engine.run.__self__` (assign bound method rồi ghi đè) — sloppy, che code smell.
- `test_manifest_seal_is_deterministic` — chỉ test cùng-input→cùng-hash; không test đổi-input→đổi-hash (M11 sống).
- Không test malformed inputs: `seal(checks=None)` → `TypeError` thay vì `VerificationFailed`; `StateCheck(result="pass")` (str, không phải CheckResult) → `AttributeError` lúc seal.
- `FAILED`/`CANCELLED`/`AWAITING_APPROVAL` trong `TaskStatus` không bao giờ được set từ `src/` — dead enum members; executor raise exception → run mắc kẹt RUNNING (không có transition FAILED nào).

## 7. Đánh giá tổng kết của invariant-tester

Mức độ "codify" thật: **invariant 2 có core tốt nhất** (deny-paths + fail-closed đều được test và mutation-resistant trên các path đó), nhưng chỉ *trong lớp* `CapabilityGateway.check` — còn việc "mọi action đi qua gateway" là convention, không có cơ chế ép. **Invariant 3 yếu nhất về bản chất**: M-0 implement đúng hình (manifest seal, candidate gate) nhưng `WorkRun.status` là public mutable field và executor return-value được tin ngang `complete()` — vậy "kernel decides" thực chất là "ai cầm được object đều decide được". **Invariant 7 có bug logic thật** (charge sau khi gọi + missing-usage=free), không phải chỉ thiếu test.

Khuyến nghị hardening (xem recommendations): gọn nhất là (a) `seal` reject `checks` rỗng, (b) engine chỉ nhận status ∈ {CANDIDATE_COMPLETE, FAILED} từ executor-return hoặc clamp VERIFIED, (c) `BudgetGuard.charge` pre-check + validate `usd >= 0` + missing usage → deny, (d) canonicalize resource trước fnmatch, (e) đóng gói `WorkRun.status` (private + transition methods) hoặc ghi rõ trust boundary in-process trong docstring — nếu đây là scaffold quyết định gác lại, hãy ghi từng bypass này thành "known-unenforced" để milestone sau không quên.
