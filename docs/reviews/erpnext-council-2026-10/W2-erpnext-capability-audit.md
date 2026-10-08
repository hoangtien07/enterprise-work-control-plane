# W2 — ERPNext/Frappe Capability Audit

**Role:** ERPNext/Frappe capability auditor · **Ngày:** 2026-10-08
**Nhiệm vụ:** audit toàn bộ requirement integration của spec §6 (`1.txt`,
665 dòng — Odoo → thay bằng ERPNext) trên fork `hoangtien07/erpnext`
(mirror upstream `frappe/erpnext@version-16`) và framework
`frappe/frappe@version-16` (v16.51.0, clone local, cite path:line),
đối chiếu `ERPNext_EWCP_Implementation_Blueprint_2026.md`.

Tất cả path cite dưới đây là code thật trên box:
`~/repos/erpnext` (= upstream `frappe/erpnext` tip `7474d9e`, v16.50.0)
và `~/repos/frappe-v16` (= `frappe/frappe` `6b450a1`, v16.51.0).

---

## 0. Tóm tắt verdict

**GO với 3 điều kiện build.** ERPNext/Frappe đáp ứng spec §6 đầy đủ —
API surface rộng hơn spec giả định cho Odoo, permission model có
tương đương record-rules, transaction semantics có đúng ràng buộc spec
lo (và giải pháp tương đương), licensing sạch hơn Odoo rõ rệt, và
không có Odoo-Online-style API gating.

3 thứ Frappe **không cho sẵn** và phải build trong bridge app:
1. **Idempotency-key layer** cho writes (§3, §6.2 của spec) — Frappe
   REST không có khái niệm này.
2. **Company-scope hardening** — `permission_query_conditions` hook +
   User Permission trên `Company`; ERPNext core **không** đăng ký hook
   này (`erpnext/hooks.py` chỉ có `has_permission` + `doc_events`).
3. **Business-atomic whitelisted methods** trong `erp-ewcp-bridge` app —
   thay vì để agent gọi doc-API thô cho multi-step writes.

Đe dọa native-AI (spec §2, "ERP vendor đã có AI agent") **thấp ngay
bây giờ**: zero LLM code trong core (grep-verified), nhưng
`frappe/flow_client` (AGPL, "AI agents for Frappe", chưa release)
đúng hình dạng threat dài hạn — xem §5.

---

## 1. API surface — ĐẦY ĐỦ, rộng hơn giả định của spec

Spec §6 giả định kiến trúc Odoo JSON-2. Frappe có 2 REST generations +
RPC chung trên cùng mount map
(`frappe/api/__init__.py:88-101` — `API_URL_MAP` mount `/api` cho v1,
`/api/v1`, `/api/v2`):

| Surface | Endpoint | Code | Trạng thái |
|---|---|---|---|
| REST v1 | `GET/POST /api/resource/<doctype>`, `GET/PUT/DELETE /api/resource/<doctype>/<name>`, `POST /api/resource/<doctype>/<name>` (gọi doc-method) | `frappe/api/v1.py:144-152` | Ổn định, legacy |
| REST v2 | `GET/POST /api/v2/document/<doctype>`, `GET/PATCH/PUT/DELETE .../<name>`, `/doctype/<doctype>/meta`, `/doctype/<doctype>/count`, `GET .../<name>/copy` | `frappe/api/v2.py:274-301` | Mới hơn, typed hơn |
| RPC | `/api/method/<dotted.method>` và `/api/method/<doctype>/<method>` | `frappe/api/v1.py:145`, `frappe/api/v2.py:280-286`; dispatch `frappe/handler.py:66-84` (`execute_cmd` → `is_whitelisted` + `is_valid_http_method`) | Bắt buộc `@frappe.whitelist()` (`frappe/__init__.py:439,479`) |
| Whitelisted client ops | `frappe.client.get_list/get/insert/insert_many/save/submit/delete/rename_doc/set_value` | `frappe/client.py:27,95,184,221,232,246,260,271,297` | `insert_many` = bulk create trong 1 request |
| Upload | `POST /api/method/upload_file` | `frappe/handler.py:129`, `frappe/api/v2.py:279` | `allow_guest` gated theo System Settings |
| Server-side custom API | Server Script type `API` → expose `/api/method/<api_method>` không cần deploy | `frappe/core/doctype/server_script/server_script.py:83` (script_type literal), `:35` (api_method), `:267` (`execute_api_server_script`) | No-deploy endpoints; restricted exec context |
| Version detect | `GET /api/method/frappe.utils.change_log.get_versions` | `frappe/utils/change_log.py:104-105` | Trả app versions cài đặt |
| Health | `GET /api/method/ping` | `frappe/api/v2.py:278` | Guest-OK |

