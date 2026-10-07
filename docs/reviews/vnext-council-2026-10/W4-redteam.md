# W4 — Red-team / migration-economics

Đối tượng review: `EWCP_PRODUCT_VNEXT_MIGRATION_BRIEF.md` + council doc
của reviewer (pasted-1791381104089.txt) + status quo.

Code base verify:

- Kernel: `enterprise-work-control-plane@0ec7c8f` (`src/ewcp/` ~18.6k
  LOC src + ~18.3k LOC tests; quy ước cite `kernel:<path>`)
- Product fork: `ewcp-product@ewcp/main` = `aade2ada`, base `v2.1.0`
  (`345f08be`); quy ước cite `fork:<path>`
- Upstream mirror: `ewcp-product@main` = `53df22bd` (upstream HEAD,
  unreleased); cite `upstream:<path>`

Mọi con số đo trực tiếp bằng `wc -l`/`git` trên các commit trên. Claim
không có code cite gắn [suy luận]/[giả định].

---

## 0. Evidence base — bảng số liệu hai bên đều phải chấp nhận

| Số liệu | Giá trị đo được | Nguồn |
|---|---|---|
| `UPSTREAM_TOUCH` | **4/8 file** (sidebar item + 3 proxy-timeout workaround) | `fork:UPSTREAM_TOUCH.md` |
| Glue fork-side production | **4,168 LOC** (py 971 + tsx 3,197) | `extensions/ewcp-packs/ewcp_packs/` (971), `frontend/src/ewcp/` (3,197) |
| Glue tests | 889 py + 2,134 tsx | cùng tree |
| ewcp/main ahead/behind | **42 ahead / 519 behind** merge-base `769589e8` (= `v2.1.0-rc0`) | `git rev-list` |
| Kernel `src/ewcp` | **18,596 LOC** (kernel 3,831; outcomes 8,232; api 3,454; foundation 1,677; mcp 606; checks 472; capability 324; runtime + workspace + sandbox còn lại) | `find src/ewcp -name '*.py' \| wc -l` |
| Kernel tests | **18,280 LOC** | `tests/` |
| Domain packs | 4 pack: invoice_recon 2,378; three_way_match 2,491; congno_doi_chieu 1,854; dossier_check 1,509 | `src/ewcp/outcomes/*` |
| Tag mới nhất của upstream | **v2.1.0** — không có release nào sau đó | `git ls-remote --tags` |
| `AgentRuns` extension API | **chỉ tồn tại trên main** (PR #6190 `beaae220`), KHÔNG có trong v2.1.0 | `upstream:backend/packages/extension-api/deerflow_extension_api/agent_runs.py:30-82`; `git show 345f08be:backend/docs/extension-agent-runs.md` → không tồn tại |
| Intake general lane | **đã async** từ PR kernel #84 (2026-10-06 09:50) — POST `/tasks` persist RUNNING + background thread | `kernel:src/ewcp/api/app.py:34-37,2536-2543`; nginx 660s touch đặt 08:58 **trước** khi fix thật land |
| Human gate bắt buộc / governed general run | **tối thiểu 2**: `contract_approval` trước execute + `approval` trước seal | `kernel:src/ewcp/foundation/executor.py:506-523`; `kernel:src/ewcp/checks/engine.py:300-311` + `src/ewcp/foundation/spec.py:37` |

---

## Phần 1 — Tấn công brief vNext

### Attack 1.1 — Bảng scoring tự chấm: effort 9/10 cho vNext nghịch với chính estimate của họ

Bảng chấm 4 chiến lược (merge→refactor 6/5/6/10 ❌; refactor→sync
4/3/6/10 ❌; **vNext-from-main 9/9/9/7 ✅**; new-repo 5/10/9/2 ❌) có 3
lỗi:

1. **Không có scale definition.** "Dev effort 9/10" cho vNext trong khi
   "merge main vào ewcp/main" chỉ 6/10 — nhưng merge là việc *bounded*
   (4 file upstream-touch; conflict ngoài bảng = boxing leak → stop),
   còn vNext là việc *unbounded* (product model + artifact lifecycle +
   grants + verify port + UI rehome + bundle). Nếu trục là "effort
   thấp = điểm cao" thì thứ tự đảo ngược. [suy luận — thang điểm không
   định nghĩa nên không thể falsify; đây chính là điểm yếu]
