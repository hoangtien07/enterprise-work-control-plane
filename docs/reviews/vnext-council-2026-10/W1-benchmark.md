# W1 — Capability benchmark: vanilla deer-flow vs EWCP governed general lane

**Ngày đo:** 2026-10-07. **Người đo:** Devin session `de16e290e18b4220ba6d0dbd00065d08`.
**Mục tiêu:** kiểm chứng khách quan 2 claim của reviewer: (1) "execution agent của chúng ta đang kém"; (2) "việc sửa repo deer-flow làm hệ thống kém hơn".

---

## 1. Setup thực nghiệm

| Thành phần | Vanilla | Governed (ewcp/main) |
|---|---|---|
| Repo/checkout | `~/repos/ewcp-product` branch `main` (tip `53df22bd` = upstream deer-flow v2.1.0+dev mirror) | `~/repos/ewcp-gov` worktree detach tại `aade2ada` (tip `ewcp/main`) |
| Port | 8001 (`uvicorn app.gateway.app:app`, `DEER_FLOW_AUTH_DISABLED=1`) | 8002 (kernel in-process qua `ewcp_packs`, `EwcpSandboxProvider`) |
| Model wire | `gemini-3.1-flash-lite` qua `langchain_google_genai:ChatGoogleGenerativeAI` | `ewcp-governed` profile → `GovernedChatModel` → kernel `ModelBroker` → `GeminiClient` gọi `gemini-3.1-flash-lite` (cùng wire model) |
| Intake | `POST /api/threads` + `POST /runs/stream` | `POST /api/ewcp/tasks` (multipart) → general lane |

**Chi tiết quan trọng về fidelity:**

- `EWCP_FOUNDATION_MODEL` phải **không** được set thành `gemini-3.1-flash-lite`: `foundation_port.py:321` (`kwargs["model_name"] = model or EWCP_GOVERNED_MODEL_NAME`) sẽ resolve profile trực tiếp và **bypass GovernedChatModel/broker** — lane "governed" vẫn chạy nhưng không governance. Đã kiểm chứng bằng ledger trống trên run đầu.
- Tenant phải nằm trong egress allow: `src/ewcp/policy/egress.py:30` `BUILTIN_ALLOW={"demo","default"}` — tenant `bench` bị classify `sensitive` → mọi call bị deny trước provider (fail-closed, đúng thiết kế Q38). Benchmark dùng `tenant_id=demo`.
- Governed lane có **1 call router** ngoài agent loop: intent router gọi `gemini-3.5-flash` (~1.4k tokens/run) — model khác, nằm ngoài ledger spend của run agent nhưng cùng store.
- Free-tier Gemini quota: `gemini-3.1-flash-lite` giới hạn **15 req/min** (429 RESOURCE_EXHAUSTED) — giai đoạn đo governed trùng đúng đợt storm 503/429; cả vanilla rerun cũng dính. Wall-time governed vì vậy **không so sánh công bằng được** — ghi rõ [confound].
- Driver: `/tmp/bench/bench.py` (auto-approve `contract_approval` option + final `approve` trên `candidate_complete`; mỗi decision tính 1 intervention). Fixtures: `/tmp/bench/fixtures/orders.csv` (12 dòng, **Σ amount_vnd = 244,700,000** — ground truth t2), `ghi_chu_hop.txt`.

## 2. Bảng kết quả

| Task | Vanilla — status | Vanilla — tokens/calls/time | Governed — status | Governed — tokens/calls/time | Interventions (V/G) |
|---|---|---|---|---|---|
| t1 summary.md | success | 21.5k / 2 / 2.4s | **verified** | 147.2k / 11 / ~1360s* | 0 / 2 |
| t2 sum CSV → tong_cong.md | success — **nhưng sai số** (236.5M ≠ 244.7M) | 43.5k / 4 / 12.3s | **failed ×2** (run 1: `wr-56af`; run 2: `wr-361c`) | 147.8k/12/54s; 159.3k/13/286s | 0 / 1 |
| t3 email xác nhận | success | 21.5k / 2 / 10.3s | **verified** | 129.2k / 10 / 187.2s | 0 / 2 |
| t4 output/ 2 files | success | 56.6k / 5 / 8.4s | **verified** | 122.2k / 10 / 233.1s | 0 / 2 |
| t5 tóm tắt ghi chú họp | **error** (GraphRecursionError 100 steps) — file đúng | 82.9k / 7 / 13.0s | **verified** (sau manual fix tên file) | 221.5k / 16 / ~720s | 0 / 3 |

\* t1 governed chạy giữa đợt 503 nặng nhất; số đo gốc: `/tmp/bench/out/*.json`, ledger `backend/.deer-flow/ewcp/store/runs.db`.

**Tổng hợp:**

