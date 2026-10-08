# FAC audit — Frappe Assistant Core làm read-path transport?

**Ngày:** 2026-10-08 · **Loại:** docs-only spike (không sửa code) · **Commit audit:**
`buildswithpaul/Frappe_Assistant_Core` @ `99deda4` (tag release v3.0.0, nhánh `main`, clone vào `/tmp` — không commit).

**Verdict: PARTIAL → dùng được cho read-path với điều kiện cấu hình + 2 tool phải tắt + AGPL constraint.**

FAC enforce Frappe DocPermissions + per-doc/user permissions trên đường đọc chính
(`get_document`, `list_documents`, `search_documents`, `generate_report`), có audit
log per-call + correlation headers, transport là JSON-RPC/HTTP thuần — kernel nối
được bằng client mỏng. Nhưng: (a) một số tool đọc bypass row-scope
(`analyze_business_data`, `run_database_query`, Query Reports theo thiết kế
Frappe); (b) write surface lớn phải tắt bằng config vì Q-W2-4 đã chốt writes qua
bridge whitelisted methods; (c) license **AGPL-3.0** → chỉ dùng được theo kiểu
"install app trong site + nói chuyện qua wire", không vendor/fork-proprietary; (d)
maintainer gần như 1 tổ chức (bus-factor), repo còn trẻ.

---

## 1. Permission enforcement

### Cơ chế (đọc code thật, không tin README)

Mỗi request MCP đi qua 4 tầng:

1. **Auth endpoint** — `api/fac_endpoint.py:330` `handle_mcp` (whitelisted
   `allow_guest=True`, tức Frappe framework không tự reject guest — nhưng
   `_authenticate_mcp_request` bên trong enforce token). Hai phương thức:
   `Bearer <oauth>` qua DocType `OAuth Bearer Token` (check `status` +
   `expiration_time`, `fac_endpoint.py:183-206`) hoặc
   `token <api_key>:<api_secret>` so với `User.api_secret` giải mã
   (`fac_endpoint.py:248-276`). Sau auth → `frappe.set_user(user)` → mọi check
   permission chạy **trong quyền user gọi**, không phải service-account nới quyền.
2. **Per-user gate** — `_check_assistant_enabled` đọc field `assistant_enabled`
   trên User; không bật → PermissionError (`fac_endpoint.py:43-51`, gate tại
   `fac_endpoint.py:378-381`). Default là disabled (issue #112 yêu cầu rõ ràng
   điều này — xem §5).
3. **Per-request tool registry** — `_build_tool_registry()` gọi
   `registry.get_available_tools(user=frappe.session.user)`
   (`fac_endpoint.py:84`), filter theo `FAC Tool Configuration.enabled`
   + `FAC Tool Role Access` (`core/tool_registry.py:113-196`, 218-262).
   `tools/call` chỉ chạy tool nằm trong registry vừa build
   (`mcp/server.py:376-390` → `tool_adapter.py:43-45` → `BaseTool._safe_execute`).
4. **Trong tool** — các document tool gọi `validate_document_access(user, doctype,
   name, perm_type)` (`core/security_config.py:452-521`):
   - doctype-level: `frappe.has_permission(doctype, perm_type, user=user)` —
     `security_config.py:481`;
   - per-document: `frappe.has_permission(doctype, perm_type, doc=name, user=user)`
     — `security_config.py:486`. Đây là cùng check REST
     `GET /api/resource/<dt>/<name>` dùng → share/owner/User Permissions
     (apply_user_permissions trên DocPerm) đều được áp [cơ chế Frappe framework —
     verify bằng đọc code FAC, không chạy được Frappe runtime trên máy này];
   - chặn write/delete trên doc đã submit (`security_config.py:493-513`);
   - chặn mutate vào `WRITE_PROTECTED_DOCTYPES` (Server Script, DocType, DocPerm,
     User Permission, Workflow…) bất kể DocPerms — `security_config.py:286-315`,
     guard tại `:443-449`.

### Tool cụ thể

