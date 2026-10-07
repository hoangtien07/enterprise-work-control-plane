# W2 — Upstream-drift audit: `ewcp/main` vs `main` (2026-10-07)

Audit khách quan claim của reviewer: **"việc sửa repo deer-flow làm hệ thống
kém hơn"** (claim 2 của council W2). Đối tượng: toàn bộ custom delta của
`hoangtien07/ewcp-product@ewcp/main` (tip `aade2ada`) so với upstream mirror
`main` (tip `53df22bd`, sync tới 2026-10-06).

Mọi con số dưới đây đo trên clone thật `~/repos/ewcp-product` (lệnh reproduce
kèm theo). Label: [đo] = measured trên repo, [suy luận] = inference,
[vendor] = đọc từ doc upstream tự ghi.

## Verdict tổng

**Claim 2 — "SÀI repo làm hệ thống kém hơn": MỘT PHẦN, và phần đúng không nằm
ở chỗ câu chữ gợi ý.**

- Ở tầng **file upstream**: SAI. Custom delta = 45 file, 7.865 dòng thêm,
  **0 dòng xóa**. Chỉ 4 file upstream bị sửa — đúng khớp `UPSTREAM_TOUCH.md`
  (budget 8) — và cả 4 đều thuần thêm (nav link, nginx location, dev-proxy
  timeout). Không file upstream nào mất capability. [đo]
- Ở tầng **general lane của sản phẩm**: ĐÚNG — agent governed bị cố tình cắt
  xuống còn `file:read, file:write, bash`, tắt MCP/subagents/clarification/
  view_image/memory/network. Nhưng đây là hạn chế **scoped trong extension**,
  chỉ bind vào `EwcpDeerFlowClient` của lane EWCP — lane thường của
  deer-flow (chat lead_agent) giữ nguyên 100% capability. [đo]
- **Drift thật là bị động**: 519 commit upstream sau pin `v2.1.0` chưa từng
  được sync (policy `UPSTREAM_SYNC.md` tồn tại nhưng chưa chạy lần nào) —
  sản phẩm bỏ lỡ 606 file upstream mới, gồm public `AgentRuns` extension API
  (`create_thread/start/get/wait/get_state/resume/cancel`) mà vNext cần. [đo]

## 1. Verify con số reviewer tự audit

| Reviewer claim | Đo trên repo | Verdict |
|---|---|---|
| Ahead 42 commits | `git rev-list --count 769589e8..origin/ewcp/main` = **42** | ĐÚNG |
| Behind 519 commits | `git rev-list --count 769589e8..origin/main` = **519** | ĐÚNG |
| Custom delta từ v2.1.0 = 45 files | `git diff 345f08be origin/ewcp/main --name-status` = **45** (41 A + 4 M, 0 D) | ĐÚNG |
| ~7.9k LOC thêm | `git diff 345f08be origin/ewcp/main --shortstat` = **7.865 insertions, 0 deletions** | ĐÚNG |
| Chỉ 4 file upstream bị sửa | 4 M: `docker/nginx/nginx.conf`, `docker/nginx/nginx.local.conf`, `frontend/next.config.js`, `frontend/src/components/workspace/workspace-nav-chat-list.tsx` — **đúng khớp bảng `UPSTREAM_TOUCH.md`** | ĐÚNG |
| ~10 commit đầu là upstream rc0→v2.1.0 | `git log 769589e8..345f08be` = **đúng 10 commit**, chạm 90 file | ĐÚNG |
| backend extension ~1.975 LOC | `extensions/ewcp-packs` (cả tests/README/pyproject) = **1.975** | ĐÚNG (prod code riêng = 971) |
| frontend EWCP ~3.517 LOC | `frontend/src/ewcp` 3.224 + `frontend/src/app/ewcp` 293 = **3.517** | ĐÚNG |
| tests ~2.134 LOC | `frontend/tests/unit/ewcp` = **2.134** | ĐÚNG (chỉ frontend; backend ext tests thêm 889) |
| FoundationPort ~400 LOC | `foundation_port.py` = **394** | ĐÚNG |

