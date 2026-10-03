# Đánh giá repo-base class PLATFORM cho execution-agent doanh nghiệp

Mục tiêu: chọn nền tảng mã nguồn mở làm "repo-base" cho sản phẩm agent thực thi — **chat front-door cho end-user không biết IT → các "nghiệp vụ pack" (domain packs) được đăng ký trong registry**. Tiêu chí: (1) license + sức sống repo, (2) mức độ sản phẩm hoàn chỉnh cho end-user, (3) độ chín agent loop (LLM-driven hay fixed workflow; pack có thể là node/flow/tool), (4) tenancy/auth/RBAC, (5) observability (run history, cost, audit), (6) marketplace/plugins, (7) seam gọi governance sidecar API, (8) độ nặng stack.

Metadata repo verify qua GitHub API ngày 2026-10-03. License "waived for demo" nhưng vẫn ghi chú rủi ro khi đi product.

## Bảng xếp hạng

| # | Platform | License | ★ | pushed_at | Chat front-door (end-user) | Agent loop | Tenancy/RBAC | Observability | Marketplace | Seam → sidecar | Stack | Điểm khớp spec |
|---|----------|---------|---|-----------|---------------------------|------------|--------------|---------------|-------------|----------------|-------|----------------|
| 1 | **Dify** (langgenius/dify) | Apache-2.0 sửa đổi (cấm multi-tenant, giữ LOGO) | 157.8k | 2026-10-03 | ✅ Webapp/embedded/API cho từng app published | ✅ Agent (ReAct/Function-calling) + Chatflow/Workflow; pack = app hoặc plugin | ⚠️ CE chỉ 1 workspace + 4 role (Owner/Admin/Editor/Member); multi-workspace = Enterprise; license cấm vận hành multi-tenant | ✅ Log/annotation, monitoring, token usage; tích hợp Langfuse/LangSmith sẵn; Human Input node (v1.13.0, 2026-03) = HITL native | ✅ marketplace.dify.ai + plugin_daemon (tool/model/agent/extension) | ✅ HTTP node, custom tool qua OpenAPI, plugin SDK (Python daemon) | Nặng (~10 container: api, worker, web, plugin_daemon, sandbox, db, redis, vector DB, ssrf_proxy, nginx) | **Cao nhất** — sản phẩm gần như đúng hình mẫu |
| 2 | **Sim** (simstudioai/sim) | Apache-2.0 (ee features: org/SSO/audit = license riêng cho production; self-host mở bằng env flags) | 29.8k | 2026-10-03 | ✅ Deploy mỗi workflow thành Chat (public link/embed), API, hoặc MCP tool | ✅ Agent block (LLM tool-loop) trong canvas; pack = deployed workflow version | ✅ Workspace→Organization; permission groups, SSO/IdP, per-member usage limit — mở bằng env trên self-host [license production cần subscription — vendor claim] | ✅ Run history từng block kể cả failure; cost tracked per workspace; audit log (flag) | ⚠️ Integration catalog + templates; chưa có pack marketplace thật | ✅ HTTP block, custom blocks (TS), MCP | Nhẹ (~3-4: app, postgres+pgvector, realtime, redis) | **Cao** — khớp nhất về mặt kiến trúc "đăng ký pack → publish chat" |
| 3 | **Activepieces** (activepieces/activepieces) | MIT core + `ee/` proprietary (source-available) | 24.9k | 2026-10-03 | ✅ Public Chat page + Forms page per flow (`chat_submission`/`form_submission` trigger); Agents feature | ✅ Agent với MCP tools; **flow-as-tool qua MCP trigger** → pack = flow đăng ký thành tool/agent | ⚠️ Projects + members; phần lớn RBAC/chat-assistant nằm trong `ee/` | ⚠️ Run history + Human Approvals (approve không cần account, pause 30 ngày); chưa có model-cost tracking | ✅ 400+ pieces catalog; MCP server per project | ✅ Piece SDK (TS), MCP, HTTP piece | Nhẹ (~3: app, postgres, redis) | **Cao-vừa** — primitive "flow→tool/chat" sạch, thiếu workbench artifact-rich |
| 4 | **Windmill** (windmill-labs/windmill) | AGPLv3 mặc định + Apache + ee proprietary (copyleft!) | 18.1k | 2026-10-03 | ✅ "Flow as chat" runtime: mỗi flow thành chatbot UI có conversation history | ⚠️ Deterministic flow là chính; có AI agent step/AI sessions (builder-side) | ✅ Tốt nhất nhóm OSS: workspace partition, groups+folders RBAC, audit log CE (retention 14d; SAML/SCIM = EE) | ✅ Runs + audit + worker groups; thiếu LLM cost | ⚠️ WindmillHub (scripts/flows/apps cộng đồng), không phải pack registry | ✅ Code-first — gọi API ngoài tầm thường; approval/suspend step built-in | Trung (~5-6 container) | Vừa — tenancy/audit mạnh nhưng hướng builder/dev, AGPL |
| 5 | **n8n** (n8n-io/n8n) | Sustainable Use License (fair-code: chỉ internal use; `.ee.` files = enterprise license) | 206.6k | 2026-10-03 | ✅ Hosted Chat + `@n8n/chat` embed widget (Chat trigger) | ✅ AI Agent node (LLM-driven + tools/memory) trong workflow; pack = workflow/tool-workflow | ❌ CE: không Sharing/Projects/SSO — chỉ owner + người tạo thấy workflow/credential (RBAC thật = paid) | ⚠️ Executions log tốt; insights/audit = paid; không có LLM cost | ✅ Community nodes (npm) + template library lớn | ✅ HTTP node, webhook, community node | Nhẹ nhất (~1-2) | Vừa — front-door + loop tốt nhưng tenancy CE rỗng + license cấm dùng làm product base |
| 6 | **Coze Studio** (coze-dev/coze-studio) | Apache-2.0 | 21.7k | 2026-07-29 (release mới nhất v0.5.1, 2026-02) | ⚠️ Studio = builder + debug chat; end-user đi qua API/ChatSDK, không có published end-user surface hoàn chỉnh | ✅ Single-agent (LLM + plugin) + workflow engine mạnh | ❌ **Không có multi-user permission** — chỉ đăng ký nhiều account độc lập, data isolate; roadmap #2218 đang nhận yêu cầu | ⚠️ Debug/run log trong studio; thiếu cost/audit | ⚠️ Plugin system có nhưng ecosystem mỏng hơn bản cloud | ✅ Plugin OpenAPI + HTTP headers (agentId/userId/conversationId/logId đã inject sẵn — seam tốt cho sidecar) | Nặng (Go server + web + mysql, redis, etcd, minio, ES, rocketmq/pulsar...) | Vừa-thấp — engine agent/workflow mạnh nhưng tenancy trống → fail spec |
| 7 | **LangGraph + Langfuse + agent-chat-ui** (langchain-ai/*, langfuse/langfuse) | MIT (LangGraph, agent-chat-ui) + MIT+`ee/` (Langfuse, ©ClickHouse) | 42.7k / 35.3k / 3.2k | đều active (09→10/2026) | ⚠️ agent-chat-ui = chat UI skeleton, phải tự build workbench | ✅ **Agent loop mạnh nhất nhóm** (graph LLM-driven, interrupt() = HITL first-class); pack = assistant/graph đăng ký trên Server | ❌ Tenancy/auth/RBAC của app phải tự làm (Langfuse có RBAC nhưng chỉ cho lớp trace) | ✅ **Observability tốt nhất** (Langfuse: trace, cost, score) | ❌ Không có marketplace | ✅ Là code — seam tự do nhất | Nặng tổng (LangGraph server + pg/redis + Langfuse: pg, clickhouse, redis, minio, worker) | Vừa — "stack lắp ghép", không phải sản phẩm; đúng nếu muốn tự build front-door |
| 8 | **Letta** (letta-ai/letta) | Apache-2.0 | 25.0k | 2026-09-10 | ⚠️ ADE = dev tool; self-host không có chat.letta.com; end-user UI phải tự build (Agent SDK) | ✅ Agent loop LLM-driven mạnh (memory+tools+approvals qua SDK) | ❌ App Server self-host ~ single-backend; org/RBAC nằm ở Letta Cloud | ⚠️ ADE inspect steps/memory; thiếu run-analytics/cost | ❌ Không có marketplace | ✅ Custom tools qua SDK/MCP | Nhẹ-trung (server + pg) | Thấp — runtime agent tốt nhưng thiếu hẳn lớp product |

## Kill-list (loại thẳng, kèm lý do)

| Platform | Trạng thái verify | Lý do kill |
|----------|-------------------|------------|
| **Flowise** | Repo **archived 2026-08-13**, ★55.5k | Vendor sunset: code freeze 29/7, archive 10-13/8, EOL 31/8/2026 — https://flowiseai.com/sunset. Đáng chú ý: lý do vendor tự viết là "rigid workflow low-code thua coding agents" — đúng luận điểm chọn execution-agent thay vì canvas cứng. Fork được (Apache-2.0) nhưng base code đã chết upstream. |
| **AutoGen Studio** (microsoft/autogen) | pushed_at 2026-04-15; README gắn badge **Maintenance Mode** | Microsoft chuyển hướng sang microsoft/agent-framework; AutoGen Studio chỉ là playground no-code, không tenancy/RBAC/observability sản phẩm. |
| **TaskingAI** | pushed_at **2024-12-02** — ~10 tháng không commit | Chết upstream; khi còn sống cũng là console/backend cho dev, không phải end-user workbench. |
| **Botpress** | Repo MIT active nhưng chỉ chứa integrations/CLI/SDK của **Botpress Cloud** | Platform Studio là SaaS đóng — không self-host được từ repo này → không phải repo-base. |
| **crewAI + AMP** | crewAI MIT ★59.3k active; AMP là proprietary (Helm/OCI, cần license credentials, egress tới registry crewai) | Framework MIT + platform đóng → chỉ lấy được thư viện, không lấy được sản phẩm. Sai class "platform repo-base". |
| **StackStorm** | Apache-2.0, ★6.5k, active | Sai paradigm: event/rule-driven automation (ChatOps ops-era), **không có LLM agent loop**, không có end-user chat workbench; stack rất nặng (rabbitmq+mongo+pg+redis+st2 services). StackStorm Exchange là "packs" đúng nghĩa nhưng cho IT-ops, không phải nghiệp vụ LLM-agent. |
| **Kestra** | Apache-2.0, ★29.0k, active | Deterministic YAML orchestrator: không chat front-door, agent loop không phải LLM-driven; **OSS chỉ basic auth — RBAC/SSO/multi-tenant/audit đều Enterprise** (https://kestra.io/docs/oss-vs-paid). Fail cả front-door lẫn tenancy. |
| **Coze Studio** | Apache-2.0, active (v0.5.1 2026-02) | Đã xếp ở bảng (#6) nhưng nói rõ: **không multi-user permission trong OSS** (xác nhận bởi roadmap issue #2218 + so sánh thứ ba) → end-user enterprise tenancy fail; plugin ecosystem mỏng; stack nặng nhất nhóm. Giữ trong bảng vì agent/workflow engine mạnh, có thể mượn engine mà không lấy tenancy. |

## Top-3 chi tiết

### 1. Dify — sản phẩm gần nhất hình mẫu "chat front-door → packs"
- Front-door: mỗi app (chatbot/agent/chatflow/workflow) publish thành webapp URL / embedded iframe / API — end-user dùng không cần hiểu builder. "Pack" = app trong workspace, hoặc plugin từ marketplace.
- Agent loop: app type **Agent** chạy ReAct/Function-calling LLM-driven; Chatflow/Workflow cho phần cần deterministic; **Human Input node (v1.13.0, 03/2026)** pause flow → form (webapp/email) → decision buttons route nhánh + SSE `human_input_required`/`form_token` để tự render HITL riêng — khớp yêu cầu approval.
- Tenancy/RBAC: CE = 1 workspace, 4 role. **License sửa đổi: cấm vận hành multi-tenant nếu không mua commercial license** + cấm bỏ LOGO khi dùng frontend. Demo OK; product SaaS multi-tenant → bắt buộc thương thảo license hoặc chấp nhận "1 tenant = 1 instance" [suy luận: với spec enterprise multi-tenant thật thì đây là rào cản pháp lý chính].
- Observability: message logs, annotation, monitoring (token usage/active users), tích hợp sẵn Langfuse/LangSmith/Opik; audit trail chi tiết = enterprise.
- Marketplace: plugin_daemon + marketplace.dify.ai — mạnh nhất nhóm (tool/model/agent/extension/bundle), đúng cơ chế "đăng ký domain pack nhanh".
- Sidecar seam: HTTP request node, custom tool qua OpenAPI schema, plugin SDK → governance sidecar gọi được ở 3 lớp. Header/context injection cho tenancy phải tự truyền trong tool payload [suy luận].
- Stack nặng nhất nhóm top-3 (~10 service) — cân nhắc nếu team nhỏ.

### 2. Sim — khớp kiến trúc "registry → publish chat" nhất
- Front-door: **Deploy workflow → Chat** tạo public chat link/embed (multi-turn, file upload, voice; bật hiển thị tool calls/thinking qua stream protocol) — đúng primitive "pack được đăng ký rồi expose thành surface end-user".
- Agent loop: Agent block = LLM tool-calling loop trong canvas visual; workflow deterministic bao quanh; pack = deployed workflow version (có version rollback).
- Tenancy/RBAC: workspace→organization, permission groups, SSO/IdP provisioning, per-member usage limits — self-host mở bằng `ENTERPRISE_ENABLED`/flags (https://docs.sim.ai/platform/enterprise/self-hosted). ⚠️ Trang intro docs nói enterprise features cần subscription cho production [vendor claim] — rào cản giống Dify nhưng ở code ee, license cấu trúc Apache+ee.
- Observability: run history từng block kể cả failure, cost tracked per workspace/member — gần nhất với "cost per run" trong spec; audit logs qua flag.
- Marketplace: integration catalog + templates — yếu hơn Dify; "pack" = workflow/template, chưa có registry-marketplace thật.
- Sidecar seam: HTTP block, MCP tool, custom blocks (TS) — đủ cho governance sidecar.
- Stack nhẹ (~3-4 service) — thân thiện team nhỏ nhất nhóm top.

### 3. Activepieces — primitive "flow→tool/chat" sạch nhất, MIT core
- Front-door: public **Chat page + Forms page per flow** (trigger `@activepieces/piece-forms`: `chat_submission`/`form_submission`) — end-user chat không cần account; Agents feature có tool gating + approval.
- Agent loop: Agent với MCP tools; **flow dùng MCP trigger tự động thành callable tool** (`{toolName}_{flowId}`) — đây là cơ chế "đăng ký nghiệp vụ pack → thành tool" trong sáng nhất của cả 15 ứng viên.
- HITL: Human Approvals piece — run pause tới 30 ngày, người duyệt không cần account.
- Tenancy/RBAC: projects + members ở core; phần chat-assistant platform (`ee/chat`) và nhiều RBAC nằm trong `ee/` — kiểm tra kỹ ranh giới MIT/ee trước khi build [suy luận: demo được, product cần audit `packages/ee/`].
- Observability: run history + issues; thiếu model-cost tracking.
- Marketplace: 400+ pieces + MCP catalog — không phải pack-registry nhưng connector coverage tốt.
- Sidecar seam: Piece SDK (TS), MCP server per project, HTTP piece — tốt.
- Stack nhẹ (~3 service). Weakness chính: end-user surface là trang chat/form đơn giản — chưa phải "workbench" có task list/artifact preview; phải tự build phần đó hoặc embed.

## Nhận định: platform khớp nhất "chat front-door → registered nghiệp vụ packs"

- **Khớp product hoàn chỉnh nhất: Dify.** Đây là ứng viên duy nhất có sẵn cả chuỗi: đăng ký app/plugin (pack registry qua marketplace + workspace) → publish → end-user chat surface → HITL native → observability. Hai lỗ hổng lớn: (a) license cấm multi-tenant khi self-host product hoá (demo waived, product phải mua license hoặc thiết kế 1-tenant-1-instance); (b) CE chỉ 1 workspace nên tenancy enterprise phải làm lại.
- **Khớp contract kiến trúc nhất: Sim** — "registered workflow → Chat deploy" gần như là spec viết từ Sim docs; governance (org/SSO/limit/cost per workspace) đúng tầng "control plane"; nhưng marketplace/registry mỏng và ee-license production cần kiểm chứng.
- **Khớp primitive 'pack→tool' nhất: Activepieces** — flow-as-MCP-tool + public chat/form + approval; nhưng thiếu workbench artifact-rich cho end-user.
- [suy luận] Với mục tiêu "demo nhanh đúng hình mẫu rồi quyết build/buy": **Dify** cho demo đầy đủ nhất; **Sim** nếu ưu tiên stack nhẹ + governance model giống control-plane; **Activepieces** nếu muốn primitive đăng-ký-pack sạch và MIT core. Cả 3 đều có seam gọi governance sidecar (HTTP/plugin/MCP) nên lớp governance của sản phẩm không bị khóa vào vendor runtime.
- [suy luận] Nghịch lý đáng ghi nhận: 2 ứng viên "canvas workflow" điển hình vừa chết hoặc suy giảm (Flowise archived, AutoGen Studio maintenance) — củng cố giả thuyết base nên là **agent-loop + registry**, không phải canvas làm hero. Nếu quyết định tự build front-door trên runtime mạnh thay vì fork product, combo **LangGraph + Langfuse + agent-chat-ui** (#7) là phương án "platform-less" đáng cân nhất — agent loop + tracing/cost tốt nhất nhóm, đổi lấy việc tự viết tenancy + marketplace + workbench.

## Ghi chú license (dù demo đã waived)

- Dify: Apache-2.0 sửa đổi — **cấm multi-tenant service + giữ LOGO** khi dùng frontend (https://github.com/langgenius/dify/blob/main/LICENSE).
- n8n: Sustainable Use License — chỉ internal/non-commercial; `.ee.` cần enterprise license (LICENSE.md).
- Sim: Apache-2.0; enterprise features (org/SSO/audit/permission groups) là license riêng cho production, self-host mở kỹ thuật bằng env flags (docs.sim.ai).
- Activepieces/Langfuse: MIT ngoài `ee/`; code ee hiện diện trong repo nhưng license riêng.
- Windmill: **AGPLv3 mặc định** — copyleft ảnh hưởng product hoá.
- Kestra: Apache-2.0 nhưng RBAC/multi-tenant/audit là Enterprise-only về tính năng.
- AutoGen: repo hiện gắn CC-BY-4.0 + maintenance mode.
- crewAI framework MIT; AMP đóng (license credentials bắt buộc cả khi self-host Helm).

## Nguồn chính

- Repo metadata + LICENSE: github.com/{langgenius/dify, coze-dev/coze-studio, simstudioai/sim, n8n-io/n8n, activepieces/activepieces, FlowiseAI/Flowise, windmill-labs/windmill, kestra-io/kestra, StackStorm/st2, langchain-ai/langgraph, langchain-ai/agent-chat-ui, langfuse/langfuse, microsoft/autogen, crewAIInc/crewAI, letta-ai/letta, TaskingAI/TaskingAI, botpress/botpress} (GitHub API, 2026-10-03)
- https://flowiseai.com/sunset — Flowise EOL timeline
- https://github.com/microsoft/autogen — banner Maintenance Mode → agent-framework
- https://docs.sim.ai/introduction, /platform/self-hosting, /platform/enterprise/self-hosted, /workflows/deployment/chat
- https://docs.dify.ai/en/self-host/use-dify/workspace/readme; /en/cloud/use-dify/nodes/human-input; https://dify.ai/blog/the-human-input-node-bringing-human-judgment-into-automated-workflows
- https://docs.n8n.io/deploy/host-n8n/community-edition-features; https://n8n.io/pricing/
- https://github.com/activepieces/activepieces/blob/main/.agents/features/{chat,human-input,mcp}.md; https://www.activepieces.com/product/ai-agent-builder
- https://www.windmill.dev/docs/flows/flow_as_chat; /docs/core_concepts/{audit_logs,roles_and_permissions,ai_generation}
- https://kestra.io/docs/oss-vs-paid; /docs/enterprise/auth/rbac
- https://github.com/coze-dev/coze-studio (README, security warning), releases v0.5.x; https://github.com/coze-dev/coze-studio/issues/2218 (roadmap, yêu cầu multi-user); https://news.aibase.com/news/19989
- https://docs.letta.com/self-hosting/
- https://docs-platform.crewai.com/platform/en/introduction; https://enterprise-docs.crewai.com/installation/installation
- https://medium.com/@cyan747/comparison-of-ai-development-tools-key-difference-facts-between-dify-and-coze-studio-open-source-3a3657b0a60c [nguồn thứ ba, dùng để cross-check tenancy Coze]
