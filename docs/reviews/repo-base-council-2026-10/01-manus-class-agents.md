# Repo-base candidates — class Manus/Devin (general execution-agent product)

Ngày khảo sát: 2026-10-03. Mục tiêu: base repo cho product "chat front-door → registered nghiệp-vụ packs" — cần agent loop mature, workbench UI (task list / step log / artifact preview / HITL approval), tenancy/auth/RBAC, observability, plugin mechanism để add domain nhanh.

Mọi con số stars/pushed_at/license lấy từ GitHub API (`api.github.com/repos/...`) và file `LICENSE` trong repo tại ngày khảo sát. Claim suy ra được gắn nhãn [suy luận].

## Phát hiện quan trọng nhất (đọc trước bảng)

1. **Suna đã rebrand thành "Kortix" và đổi license sang Elastic License 2.0** (không còn Apache-2.0 như tài liệu cũ). ELv2 cấm *"provide the software to third parties as a hosted or managed service"* — tức cấm đúng mô hình hosted demo + managed deploy vào infra khách mà founder đang nhắm. Repo: https://github.com/kortix-ai/suna/blob/main/LICENSE. Về mặt tính năng nó là match tốt nhất toàn bảng (IAM + SCIM + approvals + marketplace + audit sẵn có), nhưng về pháp lý nó chỉ dùng được để clone pattern hoặc phải mua commercial license.
2. **OpenHands đã split repo.** Repo 89.9k★ `OpenHands/OpenHands` giờ chủ yếu là GUI/app (TypeScript, Electron, react-router — chỉ còn 9 file `.py`). Agent loop nằm ở `OpenHands/software-agent-sdk` (MIT, 1.2k★). Product plane (auth/tenancy/billing) nằm ở `OpenHands-Cloud` — license **PolyForm Free Trial** ("NOT an open source license", giới hạn 30 ngày/năm không commercial license): https://github.com/OpenHands/OpenHands-Cloud/blob/main/LICENSE. Không còn một repo OSS duy nhất chứa full product.
3. **Bytebot đã bị archive** (2025-09-12, repo read-only): https://github.com/bytebot-ai/bytebot — loại khỏi danh sách base, dù kiến trúc từng đúng chuẩn.

## Bảng xếp hạng (theo mức độ fit với spec)

| # | Repo | License (evidence) | Stars / pushed | Product hay framework | Workbench UI | Tenancy / RBAC | Plugin/skill seam | Governance sidecar seam | Verdict |
|---|------|--------------------|----------------|----------------------|--------------|----------------|-------------------|-------------------------|---------|
| 1 | **ii-agent** — github.com/Intelligent-Internet/ii-agent | Apache-2.0 | 3,391 / 2026-08-16 | **Product đầy đủ** (auth+billing+UI+runtime) | React+Vite: chat-list, milestone-tracker, diff-editor, code-editor, file preview, plan-modification (`frontend/src/components/`) | JWT auth (`src/ii_agent/auth/jwt_handler.py`), users/sessions/projects/credits/billing+Stripe, Postgres (alembic+migrations) | `tools/toolkit.py` + `decorator.py` registry, builtin skills dir, MCP user tools, Composio connectors | FastAPI middleware (`app/middleware.py`) + tool registry → gọi governance service tại tool-boundary được [suy luận: cần viết adapter, không có seam tên "governance"] | **ADOPT-ABLE #1**: duy nhất có full product + license thụ động + stack Python/React trùng EWCP |
| 2 | **Kortix (ex-Suna)** — github.com/kortix-ai/suna | **Elastic License 2.0** | 20,242 / 2026-10-03 | **Product enterprise-grade nhất bảng** | Next.js app + mobile + desktop: components/approvals, app-file-preview-modal, task-list tools, threads | access-control/, iam/, scim/, oauth/, accounts/, Supabase RLS (101 policy paths) | marketplace/ (catalog, sources-store, install-session), skills/, connectors/ (Composio), MCP | connectors/call-audit + channel-rules + approval-decision — governance gần như built-in | **Match tốt nhất nhưng ELv2 chặn hosted/managed resale** → clone patterns hoặc mua license; không fork trắng |
| 3 | **Agent Zero** — github.com/agent0ai/agent-zero | MIT (© Agent Zero s.r.o) | 19,363 / 2026-10-02 | Framework→product lai; single-user oriented | webui/ (chat, canvas document cowork, XFCE desktop streaming); không có approval-gate UI chuẩn [suy luận: HITL = chat intervention] | **Không tenancy** — single-password `helpers/login.py`, file-based config, không users-DB | **Mạnh nhất bảng**: plugins/ (~100+ plugin packages: _oauth, _memory, _orchestrator, _office…), extensions/ chạy before/after mỗi tool-call | Plugin/extension hooks quanh tool-call = seam tự nhiên để inject governance check [suy luận] | **Base tốt nếu tự build tenancy**; hoặc chỉ mượn plugin-kernel |
| 4 | **OpenHands (assemble)** — OpenHands/OpenHands + software-agent-sdk + OpenHands-Cloud | MIT (GUI, SDK) / **PolyForm Free Trial** (Cloud) | 89,876 / 2026-10-03 | Product nhưng **phân mảnh 3 repo** | GUI đẹp, mature nhất mảng dev-agent (task/step view, diff, VSCode-ish) | Tenancy/billing ở OpenHands-Cloud (Keycloak + K8s Helm + Replicated) — phần này **không OSS** | `extensions` repo = public plugin registry; MCP support; microagents | agent-server API boundary (software-agent-sdk `openhands-agent-server`) → wrap được [suy luận] | Runtime MIT tốt nhưng enterprise plane trả phí + K8s-nặng; chọn khi chấp nhận tự viết lại control plane |
| 5 | **local-deep-research** — github.com/LearningCircuit/local-deep-research | MIT | 9,149 / 2026-10-03 | Product domain-hẹp (deep research) | Flask + Vite UI; run history, library, scheduler, notifications | **Có auth thật**: `web/auth/session_manager.py`, `database/models/auth.py`, per-user isolation (docs/decisions/0009) | web_search_engines + strategies pluggable; MCP support | Security posture cao (semgrep/trivy/zap config) nhưng domain = research report, không phải execution workbench | Sai domain shape; tham khảo pattern per-user isolation |
| 6 | **Skyvern** — github.com/Skyvern-AI/skyvern | **AGPL-3.0** | 23,130 / 2026-10-03 | Product vertical (browser automation) | skyvern-frontend React: workflows, run history, recordings | organizations table, org-scoped API keys (`x-api-key`), OAuth scopes — tenancy tốt | workflows/block types; không phải plugin hub | Vertical khác domain; AGPL copyleft cho network use | Tenancy-pattern tham khảo; **loại làm base** (AGPL + sai domain) |