**Auth** (`frappe/auth.py`):
- `Authorization: token <api_key>:<api_secret>` và
  `Authorization: Basic base64(api_key:api_secret)` —
  `validate_auth_via_api_keys` (`auth.py:695-719`),
  `validate_api_key_secret` (`auth.py:721-740`): key pair gắn **User**
  doctype, `enabled` check, secret lưu dạng encrypted
  (`get_decrypted_password`). Official docs:
  https://docs.frappe.io/framework/user/en/api/rest (verified).
- **OAuth2 provider đầy đủ**: `frappe/oauth.py`
  (`OAuthWebRequestValidator` — client_id/redirect_uri/scopes/
  response_type validation) + doctypes `oauth_client`,
  `oauth_bearer_token`, `oauth_scope`, `oauth_provider_settings`,
  `oauth_authorization_code` (`frappe/integrations/doctype/`). Bearer
  token map về `user` + `scopes` và `frappe.set_user(user)`
  (`auth.py:682-689`) → **user-delegated credentials hoạt động**,
  đúng spec §6.1.
- Session cookie auth + CSRF (`auth.py:81-90`), Social Login Keys
  (inbound SSO), 2FA/OTP (`auth.py:159`).
- `Frappe-Authorization-Source` header phân biệt nguồn token
  (`auth.py:705`).

**Realtime**: `frappe/realtime.py` `publish_realtime()` (`:21-50`) —
Redis pub/sub → Node socket.io server (`socketio.js`, `realtime/`
dir, port 9000 default, `frappe/public/js/frappe/socketio_client.js`).
Có `after_commit=True` — emit chỉ sau khi txn commit (tránh broadcast
dữ liệu chưa persist). Rooms theo site/user/doctype/docname/task_id.

**Webhooks outbound**: `frappe/integrations/doctype/webhook/` —
Webhook doctype fire trên doc events (`after_insert`, `on_update`,
`on_submit`, `on_cancel`, `on_update_after_submit`… `webhook.py:45-50`),
condition expression (`validate_condition` `:85`), payload template
Jinja, **HMAC `webhook_secret`** (`:57,115-118,227` — header
`X-Frappe-Webhook-Signature`), enqueue qua RQ
(`enqueue_webhook` `:148`), retry log vào `Webhook Request Log`
(`log_request` `:192-216`). `run_webhooks` gọi từ
`document.py:1265` trong `run_method` của mọi doc lifecycle event.

**Audit/observability sẵn có** (`frappe/core/doctype/`):
`api_request_log` (bật qua System Settings `log_api_requests`,
`api/__init__.py:46-53`), `activity_log`, `access_log`,
`audit_trail`, `version` (document change history), `error_log`,
`permission_log`, `scheduled_job_log`, `view_log`.
**Correlation ID**: `X-Frappe-Request-Id` header được monitor bắt
(`frappe/monitor.py:81-84`) — bridge có thể truyền WorkRun id.

**Rate limiting**: `frappe/rate_limiter.py` — site-config
`rate_limit.limit/window` (`:16-18,48-49`), trả 429.

**Attack-both-sides** (vì sao API surface có thể *không* đủ):
- Token = toàn bộ quyền của user sở hữu — không có OAuth-scope-style
  narrowing cho api_key pair. Muốn scoped token phải tạo service user
  + role perms (pattern chuẩn, nhưng là convention không phải
  enforced object). [verified: `auth.py:729-740` chỉ check
  api_key/enabled, không có per-token scope]
- `/api/resource` v1 không có bulk; `insert_many` chỉ qua RPC
  `frappe.client.insert_many`.
- `cmd`-style POST RPC deprecated, removal v17
  (`frappe/app.py:147-152`) — mọi integration phải đi `/api/method`.
- Không có schema/OpenAPI publish sẵn — contract phải tự maintain
  (blueprint topology có `integration-contracts/` repo đúng chỗ này).

---

## 2. Permission model — tương đương record-rules, cơ chế khác

Ba lớp, tất cả chạy cho **mọi** API call (auth user = permission
subject):

