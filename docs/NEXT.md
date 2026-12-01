# NEXT — work queue hiện tại

> **[THESIS V2 — 2026-10-13]** Product thesis đã lật: EWCP = Enterprise
> AI Workspace (`docs/strategy/PRODUCT_THESIS_V2.md`). Queue này là
> **governed-lane/kernel hardening** — vẫn binding, nhưng Verification-
> Manifest không còn là default completion requirement cho ordinary
> tasks (ADR 0008). Workspace-lane queue chính ở
> `docs/strategy/EXEC_AGENT_ROADMAP.md` + master plan.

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

Done 2026-10-06: M-EA6 demo e2e + re-evaluation gate — arc lạnh lặp lại
trên stack thật (kernel in-process vào fork gateway + pane): intent VN
ngoài packs → general lane → contract_approval → approve → execute
(jail netns+chroot) → VERIFIED → manifest → `/verify` public PASS.
5 candidates ngoài-pack thử, 4 VERIFIED — kill criterion (≥3 fail) không
chạm: `wr-f3b18ab1996e` (m=713919d3…2510 → 4 checks), `wr-d778b599b689`
(m=367de82c…3d96, 3 checks), `wr-cf9948d5eeec` (m=91e17f35…2510,
5 checks), `wr-08af6606e8d2` injection-file run (m=3c01e07d…9c0d,
4 checks — deliverable sạch, prompt-injection trong CSV chỉ đọc làm
data row; chứng minh containment trực tiếp qua EwcpSandbox: curl RC 6/7
không DNS/route, /etc skeleton, env sạch secrets). 1 fail
`wr-28452faf05b9`: transient `ReadTimeout` trên Gemini (single-shot
60s) giết execute đồng bộ trong `decide()` → `GeminiClient.complete`
giờ retry bounded 3 attempts cho TransportError + {408,429,5xx}
(`runtime/gemini_client.py`, 4 tests). Boundary audit: `/verify` public
không leak tenant internals (chỉ manifest+seal+check details; fake hash
404, không oracle); run chưa seal không có manifest surface
(`manifest_hash: None`, endpoints 404); mọi endpoint workrun/evidence
401 khi thiếu/sai key. Docs: `docs/ops/DEMO_SCRIPT.md`. Gaps còn lại
(post-slice queue): pane không persist API key qua F5 (UX nhỏ);
`lane card` state_warnings "goal/plan item dropped" với flash-lite —
cosmetic nhưng nên audit plan-shape trước investor demo; revise
contract chạy được nhưng prompt rule "model output = lựa chọn" cần
check thêm trên revision_note (hiện đi thẳng vào plan attempt).

Done 2026-10-08: North-Star metric `/metrics/cost-per-accepted-outcome`
(spec §11/§16, roadmap A2/S2) — `metric_events` kind `"outcome"`:
`save_run_accepted` ghi event `resolution="accepted"` trong CÙNG
transaction với run VERIFIED (không thể lệch denominator/seal, dedup
per workrun_id — double-seal/resume không đếm đôi), detail mang
ledger-derived `{usd, tokens, calls, lane}` ($ từ ledger, invariant 7).
Emit ở `engine._persist` (manifest path) nên mọi seal surface (API,
cli, invoke sub-run) đếm như nhau. Endpoint trả `accepted_outcomes`,
`total_usd` (mọi ledger $ trong window — failed/open/retries vẫn là
cost thật), `productive_usd` (subset của accepted runs, ≤ total),
`cost_per_accepted_outcome` = total/accepted + `by_outcome_type`.
Store += `spend_since` (ledger join workruns — tenant partition qua
workruns, không có tenant col trên ledger).

Done 2026-10-08 (A2′ fix, issue #105): CpAO semantic correction — entry
trên mô tả semantic CŨ (seal emit "accepted"); sửa như sau. Seal emit
`resolution="verified"` trong CÙNG transaction với run VERIFIED +
manifest (`save_run_accepted` nhận `manifest=`, `_save_manifest_row`
vào chung tx — crash không thể ra VERIFIED không manifest). Acceptance
là event riêng: `POST /workruns/{id}/accept` (actor = authenticated
principal) hoặc auto-policy `auto_accept_verified` khi run VERIFIED
(`EWCP_AUTO_ACCEPT_VERIFIED`; default on khi không cấu hình tenant keys
— dev, off khi keyed). `save_outcome_accepted` fail-closed non-VERIFIED
(409), idempotent replay. Verified event detail += `cost_coverage:
["llm_gateway"]`. Migration rename legacy seal-emitted accepted →
verified (discriminator: detail có `"calls"` = seal-derived; SELECT-gated,
không chiếm write-lock khi không có gì migrate). CpAO += `verified_outcomes`
+ per-type `verified`; denominator = accepted thật. DeerFlow-lane cost
attribution: `docs/strategy/COST_ATTRIBUTION_PLAN.md`.

## Quy tắc queue

- Không đụng items DEFERRED trong atlas (`03_DECISION_ATLAS.md`) — chúng
  được pull bởi trigger, không được build sớm.
- Founder decisions (SYNTHESIS §5) chặn item tương ứng — nếu item bị chặn,
  ghi trong PR và chuyển item khác, không tự quyết.
