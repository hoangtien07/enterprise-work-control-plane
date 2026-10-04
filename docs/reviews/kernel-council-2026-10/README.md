# Kernel Design Council 2026-10 — "Xây kernel custom như thế nào"

Council 5 chuyên gia độc lập (4 expert + 1 red-team tổng hợp), chạy trên nhánh
stack tip `devin/1790931539-m1-intake` @ `cebe22d`, sau khi founder chốt:
"kernel phải custom vì core model không repo nào có" (Q12-resolved).

- `core-arch.md` — lifecycle, durability, attempt semantics, spec contract
- `capability.md` — grant model, mint/revoke/audit, egress, threat model
- `evidence.md` — sealed manifest, validator taxonomy, attestation formats
- `llm-bridge.md` — LLM_STEP contract, gateway metering, injection defense
- `redteam.md` — phản biện chéo + verdict (verify độc lập từng claim)

**Phương pháp:** 4 expert đọc code hiện có và đề xuất thiết kế; red-team đọc
cả 4 report, đối chiếu code, giải quyết mâu thuẫn và cắt scope. Mọi claim
cite file:line hoặc gắn nhãn [suy luận]/[giả định].

## Verdict (red-team, đã verify)

> Kernel hiện **"đúng hình, thiếu răng"**: ontology đúng, hardening M-0.5
> thật — nhưng mọi claim moat (verify end-state, issuer duy nhất,
> recoverable, approver binding) đều là *convention/API-discipline* chứ chưa
> có cơ chế ép. Cộng lại ~40 đề xuất mới → làm hết là over-engineering
> (trap T8). **Kernel tối thiểu đủ moat = 3 cụm repair**, theo thứ tự.

### Cụm 1 — Seal integrity (moat số 1 phải thật)

| Item | Vì sao |
|---|---|
| OutcomeSpec v2: validators callable do kernel invoke | `close()` hiện nhận checks caller-build → API có thể fabricate PASS (residue của fix D2) |
| IntakeManifest seal tại upload (per-file sha256 + input_trust) | `_rebuild_pipeline` đo lại input tại close-time → tamper window |
| Manifest v1.1 additive: `format_version`, `sealed_at`, `tenant_id`, `spec_version`, subject digests per-input + per-deliverable | Schema đổi sau = break manifests đã seal; "khi nào/ai/của ai" là câu hỏi đầu của kiểm toán |
| Append-only manifests/decisions (bỏ `INSERT OR REPLACE`) | Tamper-evidence cơ bản |
| Email manifest+hash cho approver | Out-of-band anchor rẻ hơn signing (ký Ed25519 defer — key cạnh data = theatre) |
| `decided_by` = authenticated principal | Hiện free-text tự khai — auditor NH/CK flag ngay |

### Cụm 2 — Grant enforcement + audit journal

| Item | Vì sao |
|---|---|
| GrantRegistry persisted trong SqliteStore (mint=row) | `CapabilityGrant` là public dataclass → ai cũng forge được; object forge được, row không |
| Revoke-on-terminal/reject/cancel + cancel endpoint | Kill-switch — deploy tại khách phải dừng được run |
| Bind `workrun_id`+`attempt_seq` thật | **Bug G1**: hiện bind `task.task_id` — grant sống sót qua re-run, audit mù |
| `run_events` journal append-only PK(workrun_id,seq) + `prev_hash` | 3 agent hội tụ: 1 ordered log, event kinds dung nạp capability audit — durable forensics không cần service mới |
| `load_run(workrun_id, tenant_id)` cross-tenant check + write_guard executor write-path + upload caps + defusedxml | Cross-tenant read bằng wr-id đoán được; zip bomb/billion laughs |

### Cụm 3 — Lifecycle durability + human loop

| Item | Vì sao |
|---|---|
| Persist TRƯỚC dispatch + `reconcile_on_boot` | **Acceptance M-0.5 đang FAIL**: "kill giữa run recoverable" — `_persist` chỉ chạy terminal paths, crash giữa execute → run chưa từng tồn tại |
| `AttemptStatus` riêng + tối đa 1 live attempt + `engine.retry()` | Giải zombie `request_changes`/reject — hiện run kẹt CANDIDATE_COMPLETE vĩnh viễn |
| Decision expiry: `expires_at` + sweeper → FAILED default-deny | `AWAITING_APPROVAL` là dead state, `DecisionStatus.EXPIRED` dead — M8 chưa hiện thực |
| Concurrency: executor factory-per-run, bỏ `_runs` dual-truth, WAL+busy_timeout | `engine.run()` sync trên event loop — sống nhờ serialization-by-accident |
| `charge()` record-then-raise + `unaccounted` journal | **Bug Q8 hiện có**: over-cap spend đã trả tiền nhưng mất khỏi ledger |

## Defer có kỷ luật (đúng thiết kế, sai thời điểm)

- **LLM stack** (LLMStepRuntime choose()-only + capsule — đúng ADR 0001, giữ
  design): M-2, sau 5-điều-kiện gate.
- **Egress tổng quát / LLMDataPolicy**: M-2; hiện chỉ 1 consumer (telemetry).
- **Ký Ed25519/DSSE/in-toto-lite/TSA/sigstore/HSM**: pull khi auditor thật đòi.
- **Subprocess sandbox, macaroon, attenuation grammar**: G4/G2 — giờ chỉ cần
  doc trust boundary (in-process pack = reviewed trusted code).
- **ReBAC/OPA/Cedar/SpiceDB, DE engine (Temporal/DBOS), WORKFLOW executor**:
  CẮT — over-infra trên box khách, vi phạm on-prem zero-service.
- **Per-tenant DB split**: OPEN, defer tới managed-deploy N thật.

## Mâu thuẫn đã giải quyết (red-team)

- `capability_audit` bảng riêng vs `run_events` journal → **merge**: 1 ordered
  log, capability audit thành event kinds.
- Ký manifest ngay vs defer → **defer**: evidence tự thừa nhận signature
  không chống root-on-box; email anchor mạnh hơn chống T2.
- `decided_by` opaque-id vs identity thật → **hai tầng**: seal = identity
  thật, egress = opaque. Cả hai đúng ở layer khác nhau.
- `CANDIDATE_COMPLETE`-as-wait vs `AWAITING_APPROVAL` wired → **wired**:
  durable wait phải enumerable cho sweeper expire.

## Câu hỏi cho founder (pending)

1. **LLM data egress**: Q5 "business data không bao giờ ra ngoài" vs
   "multi-provider API tối ưu chi phí" đang mâu thuẫn ngầm — cần chọn:
   local_only (default, open-weights on-prem) / redacted / full per tenant.
   Capability + llm-bridge cùng flag. **Đây là quyết định của founder,
   không phải kỹ thuật.**
2. Có chấp nhận thứ tự 3 cụm repair trước M-2 không — hay cụm nào đổi chỗ?
3. Approver authn: transport-token per tenant (đơn giản) là đủ cho V1,
   hay cần multi-user ngay?

## Falsifiers (tự test verdict)

- Nếu concierge run đầu cho thấy auditor/khách chấp nhận hash-only +
  identity tự khai → cụm 1 có thể hạ scope.
- Nếu spike S3 cho thấy journal + reconciler không đủ durable-wait →
  DE engine được kéo ra tại G3 với evidence.