| Lớp | Cơ chế | Code |
|---|---|---|
| Role perms (DocPerm/Custom DocPerm) | read/write/create/submit/cancel/... per role, permlevel, `if_owner` | `frappe/permissions.py:284` (`get_role_permissions`), `:316-319` (perm applicability, if-owner) |
| **User Permissions** (record-level) | `{allow: DocType, for_value, applicable_for, apply_to_all_doctypes, is_default, hide_descendants}` — allowlist record/hierarchy per user | `frappe/core/doctype/user_permission/user_permission.py:26-28,95-152` (descendants expansion `:131-138`); check `has_user_permission` `permissions.py:353-480` — **kể cả trên link fields** (`check_user_permission_on_link_fields` `:418-477`) |
| `permission_query_conditions` | hook → raw SQL fragment inject vào **mọi** list query — tương đương trực tiếp Odoo record rules | `frappe/model/db_query.py:1164-1182` (hook + Server Script `permission_query` type `server_script.py:83`); `build_match_conditions` `:1032-1153` tự sinh conds từ User Permissions |
| DocShare | share từng document lẻ | `frappe/share.py`, `core/doctype/docshare` |
| Field-level | `apply_fieldlevel_read_permissions` khi đọc doc | `frappe/api/v2.py:52-60`, `client.py:114-115` |

REST paths đã enforce: `document_list`/`get` → `frappe.get_list`
(permission-checked, `frappe/__init__.py:1363`) + `has_permission`
throw `PermissionError` (`client.py:135-136,177-178`);
`read_doc` → `doc.check_permission("read")` (`v2.py:52-60`).

**Multi-company (spec §9 "Odoo multi-company scope mapping" →
ERPNext):** ERPNext core **không đăng ký**
`permission_query_conditions` trong `erpnext/hooks.py` (grep-verified:
chỉ `has_permission: erpnext.check_app_permission` `:20` và
`doc_events` `:377`). Cơ chế chuẩn ERPNext là **User Permission trên
DocType `Company`** — convention nằm trong code:
`employee.py:197-208` tự `add_user_permission("Employee", ...)` +
`add_user_permission("Company", self.company, ...)` khi tạo Employee.
Vì User Permission chống trên link fields (`permissions.py:418-477`),
mọi document có link `company` tự động scoped.

**Attack-both-sides:**
- (+) Mạnh hơn Odoo record rules ở tính fail-closed: User Permission
  là allowlist — không có permission → deny mặc định
  (`permissions.py:359` return False path). Hierarchy-aware
  (`hide_descendants`) cho Company/Account/Warehouse trees.
- (−) Yếu hơn ở chỗ: scoping theo attribute phi-link hoặc điều kiện
  phức tạp (vd "chỉ SO của team region X") cần custom
  `permission_query_conditions` hook trong bridge app — ERPNext
  không ship sẵn cho Company (phải build).
- (−) **Footgun**: `frappe.get_all` (`__init__.py:1386`) *bỏ* permission
  check — bất kỳ custom server code nào dùng `get_all` thay `get_list`
  là bypass. Bridge app phải chuẩn này + lint. Tương tự
  `doc.get()`/`frappe.db.get_value` không check quyền per-record.
- (−) `apply_strict_user_permissions` là System Setting
  (`permissions.py:368-380`) — cần bật rõ ràng cho hard mode; mặc
  định cho phép doc không có link-field value.

---

## 3. Transaction semantics — ràng buộc của spec ĐÚNG, giải pháp tương đương

Spec §3/§6 lo: "mỗi API call là một transaction riêng → multi-step ops
cần gom server-side". **Frappe giống hệt** — verify:

- `frappe/app.py` request lifecycle: `init_request` → `validate_auth` →
  handler → `sync_database()` (`:458-469`): commit **chỉ** khi request
  method ∈ UNSAFE_HTTP_METHODS hoặc `frappe.local.flags.commit`,
  còn lại `db.rollback(chain=True)` → GET luôn rollback (read-only
  safety); exception → `db.rollback(chain=True)` (`:181-183`).
  ⇒ **1 HTTP request = 1 DB transaction**, nguyên văn lo của spec.
- `frappe/database/database.py`: `commit(chain=True)` dùng
  `commit and chain` (`:1176-1195`), `before_commit`/`after_commit`
  hooks, `rollback(save_point)` (`:1196-1217`), `savepoint`
  (`:1219-1230`) + decorator `@savepoint(catch=...)`
  (`:1579-1596`) cho partial rollback.
- `enqueue_after_commit` trên `frappe.enqueue`
  (`background_jobs.py:85`) — job chỉ fire sau commit (không phantom).

**Cơ chế gom multi-step — tương đương "custom Odoo addon method":**

1. **Custom Frappe app whitelisted method** (đường chính, blueprint
   `erp-ewcp-bridge`): một `@frappe.whitelist` method chạy toàn bộ
   nghiệp vụ multi-doc trong 1 request/txn — ví dụ
   "tạo Supplier + Item + draft PO + attach evidence" atomic.
   Server Script type `API` (`server_script.py:83`) là biến thể nhẹ
   hơn, no-deploy, restricted context — phù hợp endpoint config-level,
   không phù hợp business logic cần test/versioned.
2. **DocType controller + `doc_events` hooks** (`frappe/hooks.py:179`,
   `erpnext/hooks.py:377`) — business rules in-process.
