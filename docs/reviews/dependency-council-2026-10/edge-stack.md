# EWCP — LLM gateway + demo edge stack: bản đồ adopt / adapt / custom

**Chuyên gia:** LLM gateway + demo edge stack scout · **Ngày:** 2026-10-02
**Code base:** `hoangtien07/enterprise-work-control-plane` @ `devin/1790962706-demo-council` (d4b9fd6)
**Câu hỏi gốc:** founder phản biện "đừng vẽ lại bánh xe — open-source trưởng thành được copy thoải mái". Nhiệm vụ: map chính xác component nào có mature OSS dùng được (adopt), component nào clone pattern (adapt), component nào bắt buộc custom vì là moat.

Mọi fact bên ngoài cite URL; claim nội bộ cite file path. `[suy luận]` / `[giả định]` / `[vendor claim]` gắn nhãn rõ.

---

## 0. TL;DR

**Founder đúng ở nguyên tắc, và verdict này nghiêng mạnh về adopt:** toàn bộ lớp edge (UI, TLS, rate-limit, XML parsing, form-size limits, LLM transport) đều có OSS trưởng thành license sạch. Chỉ còn **3 mảng custom mỏng** — và mỗi cái là mảng *ranh giới moat* chứ không phải cái bánh xe:

1. **Kernel LLM gateway seam** (`BudgetGuard` + `SpendEntry` ledger + `LLMStepRuntime` surface) — ~150 LOC, là điểm audit `$ / verified-outcome` và chỗ enforce invariant 7 + `LLMDataPolicy`. Không lib nào thay được vì ledger của ta sống trong evidence boundary của EWCP, không sống trong DB của proxy.
2. **Tenant authn binding** — API key per tenant hash trong `SqliteStore` + approver = authenticated principal (~100 LOC). Yêu cầu demo-council P0 là *derive tenant từ credential* — đó là logic ranh giới tenant, không phải user-management.
3. **Upload-cap middleware** — Content-Length check + streaming byte cap + zip decompression cap (~60 LOC), vì `await invoices_zip.read()` hiện đọc toàn bộ body vào RAM (`src/ewcp/api/app.py:187`).

Mọi thứ khác → adopt. LLM proxy ngoài (LiteLLM/Bifrost) = **pull-based**, chỉ khi M-2 có ≥1 LLM_STEP thật và ≥2 provider hoặc tenant đòi key-isolation — đúng invariant 8, cũng đúng tinh thần founder (adopt khi cần, không build sớm).

---

## 1. (a) LLM gateway — invariant 7 cần gì, ai cung cấp

Invariant 7 (`AGENTS.md:44-45`): *"Mọi call model trả phí qua LLM gateway với virtual-key theo WorkRun + budget cap; không gọi SDK provider trực tiếp."* Hiện trạng: `src/ewcp/runtime/llm_gateway.py` (~93 LOC) tồn tại nhưng **chỉ được import bởi tests** — chưa wired vào executor nào (`grep llm_gateway src/` → chỉ file định nghĩa; llm-bridge.md §0.2 gọi đây là "convention, chưa enforce by construction").

### 1.1 Bảng so sánh (fact đã verify)

