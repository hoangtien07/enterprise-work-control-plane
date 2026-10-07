# vNext Council 2026-10 — synthesis + decision doc

Council 4 phiên (swe-2-max), đánh giá khách quan 2 claim của reviewer
("execution agent kém" + "sửa deer-flow làm hệ thống kém hơn") và
migration brief `EWCP_PRODUCT_VNEXT_MIGRATION_BRIEF.md` + doc lý giải
chi tiết của reviewer. Mọi con số dưới đây đo trên repo thật.

Reports: [W1 benchmark](W1-benchmark.md) · [W2 drift-audit](W2-drift-audit.md) ·
[W3 arch-review](W3-arch-review.md) · [W4 redteam](W4-redteam.md)

---

## 1. Phán quyết trên 2 claim của reviewer

### Claim 1 — "execution agent đang kém"

**ĐÚNG MỘT PHẦN — và "kém" nằm ở protocol edge, không phải execution
core.** (W1, đo trực tiếp 5 task, cùng model `gemini-3.1-flash-lite`)

| Metric | Vanilla upstream | Governed lane |
|---|---|---|
| Deliverable đúng nội dung | 4/5 (t2 ship số SAI 236.5M≠244.7M) | **5/5** |
| Run kết thúc sạch | 4/5 (t5 GraphRecursionError) | 3/5 verified trực tiếp |
| Tokens | 21–83k | **122–221k (4–7×)** |
| Human interventions bắt buộc | 0 | ≥2 (contract + candidate approval) |

Ba thất bại governed lane đều ở lớp protocol tự chế, không phải model
hay harness:

1. `declare_done` envelope-or-fail — agent trả text khi xong (hành vi
   hợp lệ phía vanilla) → `KernelError` → HTTP 500 → run `failed` dù
   output đúng (t2 fail 2/2). **Governance đang phạt kết quả đúng.**
2. Contract `file_exists(uploads/x)` không resolve intake prefix
   `uploads/0000-x` (t5).
3. `state.json` drop-lặng field sai-shape → agent mất ngữ cảnh tích
   lũy.

Nghịch lý cần ghi nhận: vanilla ship số sai như success yên lặng —
governed fail lớn tiếng kể cả khi đúng. Strictness là asset đúng chỗ
nhưng đang mắc sai chỗ.

### Claim 2 — "sửa repo deer-flow làm hệ thống kém hơn"

**SAI ở phát biểu nguyên văn; đúng ở scope hẹp hơn.** (W2 audit diff
thật, verify lại self-audit của reviewer)

- 0/4 file upstream-touch là degraded/disabled — delta `v2.1.0..ewcp/main`
  = 45 file, +7.865 dòng, **pure adds**. Lane thường của deer-flow
  nguyên 100% (backend upstream 0 import `ewcp`).
- Nhưng: governed lane **tự cắt** agent xuống `file:read/file:write/bash`,
  tắt MCP/subagents/clarification/view_image/memory/net — trong ~35
  dòng `foundation_port.py`. W4 verify: **6/8 cái OFF không invariant
  nào đòi** — đây là design debt, không phải governance tax.