3. **Background jobs** — `frappe.enqueue` (`background_jobs.py:76-130`):
   queues `default/short/long`, `timeout`, `on_success`/`on_failure`
   callbacks, `job_id` + `deduplicate=True` (`:89-90,119-130`),
   `enqueue_doc` (`:212`), WorkerPool + RedisQueue (`:17-34,535-544`).
   RQ-backed — bằng mọi thứ Odoo có.
4. **Scheduler** — `scheduler_events` hooks (`frappe/hooks.py:230`),
   `frappe/utils/scheduler.py:94-132` (per-site, RQ-enqueued);
   Server Script "Scheduler Event" type.
5. **Docstatus workflow** — `submit()`/`_submit()`
   (`document.py:1330-1350`): draft(0)→submitted(1)→cancelled(2),
   submitted docs là semi-immutable (cancel tạo reversal) — đúng mô
   hình ERP transaction spec cần.
6. **Bulk ops**: `erpnext.utilities.bulk_transaction` +
   `Bulk Transaction Log` doctypes (`erpnext/bulk_transaction/doctype/`)
   — mass submit/cancel với per-record retry.

**Gap phải build — IDEMPOTENCY (spec §6.2):** Frappe REST/RPC
**không có** idempotency-key semantic nào (grep `idempot` trong
frappe/ chỉ ra test/patch nội bộ). RQ `job_id`+`deduplicate` chỉ
chặn re-queue khi job còn QUEUED/STARTED
(`background_jobs.py:119-130`) — không chặn retry-sau-khi-xong.
⇒ Bridge phải implement: custom field unique (vd
`custom_ewcp_idem_key`, `unique=1`) trên doctype mục tiêu → insert,
catch `DuplicateEntryError` → read-back doc hiện có, trả cùng kết quả.
Kết hợp `invoke_idem_key` đã có trong kernel
(`src/ewcp/foundation/invoke.py:107-118`) làm khóa nguồn.

**Caveat:** whitelisted method được quyền tự `frappe.db.commit()`
giữa request (pattern upstream dùng cho long-ops) — bridge app phải
cấm manual commit trong business-atomic methods, nếu không atomicity
vỡ trong lúc vẫn trả 200.

---

## 4. Licensing & deployment — sạch hơn Odoo rõ rệt cho model này

| Mục | Verify | Cite |
|---|---|---|
| ERPNext license | GPLv3 | `erpnext/license.txt` (GPL v3 full text) |
| Frappe framework | MIT | `frappe-v16/LICENSE` head |
| HRMS (app riêng) | GPLv3 | blueprint §2 (không re-verify repo — ngoài audit tree) |
| frappe/flow_client | **AGPL-3.0** | GitHub API repo metadata (2026-10-08) |
| API gating theo gói | **Không tồn tại** — toàn bộ API/permission/server-side extensibility là OSS core, không có Odoo Online "Custom plan" equivalent | [đối chiếu spec §3 claim vs upstream repo — không có code/licensing tier nào trong tree] |
| Python | `>=3.14,<3.15` | `frappe-v16/pyproject.toml:7` |
| Node | `>=24` | `frappe-v16/package.json:19` — build-time (esbuild), runtime socketio server |
| DB | MariaDB (mặc định) + PostgreSQL + sqlite + duckdb modules | `frappe/database/{mariadb,postgres,sqlite,duckdb}/`, `pyproject.toml:61,208` (`psycopg2-binary`, `mariadb` pkg) |
| Redis | Bắt buộc ×3 vai trò (cache, RQ queue, realtime bus) | `background_jobs.py:17,592` + `realtime.py` redis pub |
| Docker prod | `frappe/frappe_docker` official compose/layered images | blueprint §3/§7 cites repo; `pwd.yml` dev-only |
| ERPNext↔Frappe pin | `frappe >=16.50.0,<17.0.0` | `erpnext/pyproject.toml:44-45` |
| v16 GA | 2026-01-12 | frappe.io blog "Announcing Version 16" |

**Fork state (`hoangtien07/erpnext`, verify bằng git trên box):**
- `version-16` = `7474d9e` ≡ upstream `frappe/erpnext@version-16` tip
  (`git diff HEAD upstream/version-16` rỗng; cùng commit object).
- `release/erp-v16.x` tồn tại, cùng tip — đúng blueprint §3 P2 naming.
- `develop` = upstream mirror.
- **Kết luận: fork không có product-code divergence nào** — đúng
  policy "P0 no core fork". (Ghi chú: file gốc
  `transaction-deletion-import-logic-summary.md` nằm trong chính
  upstream tree 16.50.0 — HTTP 200 trên raw.githubusercontent — là
  artifact của upstream, không phải delta của fork.)
