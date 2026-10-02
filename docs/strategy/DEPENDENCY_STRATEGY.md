# DEPENDENCY_STRATEGY — 2026-10-02

Chiến lược code sau chỉ thị founder: *"không vẽ lại bánh xe, được phép
copy thoải mái, không để AI tự vẽ tính năng"*. Nguồn evidence:
`docs/reviews/dependency-council-2026-10/` (7 expert reports, license
verify trên repo thật).

## Rules (binding)

- **R1 — OSS-first cho commodity.** Mọi component có mature OSS
  (MIT/Apache/BSD/LGPL, self-hostable được) phải adopt thay vì tự viết.
  Custom chỉ khi có evidence không ai cover (bảng §3).
- **R2 — Feature phải map về spec/decision.** Không feature mới nào
  được vào code mà không trace về spec (`docs/specs/`), DECISIONS
  hoặc NEXT.md. Agent không tự vẽ tính năng.
- **R3 — License gate trước khi thêm dep.** MIT/Apache-2.0/BSD/LGPL =
  ok; AGPL/GPL/SSPL/BSL/SUL/ELv2/PolyForm = cấm cho dep-linked hoặc
  copy-code (vẫn đọc ý tưởng). Pattern từ repo độc-license = viết lại
  từ spec/docs, không paste code. `recordlinkage` cần ≥0.16 (trước
  đó GPL). Kiểm tra transitive deps (LiteLLM kéo `litellm-enterprise`).
- **R4 — Pull, không push** (invariant 8). Dep có footprint infra
  (Postgres/Redis/server riêng) chỉ pull khi falsifier/gate tương ứng
  kích hoạt — adopt sớm = over-infra y như build sớm.
- **R5 — Boundary code ở ta là custom.** Keo giữa kernel và dep
  (~50–150 LOC mỗi chỗ: journal, authn binding, upload caps) không
  phải "vẽ lại bánh xe" — là ranh giới moat. Vẽ lại bánh xe là tự
  implement replay engine / queue claiming / provider SDK / SSO.

## 1. ADOPT — dependency, có thứ tự pull

| Khi nào | Dep | License | Cho |
|---|---|---|---|
| Ngay (cụm P0/demo) | defusedxml, slowapi, itsdangerous | MIT/BSD | XML hardening, rate-limit, signed tenant tokens |
| Ngay | invoice2data ≥1.0 (viết VN templates tự — templates sẵn EU/US) | MIT | ingest template-per-issuer (Bkav/VNPT/Viettel/MISA/FPT) |
| Ngay | Gradio (hoặc Streamlit) cho thin demo UI | Apache-2.0 | upload → progress → download → approve |
| Khi ingest gặp scan/layout lạ | docling (pin, vendor models), PaddleOCR (optional, nặng) | MIT / Apache-2.0 | PDF không text-layer |
| Khi recon tier-2 recall đòi | splink; recordlinkage ≥0.16; rapidfuzz cho string-sim; dedupe cho supplier | MIT / BSD / MIT / MIT | fuzzy matching — output hard-cap NEEDS_REVIEW, cấm auto-MATCHED (invariant 3) |
| M-2 (≥1 LLM_STEP thật) | LiteLLM SDK → self-host proxy khi multi-key | MIT ngoài `enterprise/` | provider layer; kernel BudgetGuard vẫn enforcement thật (proxy fail-open không Postgres; EE features commercial) |
| Sau spike S3 (nếu pass) | DBOS | MIT | durable-exec: persist-before-dispatch, durable queues, cron |
| >2–3 scheduled jobs | APScheduler **3.x** (v4 alpha) + SQLAlchemyJobStore | MIT | durable cron trên SQLite |
| Postgres phase | Procrastinate hoặc pgqueuer; SQLAlchemy+Alembic | MIT | SKIP LOCKED queue; dialect-agnostic seam |
| Falsifier G3 | Temporal OSS hoặc Hatchet | MIT | full durable-exec (server riêng — chỉ khi zero-service nới) |
| Khách đòi SSO | Keycloak hoặc authentik | Apache-2.0 / MIT+EE | không tự viết SSO |
| Optional | Appsmith (ops UI), OpenTelemetry/AgentOps pattern (SpendEntry enrich), aiosmtplib/imapclient/yagmail (email), Caddy/Traefik (TLS) | Apache/MIT | theo nhu cầu |

## 2. ADAPT — clone pattern/semantics, không copy code