Hệ quả quan trọng khi đo bằng `main...ewcp/main`: diff 3-chấm dùng
merge-base `769589e8` (v2.1.0-**rc0**) nên trả về 135 file = 45 custom +
90 file của riêng 10 commit upstream rc0→v2.1.0. **Báo cáo này đo custom
delta từ tag `v2.1.0` (345f08be), không phải merge-base** — v2.1.0 là
ancestor của `ewcp/main` nhưng KHÔNG nằm trong lịch sử `origin/main`
(`git merge-base --is-ancestor 345f08be origin/main` = false: tag được cắt
từ release-lineage khác).

## 2. Phân loại 4 file upstream bị sửa

| File | Thay đổi (hunk) | Capability ảnh hưởng | Class | Evidence |
|---|---|---|---|---|
| `frontend/src/components/workspace/workspace-nav-chat-list.tsx` | +1 `SidebarMenuItem` Link tới `/ewcp` (icon ShieldCheck) | Không — thêm entry nav | neutral-add | diff `345f08be..ewcp/main`, hunk @@ -30 |
| `docker/nginx/nginx.conf` | +`location /api/ewcp` với 660s timeouts (connect/send/read) | Không — route mới; catch-all `/api/` nguyên | neutral-add | hunk @@ -289 |
| `docker/nginx/nginx.local.conf` | Cùng block `/api/ewcp` 660s | Không | neutral-add | cùng commit #24 |
| `frontend/next.config.js` | +`experimental.proxyTimeout: 660_000` | Không — chỉ nâng trần timeout dev-proxy | preserved | hunk @@ -32 |