- Framework `frappe/frappe` chưa fork trong org — sẽ cần mirror/pin
  riêng theo blueprint §3 (hiện chỉ erpnext được fork).

**Attack-both-sides:**
- (+) Không per-user license, không API tier — loại bỏ hẳn ràng buộc
  licensing mà spec §3 phải tính cho Odoo Online.
- (−) GPLv3 copyleft khi *distribute* ERPNext đã sửa cho khách on-prem;
  in-process custom app có nguy cơ bị coi là combined work — blueprint
  §2 đã flag đúng, cần counsel trước khi bán proprietary bridge app.
- (−) Stack nặng: MariaDB + Redis×3 + Node build + python workers —
  ops footprint > Odoo single-binary [suy luận từ dependency tree;
  chưa benchmark ops cost].
- (−) v16 GA 2026-01-12 — branch còn non (<1 năm): bug-density cao
  hơn LTS cũ; blueprint kill-switch §12.4 (upgrade >20 eng-days ×2)
  là guard đúng.

---

## 5. Native AI của ERPNext/Frappe — độ đe dọa THẬT

Spec §2 lo: "Odoo đã có AI Agent → chatbot biết gọi API không đủ
khác biệt". Re-verify cho ERPNext:

**Core = ZERO.** `grep -rin "openai|anthropic|langchain|gemini"` trên
toàn bộ `frappe-v16` và `erpnext` v16.50.0 → 0 hit production code
(chỉ test/release-note meta). ERPNext v16 **không ship** AI agent,
AI field, hay LLM integration nào trong core. Contrast trực tiếp với
Odoo 19 (Ask AI/AI Agents/Topics built-in theo spec §2).

**Official direction đang tới — `frappe/flow_client`** (Frappe Flow):
- GitHub: `frappe/flow_client`, AGPL-3.0, 80★, tạo 2026-06-02
  [vendor repo metadata]. README: "AI agents for Frappe… knows your
  DocTypes, respects your permissions, operates your site in plain
  English — creating records, emails, DocTypes, agents, tools, RAG
  chatbots". Doctypes: Flow Provider/Model/Tool/Agent/Trigger/
  Knowledge Base/Session/Run. Built-in tools: `find_doctypes`,
  `describe`, `read`, `create`, `update`, `delete`, `run_action`,
  `execute` (sandboxed python).
- Frappeverse 8/2026 recap (cratorlabs.ai): Flow/Studio/Grove
  "each labelled unreleased"; "the fuller version of Flow, with only
  a much smaller version on GitHub" — tức version public còn non.
- Đây **đúng** hình dạng threat của spec §2: in-Desk agent hiểu
  DocType + respect permissions + trigger trên doc events.

**Community layer** (không phải core):
- `frappe/mcp` — official-org repo, 169★, tạo 2025-06: "Frappe MCP
  allows Frappe apps to function as MCP servers" [GitHub API]. ⇒
  Relevant ngược chiều: ERPNext có thể **là MCP server** cho EWCP —
  native fit với kernel MCP shim hiện có.
- `vyogotech/frappe_ai` — in-desk AI assistant qua realtime +
  `AI Chat Session/Message` doctypes; agent endpoint external.
- `Friday-Labs-Inc/friday` — "governed agentic framework on Frappe
  v16", GPLv3 — cộng đồng đã đi đúng hướng governed-agents.
- `KorucuTech/kai` — CrewAI-as-DocTypes (2024, ít traction).
- `rakeshgangwar/erpnext-mcp-server` — 122★ MCP connector.

**Verdict threat level:** THẤP ngắn hạn (0 native AI trong v16 core,
Flow unreleased), TRUNG BÌNH dài hạn — Flow là chính Frappe làm
in-ERP agent, AGPL không cản việc cài cùng site. Nhưng phạm vi Flow =
in-ERP assistant; nó **không** làm cross-system orchestration,
deliverable pipeline, governed acceptance, hay multi-system capability —
đúng chỗ spec §2 phân vai cho EWCP. Khác biệt của EWCP vẫn cần bảo vệ
bằng execution quality + governance, không phải "Odoo chưa có AI"
(mà giờ là "ERPNext chưa có AI") — moat-timing không phải moat.
[suy luận từ phạm vi README của flow; chưa chạy flow thật]

---

## 6. Integration-layer mapping — spec §6 → Frappe