- Và: nhánh stale 519 commit — bỏ lỡ `AgentRuns` public extension API
  (upstream PR #6190, post-v2.1.0) chính là API mà thin adapter cần.

Mọi con số reviewer tự audit (42 ahead/519 behind/45 files/4 touches)
**verify đúng 100%** — duy chỉ "~5.5k LOC production" đo lại ~4.2–4.6k
(sai ~20–30%, và LOC là sai metric: kernel 18.6k src + 18.3k test +
semantics đã settle không nằm trong đó).

## 2. Verdict trên brief: đúng ở chẩn đoán, sai ở liều — và nó là pivot, không phải migration

Brief đúng: FoundationPort/WorkRun=thread/Attempt=turn là ontology sai;
filesystem protocol, x-ewcp-api-key, hash-as-auth, 660s-sync, dual lane,
/ewcp riêng đều là debt thật; `AgentRuns` public API là lý do chính
đáng để đi lên upstream mới.

Brief sai / thiếu (W4):
- **Scoring table là advocacy**: không scale, thiếu option rẻ nhất
  (fix-in-place), effort vNext undercount — estimate độc lập 8–13
  sessions tới parity, chưa kể port 4 packs.
- **Solver Lab đo sai biến**: evals đo solver-success, không đo câu hỏi
  governance; bake-off xếp stage 11–12 *sau khi* product model đã dựng =
  sunk-cost trap.
- **vNext-from-main ngầm phá pin policy** ("track tags, not main").
  `AgentRuns` chưa nằm trong release nào — chưa community-validated;
  phải amend policy tường minh hoặc chờ tag.
- **Moat-loss**: packs→bundles giết "governed outcome = fast-path" —
  deterministic same-input→same-output→seal là thứ kế toán trưởng ký
  được mà không cần tin model. Contract-first (acceptance criteria đàm
  phán trước khi tiêu token) thành opt-in = mất wedge. Nếu founder đổi
  thesis sang "verified workspace" thì hợp lệ — nhưng phải gọi là đổi
  thesis.

## 3. Decision đề xuất: Option A+ — kernel-as-capability-server, amend brief

Hội tụ W3+W4 (W3 "migrate theo brief" thực chất cùng hình: kernel
sống làm verification/state service qua HTTP, chỉ lớp cầu nối bị thay):

```
product/vnext (từ upstream main)
  general lane = deer-flow NATIVE (full tools/MCP/subagents/memory)
  thin adapter trên public API: AgentRuns + stream_events + upload_files
  ExecutionRun ≠ thread (runtime references)
       │ invoke_capability / MCP shim (2 surface ĐÃ TỒN TẠI)
       ▼
kernel (giữ nguyên, repo hiện tại)
  governed packs = fast-path deterministic + seal + /verify
  contract-first intake
```

Lý do: moat giữ gần hết (packs+seal+contract sống dưới kernel như
capability server), general lane được full upstream capability, debt
protocol/filesystem chết tự nhiên theo lane mới. Effort ~4–6 sessions
vs 8–13 của brief nguyên bản vs 3–5 của fix-in-place.

### Ordering đề xuất

- **P0 — fix protocol-edge ngay** (~1 sess, cần dù chọn hướng nào):
  turn degrade về declare_done khi agent trả text thay vì raise;
  contract file_exists resolve prefixed intake names; state_warnings
  echo ngược cho agent; **GeminiClient log lộ `?key=` API key trong
  traceback** (finding W1 — security bug).
- **P0.5 — Solver Lab baseline** trên vanilla (đồng ý phần này của
  brief) nhưng corpus gồm governance questions + governed lane sau khi
  nới profile.
- **P1 — nới lane profile có chủ đích**: gỡ 6/8 OFF-switch qua grant
  scopes/policy (không đụng invariant); governance theo TaskMode (2
  human gate chỉ cho GOVERNED_OUTCOME) — đây là enforcement path cho
  invariant-4 autonomy dial đang thiếu.
- **P2 — product/vnext**: amend pin policy tường minh (track tip tới
  khi upstream tag ≥ #6190) HOẶC chờ tag; thin adapter; ExecutionRun
  model; async intake + SSE (giữ 660s workaround ở legacy).
- **P3 — kernel = capability server**: packs + seal + verify giữ;
  verify permalink bọc signed-share-token + legacy redirect cho link
  đã phát hành; x-ewcp-api-key → upstream auth.
- **P4 — UI rehome** /ewcp → workspace sections (ManifestCard/
  DecisionCard/VerifyView/UnverifiedBadge port nguyên).
- **KHÔNG** port packs→bundles cho tới khi solver lab chứng minh agent
  match pack accuracy trên domain corpus — nếu không, packs ở lại
  kernel mãi, và đó là feature không phải debt.

### Gate questions cho founder

- **Q42** — pin policy: chấp nhận `product/vnext` track upstream
  dev-line `main` (vì AgentRuns chưa release) hay chờ tag kế tiếp?
  Đề xuất: track tip **có chủ đích** với policy amendment ghi rõ
  lý do + revert path.
- **Q43** — thesis check: "governed outcome = fast-path" (deterministic
  packs trước, agent fallback) còn là moat muốn giữ? Nếu đổi sang
  "verified workspace" thuần → Option C (brief nguyên bản) hợp lệ
  hơn; nếu giữ → Option A+.
- **Q44** — có chạy Option B (fix-in-place, 3–5 sess) như interim để
  governed lane đủ capability ngay, trước khi vNext xong? Đề xuất:
  CÓ — P0+P1 của A+ thực chất là B.

## 4. Phần không đo được

- "Adapter nhỏ hơn ~10×": projection thiết kế chưa tồn tại [không đo
  được] — W3 estimate seam ~250–400 LOC vs bridge hiện ~3.4k, nhưng
  verification/grants/budget chỉ dời chỗ.
- Wall-time intrinsic governed vs vanilla: confounded bởi quota storm
  free-tier 15 RPM trong window đo.
- Solver-lab tournament (deer-flow vs codex/openhands/strands/
  trueforge): chưa chạy — là item P0.5.