Tổng upstream-touch: **4/4 preserved/neutral-add, 0 degraded, 0 disabled**.
Ghi chú: hai file nginx + next.config là workaround cho intake sync 600s —
đúng "architecture smell" reviewer chỉ ra (commit message tự ghi "Hotfix tạm
thời; fix đúng = intake async"), nhưng nó là **thêm**, không **cắt**.

## 3. Capability audit — lane governed vs lane thường

Tất cả hạn chế nằm trong `extensions/ewcp-packs/ewcp_packs/` (file mới, không
tính drift). Điểm mấu chốt về scope:

- `install()` chỉ đăng ký `registry.service()` + `registry.routers()` — một
  router phủ `/api/ewcp/*` (`plugin.py:146-170`). Không middleware global,
  không override model/tool toàn cục.
- `EwcpDeerFlowClient` (subclass `DeerFlowClient`) chỉ được dùng bởi
  `DeerFlowPortImpl` — tức chỉ kernel WorkRuns đi qua.
- Grep `ewcp` trong toàn bộ upstream code ngoài boxed dirs: **1 hit duy nhất**
  = nav link. Backend upstream: **0 hit**.

| Capability | Lane governed (EWCP) | Lane thường (upstream) | Evidence |
|---|---|---|---|
| Tool groups | Chỉ `file:read, file:write, bash` | Nguyên | `foundation_port.py:60,149` |
| MCP tools | Tắt (`include_mcp=False`) | Nguyên | `foundation_port.py:150` |
| Subagents | Tắt 2 lớp: `subagent_enabled=False` + `max_total_subagents=0` | Nguyên | `foundation_port.py:152,160` |
| ask_clarification | Tool bị loại + `disable_clarification=True` vào `runtime.context` | Nguyên — deer-flow clarification của thread thường không đụng | `foundation_port.py:63,127,155` |
| view_image | Loại khỏi toolset | Nguyên | `foundation_port.py:63,155` |
| conversation_reader | Tắt | Nguyên | `foundation_port.py:153` |
| Memory | `memory_enabled: false` trong profile `ewcp-general` | Nguyên | `_EWCP_AGENT_CONFIG_YAML`, `foundation_port.py:~177` |
| Network | SOUL khẳng định "no network access"; `non_interactive=True` làm drain network-approval; chặn thật ở kernel sandbox (deny-all netns) | Nguyên — `non_interactive` chỉ được stamp trong client của lane | `foundation_port.py:128,159`; SOUL.md payload; kernel `src/ewcp/sandbox/netns.py` |
| Streaming model | `GovernedChatModel._stream` gọi `_call_broker` block tới khi response hoàn chỉnh rồi mới yield chunk — TTFT = full latency (fake streaming) | Nguyên | `governed_model.py:335-345` |
| Multi-provider | Broker kernel chỉ implement `GeminiClient` (`src/ewcp/runtime/gemini_client.py` — `deterministic.py` là keyword router, không phải LLM client) → lane governed thực tế Gemini-only | Toàn bộ provider upstream | kernel `src/ewcp/runtime/` listing |
| Multi-model per-node | 1 profile `ewcp-governed` / run (subagents đã tắt nên moot) | Nguyên | `foundation_port.py:149-161` |
| Clarification channel (product) | Không mất hẳn — re-route qua `ask_human` envelope → kernel `HumanDecision` → pane | — | `_EWCP_SOUL_MD`, `foundation_port.py` |

## 4. Bốn điểm nóng

### (1) GovernedChatModel — có cắt model upstream không?

**Không cắt gì ở phạm vi hệ thống.** Nó là `BaseChatModel` MỚI trong
extension (`governed_model.py:270+`), chỉ được dùng khi profile có
`use: ewcp_packs.governed_model.GovernedChatModel`. Lane governed mặc định
resolve `model_name = "ewcp-governed"` (`foundation_port.py`, `turn()`):
`kwargs["model_name"] = model or EWCP_GOVERNED_MODEL_NAME`. Fail-closed:
không có `ewcp_model_key` hoặc broker → raise trước khi chạm provider
(`governed_model.py:76,85`). Nhược điểm capability **trong lane**:
fake-streaming (mất TTFT), Gemini-only thực tế (kernel chỉ có
`GeminiClient`), không structured-output/provider-specific params ngoài
`max_output_tokens`, `tools`, `tool_choice`. Lane thường không bị ảnh hưởng.

### (2) non_interactive middleware — clarification còn đường nào?

Hai kênh tắt cùng lúc (đúng phân tích trong docstring `foundation_port.py:17-33`
— kwargs `stream()` không forward được, nên dùng `_get_tools` +
`_get_runnable_config` + middleware stamp `runtime.context`):
tool `ask_clarification` bị lọc khỏi toolset + `disable_clarification` /
`non_interactive` vào context. Trong lane governed, câu hỏi của agent đi qua
envelope `ask_human` tại `ewcp/outbox/*.json` → kernel decision → pane
`/ewcp` trả lời — clarification **đổi đường**, không mất. Lane thường giữ
nguyên `ClarificationMiddleware` upstream.

### (3) File protocol kernel↔agent — có chặn tools/skills/subagents không?

Có — đây chính là nguồn hạn chế lớn nhất: SOUL.md ép giao tiếp bằng JSON
envelopes (`propose_contract`/`ask_human`/`invoke_capability`/`declare_done`)
tại `ewcp/outbox/`, path tuyệt đối `/mnt/user-data/...`, tuyên bố rõ
"no network access, no subagents, no user to clarify with". Đây là chặn
**bằng thiết kế** cho lane governed — không phải lỗi drift. Nó chỉ bind
agent `ewcp-general`; upstream agent loop không đi qua protocol này.

### (4) EwcpSandboxProvider vs upstream sandbox

`EwcpSandboxProvider` nằm **kernel-side** (`enterprise-work-control-plane/
src/ewcp/sandbox/provider.py`), ngoài diff này — nó subclass upstream
`LocalSandboxProvider` và **"Ordinary threads delegate to the stock
LocalSandboxProvider path unchanged"** (docstring provider.py:14-22). Với
thread `ewcp-*`: bash bọc `ewcp-exec.sh` (rlimits + cwd pin) trong netns
deny-all + tùy chọn chroot jail (userns+mountns+pidns); `net_mode=allowlist`
đi qua EgressProxy unix-socket. So với upstream `LocalSandboxProvider` (vốn
tự khai "not a security boundary", default `sandbox_network_mode="open"`),
EWCP lane mất: net tự do, FS host, số process/env tự do — và **được**
isolation thật (rlimits/netns/jail) mà upstream local mode không có. Trade
này là cố ý theo spec 005 §4.1 — và nó không lan sang thread thường.

## 5. Ước lượng conflict khi sync/rebase

**Đo thực nghiệm, không ước lờ:**

- `git apply --check` của toàn bộ delta `345f08be..origin/ewcp/main` lên
  `origin/main`: **CLEAN** — 45 file apply không lỗi. Tức port custom code
  lên main mới về cơ khí là trivial.
- Merge simulation `git merge --no-commit origin/ewcp/main` vào worktree
  `origin/main`: **29 file conflict** — tất cả thuộc lineage 10 commit
  upstream rc0→v2.1.0 (docs `harness/extensions/*`, `subagents/*`, AGENTS.md
  ×4, CHANGELOG ×2, version-lockstep ×4: `pyproject.toml`/`uv.lock`/
  `package.json`/`Chart.yaml`, `threads.py` + tests). **0 conflict trong
  code EWCP và 0 trong 4 file UPSTREAM_TOUCH.**
- Tức reviewer's phán đoán về effort đúng hướng nhưng con số nên ghi là:
  merge `main→ewcp/main` sinh ~29 conflict nhưng toàn là "upstream-lineage
  noise" (v2.1.0 tag không nằm trong history của main — upstream đã
  rebase/split lineage), resolve hầu như bằng take-theirs; custom delta
  không cần resolve gì. Đây là bằng chứng mạnh ủng hộ quyết định
  freeze + vNext thay vì merge. [đo]