| Spec §6 component (Odoo) | Frappe equivalent / phải build gì | Evidence |
|---|---|---|
| Connection Manager | Thin httpx/frappeclient per site `(base_url, token)`; multi-tenant = per-site Frappe Site → mỗi tenant 1 endpoint + key pair. Health `/api/method/ping`; version `/api/method/frappe.utils.change_log.get_versions` | `api/v2.py:278`, `change_log.py:104-105`; sites/multitenancy https://docs.frappe.io/framework/user/en/basics/sites |
| Version-aware API Adapter | Frappe đã version sẵn: v1 `/api/resource` + v2 `/api/v2/document` cùng mount; adapter chọn v2 cho doc CRUD typed, RPC cho business methods. "Version-aware" nghĩa vụ khác Odoo — không cần version-adapter per ERP major mà cần contract-test per pinned upstream SHA (blueprint §3 đã pin SHAs) | `api/__init__.py:88-101`, `v1.py:144-152`, `v2.py:274-301` |
| Capability Provider | Bridge Frappe app expose whitelisted business-atomic methods + Server Script APIs cho config-level; capability catalog về phía EWCP map `invoke_capability` hiện có | `server_script.py:83`; kernel `src/ewcp/foundation/invoke.py` |
| Permission/Company Context Mapper | User-delegated api_key hoặc OAuth bearer → Frappe tự enforce DocPerm + User Permission + match conditions; company scope = User Permission `{allow:'Company'}` + custom `permission_query_conditions` trong bridge app cho non-link scoping | `auth.py:695-740`, `permissions.py:353-480`, `db_query.py:1164-1182`, `employee.py:197-208` |
| Governed Action Executor | EWCP giữ flow proposal→policy→approval; phía Frappe: business method trong 1 request-txn; idempotency = unique field + dup-catch (không có native); UNKNOWN reconcile = read-back theo business key/naming | `app.py:458-469` (txn boundary), §3 ở trên |
| Read/Write Audit Adapter | Leverage sẵn: `API Request Log` (opt-in), `Activity Log`, `Version` doc history, `Access Log`, `Webhook Request Log`, `Scheduled Job Log` + correlation qua `X-Frappe-Request-Id`; EWCP-side tool-call audit vẫn của kernel | `api/__init__.py:46-53`, `core/doctype/{api_request_log,activity_log,version,access_log,audit_trail}/`, `monitor.py:81-84` |
| (thêm) Outbound events | Webhook doctype (doc events + condition + HMAC secret + RQ) → EWCP bridge receiver; hoặc `frappe/mcp` cho MCP-server direction; realtime socketio cho live UX | `webhook.py:45-50,115,148,192-216`, `realtime.py` |
| (thêm) "Open in EWCP/ERP" deep-links (spec §6.3) | Frappe Desk custom app client-script/dashboard connections → nút custom; ERPNext docname → URL scheme `https://<site>/app/<doctype-slug>/<name>` | [suy luận — Desk customization standard; chưa verify code-level] |

**Cái spec §6 viết cho Odoo mà ERPNext làm khác:**
- Không có JSON-2-vs-XMLRPC generations: Frappe có v1/v2 REST song
  hành + 1 RPC — ít phức tạp hơn adapter-version matrix.
- "Odoo addon cho atomic txn" → Frappe custom app whitelisted method
  (in-process, hooks, DocType controllers) — văn hóa tương đương,
  DX nhẹ hơn (app = pip package + hooks.py + DocTypes JSON).

---

## 7. Blueprint cross-check — `ERPNext_EWCP_Implementation_Blueprint_2026.md`

Blueprint §4 runtime diagram: `ERP Integration Gateway` +
`ERP Custom Command/API App` + `ERP Business Event Outbox /
CDC-safe adapter` — **khớp spec §6 adapter model ở mức kiến trúc**.
Session deploy đang chạy theo §14 bootstrap (bench + vendor clones +
app skeleton) — không conflict với adapter architecture vì
gateway/bridge là repos riêng (`erp-ewcp-bridge` trong topology §3),
chưa tồn tại.

**Coverage đúng của blueprint** (đối chiếu spec):
- §4 security: service identities scoped, admin forbidden, read-only
  default, business command + idempotency key + audit, exact-payload-hash
  approval + expiry + revision revalidate, UNKNOWN reconcile by
  business key — khớp spec §6.1/§6.2 verbatim-grade.
- §3 fork policy (no core fork, pinned SHAs, `release/erp-v16.x`) —
  đã khớp reality: fork = upstream tip.
- §5 golden path (read-only fetch → validator → approve → **draft** PO,
  no submit) — đúng conservative-write posture.
- §11 acceptance matrix có "per-payload approval, replay, crash, 409
  concurrency tests" — đúng spec §6.2 UNKNOWN/idempotency yêu cầu.

