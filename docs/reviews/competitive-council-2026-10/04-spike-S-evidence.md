# Spike: graft EWCP governance sidecar vào deer-flow 2.x dưới dạng extension

**Verdict: PASS** — cả 3 kill criteria đều thỏa, có 2 gap kiến trúc cần ghi nhận (xem §4, §5).

- Repo pin: `bytedance/deer-flow` @ `9eb01b371a478d9be477476eb19bc8381433b2ba` (clone `~/deer-flow`)
- Demo thread: `74182f7e-61d5-4744-8f71-85c3b910aed4`, run `f887cee0` — status `success`, 6 messages, 2 card `human_input` trong state.
- Evidence stream: `/tmp/run2_stream.jsonl` (values + messages-tuple).

## 1. Kill criteria

| # | Tiêu chí | Kết quả | Bằng chứng |
|---|----------|---------|-----------|
| a | Đăng ký tool/router không cần sửa file upstream (chỉ thêm extension package + config) | **PASS** | Install qua managed CLI `deerflow extensions install /home/ubuntu/ewcp_packs --yes`. `git diff` tracked files: chỉ `backend/pyproject.toml` (+`extensions = ["ewcp-packs"]`, `+tool.uv.sources`) và `uv.lock` (+11 dòng) — cả hai do CLI của họ tự ghi (comment trong file: "Managed extension packages are added here by `deerflow extensions install`"). Source được snapshot sang `backend/extensions/sources/ewcp-packs/` (dir gitignored). Zero hand-edits vào code upstream. |
| b | `ask_clarification` trigger được từ extension/middleware path | **PASS** (2 đường, xem caveat §4) | Run log: model gọi `ewcp_ping` → tool POST sidecar → verdict `pending_questions` → tool trả `Command(update={"messages":[ToolMessage(artifact={"human_input": …})]})` — artifact xuất hiện trong state (đúng schema parser của frontend). Tiếp đó model tự gọi built-in `ask_clarification` → `ClarificationMiddleware` intercept ("Intercepted clarification request" trong gateway log) → interrupt thật, card `source: ask_clarification`, `input_mode: form`, 3 fields. |
| c | Gateway + extension chạy cùng nhau local | **PASS** | `uvicorn app.gateway.app:app` port 8001 + extension loaded ("Extensions loaded: 1/1"), `/api/ewcp/health` 200, `/api/ewcp/sidecar/*` proxy tới stub 8899, run API 200. |

Partial-pass note: verdict là PASS trọn vẹn; §4 liệt kê các giới hạn contract phát hiện được (không vượt kill criteria nhưng quan trọng cho quyết định graft thật).

## 2. Extension `ewcp_packs` — file & đoạn code chính

Cây source: `~/ewcp_packs/` (bản snapshot do installer copy: `~/deer-flow/backend/extensions/sources/ewcp-packs/`).

```
ewcp_packs/
├── pyproject.toml                  # hatchling; entry point group "deerflow.extensions"
└── ewcp_packs/
    ├── __init__.py                 # from ewcp_packs.plugin import install
    └── plugin.py                   # ~300 dòng, toàn bộ contribution
```

`pyproject.toml` — điểm mấu chốt là entry point:

```toml
[project.entry-points."deerflow.extensions"]
ewcp_packs = "ewcp_packs:install"
```

`plugin.py` — 3 contribution kind qua `install(registry, config)`:

```python
@extension(api="0.2", name="ewcp_packs")
def install(registry, config):
    sidecar_url = str(config.get("sidecar_url") or DEFAULT_SIDECAR_URL).rstrip("/")
    service = EwcpService(sidecar_url)
    registry.middlewares(EwcpMiddlewareContributor(sidecar_url))  # mang tool vào agent
    registry.service(service)                                     # lifetime = app
    registry.routers([build_router(service)])                     # /api/ewcp/*
```

Tool `ewcp_ping` (declared qua `middleware.tools` — cơ chế chính thống để extension thêm tool):