2. **Effort của vNext bị undercount.** Roadmap stage 0–12 của họ gồm:
   freeze+tag (rẻ), product model (ExecutionRun/Artifact/VerificationRun/
   CapabilityGrant — mới hoàn toàn, không có code để port, chỉ có
   "concept"), thin adapter (rẻ nếu `AgentRuns` đủ — xem 1.3), verify
   port, artifact lifecycle, UI rehome vào upstream workspace (đụng
   `frontend/src/` dày đặc — UPSTREAM_TOUCH budget 8 sẽ bị thổi),
   grant/policy layer, budget port, bundle đầu tiên. Estimate độc lập
   của tôi: **8–13 sessions** để đạt parity với những gì `ewcp/main`
   đang có hôm nay, **chưa kể** port 4 pack domain (stage 10 chỉ nói
   "first capability bundle"). [giả định — estimate từ đọc code,
   calibrate theo velocity M-EA0..EA6]
3. **Option space thiếu chính đối thủ.** Bảng không có hàng
   "fix-in-place / graduate the lane" — lựa chọn rẻ nhất để đạt đúng
   mục tiêu "maximize solver capability" (xem §2.1). Một scoring table
   mà lựa chọn rẻ nhất không xuất hiện là advocacy, không phải
   evaluation.

### Attack 1.2 — "5.5k LOC không đáng giữ" — đúng con số, sai metric

- Con số của họ đếm sai ~30%: production glue thực là **4,168 LOC**
  (971 py + 3,197 tsx), không phải ~5.5k. Order-of-magnitude đúng —
  nhưng sự lệch cho thấy con số được chọn để làm argument chứ không
  phải đo.
- Quan trọng hơn: **LOC là sai metric.** Giá trị của `ewcp/main` +
  kernel không nằm ở dòng code mà ở:
  - Semantics đã settle qua council: contract-approval fail-closed,
    `declare_done` là completion signal duy nhất, supersede-stale
    decisions, idempotency-key intake, kill-honesty reconciliation
    (`kernel:src/ewcp/api/app.py:38-40`), `on_crash="interrupt"` cho
    general lane (`kernel:src/ewcp/foundation/spec.py:71-74`). Mỗi cái
    là một bug đã trả học phí — vNext sẽ phải học lại hoặc port lại.
  - 18.3k LOC tests + wire-contract tests (pane↔kernel) — tài sản
    regression, không đếm trong 5.5k.
  - `docs/brain` + 5 spec + 5 ADR + fixture ẩn danh thật — knowledge
    moat, không phụ thuộc repo nào sống.
  - **Kernel 18.6k LOC không hề nằm trong con số 5.5k** — brief nói
    "drop kernel as execution authority" nhưng không nói kernel repo
    đi đâu: verification primitives + packs + seal phải có nhà. Đây là
    khoản chi phí ẩn lớn nhất của brief (xem 1.5).

### Attack 1.3 — Moat check: kernel thu về "thin adapter + verification" = moat còn đúng 1 lớp

Đếm những gì **sống sót** trong vNext theo đúng text của brief:

| IP hiện tại | Số phận vNext | Chứng cứ |
|---|---|---|
| Sealed manifest + `/verify` | Sống — thành VerificationRun/Finding + seal ideas | brief §Verification, KEEP list |
| VerificationManifest concept | Sống như *concept*, implementation viết lại | brief KEEP |
| `UnverifiedBadge`, manifest UI | Sống, re-home | brief KEEP |
| Model budget/broker | Sống như *idea*, rewrite | brief KEEP/rewrite |
| **Governed intake (contract trước khi chạy)** | **Chết** — thành "approval only when required" | brief DROP governed lane + flow mới "Review/Approval only when required" |
| **Packs = fast-path deterministic** | **Chết** — thành capability bundles (skills+tools+validators+templates) | brief DROP packs-as-pipelines |
| Filesystem protocol, dual lanes, x-ewcp-api-key, hash-verify | Chết (đúng — debt) | brief DROP |

Hai cái chết quan trọng nhất không phải debt mà là **thesis**:

- **"Governed outcome = fast-path"** là khác biệt cốt lõi với
  yet-another-agent-platform: task quen thuộc chạy deterministic
  pipeline (cùng input → cùng output, verifier-friendly, rẻ), agent
  chỉ là fallback. Brief đảo ngược: agent-first, verify sau. Với đối
  chiếu công nợ/3-way-match kiểu Việt Nam, độ chính xác deterministic
  *là* sản phẩm — bỏ pipeline để agent+skill làm lại từng lần là đánh
  đổi auditability lấy flexibility mà khách enterprise không hỏi.
  [suy luận — nhưng đây là reading trung thực của KEEP/DROP list]
- **Contract trước execution** (`propose_contract` → human approve →
  execute) là cơ chế duy nhất biến "acceptance criteria" thành điều
  *đàm phán trước khi tiêu token*. "Review/Approval only when
  required" = nó thành opt-in policy mà đa số user sẽ bỏ qua →
  differentiation mất trong UX mặc định.

Brief có bảo toàn "governed outcome = fast-path" không? **Không — nó
giết thesis đó và thay bằng "verified workspace"**. Có thể đó là đúng
về mặt chiến lược, nhưng brief/reviewer phải nói thẳng đây là *đổi
thesis*, không phải "port IP tốt".

### Attack 1.4 — Solver Lab đo sai biến

Brief đặt Solver Lab trước mọi custom solver work — hướng đúng cho câu
hỏi *capability*. Nhưng evals đo `verified task success`, `$/verified
outcome`, `tokens/success` — tức đo **solver**, không đo câu hỏi quyết
định migration: *"governance layer có đáng giữ không, và giữ ở đâu?"*

- Bake-off DeerFlow vs Codex/OpenHands/Strands/TrueForge trả lời
  "harness nào giải task tốt" — không trả lời "doanh nghiệp trả tiền
  cho verified outcome hay cho agent giỏi".
- Nếu eval ra DeerFlow thua → brief đã commit rebuild trên DeerFlow
  rồi, bake-off đến stage 11–12 *sau khi* cả product model đã dựng →
  sunk-cost trap ngay trong roadmap của chính họ. Solver Lab nên là
  stage 0.5 trước cả freeze-decision, và corpus phải chứa câu hỏi
  governance (run nào cần contract? verify rate? intervention rate?)
  chứ không chỉ task-success. [suy luận]

### Attack 1.5 — Ba khoản chi phí roadmap không nêu