**Gaps blueprint vs audit này:**
1. **Permission/Company Context Mapper chưa cụ thể hóa.** Blueprint
   nói "check EWCP authorization *and* ERPNext document-level
   authorization" nhưng không nói cơ chế. Đề xuất kỹ thuật (§2):
   User Permission trên `Company` + `permission_query_conditions`
   hook trong bridge app + strict setting — cần ghi vào bridge spec.
2. **"CDC-safe adapter" không có mechanism.** Frappe không có CDC
   native; Webhook doctype + doc_events + RQ là đường thật (§1).
   Poll-based fallback cần `modified` watermark — phải nói rõ,
   không được ngầm hiểu "CDC" theo nghĩa binlog.
3. **Audit Adapter thiếu leverage Frappe native logs.** Blueprint
   nhắc audit nhưng chưa kể `API Request Log`/`Activity Log`/`Version`/
   `X-Frappe-Request-Id` correlation (§6).
4. **Identity model nghiêng service-account.** Blueprint §4 chọn
   "service identities scoped" + long-lived creds in vault. Spec §6.1
   đòi minh bạch requester/approver/executor — user-delegated path
   (per-user api_key/OAuth bearer, `auth.py:682-689` set_user) là
   cần thiết cho "act as requester" reads + ERP-side audit đúng
   người. Blueprint nên ghi hybrid rõ.
5. **Idempotency chỉ ở mức khái niệm** ("idempotency key" trong
   security bullets). Chưa có cơ chế — audit này đề xuất unique-field
   + dup-catch + kernel `invoke_idem_key` làm nguồn (§3).
6. **`frappe/mcp` + `frappe/flow_client` chưa xuất hiện** trong
   blueprint — cả hai là native fit (MCP server direction / competitive
   radar). Nên có trong integration-contracts evaluation.
7. **AGPL exposure của flow_client** — nếu từng cài Flow cạnh bridge,
   network-copyleft review cần thiết (blueprint §2 đã flag AGPL cho
   CRM/Helpdesk nhưng chưa cho Flow).

---

## 8. Verdict

| Spec §6 requirement | ERPNext verdict |
|---|---|
| Adapter architecture (không raw-SQL) | ✅ Đầy đủ: REST v1/v2 + RPC + server scripts; không cần chạm MariaDB |
| Connection Manager | ✅ Trivial — per-site endpoint+key; ping/get_versions sẵn |
| Version-aware API Adapter | ✅ v1+v2 song song; contract-test per pinned SHA thay version matrix |
| Capability Provider | ⚠️ Build trong bridge app (whitelisted atomic methods + Server Script API); doc-API thô chỉ cho reads/draft-level |
| Permission/Company Mapper | ⚠️ Có machinery (User Permission Company + query hooks) nhưng phải tự wire — ERPNext không ship company-scoping hook |
| Governed Executor (idempotent writes, UNKNOWN reconcile) | ⚠️ Flow/policy ở EWCP; **idempotency key KHÔNG có native** — phải build unique-field+dup-catch; `job_id`+`deduplicate` chỉ dedup in-flight |
| Audit Adapter | ✅ Phong phú native (API/Activity/Version/Access/Webhook-Request logs + request-id correlation) — chỉ cần wire vào EWCP audit |
| Transaction atomicity concern | ✅ Giống Odoo (1 request=1 txn) → giải pháp custom-app-method giữ nguyên giá trị |
| Identity (delegated vs service) | ✅ Cả hai path được native support (per-user key + OAuth provider + bearer set_user) |
| Multi-company scope (§9) | ⚠️ Convention-based (User Permission Company); hardening cần hook — mapping khác Odoo record-rules nhưng đủ mạnh |
| Realtime/events | ✅ Webhooks HMAC + socketio + doc_events — đủ cho outbox pattern |
| Licensing/self-host | ✅ Tốt hơn Odoo: full OSS, không API tier gating |
| Native-AI threat (§2) | ✅ Thấp ngắn hạn (zero AI trong v16 core); theo dõi Flow (AGPL, unreleased) |

**Bottom line:** ERPNext thoả spec §6 ở mức ≥ Odoo. Ba build items
duy nhất là idempotency-layer, company-scope hook hardening, và
bridge atomic methods — tất cả nằm trong `erp-ewcp-bridge` app đã
được blueprint topology dự liệu. Không phát hiện blocker kiến trúc.

## 9. Gate questions cho founder

- **Q-W2-1 — Identity model:** hybrid nào? Đề xuất: Phase-1 scoped
  service users per capability-domain (đơn giản ops); user-delegated
  api_key/OAuth cho read paths cần ERP-side per-user audit. Spec §6.1
  muốn phân biệt requester/approver/executor — chấp nhận service-user
  với `X-EWCP-Requester` field log ở bridge + EWCP-side binding,
  hay bắt buộc delegated creds từ đầu?
