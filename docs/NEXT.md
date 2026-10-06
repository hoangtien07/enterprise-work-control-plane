# NEXT — work queue hiện tại

Session mới bắt đầu từ đây. Thứ tự ưu tiên; mỗi item kèm definition of
done. Nguồn: council synthesis (`docs/reviews/council-2026-10/SYNTHESIS.md`)
+ roadmap (`docs/strategy/DEVELOPMENT_STRATEGY.md`).

> **Exec-agent track (Q33–Q36, 2026-10-05):** lộ trình milestones
> M-EA0..M-EA6 ở `docs/strategy/EXEC_AGENT_ROADMAP.md` — queue chính
> cho general-lane work; items 17+ dưới đây chạy song song/nền,
> rewrite đầy đủ ở M-EA6.

## Queue (thứ tự)

### Kernel hardening (trước mọi outcome work)

1. `seal()` reject checks rỗng + `close()` enforce mode governed +
   checks từ outcome contract — fix C2. Tests: `close(run,[])` raise;
   EXPLORATORY close → raise.
2. Executor return không nhận `VERIFIED`; FAILED/CANCELLED sticky qua
   candidate signal; executor throw → run FAILED (+persist khi có store)
   — fix C1, M-B, M-C. Tests pinning: return-VERIFIED không verify,
   FAILED-executor không closeable.
3. `WorkRun.status` encapsulate (private + transition methods) hoặc
   documented trust-boundary — fix C3. Test: status forge raise.
4. `BudgetGuard`: pre-check trước call, missing usage → deny, record
   spend luôn, persisted ledger — fix C4. Tests: spy-client không được
   gọi khi quá cap; missing-usage raise; negative charge raise.
5. Resource canonicalization trước `fnmatch` (reject `..` segments) +
   định nghĩa scope grammar — fix M-J. Test: traversal deny.
6. `VERIFIED` terminal (founder chốt Q3 — `docs/strategy/DECISIONS_2026-10.md`):
   `start_attempt()` sau VERIFIED raise; FAILED/CANCELLED sticky.

### M-0.5 build-out

7. `OutcomeRegistry` + `outcome_type` validate tại engine boundary +
   import-boundary test — fix M-A.
8. `StateCheck` gains `validator_ref` + artifact/state hashes; canonical
   manifest bind chúng — fix M-D.
9. Persistence: SQLite entities + FS CAS; WorkRun/Attempt/manifest/
   ledger/HumanDecision recoverable sau restart — fix M-H.
10. Grant issuer tối thiểu (kernel-internal factory; grant bind
    workrun_id) hoặc documented deferred — fix M-E phần mint/binding.
11. Wire `KeyedWriteLocks` vào write-path của gateway, hoặc xóa khỏi src
    tới khi có chỗ dùng — fix M-I.
12. Executor emits `ExecutionReceipt`/`EvidenceBundle`; `Deliverable`
    wired vào output — fix M-G.
13. `invoice_recon` outcome sub-scope (spec 001 port vào `docs/specs/`)
    + fixtures ẩn danh — **data thật** qua nguồn kế toán của founder
    (Q11), anonymize trước khi commit.
14. CLI `ewcp run`.
15. Pinning tests bổ sung theo invariant-tester §5: hash-sensitivity,
    grant-workrun binding, flaky locking test → dùng `threading.Event`.
16. `tenant_id` field explicit trên `TaskRequest` (Q4) — partition key
    cho locks/grants/audit; design cùng persistence item 9.

### Hậu M-0.5

17. Spec spike khi có decision phụ thuộc (S5→G2, S3→G3, S6→routing, S4,
    S7, S2 educational) — xem bảng spike trong strategy.
18. **S8 spike** (council2, ~1 session): tạo Zalo bot thật → send/recv
    .xlsx → verify OA `user_send_file` webhook + OA file-send limits →
    chốt kênh notify (Bot DM vs OA/ZNS vs chỉ email).
19. **Concierge A/B** (founder-executable): 1 kỳ recon qua email
    attachment, 1 kỳ qua chat — đo artifact-open + correction-return;
    falsifier cho channel bet.
20. M-1: FastAPI intake + spec 001 đầy đủ + correction capture +
    `DataExportPolicy` seam (telemetry egress có consent per tenant,
    anonymized — Q5) + HumanDecision deliverers in-app + email
    (Q6, **không Slack**). **Email là file-ingest chính** (council2).
    Zalo Bot DM notify optional — thin adapter ~500-800 LoC sau S8;
    KHÔNG qua OpenClaw (atlas DEFERRED).