## Top-3 shortlist

### 1. ii-agent — ứng viên adopt chính
- **Product completeness đã verify**: `src/ii_agent/` có `auth/jwt_handler.py`, `billing/`, `credits/`, `users/`, `sessions/`, `projects/`, `realtime/ws_server.py`, `workers/`, `integrations/`; alembic + `migrations/` → Postgres multi-user thật. Stack: FastAPI + uvicorn + PyJWT + bcrypt + fastmcp + E2B sandbox + Playwright (pyproject.toml). Frontend React+Vite (+Tauri desktop app `src-tauri/`).
- **Workbench**: chat-list, milestone-tracker, plan-modification-options, diff-editor, code-editor, fork-session-dialog, google-drive-picker, protected-route — đủ task list/step log/artifact; approval chưa thấy UI riêng, có `ask_user`/`ask_user_select` tools (HITL dạng in-chat) [suy luận].
- **Domain-pack seam**: `agents/tools/toolkit.py` + `decorator.py` = tool registry; `agents/skills/builtin/` = skill packs (agent-browser…); MCP user tools (`agents/factory/mcp/user_mcp_tool.py`) + Composio connectors → map thẳng sang khái niệm "registered nghiệp vụ packs" [suy luận].
- **License Apache-2.0** — không rào cản hosted/commercial.
- **Rủi ro**: 3.4k★, last push 2026-08-16 (~7 tuần) — velocity chậm lại; team nhỏ → phải sẵn sàng tự maintain fork. GAIA-oriented, quality code tương đối sạch (ruff+mypy+pre-commit).

### 2. Kortix (ex-Suna) — feature-complete nhất, license là vấn đề duy nhất
- **Gần như đúng spec gốc**: `apps/api/src` chứa `iam/`, `scim/`, `access-control/`, `oauth/`, `accounts/`, `billing/`, `notifications/`, `skills/`, `mcp/`, `secrets/`; Supabase RLS policies (101 hits). `connectors/` có `call-audit`, `channel-rules`, `channel-read/write-scope` — chính là governance seam cho tool boundary. `channels/` có approval-card cho Slack + Teams + `approval-decision` → HITL approval cross-channel sẵn có.
- **Marketplace thật**: `marketplace/catalog.ts`, `sources-store`, `marketplace-install-session` — agents/skills cài 1-click từ repo (mô hình `kortix.yaml` + git-ops, xem README).
- Stack khác EWCP: **Bun + Hono + drizzle + Supabase/Postgres + Daytona/E2B + Composio** (apps/api/package.json) — TypeScript hậu cần.
- **ELv2 kill-switch**: không được cung cấp cho bên thứ 3 dưới dạng hosted/managed service → vi phạm trực tiếp mô hình "hosted demo → managed deploy vào infra khách" của founder (manged deploy = managed service). Đường đi hợp lệ: (a) clone patterns/UX, không lấy code; (b) xin commercial license từ Kortix; (c) chỉ dùng nội bộ/demo [suy luận về ranh giới pháp lý — nên hỏi luật sư nếu nghiêm túc].