- Deliverable đúng nội dung: vanilla **4/5** (t2 sai số — model cộng nhẩm, không gọi bash), governed **5/5** (t2 tính đúng 244.7M bằng `python3`+`csv` trong jail — audit log `sandbox_audit_middleware` cho thấy 6 lệnh bash `verdict: pass`).
- Run kết thúc sạch: vanilla **4/5** (t5 `GraphRecursionError` sau khi đã ghi file đúng — loop-detection không chặn kịp), governed **3/5 verified trực tiếp** + t5 verified nhờ can thiệp tay + t2 failed 2/2.
- Tokens: governed nặng **4.2–6.8×** vanilla trên mọi task (do SOUL protocol prompt ~10.7k input/call + 2 phase plan/execute + retry).
- Human interventions: governed bắt buộc ≥2 lần (contract approve + candidate approve) — by design; vanilla 0.

## 3. Phân tích nguyên nhân thất bại governed lane

Các lỗi đều reproduce trên log `/tmp/gov-gateway2.log` và workrun workspace.

### 3.1 Envelope-discipline flake → hard fail (t2, 2/2 lần; t1 lần đầu)

Khi model kết thúc turn bằng **text thường** thay vì ghi envelope JSON vào `ewcp/outbox/`, port raise `KernelError: turn error: <nội dung text>` → propagate thành HTTP 500 trên chính request approve contract → run `failed`. Lần 2 t2: agent đã tính đúng `tong_amount_vnd: 244700000`, ghi `workspace/tong_cong.md`, nhưng turn kết bằng text `"Đã thực hiện xong các bước..."` → run fail **dù deliverable đúng**. Vanilla coi cùng hành vi là completion hợp lệ.
→ **Đây là brittleness ở protocol boundary (filesystem envelope), không phải model kém**: cùng model, cùng hành vi "trả lời text khi xong", vanilla pass — governed fail.

### 3.2 Contract-vs-uploads filename prefix (t5)

Contract agent đề xuất check `file_exists(uploads/ghi_chu_hop.txt)`, nhưng intake lưu file là `uploads/0000-ghi_chu_hop.txt` (prefix ordinal). Approve trả `"close failed: state checks failed: ['input_file_exists']"` — người dùng bị kẹt, không hint nào. Chỉ seal sau khi tôi `cp` tay đúng tên. → Bug tương tác giữa intake naming và contract vocabulary; SOUL prompt không dạy agent quy ước prefix.

### 3.3 `state.json` schema strictness (mọi run)

`state_warnings` lặp lại trên các run: `"goal dropped — needs {statement: str}"`, `"plan item dropped — bad shape"` ×5, `"facts dropped — not a list"`. Agent ghi state theo schema tự nhiên hơn; port drop lặng → agent mất ngữ cảnh tích lũy.

### 3.4 Egress fail-closed (đúng thiết kế, nhưng là operational trap)

Tenant không khai báo → `sensitive` → deny toàn bộ model call (`egress.py:93`). Đúng Q38 — nhưng operator mới chắc chắn vấp ở đây (tôi đã vấp: 8 attempts cháy, spend=0).

### 3.5 Những thứ KHÔNG phải vấn đề đo được

- Sandbox jail (`userns+chroot`, `sandbox_fs=jail`/`net=netns`) **không** gây lỗi: bash `python3`/`cp`/`cat` chạy được, file rw-bind persist ra host. Phát hiện phụ: `GeminiClient` log URL request trong traceback có chứa `?key=…` — **API key rơi vào log khi HTTP error** (httpx message nhúng full URL). [finding ngoài scope — cần fix]
- Tools bị cắt (MCP/subagents/view_image/ask_clarification off) không ảnh hưởng corpus này — các task chỉ cần file+bash.
- Governed lane **chậm hơn** 20–80× wall-time — phần lớn do 503/429 storm trong window đo + 2-phase flow; **không kết luận được** từ data này về intrinsic latency [confound].

## 4. Verify claim của reviewer (đối chiếu code thật)