Done 2026-10-01: EVIDENCE_MAP cập nhật — lab PRs #46–51 merged vào `dev`
(Q1), citations resolve thật. Items 1–8, 10–11, 15–16 (kernel hardening)
→ PR #3. Items 9, 12, 13, 14 → PR #4 (persistence SqliteStore+FileCAS,
evidence tiers wired, spec 001 + synthetic fixtures, `ewcp` CLI).
M-0.5 hoàn tất; còn lại chỉ items 17+ (hậu M-0.5, gated).

Done 2026-10-06: M-EA3 model governance (kernel side) — `ModelBroker`
(`runtime/model_broker.py`) mint virtual key opaque per WorkRun →
`LLMGateway` + `BudgetGuard` $-cap (`budget_usd`, reserve est+max_out
trước call, deny khi chạm cap, guard re-seed spent từ durable ledger);
`GeminiClient` nâng lên full chat surface (systemInstruction,
functionCall/functionResponse, toolConfig, thoughtSignature echo +
DUMMY patch cho active loop — verified live trên gemini-3.1-flash-lite);
`SpendEntry.virtual_key` + ledger migration; executor mint key mỗi
attempt truyền `turn(virtual_key=)`; `_run_view.spend{tokens,usd,calls,
cap_usd?}`; `FoundationConfig` += `budget_usd`(2.0)/`max_output_tokens`
(8192) env `EWCP_FOUNDATION_{BUDGET_USD,MAX_OUTPUT_TOKENS}`. Cap chỉ bite
khi `token_usd_per_mtok>0` có giá (đúng spec: 0 = ghi tokens không giá).
Còn lại trên fork: `GovernedChatModel` adapter + key inject vào
configurable + governed profile config.yaml.

Done 2026-10-06: M-EA1 kernel side (spec 005) — outcome `general` lane
(registry guard + `_require_outcome`), `FoundationPort` seam +
`FoundationAgentExecutor` (plan/execute phases, limits fail-closed),
`AcceptanceContract` + `contract_approval` decision + `approve_contract`
action (ADR 0004 — extension có chủ đích của closed vocabulary),
checks engine 6 validators, file-protocol workspace + `TaskState`,
`CapabilityCatalog` materialize, sandbox modules (netns deny-all probe +
env whitelist + `ewcp-exec.sh` + `EwcpSandboxProvider` cho product env),
app fallback + `supply_inputs`/`decide()`/`_run_view` wiring.
Còn lại trên fork (worker khác): `DeerFlowPortImpl` + `sandbox.use` config
+ fixture demo AC9. Gap đã ghi trong PR: không $-cap (invariant 7).

Done 2026-10-06: M-EA2 governed invoke — `invoke_capability` mở thành
execution thật. `foundation/invoke.py` (`CapabilityInvoker`): envelope →
TaskRequest GOVERNED_OUTCOME → cùng path governed của /tasks in-process
(`_invoke_run_governed` = `_sync_execute` + summary + post-run decisions,
không HTTP); staged inputs từ workspace parent qua `ws.resolve` confine,
honor `InputReq.slot_name`; dedup `sha256(cap+canonical payload)` per
parent run (records kernel-owned trong `task.context["general"]
["invocations"]` — poll/retry không dup, FAILED/CANCELLED/stale-RECEIVED
→ respawn + `superseded` audit) + claim store-level
`sha256(parent,cap,seq,payload)`. Inbox `{capability,status,run_view,
manifest_hash?,deliverable_refs}` — pending (candidate/awaiting/decision)
= escalation qua `ask_human`; deliverable refs stage bytes thật vào
`workspace/invoke/<sub-wid>/`. `pack_checks_pass` unreserved: validator
đo store (VERIFIED+manifest), evidence_hash = manifest_hash — trust rule
giữ: seal sub-run không promote artifact parent (test: parent seal khi
sub còn candidate → 422). Thiếu scope `(invoke,capability)` → deny
fail-closed trước spawn/stage. Kill criterion pass — không leak.

## Quy tắc queue

- Không đụng items DEFERRED trong atlas (`03_DECISION_ATLAS.md`) — chúng
  được pull bởi trigger, không được build sớm.
- Founder decisions (SYNTHESIS §5) chặn item tương ứng — nếu item bị chặn,
  ghi trong PR và chuyển item khác, không tự quyết.