## 6. What survives — upstream capability nguyên 100%

- Toàn bộ agent loop lead_agent: tools, subagents, MCP, skills, memory,
  clarification, channels — 0 file upstream bị sửa đổi semantics.
- Auth/CSRF/authz gateway, persistence, scheduler, extension-api: nguyên.
- Extension contract `@extension(api="0.2.0")` dùng đúng hướng (service +
  router), không monkey-patch.
- `x-ewcp-api-key` chỉ tồn tại trong header allowlist của router
  `/api/ewcp/*` (`plugin.py:31-36`) — không thay đổi auth universe của
  gateway.

## 7. Không đo được / cần thêm

- **"Khả năng execution agent đang kém"** (claim 1) nằm ngoài audit diff:
  cần solver-lab benchmark cùng corpus/model/verifier để kết luận. Diff chỉ
  cho thấy lane governed chạy với toolset tối thiểu — [suy luận] điều đó
  *plausibly* làm giảm task success, nhưng không có số.
- Tỉ lệ upstream-commits-thật-sự-conflict-khi-rebase (vs merge): chưa đo —
  cần `git rebase --onto` thử nghiệm; nhưng vì delta apply clean, hướng
  vNext+port không phụ thuộc con số này.
- Mức ảnh hưởng runtime của `proxyTimeout` global trong dev tới các rewrite
  khác: chỉ nâng trần, không loại trừ — không cần đo cho verdict.
- `main` mirror có nguyên vẹn không (bao nhiêu commit upstream mà mirror
  bỏ sót/chưa sync tới tip bytedance/deer-flow): chưa đo — cần fetch remote
  `upstream` thật so với `origin/main`.

## 8. Kết luận

- **Claim 2 ("fork làm hệ thống kém hơn"): SAI ở phát biểu nguyên văn.**
  Fork không sửa/hủy capability upstream nào (0 file degraded/disabled,
  counter UPSTREAM_TOUCH khai đúng 4/4). Phần đúng rút ra được là hẹp hơn:
  (a) lane governed tự cắt capability agent (by design, scope extension);
  (b) nhánh stale 519 commit — bỏ lỡ upstream improvements gồm AgentRuns
  public API mà architecture vNext cần.
- Reviewer self-audit: **toàn bộ con số verify ĐÚNG** (45 files, 4 upstream
  touches, 42/519, ~7.9k LOC, 10 upstream commits). Đánh giá "fork
  discipline A-" có căn cứ.
- Với migration: delta port sạch (`git apply` clean lên main mới); cost thật
  nằm ở việc viết lại semantics (WorkRun≠thread, filesystem protocol,
  governed-lane restrictions) — đúng như migration brief, không phải ở
  merge conflicts.