1. **vNext-from-`main` = build trên code chưa release.** `main` mirror
   là upstream HEAD, 519 commit sau v2.1.0, không có tag. Chính policy
   của repo (`fork:docs/ewcp/UPSTREAM_SYNC.md`: "Track tags, not
   main… never a moving branch") cấm điều này. Reviewer không nhận ra
   mình đang đề xuất phá chính pin discipline mà họ khen "A-". Công
   bằng mà nói: `AgentRuns` API chỉ có post-v2.1.0 → *có lý do* để đi
   trước tag — nhưng brief phải nói thẳng "amend pin policy: vNext
   theo tip vì cần #6190" thay vì ngầm đổi. Và khi sync tiếp, vNext sẽ
   phải tự định nghĩa lại cadence (tip-merge mỗi tag? cherry-pick?).
2. **Data/contract migration cho người dùng hiện có**: `runs.db`
   tenants, quy ước `x-ewcp-api-key`, và **verify permalink đã phát
   hành** — đổi hash-as-capability sang signed-share-token (đúng về
   security) phá vỡ mọi link đã gửi cho bên thứ ba. Cần legacy-verify
   redirect hoặc chấp nhận break — roadmap không nhắc.
3. **Pack→bundle port**: 8,232 LOC deterministic ingest/match/export
   không tự biến thành "skills+validators+templates". Ingest/match
   logic (VD: `invoice_recon/recon/match.py`, `three_way_match/match`)
   là rule-based đúng chuẩn kế toán — đưa nó vào "skill" nghĩa là viết
   lại spec + test lại từng rule + chứng minh equivalence. Stage 10
   chỉ nói "first bundle". 3 pack còn lại không được estimate.

---

## Phần 2 — Tấn công status quo

### Attack 2.1 — Capability debt là thật, nhưng phần lớn là design debt, không phải invariant

Lane profile tắt trong ~35 dòng (`fork:extensions/ewcp-packs/ewcp_packs/foundation_port.py`):

```python
60:  EWCP_TOOL_GROUPS = ("file:read", "file:write", "bash")
63:  _DISABLED_BUILTIN_TOOLS = frozenset({"ask_clarification", "view_image"})
150: include_mcp=False
152: subagent_enabled=False        # "never widen to the caller's flag"
160: cfg["configurable"]["max_total_subagents"] = 0
127-128: disable_clarification / non_interactive stamp vào runtime.context
184: memory_enabled: false          # trong agent config yaml
```

và `kernel:src/ewcp/foundation/port.py:72` `net_mode="deny_all"`
default (M-EA5 đã thêm allowlist mode).

**Phân loại cố ý vs lỗi:**

| OFF | Invariant đòi hỏi? | Phán quyết |
|---|---|---|
| Clarification tool | Không — kernel tự có `ask_human` envelope → HumanDecision; tắt upstream tool rồi tái tạo mailbox-style là *workaround*, không phải invariant | **Design bug** — upstream có structured form; pane phải invent lại |
| Subagents | Không — subagent chạy dưới cùng grant/virtual key không vi phạm invariant nào (prevention ở capability boundary, không phải ở topology) | **Design bug** — `spec §9` chọn, không có lý do invariant |
| MCP | Không — `CapabilityEntry.kind` đã có `"mcp"` (`kernel:src/ewcp/capability/registry.py:21`), registry đã chờ | **Design bug** — chưa wire grammar cho MCP resource scopes |
| Memory | Không | **Design bug** — per-run amnesia ép agent viết `state.json` tay |
| view_image | Không | Minor |
| Network deny_all | **Có** — founder constraint "data lưu tại doanh nghiệp" (AGENTS.md) | Cố ý, đúng — nhưng egress-allowlist seam đã có |
| Contract approval + declare_done | **Có** — invariants 2/3 | Cố ý, đúng — đây là moat |
| Không streaming run events | Không | **Design bug** — pane phải `setInterval` poll (`fork:frontend/src/ewcp/components/task-thread.tsx:147`) trong khi upstream có SSE |

**Kết luận trung lập:** reviewer nói "agent bị cố tình làm yếu" là đúng
ở kết quả, nhưng sai ở chẩn đoán — không phải thesis governance đòi
tắt capability, mà là *lane profile* cụ thể chọn thế. Gỡ 6 trong 8 cái
OFF không đụng invariant nào — đây chính là cơ sở mạnh nhất cho
fix-in-place.

### Attack 2.2 — Over-governance: tối thiểu 2 human round-trip mỗi governed run

- `contract_approval`: fail-closed trước execute — agent không đề xuất
  được thì kernel auto-draft rồi vẫn đứng chờ human
  (`kernel:src/ewcp/foundation/executor.py:337-343,506-523`).
- `human_approval`: required check trong mọi general spec
  (`kernel:src/ewcp/foundation/spec.py:37`: `required = [...] +
  ["acceptance_contract_bound", "human_approval"]`); seal FAIL khi
  không có decision `kind="approval"`, `answer="approve"`
  (`kernel:src/ewcp/checks/engine.py:300-311`).

Tức **governance là all-or-nothing**: không có đường zero-touch cho
run đủ-tin-cậy, dù invariant 4 hứa AutonomyRecommendation → policy
relax gate. Dial đó hiện *không có enforcement path* — policy không
thể nới 2 gate trên vì chúng hard-coded trong spec + executor. Đây là
defect nghiêm trọng nhất của status quo với tư cách "execution agent":
agent không bao giờ được tự chủ kể cả khi evidence cho phép. Reviewer
bên brief không bắt được điểm này vì họ không đọc `checks/engine.py`
— họ chỉ nhìn UX 2 pane.

### Attack 2.3 — Fork burden: rẻ hơn cả hai phía tưởng, nhưng pin đang chặn API cần thiết

- UPSTREAM_TOUCH đếm **4/8**, và 3 trong 4 (nginx x2 + next.config
  proxyTimeout, đặt 2026-10-06 08:58) là workaround cho sync-intake —
  kernel PR #84 land async intake lúc 09:50 cùng ngày. Rất có thể 3
  touch đó **đã vestigial** → fork touch thật ≈ **1 file** (sidebar nav
  item). [cần verify trên deploy hiện tại — nếu POST /tasks giờ trả
  ngay, nên revert 3 touch để UPSTREAM_TOUCH = 1/8]
- Reviewer nói "tiết kiệm hơn merge 519 commit" là **strawman**: policy
  hiện hành không bao giờ merge unreleased main — sync cost thật = 1
  PR/tag theo checklist `UPSTREAM_SYNC.md`, conflict chỉ trong bảng
  touch. Burden hàng tháng ≈ gần-0 khi upstream không release tag mới.
- **Nhưng** chi phí thật của pin là ngược chiều: `AgentRuns` protocol
  (`create_thread/start/resume/get_state/wait/cancel`) chỉ có trên
  post-v2.1.0 (`upstream:backend/packages/extension-api/deerflow_extension_api/agent_runs.py:30-82`,
  PR #6190). `DeerFlowClient.stream()` trên v2.1.0 không có interrupt/
  resume/run-handle → FoundationPort buộc phải quấn private internals:
  override `_get_tools`, `_get_runnable_config`, stamp
  `runtime.context` keys — docstring của chính nó thừa nhận phải
  reverse-engineer `client.py:85-95,944-957`. **Fork "rẻ" vì nó trả giá
  bằng capability starvation, không chỉ nhờ boxing.**
- Câu hỏi lock-in "AI đổi API thì ai port": thực tế nghiêng *về phía
  brief* — `AgentRuns` là public versioned contract (extension-api
  `api="0.2.0"`), compat burden thuộc upstream cho mọi extension
  author; còn quan hệ hiện tại là private-seam coupling, mỗi sync là
  re-verify tay các internal assumption. 6 hàm thin-adapter trên
  public contract rẻ hơn duy trì 394 LOC private-seam wrapper.

### Attack 2.4 — Kernel execution-authority còn residue lớn

- `kernel:src/ewcp/api/app.py` = **3,454 LOC monolith** — intake,
  routing, decisions, seal, verify, schedule, metrics, demo fixtures
  cùng một file. Council đã flag (kernel-council cluster 3); chưa tách.
- Hash-as-capability permalink: `GET /verify/{manifest_hash}` public
  cross-tenant "by design" (`kernel:src/ewcp/api/app.py:3166-3184`,
  docstring tự khai "the hash is the capability"). Unguessable ≈ ok,
  nhưng không expiry/revocation và manifest lộ filenames/checks/
  workrun ids — reviewer có lý khi đòi redesign. Counter-evidence:
  `POST /verify` vẫn cần upload bytes — permalink chỉ attest seal tồn
  tại; rủi ro là metadata disclosure + link vĩnh viễn.
- Council 2026-10 ghi M-E (grant tự mint), M-F (gateway opt-in),
  M-I (KeyedWriteLocks không nơi gọi) — NEXT.md nói "M-0.5 hoàn tất"
  nhưng item 10–11 chỉ "tối thiểu hoặc documented deferred". Phần
  residue đó vẫn là trust-boundary in-process.
- Red-team trước (`docs/reviews/exec-agent-council-2026-10/03-red-team-safety.md`)
  đã chứng minh LocalSandboxProvider không phải security boundary —
  M-EA5-A đã thêm userns+chroot fs jail + net allowlist (PR #85),
  nhưng hardening đó đi cùng lane bị cụt capability: sandbox tốt cho
  agent không được dùng tool.

---

## Phần 3 — Phương án thứ 3

Hai phương án cả hai bên đều bỏ sót. Boundary cho rõ.

### Option A — Kernel-as-capability-server (hybrid, phần lớn đã build)

**Boundary:** general lane trở thành deer-flow-native (full tools/MCP/
subagents/clarification/memory/streaming) trên `product/vnext`; kernel
**giữ nguyên vai trò governed execution** cho pack + verify, tiếp xúc
qua 2 surface **đã tồn tại**:

- `invoke_capability` envelope → governed sub-run in-process
  (`kernel:src/ewcp/foundation/invoke.py` 619 LOC, M-EA2)
- EWCP-as-MCP-server shim (`kernel:src/ewcp/mcp/server.py` 606 LOC —
  `ewcp_submit_task`/`ewcp_get_run`/`ewcp_verify`, fail-closed
  caller-scoped)

Tức: agent chính của vNext gọi kernel như *một capability*, không bị
kernel gọi như *một worker*. `ExecutionRun != thread` đúng ngay trên
surface này vì MCP tool-call vốn không phải thread.

Cần thêm (chưa có): AgentRuns adapter 6 hàm (~300-400 LOC, public
contract #6190 — chỉ có post-v2.1.0), ExecutionRun/ArtifactVersion
model mỏng, verification UI re-home, `CapabilityGrant` gate trước
`ewcp_submit_task`-class calls (egress = privileged boundary).

**Effort:** ~4–6 sessions (adapter 0.5–1; product model 1; UI rehome
1–1.5; grant boundary 1; solver lab + baseline 1; bundle đầu 1).
**Risk:** kernel repo sống tiếp với tư cách capability/verification
service — phải chọn in-process mount (giữ) hay sidecar (deploy nặng
hơn nhưng cô lập hơn); dual-runtime cognitive overhead. **Moat
preserved:** packs deterministic + seal + contract flow — đúng
"governed = fast-path". **Migrate cost:** runs.db giữ nguyên (kernel
vẫn là authority cho governed runs); verify permalink chỉ cần bọc
policy, không break.

### Option B — Fix-in-place / graduate the lane

**Boundary:** giữ nguyên kernel-as-authority và `ewcp/main`; gỡ đúng 6
capability OFF ở §2.1 mà invariants không đòi:

1. `EWCP_TOOL_GROUPS`/`include_mcp`/`subagent_enabled` → policy-driven
   từ grant scopes (CapabilityGateway đã có `check()`; thêm scope
   class `("invoke","mcp:<server>")`, `("spawn","subagent")`).
2. Virtual-key propagation vào subagent/tool model calls —
   `ewcp_model_key` đã đi qua `configurable`; subagent runnable cần
   cùng config channel. [giả định — cần verify LangGraph subagent
   kế thừa configurable; nếu không, GovernedChatModel đã resolve qua
   `ensure_config()` nên khả năng cao chỉ là plumbing]
3. Clarification: map upstream `ask_clarification` structured form →
   `HumanDecision` kind hiện có (option_choice/missing_input) thay vì
   tắt tool — inbox/outbox vẫn làm durable wait, nhưng user thấy form
   native.
4. Graduate governance: contract-approval + human_approval thành
   *policy theo TaskMode* (GOVERNED_OUTCOME giữ cả 2; chế độ thấp hơn
   giảm còn seal-only hoặc audit-only) — đây chính là enforcement path
   cho invariant 4 đang thiếu.
5. SSE run-view cho pane (thay `setInterval` poll); interrupt/resume
   qua run handles khi pin lên >v2.1.0.

**Effort:** ~3–5 sessions (mở lane + policy ~1.5; clarification map
~1; graduation ~0.5–1; SSE ~0.5). **Risk:** capability surface mới
kéo theo policy surface mới (egress cho MCP tool, grant grammar) —
phần khó không phải mở tool mà là govern nó; và giữ luôn architecture
debt §2.4 (app.py monolith, fs protocol, hash-auth — vẫn phải sửa,
không được sửa). **Moat preserved:** toàn bộ. **Migrate cost:** ~0.

### Option C (tham chiếu) — vNext nguyên bản theo brief

Kernel → thin adapter + verification + product model; drop packs/
protocol/lanes/identity; solver lab trước. Effort ~8–13 sessions tới
parity + chi phí ẩn §1.5; moat = verification-only.

### Bảng trade-off

| | A — kernel-as-capability-server | B — fix-in-place | C — vNext brief |
|---|---|---|---|
| Effort tới "agent đủ capability" | 4–6 sess | **3–5 sess** | 8–13 sess + chi phí ẩn |
| Capability gain | Full vanilla + governed packs callable | Full vanilla, governance giữ | Full vanilla |
| Moat preserved | **Cao** — packs+seal+contract sống, agent layer dùng upstream | Cao nhất | **Thấp** — chỉ còn verification |
| Upstream coupling | Public extension contract (#6190) | Private seams (giữ debt) | Public contract |
| Architecture debt | Kernel sống → debt nằm trong kernel boundary, không lan | Debt giữ nguyên, phải trả riêng | Trả sạch nhưng trả giá rebuild |
| Revert cost | Trung bình (kernel vẫn chạy như cũ) | ~0 | Cao (ontology mới + data) |
| Policy-sync burden | Tag cadence giữ được; vNext pin cần amend như C | Không đổi | Phải định nghĩa lại (tip vs tag) |
| Trả lời câu hỏi solver | Có — solver lab chạy trên vanilla lane | Có — nhưng governed lane nhiễu baseline | Có |

---

## "Nếu brief đúng hết thì mất gì" — moat-loss thẳng

Giả sử vNext ship đúng roadmap, mọi benchmark đẹp:

- Founder còn **một workspace có verifier**. Mất: đường đối chiếu
  deterministic mà cùng input → cùng output → cùng seal, tức thứ duy
  nhất một kế toán trưởng VN có thể ký vào mà không cần tin model.
  Agent+skill làm đối chiếu sẽ *thường* đúng — "thường" với kế toán
  là không đủ, và verify-sau-khi-agent-làm không tương đương
  pipeline-đúng-theo-cấu-trúc: verifier chỉ check được cái contract
  định nghĩa được; pack pipeline enforce correctness *bằng cấu trúc*
  của chính nó. [suy luận — đây là khác biệt bản chất giữa
  verified-agent-output và deterministic-computation]
- Mất contract-first execution như default: khách mua "agent hiểu nghiệp
  vụ và chịu trách nhiệm theo tiêu chí đã chốt" — vNext cho "agent giỏi
  + có review khi cần", tức cùng hàng với mọi agent-platform có
  approval gate.
- Mất governed intake làm wedge bán hàng: "đưa hóa đơn vào, nhận file
  đối chiếu đã seal" là demo 5 phút; "workspace + verify khi cần" là
  demo giống 50 vendor khác.
- Giữ: seal/verify (IP thật), budget broker idea, discipline fork,
  test corpus, docs/brain.
- **Net**: đổi từ "control plane cho enterprise work" thành "agent
  workspace + verifier" — moat thu hẹp còn 1 lớp, và lớp đó chưa chứng
  minh được ai trả tiền. Đó có thể là bet đúng; nhưng brief viết như
  refactor, thực chất là pivot thesis.

## Verdict

1. **Brief đúng ở chẩn đoán, sai ở liều và cách trình bày cost.**
   Kernel-as-authority ép `WorkRun=thread`/`Attempt=turn` + filesystem
   protocol + capability starvation là debt thật; `AgentRuns` chỉ có
   post-v2.1.0 là lý do thật để lên main — nhưng scoring table của họ
   là advocacy (thiếu option rẻ nhất, effort undercount, LOC làm
   metric), và "9/10 effort" cho vNext không đứng nổi đối chứng.
2. **Status quo đúng ở moat, sai ở mức siết.** Invariants không đòi
   tắt MCP/subagent/clarification — đó là lane-profile choice; 2 human
   gate bắt buộc/run giết autonomy claim của chính thesis; pin v2.1.0
   đang chặn đúng public API mà thin adapter cần.
3. **Recommend: Option A**, theo thứ tự commit evidence:
   - Ngay: Solver Lab trên vanilla DeerFlow (tán thành phần này của
     brief — đo trước khi tin bất kỳ phía nào), corpus **có câu hỏi
     governance** không chỉ task-success.
   - Track `product/vnext` cho general lane native (AgentRuns adapter,
     ExecutionRun≠thread, async intake + SSE, grants ở privileged
     boundary) — amend pin policy explicit ("vNext tracks tip until
     upstream tags ≥ #6190") thay vì ngầm phá.
   - Kernel giữ governed execution cho packs qua `invoke_capability`
     + MCP shim — **hai surface này đã tồn tại, không phải xây**;
     rewrite chỉ là re-home chúng ra sau extension boundary.
   - Port verification/seal sang product boundary, bọc permalink bằng
     signed-share-token, giữ legacy `/verify/{hash}` redirect cho link
     đã phát hành.
   - KHÔNG port packs→bundles cho tới khi solver lab chứng minh agent
     match được pack accuracy trên corpus domain — nếu không, packs
     ở lại kernel mãi, và đó là feature không phải debt.
4. Option B là fallback nếu A bị chặn bởi extension-api version
   (vNext graft yêu cầu `api` contract mà lane kernel không nhận
   được) — nó rẻ nhất nhưng giữ nguyên debt.
5. Option C (brief nguyên bản) chỉ chọn nếu founder thực sự đổi thesis
   sang "verified workspace" — và nếu đổi thesis, hãy nói là đổi
   thesis, đừng gọi là migration.