| Tool | Cơ chế đọc | Cite |
|---|---|---|
| `get_document` | `validate_document_access` (read, doc-level) + `filter_sensitive_fields` theo role | `plugins/core/tools/get_document.py:82-104` |
| `list_documents` | `validate_document_access` + `frappe.get_list(ignore_permissions=False)` → permission_query_conditions + user-perms áp dụng; User doctype tự giới hạn về chính mình cho role thấp | `list_documents.py:325-330`, `:370-377`, `:338-342` |
| `search_documents` | global-search hits re-check qua `frappe.get_list` (issue #189 fix — index chỉ intersect doctype-read, không phải row-level); `search_link` delegate `frappe.desk.search.search_link` (standard_queries + user perms) | `search_tools.py:204-256`, `:223-229`, `:380-387` |
| `generate_report` | `has_permission("Report","read",name)` rồi delegate `frappe.desk.query_report.run` | `report_tools.py:53`, `:261`, `:386`, `:497` |
| `extract_file_content` | `requires_permission="File"` + check `has_permission(attached_doctype,"read",attached_name)`; private file không gắn doc → System Manager only | `extract_file_content.py:75`, `:250-258` |

### Path leak xuyên user/company scope — CÓ

- **`analyze_business_data`** — check `has_permission(doctype,"read")`
  (`analyze_business_data.py:127`) nhưng fetch bằng **`frappe.get_all`**
  (`analyze_business_data.py:211`) = `ignore_permissions` → **bỏ qua
  permission_query_conditions + User Permissions** → user có Company-scope vẫn
  đọc/aggregate được data mọi company. ⇒ *Tắt tool này cho bridge user.*
- **`run_database_query`** — `frappe.db.sql(query)` thô
  (`run_database_query.py:203`), không có row-scope nào. Gate duy nhất là role
  `System Manager` (`:92-97`) + blocklist keyword xem §6. ⇒ *Không cấp System
  Manager cho FAC user; tắt tool.*
- **Query Reports qua `generate_report`** — Query Report là SQL admin-authored;
  Frappe check quyền trên Report + ref doctype nhưng **không inject row-level
  user permissions** vào SQL [đặc tính framework Frappe, không phải bug FAC —
  suy luận từ cách `_execute_query_report` gọi `query_report.run`,
  `report_tools.py:261-390`]. ⇒ *Bridge phải whitelist từng report name.*
- **`list_documents` không leak** — `ignore_permissions=False` đúng chuẩn;
  nhưng lưu ý `total_count` cũng qua `get_list` nên không đếm lộ hàng.
- **Dead code gây hiểu nhầm:** `ROLE_TOOL_ACCESS`/`BASIC_CORE_TOOLS`
  (`security_config.py:28-109`) và `check_tool_permissions`
  (`utils/permissions.py:26-45`) **không có call site** — enforcement thật nằm ở
  `FAC Tool Configuration` + `FAC Tool Role Access`. Đọc nhanh sẽ tưởng có
  role-matrix cứng; thực tế là config-per-site.

## 2. Write vs read surface

Đếm theo `self.name` trong `frappe_assistant_core/plugins/**/tools/` — **31 tool**
(README ghi "24 built-in" [không khớp — có thể không đếm browser/viz/chatgpt
tools; suy luận]).

- **Read (12):** `get_document`, `list_documents`, `search_documents`,
  `search`, `fetch`, `get_doctype_info`, `report_list`, `report_requirements`,
  `generate_report`, `get_pending_approvals`, `list_user_dashboards`,
  `extract_file_content`.
- **Read-nhưng-nguy-hiểm (3):** `analyze_business_data` (get_all bypass),
  `run_database_query` (raw SQL), `run_python_code` (exec subprocess, SM-gated).
- **Write/mutate (16):** `create_document`, `update_document`,
  `delete_document`, `submit_document`, `run_workflow`, `send_email` (không có
  permission check nào trong `execute` — `send_email.py:82-115`),
  `generate_document`, `create_dashboard`, `create_dashboard_chart`,
  `migrate_visualization`, 6× `browser_*` (UI automation).

**Restrict về read-only được không?** Có, không cần fork: `FAC Tool
Configuration.enabled` tắt per-tool + `FAC Tool Role Access` chặn per-role
(`tool_registry.py:113-196`). `tool_category` (`read_only`/`write`/`read_write`/
`privileged`) có sẵn để audit cấu hình (`tool_category_detector.py:13-39`).
Lưu ý: không có "read-only mode" một-nút — phải tắt ~19 tool từng cái per site
(script trong bridge deploy). Writes Q-W2-4 vẫn qua bridge methods như đã chốt;
FAC chỉ phục vụ đọc.

## 3. Idempotency / audit surface

- **Audit log: có, built-in, không tắt được.** Mọi `_safe_execute` ghi
  `Assistant Audit Log` DocType: `user`, `status` (Success/Error/Timeout/
  Permission Denied), `execution_time`, `target_doctype/name`, `input_data`
  (args đã sanitize — `***REDACTED***` cho key nhạy cảm,
  `base_tool.py:31-65`), `output_data` (cap 50KB, flag `output_truncated`),
  `error_message/type/traceback` (`base_tool.py:397-441` →
  `utils/audit_trail.py:119-143`). Insert `ignore_permissions=True` — hợp lý
  vì là sink hệ thống. Retention: cron daily `cleanup_old_logs` đọc
  `audit_log_retention_days` (`hooks.py:150`,
  `assistant_core/server.py:170-177`). Query-scope: Assistant User chỉ thấy
  log của mình (`utils/permissions.py:56-73`).
- **Trace correlation: có.** `Mcp-Session-Id` header hoặc
  `X-Assistant-Session-Id`/`X-Assistant-Client-Id` → `frappe.local.assistant_*`
  → ghi vào `client_id`/`session_id` của audit row (`mcp/server.py:256-287`,
  `audit_trail.py:130-133`). ⇒ Kernel truyền `workrun_id` vào
  `X-Assistant-Session-Id` là join được ngay với ledger.
- **Idempotency: không có.** Không một cơ chế nào (grep `idempot` chỉ hit code
  chat/OAuth không liên quan). Read-path không cần; nếu sau này lỡ dùng FAC cho
  write thì retry = double-execute — thêm lý do giữ writes ở bridge methods.

## 4. Transport / MCP shape

- Endpoint: `POST /api/method/frappe_assistant_core.api.fac_endpoint.handle_mcp`,
  JSON-RPC 2.0, MCP **StreamableHTTP**, protocol `2025-06-18`
  (`fac_endpoint.py:330-344`, `mcp/server.py:299`). Response là JSON document
  hoàn chỉnh per POST (`mcp/server.py:443-459`) — **không cần SSE** cho
  tools/list hay tools/call; notifications nhận 202 (`mcp/server.py:191-197`).
  Methods: `initialize`, `tools/list`, `tools/call`, `resources/*`,
  `prompts/*`, `ping` (`mcp/server.py:211-234`).
- **Kernel shim nối được không?** Shim hiện tại (`src/ewcp/mcp/server.py`) là
  MCP *server* stdio-NDJSON — khác vai trò (server ≠ client) và khác
  transport. Nhưng shape protocol giống hệt (JSON-RPC initialize/tools.list/
  tools.call, shim đã declare `2025-06-18` ở `server.py:44`). ⇒ Cần một **MCP
  HTTP client mỏng** trong kernel (~150 LOC, httpx đã là dep): POST
  `{"jsonrpc":"2.0","id":n,"method":"tools/call","params":{...}}` +
  `Authorization: token <key>:<secret>` + `X-Assistant-Session-Id`. Không cần
  `mcp` SDK. Ngoài wire ra thì shim pattern (method dispatch, error mapping
  -32700/-32602…) copy được y nguyên.

## 5. Maintenance health

- **License: AGPL-3.0-or-later** (`pyproject.toml:423`, `LICENSE`). Có
  `COMMERCIAL.md` — dual-licensing qua maintainer, services qua Promantia.
  Hệ quả: install FAC nguyên bản trong site khách + gọi qua HTTP → kernel/bridge
  không phải derivative work, ổn. **Không được** import module FAC vào bridge
  in-process hay fork-sửa-đóng — cả hai kéo bridge thành AGPL [đánh giá license
  quen thuộc; giả định mức counsel-level cần xác nhận nếu muốn ship fork].
- **Stars/forks/issues:** 319★ / 193 forks / 7 open issues; tạo 2025-06-21
  (repo ~15 tháng tuổi). Contributors gần như 1 tổ chức: `buildswithpaul` (96),
  `paulpromantia` (73) — Paul Clinton là founder Promantia → **bus-factor ≈ 1
  org**; `rachana-promantia` (16) cùng công ty.
- **Cadence:** v3.0.0 release 2026-09-23; commits đều từ 2026-08 → 2026-09
  (git log). Security-fix track record tốt gần đây: #189 (row-perms search),
  #197 (per-request registry), #249 (read-blocklist → WRITE_PROTECTED), #232 —
  đều cite trong code.
- **Open issues đáng chú ý** (fetch GitHub 2026-10-08): #126 file-leak
  (đã thấy fix `extract_file_content.py:250-258` trong code — issue vẫn mở,
  có thể residual), #125 deprecated-visualization raw SQL (tool
  `create_visualization` không còn trong code — chỉ còn tên trong
  `BASIC_CORE_TOOLS` dead config), #124 admin-endpoint (**xác nhận còn**:
  `plugin_api.py:108` `get_available_tools` và `:130` `refresh_tool_registry`
  không có `only_for` trong khi các endpoint khác trong file có —
  read/refresh-only nhưng là config-surface leak cho user thường),
  #112 assistant-enabled default (hiện đã opt-in đúng ý issue).