| Nguồn | Lấy gì | License note |
|---|---|---|
| Temporal approval pattern | Signal + `wait_condition` cho HumanDecision | MIT — semantics |
| Windmill suspend step | resume-URL per-approver, `required_events` N-of-M, `user_auth_required` | AGPL — ý tưởng only |
| Kestra `Pause.onResume` | input-schema thu thập quyết định | Apache — docs |
| StackStorm `core.ask` | JSON-schema inquiry | Apache |
| Airflow `HITLOperator` | options/multiple/default | Apache |
| Camunda/Flowable `userTask` | assignment + escalation timer + delegation → decision expiry sweeper | EOL repo — semantics |
| Odoo CE `l10n_vn`, `l10n_vn_edi_viettel`, `account_reconcile_model` | TT200 CoA data, SInvoice EDI flow, recon-rule semantics (S5) | LGPL — data+pattern, không copy module, cấm OCA-AGPL |
| in-toto Statement + DSSE | shape manifest v2: `predicateType: ewcp.dev/verification/v1`, subject digests | Apache — defer, `format_version` giữ đường |
| Cedar PARC | shape `check()` khi có consumer | Apache — không nhúng runtime |
| Letta `approval_request/response` | HumanDecision contract cho channel seam | Apache |
| OpenClaw | gateway/channel delivery pattern; ClawJacked = cautionary-tale cho API intake | MIT nhưng TS — reference only |
| OpenHands `EventStream`, `AlwaysConfirm/ConfirmRisky` | run_events ↔ event stream; confirmation policy rails | MIT — reference/adapter sau G4 |

## 3. CUSTOM — moat, không OSS nào cover (evidence trong council)

- `src/ewcp/kernel/` ~1.2k LOC: TaskRequest/WorkRun lifecycle,
  VerificationManifest seal, per-workrun grants, OutcomeRegistry,
  BudgetGuard ledger, tenant partition. **Verify end-state + sealed
  evidence + per-run grant: trống trên toàn OSS** (mọi vendor giữ
  closed/EE).
- `run_events` journal append-only + hash-chain (~150 LOC) —
  immudb=BSL server riêng, pymerkle=GPL, eventsourcing=sai shape.
- outbox persist-before-dispatch + reconcile_on_boot (~80 LOC).
- Tenant authn binding (~100 LOC) — derive tenant từ credential
  (P0 demo-council), approver = authenticated principal.
- Upload-cap middleware (~60 LOC) — Content-Length + streaming +
  zip-decompression caps.
- VN-domain packs: NĐ123 XML parser, MISA/Fast/BRAVO adapters, TT200,
  TCT tracuu (UNVERIFIED_SOURCE tier — không API chính thức).
- HumanDecision + expiry sweeper + AttemptStatus/retry semantics —
  domain lifecycle, copy pattern ở §2 nhưng implement là của ta.

## 4. REJECT — đã verify, không tranh luận lại

n8n (SUL), Windmill (AGPL), Inngest (SSPL), Airbyte/immudb (ELv2/BSL),
Akaunting (BSL), ERPNext (GPL), Suna (ELv2), AutoGPT Platform
(PolyForm), Activepieces-fork (EE-paywalled governance + TS ~1M LOC),
StackStorm-fork (cadence + Mongo/RabbitMQ), Kestra-fork (Java+EE),
Camunda 7 (EOL), OpenClaw base, OpenHands product base, OPA/Cedar
embedded, InvoiceNet, recordlinkage <0.16, unstructured (redundant),
reconcile-py/recskit (toys), mọi repo VN không LICENSE (all rights
reserved).

## 5. Seams nâng cấp (không phải dependencies ngay)

- SQLite → Postgres: `RunStore` Protocol + DDL dialect-agnostic.
- SDK-direct → LiteLLM proxy: virtual-key seam đã có ở kernel gateway.
- Journal custom → DBOS/Temporal: falsifier S3/G3 quyết, pull-based.
- Thin UI → Frappe-framework-only (MIT): nếu UI+admin+scheduler phình
  quá custom-capacity — defer, FastAPI+SQLite hôm nay đủ.
- Kernel-trên/OpenHands-runtime-dưới: adapter G4 khi FOUNDATION_AGENT
  có evidence — "fork theo thời gian", không làm base từ đầu.

## 6. Effort & trạng thái

Path B (đã chọn) tới demo wedge ≈ 5–7 sessions: 3 cụm kernel repair
+ P0 demo-blocking + thin UI + VPS bring-up. Chi tiết:
`dependency-council-2026-10/combine-architect.md` §3.