| | **LiteLLM proxy** | **LiteLLM SDK** (pip) | **Bifrost (Maxim)** | **Portkey gateway OSS** | **OpenRouter** | **SDK-direct qua kernel gateway** |
|---|---|---|---|---|---|---|
| License | MIT ngoài `enterprise/`; commercial trong `enterprise/` — **và `litellm-enterprise` là dep bắt buộc trong requirements.txt** ([issue #21875](https://github.com/BerriAI/litellm/issues/21875), ranh giới mờ [issue #34241](https://github.com/BerriAI/litellm/issues/34241)) | MIT (core), cùng cảnh báo transitive dep | **Apache-2.0** — sạch nhất nhóm ([repo](https://github.com/maximhq/bifrost)) | **MIT** ([LICENSE](https://github.com/Portkey-AI/gateway/blob/HEAD/LICENSE)) | SaaS | — |
| Footprint | Service riêng + **Postgres bắt buộc cho virtual keys/budgets** — docs nói thẳng: *"Need a postgres database"*; DB-less thì *"none of them cap anything… fails open"* ([virtual_keys](https://docs.litellm.ai/docs/proxy/virtual_keys), [users](https://docs.litellm.ai/docs/proxy/users)) | In-process Python lib | **Go single binary; `config_store` = SQLite hoặc Postgres** ([storage docs](https://docs.getbifrost.ai/deployment-guides/config-json/storage)) — SQLite → zero-service-DB | Node/TS single process (`npx @portkey-ai/gateway`), không DB | 0 ops | 0 — key trong env |
| Virtual key + budget cap | **Native**: `/key/generate` với `max_budget`, `budget_duration`, `duration`, `tpm/rpm_limit`, `models` allowlist, `metadata`; `upperbound_key_generate_params` bound server-side ([docs](https://docs.litellm.ai/docs/proxy/virtual_keys)) | Không — SDK chỉ là client | Virtual keys + governance rules trong OSS `config_store` ([docs](https://docs.getbifrost.ai/deployment-guides/config-json/storage)) | **Không trong OSS** — virtual keys/vault/budgets nằm ở Portkey control plane (cloud/enterprise) ([docs](https://portkey.ai/docs/product/ai-gateway)) | Key có credit limit; **không per-WorkRun** | Kernel `BudgetGuard` tự làm (đã có) |
| Spend tracking | Per key/user/team, trong Postgres của nó | Trả `response_cost`/usage per call | Budgets/usage **in-memory** trong OSS ([multinode docs](https://docs.getbifrost.ai/deployment-guides/how-to/multinode)) | Cloud dashboard | Dashboard SaaS | `SpendEntry` → `SqliteStore.ledger` (đã có, `src/ewcp/kernel/persistence.py:74-81`) |
| Residency | Chạy trong boundary khách — tốt nhất | = provider chọn | Trong boundary khách — tốt | Self-host được nhưng control-plane features cloud | **US transit**; EU in-region chỉ paid tier ([pricing](https://openrouter.ai/pricing)); VN không pin được | = provider chọn (Vertex/Azure/Bedrock pin region) |
| Maturity | Repo 2023-07, 57.9k stars, nhiều production users; CVE/issue về license boundary + dep ép enterprise (ở trên) | Cùng repo | **2025-03, ~18 tháng, 7.5k stars — trẻ nhất**; OSS không multi-node Postgres ([docs](https://docs.getbifrost.ai/deployment-guides/how-to/multinode)); "50x faster than LiteLLM" [vendor claim] | 2023-08, 12.8k stars; OSS = routing engine | SaaS trưởng thành; 5.5% phí nạp credit ($0.80 min) ([FAQ](https://openrouter.ai/docs/faq)) | — |
| Fit invariant 7 | Đủ ở lớp proxy; kernel ledger vẫn phải là source of truth | Đủ cho transport | Đủ ở lớp proxy, nhẹ hơn LiteLLM về ops | **Thiếu** key/budget control plane trong OSS | Không (chỉ founder-side) | Đủ cho V1 |

### 1.2 Verdict

**CUSTOM (moat, giữ):** kernel-side seam — `LLMGateway`/`BudgetGuard`/`SpendEntry`/`LLMStepRuntime`. Lý do không lib nào thay được:

- Ledger `$ / verified-outcome` phải keyed `workrun_id` *trong* `SqliteStore` để join với manifest/evidence — LiteLLM/Bifrost ghi spend vào DB **của chúng**, ngoài evidence boundary.
- `precheck()` deny **trước** call (`llm_gateway.py:30-35`) + missing-usage → deny (`:83-88`) là fail-closed theo Q8; LiteLLM proxy budget *fails open khi không có DB* ([docs/proxy/users](https://docs.litellm.ai/docs/proxy/users)) — proxy là defense-in-depth, không phải điểm enforce duy nhất (khớp llm-bridge.md §b.3).
- `LLMDataPolicy` tiers {OFF|REDACTED|FULL} enforce trước client call — policy của tenant, không phải của gateway vendor.

Đây là ~150 LOC seam, không phải "tự viết gateway" — nó *wrap* client, không reimplement HTTP/provider.

**ADOPT khi M-2 (pull-based, không build sớm):**

- **Default: `litellm` SDK (pip) làm `ModelClient` impl** — provider normalization + usage/cost per-call, in-process, không thêm service. `ModelClient` protocol đã LiteLLM-compatible (`llm_gateway.py:54-58`). Caveat license: pin version + audit dep `litellm-enterprise` (dep bắt buộc, license commercial — xem risks).
- **Khi tenant đòi proxy-level isolation trong infra họ: Bifrost self-host** — Apache-2.0 sạch, Go binary + SQLite config_store = zero-service-DB, virtual keys + governance OSS. Phù hợp "chạy được trong môi trường khách" hơn LiteLLM-proxy (vốn ép Postgres). Chọn Bifrost > LiteLLM-proxy trừ khi cần API `/key/generate` programmatic để mint key-per-WorkRun tự động — đó là điểm LiteLLM proxy làm sẵn, Bifrost cần CRUD config_store [giả định — verify khi adopt].
- **OpenRouter: chỉ founder-side evals** (S6 `$ / verified-outcome` trên fixture ẩn danh) — US transit, không residency, data-policy routing gated paid tier. Cấm làm path tenant data (khớp demo-council).
- **Portkey OSS: bỏ** — router thuần, không giải quyết invariant 7; virtual keys nằm ở control plane trả phí.

### 1.3 Extend virtual-key-per-WorkRun — 2 lớp

1. **Kernel (bắt buộc, đã có khung):** engine mint `vk-<workrun_id>` khi `start_attempt()`; key này bind `BudgetGuard(run.workrun_id, cap)` + `LLMStepRuntime` — step chỉ thấy `choose()`, không thấy `ModelClient`/provider key (llm-bridge.md §a.3). Provider key thật ở env/secret-store của process gateway.
2. **Proxy (optional, lớp 2):** nếu adopt Bifrost/LiteLLM-proxy, mirror key: tạo virtual key per run `{models: [resolved], max_budget: cap, duration: run_ttl, metadata:{workrun_id, tenant_id}}` — provider-side enforcement thứ hai. Kernel ledger vẫn là audit source.

---

## 2. (b) Demo UI — 'upload zip → progress → download xlsx → approve/reject'

### 2.1 Bảng so sánh

| | License | Embed FastAPI? | Code cho journey | Fit |
|---|---|---|---|---|
| **Gradio** | Apache-2.0 ([LICENSE](https://github.com/gradio-app/gradio/blob/main/LICENSE), v6.x [pypi](https://pypi.org/project/gradio/)) | **Có — `gr.mount_gradio_app(app, blocks, path="/ui")` cùng process** ([docs](https://gradio.app/4.44.1/docs/gradio/mount_gradio_app)); có `auth_dependency: Callable[[Request], str|None]` + `max_file_size` param ([routes.py](https://github.com/gradio-app/gradio/blob/main/gradio/routes.py)) | ~200-300 LOC: `gr.File` upload + `gr.Dataframe` exceptions + `gr.File` download + `gr.Button` approve/reject | **Ít code nhất**, không JS build; trông "tool-like" hơn là "product" |
| **Streamlit** | Apache-2.0 ([LICENSE](https://github.com/streamlit/streamlit/blob/master/LICENSE)) | Từ 1.53 có **experimental** ASGI mount `streamlit.starlette.App` — trước đó Tornado riêng, không embed được ([issue #4567](https://github.com/streamlit/streamlit/issues/4567)) | Tương đương Gradio nhưng rerun-whole-script model + mount experimental | Reject — experimental + UX paradigm khác |
| **Reflex** | Apache-2.0 ([pyproject](https://github.com/reflex-dev/reflex/blob/v0.7.14/pyproject.toml)) | Compile → Next.js frontend + FastAPI app **của nó** — không phải mount vào app có sẵn | Full framework, nhiều LOC hơn | Reject — overkill cho thin UI |
| **Jinja2 + HTMX + CSS tĩnh** | Jinja BSD-3, HTMX MIT | Native (FastAPI serve static + templates) | ~400-500 LOC server-rendered | Lựa chọn 2 — "product-looking" nhất, thêm ~1 ngày [suy luận] |
| **React tối thiểu** | MIT | Cần build step hoặc CDN bundle | Nhiều nhất | Reject cho demo |

### 2.2 Verdict

- **ADOPT: Gradio mount trong `create_app()`** — cùng process, ít code nhất, `auth_dependency` hook cho tenant auth §3, `max_file_size` cho upload cap §4. Phù hợp deadline demo P0.
- **Đường dự phòng có kỷ luật:** nếu buổi pitch cần vẻ "sản phẩm" hơn "tool" → Jinja2+HTMX server-rendered (vẫn zero-JS-build). Không phải quyết định hôm nay — Gradio ship trước, swap sau vì UI không phải moat.
- Streamlit/Reflex/React: reject theo lý do bảng trên.

---

## 3. (c) Tenant authn — đủ để "không còn IDOR" mà không kéo Keycloak

Yêu cầu P0 (demo-council README §2, product-egress §1.3 gap 1): credential → derive tenant server-side; bỏ `tenant_id` param (`app.py:170-171`, `:230` — hiện caller tự khai); `decided_by` = authenticated principal (`app.py:51` hiện free-text).

| | License | Footprint | Đủ "no IDOR"? | Verdict |
|---|---|---|---|---|
| **Opaque API key per tenant (custom ~100 LOC)** | — | `tenants` table trong `SqliteStore` đã có (key_sha256 + tenant_id + approver principal); `APIKeyHeader` dep | **Có** — tenant derive từ key hash; per-approver sub-key bind `decided_by` thật; revoke = xóa row | **CUSTOM chọn** — yêu cầu là tenant-boundary binding (moat-adjacent), không phải user-mgmt |
| **itsdangerous signed token** | BSD-3 ([repo](https://github.com/pallets/itsdangerous)) | pip, stateless | Có, nhưng revocation cần denylist → lại cần store | Reject cho demo — opaque key đơn giản + revocable hơn; itsdangerous hợp nếu sau này muốn HMAC stateless |
| **fastapi-users** | MIT ([repo](https://github.com/fastapi-users/fastapi-users)) | +user model/SQLAlchemy/JWT | Dư thừa cho "1 tenant code/công ty"; **project đang maintenance mode — chỉ security updates** ([PyPI](https://pypi.org/project/fastapi-users/)) | Reject cho demo; revisit nếu multi-user thật |
| **Authelia** | Apache-2.0 ([LICENSE](https://github.com/authelia/authelia/blob/master/LICENSE)) | Go service + `configuration.yml` + storage (SQLite/PG) + session (memory default, Redis cho HA — [docs](https://www.authelia.com/configuration/session/redis/)) + forward-auth qua reverse proxy | Có, nhưng kéo IdP service + proxy integration | **Defer** — đúng công cụ khi multi-user/SSO thật, over-infra trên box demo $5 |
| **Keycloak** | Apache-2.0 | JVM + DB + realm admin | Quá nặng — đúng câu hỏi đã loại | Reject |

**Thiết kế ~100 LOC:** `POST` endpoints (trừ `/health`) require `X-EWCP-Key`; middleware hash key (sha256, `hmac.compare_digest`) → resolve `{tenant_id, principal}` → inject vào request scope; route signatures bỏ `tenant_id` param; `decided_by` = principal từ key, không còn free-text. Rate-limit per-key (§4). Đây là custom nhưng là *keyhole của moat*, không phải bánh xe — mọi option nặng hơn đều kéo infra trái tinh thần zero-service.

---

## 4. (d) Edge hardening

| Gap | Hiện trạng | Candidate | License | Verdict |
|---|---|---|---|---|
| Rate limit | Không có | **slowapi** (wrap `limits`) | MIT ([repo](https://github.com/laurentS/slowapi)) | **ADOPT** — in-memory backend đủ single-process; key_func = tenant key hoặc IP |
| Upload size cap | `await invoices_zip.read()` đọc hết vào RAM (`app.py:187`) | Middleware Content-Length→413 + stream-read cap; `request.form(max_files=, max_fields=)` — Starlette ≥0.25 ([GHSA-74m5](https://github.com/Kludex/starlette/security/advisories/GHSA-74m5-2c7w-9w3x)); `spool_max_size` configurable đã merge ([PR #3190](https://github.com/Kludex/starlette/pull/3190)); `python-multipart` Apache-2.0 ([LICENSE](https://github.com/Kludex/python-multipart/blob/master/LICENSE.txt)) | — | **ADAPT** — ~60 LOC custom middleware (không có lib mature cho "cap + streaming + zip-bomb"); reuse parser limits của starlette |
| Zip bomb / XML DoS | `zipfile` extract không cap decompressed size (`app.py:189-199`); `xml.etree.ElementTree` raw (`ingest/xml_parser.py:5,32`) | decompressed-size cap khi extract (custom, cùng middleware) + **defusedxml** | defusedxml PSFL ([pypi](https://pypi.org/project/defusedxml)) | **ADOPT defusedxml** cho XML parser (kernel-council đã flag); zip cap = adapt |
| TLS | uvicorn 127.0.0.1 (`app.py:332`) | **Caddy** auto-HTTPS vs Traefik | Caddy Apache-2.0 ([LICENSE](https://github.com/caddyserver/caddy/blob/HEAD/LICENSE)); Traefik MIT ([LICENSE](https://github.com/traefik/traefik/blob/master/LICENSE.md)) | **ADOPT Caddy** — 1 binary + 3 dòng Caddyfile, auto LE; chuẩn cho 1 VPS 1 app. Traefik fine nhưng config nặng hơn |

---

## 5. Adopt list tổng hợp (e)

| Component | Lib | Lý do 1 dòng |
|---|---|---|
| LLM transport (M-2) | `litellm` SDK (ModelClient impl) hoặc **Bifrost self-host** nếu tenant đòi proxy-in-boundary | provider normalization + virtual keys/budgets OSS; Bifrost Apache-2.0 + SQLite config → footprint nhẹ nhất |
| Demo UI | **Gradio** `mount_gradio_app` | embed cùng process FastAPI, ít code nhất cho journey upload→poll→approve→download |
| Tenant authn | *(custom ~100 LOC — xem custom_list)* | — |
| Rate limit | **slowapi** | MIT, decorator per-route, in-memory đủ |
| TLS/edge | **Caddy** | Apache-2.0, auto-HTTPS single binary |
| XML parser | **defusedxml** | PSFL, drop-in replace ElementTree, chặn billion-laughs |
| Founder-side evals | **OpenRouter** | 1 key → 500+ model cho S6 bench; chỉ fixture ẩn danh |

## 6. Custom list (ranh giới moat — không lib nào thay đúng)

1. **Kernel LLM gateway seam** (`llm_gateway.py` + `LLMStepRuntime` + ledger) — invariant 7 audit point + LLMDataPolicy tier enforce trước client call; ledger phải sống trong `SqliteStore` cùng evidence.
2. **Tenant authn binding** — API key per tenant hash trong store + approver-principal bind `decided_by`; bỏ `tenant_id` param → chết IDOR.
3. **Upload-cap middleware** — Content-Length early-reject + streaming byte cap + zip decompressed-size cap.
4. **LLMDataPolicy consent record + field-allowlist redaction** — đã thiết kế trong demo-council `product-egress.md` §2 (tiers OFF/REDACTED/FULL, fail-closed default).

## 7. Risks

1. **LiteLLM license boundary mờ:** code MIT ngoài `enterprise/` nhưng `litellm-enterprise` là dep bắt buộc trong requirements.txt và nhiều gate ở file MIT ([issue #21875](https://github.com/BerriAI/litellm/issues/21875), [#34241](https://github.com/BerriAI/litellm/issues/34241)) → nếu adopt LiteLLM (SDK hay proxy), pin version + audit dep tree; Bifrost tránh được vấn đề này (Apache-2.0 toàn phần).
2. **LiteLLM budget fail-open khi DB-less** ([docs/proxy/users](https://docs.litellm.ai/docs/proxy/users)) — nếu deploy proxy không Postgres, cap là theatre; kernel `BudgetGuard` phải luôn là enforcement thật, proxy chỉ mirror.
3. **Bifrost trẻ (~18 tháng) + budgets in-memory OSS** ([multinode](https://docs.getbifrost.ai/deployment-guides/how-to/multinode)) — restart mất spend tracking tầng proxy → càng củng cố kernel ledger là source of truth; verify restart-durability của virtual-key spend trước khi adopt.
4. **fastapi-users maintenance mode** ([PyPI](https://pypi.org/project/fastapi-users/)) — nếu sau này multi-user thật, cân nhắc fork cost vs Authelia.
5. **Gradio `auth_dependency`/`max_file_size` signature** theo version — pin khi adopt; auth phải enforce ở FastAPI dependency chung (mounted app + REST), không tin UI layer.
6. **OpenRouter**: fee 5.5% + ZDR/data-policy routing gated paid tier + US transit — giới hạn eval, cấm tenant data path.
7. **Invariant 8 ràng buộc cả "adopt":** proxy LLM ngoài chỉ pull khi ≥1 LLM_STEP thật tồn tại (M-2) — adopt-sớm cũng là over-infra y như build-sớm.
8. `auth_dependency` + `max_file_size` của Gradio: verify trên version chốt (signature lấy từ `routes.py` main branch — có thể khác giữa major).

## 8. Nguồn chính

- LiteLLM: [virtual keys](https://docs.litellm.ai/docs/proxy/virtual_keys) · [users/budgets](https://docs.litellm.ai/docs/proxy/users) · [enterprise](https://docs.litellm.ai/docs/enterprise) · [issue #21875](https://github.com/BerriAI/litellm/issues/21875) · [issue #34241](https://github.com/BerriAI/litellm/issues/34241)
- Bifrost: [repo](https://github.com/maximhq/bifrost) · [storage](https://docs.getbifrost.ai/deployment-guides/config-json/storage) · [multinode](https://docs.getbifrost.ai/deployment-guides/how-to/multinode) · [llm-gateway page](https://www.getmaxim.ai/llm-gateway)
- Portkey: [LICENSE](https://github.com/Portkey-AI/gateway/blob/HEAD/LICENSE) · [AI gateway docs](https://portkey.ai/docs/product/ai-gateway)
- OpenRouter: [FAQ](https://openrouter.ai/docs/faq) · [ZDR](https://openrouter.ai/docs/guides/features/zdr) · [pricing](https://openrouter.ai/pricing)
- UI: [Gradio LICENSE](https://github.com/gradio-app/gradio/blob/main/LICENSE) · [mount_gradio_app](https://gradio.app/4.44.1/docs/gradio/mount_gradio_app) · [Streamlit #4567](https://github.com/streamlit/streamlit/issues/4567) · [Reflex pyproject](https://github.com/reflex-dev/reflex/blob/v0.7.14/pyproject.toml)
- Authn: [fastapi-users](https://github.com/fastapi-users/fastapi-users) + [PyPI](https://pypi.org/project/fastapi-users/) · [Authelia LICENSE](https://github.com/authelia/authelia/blob/master/LICENSE) + [session/redis](https://www.authelia.com/configuration/session/redis/) · [itsdangerous](https://github.com/pallets/itsdangerous)
- Edge: [slowapi](https://github.com/laurentS/slowapi) · [Starlette GHSA-74m5](https://github.com/Kludex/starlette/security/advisories/GHSA-74m5-2c7w-9w3x) · [starlette PR #3190](https://github.com/Kludex/starlette/pull/3190) · [Caddy LICENSE](https://github.com/caddyserver/caddy/blob/HEAD/LICENSE) · [Traefik LICENSE](https://github.com/traefik/traefik/blob/master/LICENSE.md) · [defusedxml](https://pypi.org/project/defusedxml/)

    adopt_list: LLM transport (M-2) → litellm SDK làm ModelClient impl → provider normalization + usage/cost in-process, không thêm service; pin version + audit dep litellm-enterprise, LLM proxy khi tenant đòi key-isolation trong infra họ → Bifrost self-host → Apache-2.0 sạch, Go binary + SQLite config_store (không cần Postgres như LiteLLM), virtual keys+governance trong OSS, Demo UI → Gradio mount_gradio_app → embed cùng process FastAPI, ít code nhất (~200-300 LOC) cho upload→poll→exceptions→approve→download, có auth_dependency + max_file_size hook, Rate limit → slowapi → MIT, decorator per-route, in-memory backend đủ single-process, key_func=tenant-key, TLS edge → Caddy → Apache-2.0, auto-HTTPS (Let's Encrypt) single binary + 3 dòng Caddyfile, chuẩn cho 1 VPS 1 app, XML parsing → defusedxml → PSFL, drop-in thay xml.etree.ElementTree (ingest/xml_parser.py) chặn billion-laughs, Founder-side evals (S6) → OpenRouter → 1 key → 500+ model trên fixture ẩn danh; cấm tenant data path (US transit, 5.5% fee, policy routing gated)
    custom_list: Kernel LLM gateway seam (BudgetGuard + SpendEntry ledger + LLMStepRuntime + LLMDataPolicy tiers OFF/REDACTED/FULL) — invariant 7 audit point, ledger keyed workrun_id phải sống trong SqliteStore cùng evidence boundary; proxy OSS không thay được deny-pre-call + tenant policy, Tenant authn binding (~100 LOC) — opaque API key per tenant hash trong SqliteStore → derive tenant server-side, bỏ tenant_id param (kill IDOR), per-approver key bind decided_by thật; mọi lib nặng hơn (fastapi-users maintenance mode, Authelia=IdP service) đều over-infra cho demo, Upload-cap middleware (~60 LOC) — Content-Length early-reject 413 + streaming byte cap + zip decompressed-size cap; app.py:187 hiện đọc toàn bộ body vào RAM; reuse starlette request.form(max_files/max_fields), LLMDataPolicy consent record + field-allowlist redaction — tenant-admin quyết, persisted, enforce tại LLMGateway trước client call (đã thiết kế trong product-egress.md §2)