- **Frappe v16:** CI matrix chạy `version-15` **và** `version-16`
  (`.github/workflows/ci.yml:24-29`, python 3.14); README:107 ghi rõ
  "Requires Frappe v15 or v16". ⇒ Tương thích v16 đúng như foundation ta.

## 6. Security posture

- **Input validation:** `validate_arguments` check required + JSON-schema
  types (`base_tool.py:112-140`) — nông (không check enum/string-shape sâu),
  các tool tự validate thêm (vd `search_documents._clamp_limit`).
- **SQL injection:** các tool chính không nối chuỗi input vào SQL — filters đi
  qua `frappe.get_list` (parameterized). Raw-SQL chỉ ở 2 chỗ user-controlled:
  `run_database_query` (SM-gated; blocklist check `" KW "` trong query đã strip
  comment — `run_database_query.py:147-189`; **holes:** `INTO`, `LOAD_FILE`,
  `SLEEP`, `BENCHMARK` không nằm trong list [đọc từ list keyword `:160-173`])
  và `ReadOnlyDatabase` trong sandbox python (giống lỗ hổng,
  `read_only_db.py:107-145`). Audit prompts/resources handlers có
  `frappe.db.sql` nhưng trên doctype nội bộ FAC, không từ tool args
  (`api/handlers/prompts.py:122`, `resources.py:98`).