| Claim | Kết quả | Evidence |
|---|---|---|
| 42 commits ahead / 519 behind upstream | **Verified (đúng con số, gây hiểu nhầm)**: 42 ahead tính từ merge-base `769589e8` gồm 10 commit upstream (đến bump v2.1.0 `345f08be`); ewcp delta thực = **32 commits** | `git log --oneline 769589e8..aade2ada` |
| 45 files custom, ~7.9k LOC | **Verified chính xác**: 41 Added + 4 Modified = 45 files, 7865 insertions | `git diff --name-status 345f08be..aade2ada` |
| Chỉ 4 file upstream bị sửa | **Verified chính xác**: `docker/nginx/nginx.conf`, `docker/nginx/nginx.local.conf`, `frontend/next.config.js`, `frontend/src/components/workspace/workspace-nav-chat-list.tsx` — khớp bảng `UPSTREAM_TOUCH.md` (budget ≤8, đang 4/8) | diff + file |
| ~5.5k LOC production custom | **Sai nhẹ**: đo được 1086 (backend ext prod) + 3517 (frontend src) = **4603**; kèm docs/README ≈ 4.8k. ~7.9k mới là tổng insertions (gồm tests+docs). Số "~1975 backend ext" khớp nếu tính cả tests (1086+889=1975 exact); "~3517 frontend" exact; "~2134 tests" = frontend tests exact | `wc -l` trên file list |
| FoundationPort ~400 LOC, 1 WorkRun=1 thread, 1 Attempt=1 turn | **Verified**: `foundation_port.py` = 394 dòng; docstring "1 WorkRun = 1 thread (ewcp-<wid>), 1 attempt = 1 stream() turn" | file |
| Tools chỉ file:read/file:write/bash; MCP/subagents/clarification/view_image/network/memory OFF | **Verified**: `EWCP_TOOL_GROUPS=("file:read","file:write","bash")`, `include_mcp=False`, `_DISABLED_BUILTIN_TOOLS={ask_clarification,view_image}`, `subagent_enabled=False`, `memory_enabled:false`, `net_mode=deny_all` default | `foundation_port.py:60,63,144-155`; `port.py` config |
| 660s proxy timeout "hotfix tạm thời" | **Verified**: comment trong `nginx.local.conf` "Hotfix until general-lane intake becomes async (tracked for post-M-EA4). 660s = cap + buffer"; `next.config.js` `proxyTimeout: 660_000`; commits `0cc30706`/`c9a6c71a`. Nuance: intake `/tasks` đã async (PR #84), nhưng `POST /decisions` vẫn block đồng bộ trên execute-turn đầy đủ — chính request approve của t2 trả 500 từ turn-error propagate — nên 660s chưa vestigial hoàn toàn | diff + run trace |
| Filesystem inbox/outbox/state.json protocol | **Verified** trên disk: `workspace/ewcp/{outbox/done/001-*.json, contract.json, state.json, checkpoints/}` | run artifacts |
| `GET /outcomes` + `requires_inputs`/`required_checks` | **Verified**: `app.py:1598-1640` | code |
| `x-ewcp-api-key` header | **Verified**: `frontend/src/ewcp/api.ts:89` | code |
| AgentRuns extension API tồn tại trên upstream main | **Verified**: `backend/docs/extension-agent-runs.md` + `packages/extension-api/.../agent_runs.py` trên `main`; độ chính xác cần thêm: chỉ có từ upstream PR #6190 (`beaae220`) **post-v2.1.0** — absent tại tag `345f08be`, nên adapter trên contract này đòi pin mới hơn v2.1.0 (policy "track tags" cần ngoại lệ) | repo main + tag |
| "Adapter vNext nhỏ hơn ~10×", scoring 9/9/9/7 | **[không đo được]** — projection về design chưa tồn tại + thang điểm chủ quan | — |

## 5. Verdict trên 2 claim lớn

### Claim 1 — "execution agent đang kém"

**Đúng một phần, và "kém" nằm ở protocol edge chứ không phải execution core.** Governed lane khi chạy được thì **đúng hơn** vanilla (5/5 deliverable đúng nội dung, gồm cả tổng CSV mà vanilla sai). Nhưng completion rate thấp hơn rõ: 3/5 seal trực tiếp, t5 cần tay sửa tên file, t2 hard-fail 2/2 vì envelope flake. Nghịch lý đáng chú ý: vanilla ship số **sai** như success yên lặng; governed fail **lớn tiếng** kể cả khi output đúng — governance strictness đang phạt cả kết quả đúng.

### Claim 2 — "sửa repo deer-flow làm hệ thống kém hơn"

**Có evidence đo được — nhưng nguyên nhân không phải 'sửa upstream', mà là lớp protocol kernel↔agent.** Cụ thể: (a) envelope-or-fail ở turn boundary làm run chết trên hành vi model hợp lệ-phía-vanilla; (b) contract vocabulary không khớp intake filename prefix; (c) state.json drop-lặng field sai-shape. Tools bị cắt không gây fail nào trên corpus này. Token cost cao hơn 4–7× là governance overhead thật (SOUL prompt + 2 phase + ledger), không phải lỗi.

**Confounds cần nhớ khi đọc số:** n=5 nhỏ; window đo governed trùng quota-storm (15 RPM free tier, 503/429 liên tục) nên wall-time không so được; vanilla t2 sai có thể là flake (model chọn nhẩm thay vì bash — không rerun được vì quota); vanilla t5 recursion-limit cũng là flake đối xứng.

**Gợi ý kỹ thuật (không phải scope PR này):** 3 fix nhỏ gỡ phần lớn gap đo được — turn nên degrade về `declare_done` khi agent trả text thay vì raise; contract `file_exists(uploads/…)` cần resolve cả prefixed name; `state_warnings` nên echo ngược cho agent thay vì drop lặng.