```python
@tool("ewcp_ping", parse_docstring=True)
def ewcp_ping(brief, tool_call_id: Annotated[str, InjectedToolCallId]):
    payload = _post_task(sidecar_url, brief)          # POST {sidecar}/tasks
    if payload.get("pending_questions"):
        return _clarification_command(tool_call_id, payload["pending_questions"][0])
    return json.dumps(payload)
```

Mapping `pending_questions` → interrupt (`_clarification_command`) tái sản xuất y hệt shape mà `ClarificationMiddleware` emit: `Command(update={"messages":[ToolMessage(artifact={"human_input": {version:2, kind:"human_input_request", source:"ewcp_packs", clarification_type:"missing_info", input_mode:"form", fields:[…]}, …})]}, goto=END)`. Field spec của sidecar được normalize sang v2 form schema (whitelist type `text/textarea/number/select/multi_select/checkbox/date`; `select`/`multi_select` thiếu options → degrade `text`; options normalize `{id,label,value}`).

Router: `APIRouter(prefix="/api/ewcp")` + `GET /health` + `api_route("/sidecar/{path:path}")` proxy httpx — mount sau `AuthMiddleware` của host.

Config (`~/deer-flow/config.yaml`, top-level `plugins:` — operator-controlled):

```yaml
plugins:
  - name: ewcp_packs
    package: ewcp-packs
    use: ewcp_packs:install
    enabled: true
    required: false
    config:
      sidecar_url: http://127.0.0.1:8899
```

Stub sidecar: `~/ewcp_stub.py` — FastAPI `127.0.0.1:8899`, `POST /tasks` → `{status:"pending_questions", pending_questions:[{question, context, fields:[owner(select), scope(multi_select), ticket(text)]}]}`.

## 3. Lệnh tái hiện

```bash
# 1. clone + env
git clone https://github.com/bytedance/deer-flow ~/deer-flow && cd ~/deer-flow
git checkout 9eb01b371a478d9be477476eb19bc8381433b2ba
cp config.example.yaml config.yaml
cp extensions_config.example.json extensions_config.json
cd backend && uv sync --frozen --all-groups   # hoặc make install

# 2. extension
cd ~/deer-flow/backend
uv run --frozen --no-group extensions deerflow extensions install /home/ubuntu/ewcp_packs --yes
# (thêm block plugins: + model entry vào config.yaml như §2 / §5)

# 3. chạy
python ~/ewcp_stub.py &                                        # stub :8899
cd ~/deer-flow/backend && DEER_FLOW_AUTH_DISABLED=1 PYTHONPATH=. \
  .venv/bin/uvicorn app.gateway.app:app --port 8001            # gateway :8001

# 4. demo
curl -X POST localhost:8001/api/threads -H 'content-type: application/json' -d '{}'
curl -N -X POST localhost:8001/api/threads/$TID/runs/stream -H 'content-type: application/json' -d '{
  "assistant_id":"lead_agent",
  "input":{"messages":[{"role":"user","content":"Before doing anything, call the ewcp_ping tool with brief=\"demo\"…"}]},
  "context":{"model_name":"gemini-3.5-flash-lite"},
  "stream_mode":["values","messages-tuple"]}'
```

## 4. Khó khăn gặp phải (đều đã giải quyết hoặc định vị chính xác)

. **`IsolatedMiddleware` vứt return value của wrap hook** — `wrap_tool_call` của extension là *observational-only by design*: inner hook return bị discard, chỉ `handler_result` đi tiếp; không gọi handler → runtime raise + fallback `handler(request)`. → Không thể substitute tool result từ middleware. **Workaround đã verify**: `Command` trả thẳng từ tool callable — ToolNode xử lý như mọi tool Command (`update.messages` apply vào state). Đây là giới hạn contract cần biết khi thiết kế thật: EWCP muốn *chặn* tool call của agent thì phải làm ở tool layer hoặc trước model, không làm ở wrap layer.

. **`Command(goto=END)` từ tool không hard-stop loop** — quan sát: `update` apply nhưng `goto` bị nuốt; cơ chế dừng của `ask_clarification` thật ra là `return_direct=True` trên tool (edge `tools→model` route tới `exit_node`), không phải `goto`. `return_direct` là per-tool, không per-call → không dùng cho verdict "proceed". → Thiết kế cuối: artifact graft qua Command (card vào state, deterministic) + turn tiếp tục để model relay câu hỏi; interrupt cứng đạt được bằng model gọi built-in `ask_clarification` (đã xảy ra tự nhiên trong demo — model map nguyên `fields` của sidecar vào `ClarificationFormField`).