- **Prompt-injection surface:** tool descriptions chỉ hướng dẫn dùng tool, không
  yêu cầu dangerous ops. Ngược lại `run_python_code` description **khuyến khích**
  model fetch data trong code (`run_python_code.py:111-121`) — gián tiếp khuyến
  khích exec-path; SM-gate giảm thiểu. `send_email` không check permission → nếu
  để enabled, prompt-injection từ nội dung doc đọc được có thể lừa agent gửi mail
  exfil — thêm lý do tắt mọi tool ngoài read-set.
- **Auth endpoint:** Bearer + api-key như §1; rate-limit không thấy [không tìm
  thấy — có thể thiếu, nên đặt sau reverse proxy có throttle]. OAuth dynamic
  client registration là guest POST (`oauth_registration.py:70`,
  `allow_guest=True`) — tắt bằng `enable_dynamic_client_registration` nếu không
  cần. `server_enabled` trong Settings **không** được check ở `handle_mcp` —
  tức flag đó không phải kill-switch cho MCP endpoint [đọc `fac_endpoint.py`
  toàn bộ không thấy reference].
- **Sensitive-field filtering:** `filter_sensitive_fields` redact theo role cho
  `password/api_key/…` + `ADMIN_ONLY_FIELDS` (`security_config.py:112-274`,
  `:377-420`) — nhưng chỉ áp cho Assistant User; "Default" role (mọi user khác,
  `get_user_primary_role` `:524-545`) **không** được strip ADMIN_ONLY — chỉ
  SENSITIVE. ⇒ Bridge user nên gán role "Assistant User" hoặc role thấp nhất.

