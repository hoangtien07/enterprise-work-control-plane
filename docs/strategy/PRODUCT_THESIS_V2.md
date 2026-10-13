# Product Thesis V2 — Enterprise AI Workspace

Status: **proposed — pending founder review** (WS0, 2026-10-13). Supersedes
`REBUILD_THESIS_V1.md` **ở tầng product framing**; mọi invariant và governed
mechanism của v1 được **giữ nguyên verbatim** (§4).

## 1. Thesis một câu (V2)

EWCP là **Enterprise AI Workspace**:
**user intent → enterprise context → genuinely useful completed work.**

- **Workspace = default product.** Người dùng giao việc tự do (chat →
  general-agent execution); workspace nắm enterprise context (tenant,
  resource, policy, cost) và trả về việc hoàn thành có ích.
- **Governed lane = protected lane bên trong workspace.** Outcome packs,
  AcceptanceContract, VerificationManifest, Capability Gateway áp dụng khi
  task *elected* vào governed mode (workflow/outcome pack, governed ERP
  write, contract-approved run) — không phải ceremony mặc định trên mọi
  query.
- **VerificationManifest KHÔNG phải value prop mặc định** và KHÔNG phải
  completion requirement cho ordinary general-agent task. Nó là trust
  primitive + completion proof **của governed lane**.

Canonical goal đã ghi sẵn ở `docs/program/MASTER_EXECUTION_PLAN.md:13`:
"self-hostable, cost-controlled, Claude-like enterprise AI workspace that
solves genuinely new general tasks…". V2 chỉ **đưa framing đó lên làm
product thesis** và thu hẹp claim verification-first còn sót lại ở các
doc cũ (§5).

## 2. Hai lane của product

| | Workspace lane (DEFAULT) | Governed lane (PROTECTED) |
|---|---|---|
| Entry | Chat/general-agent trên DeerFlow | Outcome pack hoặc task elected governed (contract approval, governed write) |
| TaskMode | `EXPLORATORY` (và native execution không tạo WorkRun) | `GOVERNED_WORKFLOW` / `GOVERNED_OUTCOME` (+ kernel `general` WorkRun chạy theo elected contract — spec 005/ADR 0004) |
| Closure | ExecutionReceipt/EvidenceBundle + acceptance signal (reaction, undeliverable, gate void rung, CpAO-inputs) | VerificationManifest (GOVERNED_OUTCOME) hoặc contract-checks seal không human-approval (GOVERNED_WORKFLOW — Q-W3.2) |
| Gate | Capability admission lúc điều phối; semantics manifest-off per design (`COST_ATTRIBUTION_PLAN.md:40-43`) | Contract → checks → seal/verify per ADR 0001-0007 |
| Value claim | Genuinely useful completed work | Verified outcome có bằng chứng |

Mapping này đã tồn tại trong code/decision (Q-W3.2 mode→gate,
`DECISIONS_2026-10.md:253-255`; GP-01 `MASTER_EXECUTION_PLAN.md:34`;
invariant 1 + atlas FROZEN `03_DECISION_ATLAS.md:19`). V2 **không mở
ontology mới** — chỉ lật mặc định: lane được bảo vệ là phần bên trong,
không phải toàn bộ product.

## 3. 3 prohibited regressions (regression bị cấm)