### 3. Agent Zero — MIT, extensibility sâu nhất, thiếu tenancy
- README tự định vị "open agent framework": Dockerized Linux desktop, browser DOM annotation, document cowork, **Plugin Hub 100+ community plugins**, projects+memory, multi-agent subagents, host-machine bridge.
- Kiến trúc plugin là core: `plugins/` chứa ~100 package (mỗi cái có api/extensions/helpers/webui riêng), `extensions/` hook points → seam tự nhiên để gắn governance service quanh mọi tool-call [suy luận: extension before/after hooks].
- **Thiếu tenancy**: chỉ single-password `helpers/login.py`; không users/RBAC DB → phải tự xây lớp tenancy + audit (khối lượng không nhỏ).
- Phù hợp nếu chọn chiến lược "mượn agent-kernel + plugin system, tự viết control plane EWCP" — khớp với verdict council trước của mình (clone features, không adopt codebase).

## Kill-list (rejected + lý do)

| Repo | License | Lý do loại |
|------|---------|-----------|
| **OWL** (camel-ai/owl, 20.2k★) | Apache-2.0 (`licenses/LICENSE` + header từng file) | Framework nghiên cứu multi-agent trên CAMEL; UI = `owl/webapp.py` **Gradio demo** — không auth/persistence/tenancy. Tham khảo agent-society pattern thôi. |
| **OpenManus** (FoundationAgents/OpenManus, 58.5k★) | MIT | Framework/CLI (`main.py`, `run_flow.py`, `app/{agent,flow,tool,mcp}`) — không UI, auth, tenancy; pushed còn sống (2026-09-30) nhưng shape = library, không phải product. |
| **agenticSeek** (Fosowl/agenticSeek, 27.4k★) | **GPL-3.0** | `api.py` tự cảnh báo *"The API is unauthenticated… put behind authenticating reverse proxy"*; agents/tools hardcode trong `sources/`; GPL copyleft kích hoạt khi distribute/managed deploy cho khách. |
| **Devika** (stitionai/devika, 19.6k★) | MIT | **Bỏ rơi**: last push 2025-09-25 (>1 năm); product-shape đúng (ui/ + agents/planner/researcher) nhưng chết. |
| **Bytebot** (bytebot-ai/bytebot, 11.1k★) | Apache-2.0 | **Repo archived 2025-09-12** (read-only). Kiến trúc từng chuẩn (NestJS agent + Next UI + containerized desktop + llm-proxy) nhưng project đã đóng. |
| **local-deep-researcher** (langchain-ai, 9.4k★) | MIT | Chỉ 22 files — LangGraph Studio template, không phải product. Bản productized hơn là `LearningCircuit/local-deep-research` (xếp #5). |
| **LangManus** | — | Không còn repo canonical (`langmanus/langmanus` 404; fork lớn nhất `darwin-lau/langmanus` 1.3k★, chết từ 2025-03). |
| **Skyvern** | AGPL-3.0 | (Giữ ở bảng chính #6) — vertical browser automation + AGPL → không làm base general-agent được; tenancy pattern đáng đọc. |

## Governance-sidecar seam (đánh giá nhanh cho EWCP adapter)

- **Seam sẵn có (không cần fork)**: Kortix `connectors/call-audit` + `channel-rules` + `approval-*` (tốt nhất); Agent Zero `extensions/` before/after hooks; ii-agent `tools/toolkit.py` decorator registry + FastAPI `middleware` chain.
- **Seam ở API boundary**: OpenHands `openhands-agent-server` (OpenAPI server giữa GUI và runtime — proxy được).
- **Không seam rõ (hardcoded)**: OWL, OpenManus, agenticSeek — tool classes inline, phải patch code.

## Khuyến nghị

1. **Fork-base chính: ii-agent** (Apache-2.0, duy nhất đủ auth+billing+UI+tool-registry trên stack Python/React giống EWCP). Verify độ sống bằng cách mở issue/PR test trước khi commit; nếu maintainer dead → vẫn fork được vì license cho phép.
2. **Kortix = reference implementation, không phải base**: học pattern `connectors/call-audit`, `channel-rules`, `approvals`, `marketplace` và `kortix.yaml` git-ops — đúng chữ "registered packs". Cân nhắc hỏi giá commercial license nếu muốn tận dụng code.
3. **Agent Zero = mượn plugin-kernel** nếu quyết định tự xây workbench từ đầu; tenancy phải tự làm.
4. Không cân nhắc thêm: OWL/OpenManus/agenticSeek/Devika/Bytebot/LangManus — lý do ở kill-list.

Nguồn dữ liệu: GitHub REST API (`api.github.com/repos/{owner}/{repo}` cho stars/license/pushed_at; `/git/trees/{branch}?recursive=1` cho file layout; `raw.githubusercontent.com` cho LICENSE/README/key files) — truy xuất 2026-10-03.