## Verdict: **PARTIAL — dùng cho read-path, với cấu hình bắt buộc**

### Integration shape

```
kernel ──CapabilityGateway grant check──> MCP HTTP client (mới, ~150 LOC)
      ──Authorization: token key:secret, X-Assistant-Session-Id=workrun_id──>
FAC handle_mcp ──per-user filtered registry──> tool._safe_execute
      ──frappe DocPerms + User Perms (trong-quyền bridge-user)──> ERPNext data
```

- **CapabilityGateway wrap ở kernel**: grant theo TaskRequest scope → whitelist
  tool name + doctype + report name trước khi call. FAC's enforcement là lớp
  thứ hai (per-user ERP), không thay thế gateway.
- **Cấu hình bắt buộc per site** (script hóa trong bridge deploy):
  1. FAC user riêng (service-account), `assistant_enabled=1`, role "Assistant
     User" (được ADMIN_ONLY strip), **không** System Manager, User Permissions
     scope theo Company cần thiết;
  2. Disable ít nhất: mọi write tool + `run_database_query` +
     `run_python_code` + `analyze_business_data` + `send_email` + `browser_*`
     + `generate_document` (+ toàn bộ chat module giữ disabled — default);
  3. `generate_report`: chỉ cho phép list report tên-cụ-thể ở tầng gateway;
     Query Reports không được gọi trừ khi SQL đã review company-scope;
  4. Tắt `enable_dynamic_client_registration` nếu không dùng OAuth flow động;
     auth bằng api_key:secret cho service-account.
- **Còn thiếu phải tự build** (không có trong FAC):
  - Company-scope hook ở tầng gateway (FAC không có khái niệm tenant-scope;
    enforcement thật vẫn là User Permissions của bridge user — đủ cho
    get/list/search, không đủ cho analyze/reports → 2 tool đó không dùng);
  - Idempotency/dedup ở ledger (FAC không có — read nên OK);
  - Audit adapter: kéo `Assistant Audit Log` rows (join qua
    `X-Assistant-Session-Id=workrun_id`) về EWCP evidence bundle;
  - MCP client phía kernel như §4.
- **AGPL check cho plan**: chỉ `bench get-app` stock FAC + gọi HTTP. Bridge app
  `erp-ewcp-bridge` không import `frappe_assistant_core.*` — nếu sau này cần
  sửa FAC, fork vẫn AGPL và phải publish fork (không phải vấn đề nếu fork public).

### Khi nào chuyển thành SKIP

Nếu founder muốn read-path *chỉ đọc một tập nhỏ DocType do ta định nghĩa* với
kiểm soát tuyệt đối → bridge-read methods (blueprint path) rẻ hơn vì không phải
quản FAC config surface + plugin/tool inventory 31 tool + upgrade FAC. FAC đáng
giá nhất khi muốn **generic read across nhiều DocType** + per-user auth + audit
sẵn — đúng Phase A4 read intent.

## Open questions cho founder

1. AGPL-3.0: chấp nhận mô hình "install stock + HTTP only", hay muốn email
   maintainer hỏi dual-license/commercial ngay từ đầu (rẻ nhưng chậm)?
2. FAC user model: một service-account chung với User Permissions rộng, hay
   map từng EWCP tenant-user → một Frappe user riêng (audit đẹp hơn, setup
   nặng hơn)?
3. Query Reports (SQL admin-authored, vốn không row-scoped): cần cho agent gọi
   không, hay chỉ Script Reports + document reads?
4. `analyze_business_data`/`run_database_query` disable luôn, hay giữ
   `run_database_query` cho một ops-user riêng (không phải bridge user)?
5. Pin version nào: `v3.0.0` (mới nhất, kéo cả FAC Chat surface — default off)
   hay `v2.5.1` (gọn hơn, chưa có chat module)?