. **Gemini 3.x qua OpenAI-compat endpoint: `thought_signature` bị drop → 400 ở mọi tool-call replay.** [verified bằng curl trực tiếp] API trả `tool_calls[].extra_content.google.thought_signature`; `PatchedChatOpenAI` chỉ tìm `raw_tc["thought_signature"|"thoughtSignature"]` top-level, còn langchain_openai thì drop luôn `extra_content` khi parse → không có gì để restore. **Đây là gap của upstream** (file `deerflow/models/patched_openai.py`) — không sửa upstream: fix bằng config `use: langchain_google_genai:ChatGoogleGenerativeAI` (native client, replay signature qua `additional_kwargs["__gemini_function_call_thought_signatures__"]` — verified 2-turn OK). Lưu ý cho council: extension *cũng có thể* cung cấp model adapter qua `use:` nếu cần patch mà không đụng upstream [suy luận — chưa test, nhưng `use:` resolve arbitrary `module:attr`].

. Rate limit free-tier: `gemini-2.5-flash` 404 (retired cho new users), `gemini-3.8-flash` 503→429 liên tục → chọn `gemini-3.5-flash-lite` (ổn định, vẫn đủ sức gọi tool + map fields).

. Nhỏ: `stream_mode: "messages"` bị từ chối ở runs API — dùng `"messages-tuple"`; `make extension-install` prompt tương tác → gọi `deerflow extensions install … --yes` trực tiếp.

## 5. Unknowns còn lại (cần spike tiếp nếu council go)

- **Auth mapping**: extension routers mount *sau* `AuthMiddleware` của host (tốt — không bypass được), nhưng contract không document cách lấy principal/identity trong handler để forward sang sidecar. Local demo chạy `DEER_FLOW_AUTH_DISABLED=1`. Cần đọc `AuthMiddleware`/request state để map sang EWCP identity.
- **File upload path**: run state expose `thread_data.uploads_path` (per-thread `user-data/uploads`) — extension tool có thể chạm workspace qua `ExtensionRuntimeDeps`, nhưng contract upload→tool (file có sẵn cho tool args? lifecycle?) chưa verify.
- **Frontend render**: artifact `human_input` v2/form đã được verify khớp với `frontend/src/core/messages/human-input.ts` parser (HumanInputCard render mọi ToolMessage có artifact hợp lệ, `source` là free string). Chưa mở browser check trực quan — backend-level demo theo brief. Nút "trả lời → resume run" của card là của host — path submit answer → tiếp tục turn chưa được demo (run có `status: success`, thread chờ input — resume semantics cần 1 run nữa).
- **Interrupt cứng per-call**: nếu EWCP cần "tool chặn turn ngay khi pending" mà không qua quyết định của model, contract hiện tại không cho (wrap observational; `return_direct` per-tool; `jump_to` cần `@hook_config` mà IsolatedMiddleware không forward). Phương án thật: model-mediated `ask_clarification` (đã demo) hoặc đề xuất upstream thêm hook intercept — đúng chính sách "extension-first" của repo.
- **Plugin `my_package.mcp.auth`**: `extensions_config.json` mặc định tham chiếu interceptor mẫu không tồn tại → warning fail-open vô hại, nên xóa khi deploy.

## 6. Kết luận cho council

deer-flow 2.0 host được EWCP sidecar dưới dạng extension **không cần sửa upstream** (tool + service + router + interrupt semantics). Khuyến nghị kiến trúc thật: giữ graft Command-artifact cho audit (card deterministic trong state) và dùng model-mediated `ask_clarification` cho hard interrupt; gap lớn nhất không nằm ở extension contract mà ở model adapter (`PatchedChatOpenAI` chưa handle `extra_content.google.thought_signature`) — cân nhắc 1 PR upstream nhỏ cho việc đó.