1. **Không force governed ceremony lên task thường.** Pack, acceptance
   contract, approval, hay seal trên một exploratory query bình thường là
   regression (GP-01; BELIEF-009 "governance không được thành ceremony trên
   exploratory work"; non-goal "blanket mandatory governance on every chat
   message" `MASTER_EXECUTION_PLAN.md:41`).
2. **Không nới governed lane.** Verification, capability authorization,
   tenant isolation, budgets, security controls giữ nguyên — founder
   directive verbatim. Sửa scope invariant 3 chỉ qua ADR (0008), không
   qua edit mờ.
3. **Không evidence laundering.** Workspace-lane close = UNVERIFIED/
   CANDIDATE semantics — không gọi là "verified", không gắn manifest hở;
   claim verified chỉ khi VerificationManifest thật (invariant 3 scope,
   ADR 0008; CpAO verified ≠ accepted `DECISIONS_2026-10.md` Batch 11;
   trap `04_TRAPS.md` T9 evidence laundering).

## 4. Invariants — giữ nguyên verbatim (PRESERVED)

10 invariant từ `AGENTS.md` giữ nguyên nguyên văn cho governed lane và
kernel; không thêm/bớt/viết lại. Invariant 3 có scope clariﬁcation qua
`docs/adr/0008-verify-end-state-scope.md` (binding cho governed close;
GENERAL/EXPLORATORY không bị force vào manifest).

> 1. **TaskRequest là root.** Outcome là một TaskMode
>    (GOVERNED_OUTCOME), không phải universal root. Exploratory task không
>    cần outcome type.
> 2. **Prevention > proof.** Mọi action đi qua Capability Gateway; không
>    grant → deny (fail-closed). Permission không bao giờ enforce ở prompt.
> 3. **Verify end-state, không tin self-report.** Attempt tự kết thúc chỉ
>    tạo *candidate completion*; WorkRun đóng chỉ qua VerificationManifest
>    (state-check đo được).
> 4. **Performance ≠ authority.** Metric (pass^k, accuracy…) chỉ tạo
>    AutonomyRecommendation → policy/human quyết. Không auto-grant.
> 5. **Writes keyed-serialized.** Serialize theo conflict-key per resource,
>    không global mutex.
> 6. **Model output là lựa chọn, không phải code.** Output LLM = lựa chọn
>    trong tập đã index hoặc JSON conform schema cứng — không bao giờ thành
>    code/SQL/selector/path được thực thi.
> 7. **LLM qua gateway.** Mọi call model trả phí qua LLM gateway với
>    virtual-key theo WorkRun + budget cap; không gọi SDK provider trực tiếp.
> 8. **Abstraction pulled, not pushed.** Interface nặng (FoundationPort…) chỉ
>    tồn tại sau ≥1 implementation thật; seam nhẹ (enum/dispatch) ngày-1 là
>    đủ. Không chọn substrate trước gate evidence.
> 9. **Không sửa test/validator/fixture để CI pass.** Nghi test sai → dừng,
>    nêu trong PR.
> 10. **Thay đổi cần ADR** chỉ cho: ontology root (TaskRequest/TaskMode),
>     schema VerificationManifest, Capability Gateway contract,
>     ExecutionStrategy seam. Thay đổi khác ghi PR description.

## 5. Conflict-resolution table — audit verification-first claims

Legend: **keep-as-invariant** = claim đúng nguyên văn, giữ nguyên;
**scope-restrict** = claim đúng nhưng chỉ cho governed lane, ngừng là
product-level promise; **supersede** = claim product-level bị V2 thay;
**historical** = doc point-in-time, không còn binding.

| # | Old claim | Vị trí | Resolution | Lý do / bằng chứng |
|---|---|---|---|---|
| C1 | "execution agent cho nghiệp vụ doanh nghiệp với governed outcomes" là định nghĩa product | `AGENTS.md` (intro, L3-4) | **scope-restrict** | Governed outcomes = protected lane; product = workspace. Master plan goal `MASTER_EXECUTION_PLAN.md:13` đã là workspace. |
| C2 | "routing theo $/verified-outcome" là constraint product | `AGENTS.md:23` | **scope-restrict** | Metric nền của governed lane (M16). Workspace measure = cost per accepted useful work (CpAO split verified/accepted, Batch 11). Constraint verbatim "multi-provider tối ưu chi phí" vẫn giữ. |
| C3 | "WorkRun đóng chỉ qua VerificationManifest" | `AGENTS.md:35` (invariant 3) | **keep-as-invariant + scope qua ADR 0008** | Binding cho governed close; EXPLORATORY/native general-lane không bị force manifest. Không đổi chữ invariant — scope ghi ở ADR. |
| C4 | Thesis one-liner v1 chuỗi kết thúc bằng "verified outcome có bằng chứng" | `REBUILD_THESIS_V1.md:11-14` | **supersede** | V2: chuỗi là intent → context → completed work; verified outcome = endpoint của governed lane thôi. |
| C5 | "VerificationManifest không universal; capability của GOVERNED_OUTCOME" | `REBUILD_THESIS_V1.md:28-31` | **keep-as-invariant** | Đã đúng — V2 mở rộng cùng hướng: default lane nằm dưới manifest tier. |
| C6 | Moat list gồm "$/verified-outcome economics" như product moat | `REBUILD_THESIS_V1.md:74-76` (principle 11) | **scope-restrict** | Moat governed lane. V2 product moat = completed-useful-work trên enterprise context + governed trust (mục moat mở cho founder — §7). |
| C7 | Non-goal "No-code outcome builder / Studio trước V1" | `REBUILD_THESIS_V1.md:80-86` | **partially supersede** | App-spawning vẫn non-goal; "studio" đã reframe = governed pack surface (Q-W2.2). Không xóa — đánh dấu. |
| C8 | "execution agent… 'Devin for business'… governed outcomes đo được" là context | `DEVELOPMENT_STRATEGY.md:9-12` | **supersede (context)** | Banner trên đầu file trỏ V2; nội dung kernel/governed giữ làm lane history. |
| C9 | Strategy tối ưu "$/verified-outcome (M16)" | `DEVELOPMENT_STRATEGY.md:18` | **scope-restrict** | Như C2. |
| C10 | "EWCP = Enterprise AI Work Platform… Moat = outcome third-party-verifiable" | `HANDOFF_2026-10-08.md:10-13` | **scope-restrict + historical** | Handoff là point-in-time [HISTORICAL]; moat claim thu hẹp về governed lane. |
| C11 | BELIEF-005 "Verify end-state, không tin self-report" | `beliefs.md` BELIEF-005 | **keep-as-invariant** | Scope governed — ADR 0008. |
| C12 | BELIEF-009 "manifest chỉ GOVERNED_OUTCOME; governance không ceremony" | `beliefs.md` BELIEF-009 | **keep-as-invariant** | Đây là nguồn gốc của V2 — governance scoped, không phủ. |
| C13 | BELIEF-010 invoice-recon là wedge duy nhất chứng minh $/verified-outcome | `beliefs.md` BELIEF-010 | **scope-restrict** | Wedge = governed-lane wedge (vẫn đúng cho lane); product wedge = workspace usefulness. Founder chưa đổi BELIEF-010 nội dung — đánh dấu, không xóa. |
| C14 | BELIEF-017 "M-0 deterministic = falsifier rẻ nhất" | `beliefs.md` BELIEF-017 | **historical** | Đúng lúc M-0 gate; vẫn dùng cho lane research, không còn là falsifier của product. |
| C15 | BELIEF-011/020/021 moat & flywheel gắn verified outcome | `beliefs.md` | **scope-restrict** | Như C6; flywheel mạnh hơn trong workspace (nhiều correction data). |
| C16 | M7 "verify end-state" / M16 "$/verified-outcome metric gốc" | `02_MENTAL_MODELS.md` M7, M15, M16 | **keep-as-invariant + scope-restrict** | M7/M15 giữ; M16 = metric gốc *của governed lane*; workspace metric tách (CpAO). |
| C17 | Atlas FROZEN: "Verify end-state" + "Evidence tiers" + "12 nguyên tắc" + "Sequencing M0→G4" | `03_DECISION_ATLAS.md:19-27` | **keep (FOUNDATIONAL) + banner** | Rows không xóa/không đổi chữ; banner + tag phân lớp. Verify row tham chiếu ADR 0008. Sequencing đánh dấu [HISTORICAL] cho V1 order — V2 sequencing = master plan. |
| C18 | Q-W4.1 thin-moat = "governed execution + verifiable artifacts (1 trục)" | `DECISIONS_2026-10.md` Batch W4 | **scope-restrict** | Thin-moat governed lane; V2 moat rộng hơn — §7 founder item. |
| C19 | Q-W3.2 mode→gate (GOVERNED_OUTCOME 2 gate, GOVERNED_WORKFLOW contract-checks, EXPLORATORY không seal) | `DECISIONS_2026-10.md:253-255` | **keep-as-invariant** | Đã aligned V2 hoàn toàn. |
| C20 | Whitespace = "runtime acceptance + sealed evidence manifest chưa có chủ" | `01_INDUSTRY_MAP.md` (whitespace list) | **keep (lane positioning)** | Positioning governed lane giữ; V2 thêm workspace surface — không contradict. |
| C21 | "general lane chạy hẳn qua kernel WorkRun" (spec 005/ADR 0004) | `docs/specs/005`, `docs/adr/0004` | **keep** | Đó là *governed general lane* (elected contract). V2 default lane = native DeerFlow execution không tạo WorkRun — GP-01. |
| C22 | NEXT.md queue = kernel governed-lane work | `docs/NEXT.md` | **keep + banner** | Items vẫn là governed-lane hardening; banner ghi lane context. |
| C23 | DECISION_QUEUE A6-11 ("Kiểm chứng" reserved governed surfaces) | `docs/program/DECISION_QUEUE.md` | **keep** | Naming đã aligned (workspace = "Công việc"). |
| C24 | CpAO denominator = accepted governed outcomes only | `COST_ATTRIBUTION_PLAN.md:40-43` | **keep** | Đúng cho governed lane; workspace-lane usefulness metric là view riêng (future). |
| C25 | ADR 0001-0007 (seal, deliverable binding, context/status, general lane, key rotation, fingerprint, governed-write) | `docs/adr/` | **keep-as-invariant** | Toàn bộ là governed-lane contracts — bảo toàn nguyên. |
| C26 | MASTER_EXECUTION_PLAN goal/workspace framing | `MASTER_EXECUTION_PLAN.md:13,31,34,41` | **keep-as-invariant** | Đây là nguồn V2 — cited authority. |
| C27 | Q33 "general-purpose execution agent; outcome packs là fast-path" | `DECISIONS_2026-10.md:202-204` | **keep-as-invariant** | Đã là V2 trước khi có tên. |

## 6. ADR cần hay không

Rule: ADR chỉ khi đụng ontology root, VerificationManifest schema,
Capability Gateway contract, ExecutionStrategy seam (`AGENTS.md` #10,
`03_DECISION_ATLAS.md:60`).

| Item | Cần ADR? | Trạng thái |
|---|---|---|
| Thesis V2 / workspace-default framing | **Không** — PR description đủ | Ghi trong PR này |
| Scope của "Verify end-state" (invariant 3) | **Có** — `docs/adr/0008-verify-end-state-scope.md` | Đề xuất, pending founder review |
| Tag [FOUNDATIONAL]/[HISTORICAL]/[REPLACED] trên FROZEN rows | **Không đổi row** — banner + note, giữ nguyên chữ | Trong PR; nếu founder muốn unfreeze row "Sequencing" → ADR riêng |
| Kernel `general` WorkRun close không manifest (nếu có) | Chưa quyết — implementation question về contract schema | Flag §7 |

## 7. Cần founder ruling

1. **Moat V2**: product moat = "completed useful work + enterprise context
   + governed trust" (proposal) hay giữ thin-moat governed 1-trục
   (Q-W4.1)? Ảnh hưởng marketing/wedge wording.
2. **BELIEF-010**: invoice-recon còn là *product wedge* hay chỉ còn là
   governed-lane reference vertical?
3. **Atlas row "Sequencing (M-0 → G4)"**: giữ [HISTORICAL] hay mở ADR để
   thay bằng V2 stage map? (Rule atlas: đổi FROZEN cần ADR.)
4. **General kernel WorkRun close semantics**: contract có thể khai "không
   cần manifest" không, hay manifest vẫn gắn mọi elected contract (hiện
   hành spec-005)? Ảnh hưởng schema — nếu đổi cần ADR schema-level.