- **Q-W2-2 — Bridge dạng:** in-process Frappe app (`erp-ewcp-bridge`,
  đúng blueprint §3) cung cấp atomic methods + hooks — xác nhận
  ĐÂY là hướng (vs external-service-only gọi REST/RPC)? Ảnh hưởng
  GPL/IP posture — cần counsel trước khi proprietary (blueprint §2
  đã flag).
- **Q-W2-3 — Idempotency mechanism:** unique custom field
  (`unique=1`) + catch DuplicateEntryError + read-back — chấp nhận
  pattern này làm chuẩn cho mọi business write qua bridge?
  (Alternative: bảng `EWCP Idempotency Record` riêng —
  generic hơn nhưng thêm 1 write per op.)
- **Q-W2-4 — Write surface discipline:** xác nhận rule "agent-facing
  writes chỉ qua bridge whitelisted methods; doc-API (`/api/v2/document`,
  `frappe.client.*`) chỉ cho reads + draft tối đa"? Nếu cho phép
  doc-API writes trực tiếp, multi-doc atomicity + idempotency không
  enforce được [hệ quả của §3].

---

## Phụ lục A — Evidence index

| Claim | Nguồn |
|---|---|
| REST v1/v2 routes | `frappe/api/v1.py:144-152`, `v2.py:274-301`, `api/__init__.py:88-101` |
| Token/Basic/OAuth bearer auth | `frappe/auth.py:633-740` |
| OAuth2 provider | `frappe/oauth.py`, `integrations/doctype/oauth_*` |
| Whitelist gate | `frappe/handler.py:66-84`, `frappe/__init__.py:439,479` |
| Client bulk ops | `frappe/client.py:184,221,232,246,260,271,297` |
| Request=transaction | `frappe/app.py:458-469,181-183` |
| Commit/rollback/savepoint | `frappe/database/database.py:1171-1230,1579-1596` |
| RQ jobs + dedup + after_commit | `frappe/utils/background_jobs.py:76-130,212,535-544` |
| Scheduler | `frappe/utils/scheduler.py:94-132`, `hooks.py:230` |
| Permissions 3 lớp | `frappe/permissions.py:81,284,353-480`, `db_query.py:1032-1182`, `core/doctype/user_permission/` |
| Webhooks | `frappe/integrations/doctype/webhook/webhook.py:45-227` |
| Realtime | `frappe/realtime.py:21-50`, `socketio.js`, `realtime/` |
| Server Script types | `frappe/core/doctype/server_script/server_script.py:35,38-55,83,214,267` |
| Audit doctypes | `frappe/core/doctype/{api_request_log,activity_log,access_log,audit_trail,version,permission_log,scheduled_job_log}/` |
| Correlation header | `frappe/monitor.py:81-84` |
| Rate limit | `frappe/rate_limiter.py:16-29` |
| ERPNext GPL + frappe pin | `erpnext/license.txt`, `erpnext/pyproject.toml:44-45` |
| ERPNext permission wiring | `erpnext/hooks.py:20,377`, `erpnext/controllers/queries.py:36-79`, `erpnext/setup/doctype/employee/employee.py:197-208` |
| Bulk Transaction | `erpnext/bulk_transaction/doctype/`, `erpnext.utilities.bulk_transaction.retry` |
| Fork=upstream | `git diff` rỗng; `7474d9e` ≡ upstream tip; `release/erp-v16.x` same tip; raw.github HTTP 200 cho stray file |
| Python/Node/DB | `pyproject.toml:7,61,208`, `package.json:19`, `frappe/database/*` |
| No native AI | `grep -rin "openai|anthropic|langchain|gemini"` = 0 production hit trong frappe-v16 + erpnext |
| Flow | github.com/frappe/flow_client (AGPL-3.0, 80★, 2026-06); cratorlabs.ai Frappeverse-2026 recap |
| frappe/mcp | github.com/frappe/mcp (169★, 2025-06) |
| v16 GA | frappe.io/blog/engineering/announcing-version-16 (2026-01-12) |
| Token auth docs | docs.frappe.io/framework/user/en/api/rest |

**Không đo được / chưa verify:**
- ERPNext perf dưới multi-tenant scale (RPO/RTO targets blueprint §7)
  — [không đo được] cần staging benchmark (blueprint G4/G6).
- `frappe/flow_client` thực hành — chưa cài/chạy; verdict threat dựa
  trên README + Frappeverse recap [vendor claim + reporting].
- "Open in EWCP" Desk button — mechanism tồn tại (client scripts /
  custom app) nhưng chưa verify code-level [suy luận].
- ERPNext v16 trên Postgres — ERPNext historically MariaDB-first;
  postgres path cần smoke test trước khi cam kết [giả định].
