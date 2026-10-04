# Workflow/Automation Platform Fork Scout — EWCP

Chuyên gia: survey nền tảng workflow/automation có thể **fork làm product base** hoặc **dùng làm dependency**, trả lời: *platform nào có sẵn execution engine + UI + approvals + audit để graft governed-outcome lên?*

Phương pháp: license verify từ file LICENSE thật trên repo (GitHub API), LOC ước tính từ bytes/ngôn ngữ (GitHub `/languages`), features cite docs chính thức, maturity = release cadence + tuổi dự án (không phải star count). Claim không verify được gắn nhãn [suy luận]/[giả định]/[vendor claim].

---

## TL;DR — Verdict

1. **Approval gate là commodity** — founder đúng: ~10/15 platform đã có sẵn (Windmill, Kestra, StackStorm, n8n, Activepieces, Prefect, Airflow 3.1+, Camunda/Flowable, Trigger.dev, Hatchet).
2. **Tamper-evident/sealed run record KHÔNG có sẵn** — không platform mainstream nào có hash-chained/sealed evidence; audit log chỉ là DB rows mutable, và bản đầy đủ thường nằm sau paywall Enterprise. Chỉ có plugin/toolkit cá nhân nhỏ làm kiểu này. → **moat EWCP vẫn phải tự viết dù fork cái gì.**
3. **Không fork platform làm base.** Ứng viên license-sạch duy nhất đủ "product-shaped" là Activepieces (MIT core) — nhưng đúng phần governed (audit, authz, platform admin) lại nằm trong `packages/ee` = proprietary; fork = nhận UI+pieces rồi vẫn tự viết governance + moat, trên stack TS lệch team.
4. **Đường đúng = kernel custom mỏng (giữ nguyên) + dep chọn lọc + copy-pattern**: durable-execution dep (Temporal MIT / Hatchet MIT) chỉ pull tại gate G3 khi falsifier của kernel council kích hoạt; approval/decision semantics copy từ Windmill/Kestra/StackStorm/Temporal/Camunda; connector catalog tham khảo Airbyte (MIT) / Activepieces / n8n.

---

## Câu hỏi riêng của founder: "có platform nào ĐÃ có 'human approval gate + tamper-evident run record' sẵn không?"

**Approval gate: có sẵn, phổ biến.** Verify từng cái:

| Platform | Cơ chế approval | Nguồn |
|---|---|---|
| Windmill | Suspend step + resume URL bí mật per-approver, `required_events` (N-of-M), `user_auth_required`, form on-resume | windmill.dev/docs/flows/flow_approval |
| Kestra | `io.kestra.plugin.core.flow.Pause` + `onResume` inputs, resume qua UI/API | kestra.io/plugins/core/flow/io.kestra.plugin.core.flow.pause |
| StackStorm | `core.ask` Inquiry — pause workflow chờ JSON payload khớp schema | docs.stackstorm.com/latest/inquiries.html |
| n8n | "Send and Wait for Response" với response type Approval trên node email/Slack/Teams/chat | docs.n8n.io (n8n-nodes-langchain.chat + PR n8n-docs#3057) |
| Activepieces | "Create Todo + Wait for Approval" — task inbox trong dashboard | community.activepieces.com/t/activepieces-todos-is-live/9206 |
| Prefect | `pause_flow_run(wait_for_input=...)` — Pydantic-typed input, resume qua UI | docs.prefect.io/v3/advanced/interactive |
| Airflow | `HITLOperator`/`HITLEntryOperator` (standard provider, từ 3.1); state `awaiting_input` | airflow.apache.org/docs/apache-airflow-providers-standard/stable/operators/hitl.html |
| Temporal | Pattern chính thức "Approval": block bằng `wait_condition` + Signal mang approver metadata | docs.temporal.io/design-patterns/approval |
| Hatchet | Durable event waits — checkpoint, evict khỏi worker slot trong lúc chờ | docs.hatchet.run/v1/durable-event-waits |
| Trigger.dev | Waitpoint tokens (`wait.forToken`/`completeToken`, scoped public token) | trigger.dev/docs/wait-for-token |
| Camunda 7 / Flowable | BPMN `userTask` + Tasklist — mô hình approval giàu nhất (assignment, escalation timer, delegation) | docs camunda/flowable [vendor claim phần EE] |

**Tamper-evident run record: KHÔNG có trong platform mainstream nào** [đã search + verify, không tìm thấy]:
- Audit log tồn tại nhưng là **DB rows mutable**: Kestra quảng cáo audit "immutable" nhưng chỉ là append-only table **trong EE** (kestra.io/docs/enterprise/governance/audit-logs) [vendor claim]; Windmill OSS audit logs **bị redacted**, retention 14 ngày, full + export = EE (windmill.dev/docs/core_concepts/audit_logs); n8n/Activepieces audit = EE; StackStorm/Airflow/Camunda có audit/history trong OSS nhưng là bảng DB thường — admin DB sửa được, không có cơ chế phát hiện.
- Temporal có workflow history event-sourced (durable, replayable) — gần nhất về "record không mất", nhưng vẫn là rows trong DB của server, không hash-chain, không seal [suy luận từ kiến trúc event-sourcing đã documented].
- Chỉ có **repo cá nhân nhỏ** làm đúng bài: `GoCodeAlone/workflow-plugin-audit-chain` (hash-chained log + Merkle root + OpenTimestamps/Sigstore anchor), `KaushikKC/AgentAudit` (Ed25519 + Merkle + offline verifier cho agent evidence), `sekacorn/AIAuditLog`. Pattern đúng hướng moat EWCP nhưng maturity = cá nhân, không phải nền tảng.

**Kết luận câu hỏi riêng**: founder đúng một nửa — approval là commodity (đừng viết lại). Sai nửa còn lại — "phần định giá" (governed evidence: verify end-state + sealed record + per-run grants) **không có sẵn trong OSS nào**, kể cả bản EE trả phí. Đó chính xác là phần phải custom — và nó nhỏ (~3k LOC kernel hiện có).

---

## Bảng tổng hợp candidates

License verify từ file LICENSE thật (GitHub API `repos/{}/license`). LOC ~ ước tính từ bytes mã nguồn (`/languages`), không phải đếm dòng chính xác [ước tính]. Cadence = 3 release gần nhất.

| Platform | License (verified) | Stack / size | Approval | Audit log | SSO/RBAC | Multi-tenant | Cadence | Verdict |
|---|---|---|---|---|---|---|---|---|
| **Windmill** | AGPLv3 core + Apache parts + **EE proprietary** | Rust 18.4MB + Svelte/TS ~26MB | ✅ suspend/resume | OSS redacted, 14d; full = EE | SAML/SCIM = EE (OAuth cơ bản OSS) | workspaces (OSS) | v1.821 — rất nhanh | **REJECT-fork** (AGPL độc), reference cao |
| **Kestra** | Apache-2.0 (EE overlay riêng) | Java 12.9MB + Vue/TS ~9MB | ✅ Pause+onResume | **EE only** | SSO/RBAC/SCIM = **EE** | tenant = **EE** | v2.0.4 — nhanh | **REJECT-fork** (Java + moat-parts paywalled), reference |
| **n8n** | **Sustainable Use License** + EE | TS 132.8MB + Vue 9.1MB | ✅ send&wait | executions list; log streaming = EE | SAML/LDAP = EE | teams/projects = EE | rất nhanh | **REJECT** (SUL cấm bán lại/host third-party) |
| **Activepieces** | **MIT core** + `packages/ee` proprietary | TS 55.9MB (~1M+ LOC) | ✅ Todos | **EE** | SAML/SCIM/managed-authn = **EE** | platform/projects = EE phần | 0.92 — nhanh | **Fork-candidate duy nhất** (điều kiện) / dep-reference |
| **StackStorm** | Apache-2.0 | Python 6.9MB (~150k LOC) | ✅ inquiries | ✅ OSS (access+audit logs) | **RBAC+LDAP trong OSS** | yếu (single install) | v3.9.0 2026-01; trước đó v3.8.1 **2023-12** — ~2 năm/release | **REJECT-fork** (cadence + mongo/rabbitmq nặng), dep/reference |
| **Temporal** | **MIT** (server) + MIT Python SDK | Go 31.4MB | ~ pattern signals | history event-sourced (không sealed) | mTLS/JWT authorizer OSS; SSO=Cloud | namespaces first-class | v1.32 — rất nhanh | **DEP-candidate tại G3** (không fork) |
| **Hatchet** | MIT | Go 7MB | ~ durable event waits | durable event log (checkpoint) | cơ bản | tenants first-class | trẻ (2023-12), nhanh | **DEP-backup** (nhẹ hơn Temporal, cộng đồng nhỏ) |
| **Inngest** | **SSPL v1** (server) | Go | ~ waitForEvent | dev UI | — | envs | nhanh | **REJECT** (SSPL độc cho service bán lại) |
| **Trigger.dev** | Apache-2.0 | TS 37.3MB | ~ waitpoint tokens | realtime runs | cloud | orgs (cloud) | nhanh | **REJECT-fork** (TS + self-host cắt giảm), reference |
| **Airbyte** | **ELv2** core + MIT connectors | Kotlin 13.3 + Py 13.7 + Java 1.8MB | ✗ (sai domain) | sync history | =EE/cloud | workspaces | nhanh | **REJECT** (ELv2 + data-pipeline, không phải workflow) |
| **Airflow** | Apache-2.0 | Python 70.2MB (~1.5M LOC) | ✅ HITLOperator (3.1+) | event log + task log OSS | **FAB OAuth/LDAP/RBAC OSS** | yếu (single deploy) | 3.3.2 — nhanh | **REJECT-fork** (quá nặng, batch-DAG sai paradigm) |
| **Dagster** | Apache-2.0 | Python 33.1MB | ✗ | OSS runs/asset catalog | cloud | cloud | nhanh | **REJECT** (data-asset paradigm) |
| **Prefect** | Apache-2.0 | Python 24.4MB (~500k LOC) | ✅ pause+wait_for_input | run events (user-audit=Cloud) | **không trong OSS** | không trong OSS | rất nhanh | **DEP-weak / reference** (thiếu auth+audit OSS) |
| **Camunda 7** | Apache-2.0 | Java 46.5MB | ✅ userTask | ✅ history OSS | LDAP plugin OSS; SSO=EE | tenant-id có | **CE EOL 2025-10, repo archived** | **REJECT** (EOL + Java) |
| **Flowable** | Apache-2.0 | Java 47.1MB | ✅ userTask | ✅ history OSS | cơ bản | có | vừa | **REJECT** (Java embed), reference semantics |
| **Node-RED** | Apache-2.0 | JS 2.6MB | ✗ | ✗ | cơ bản | ✗ | chậm | **REJECT** |
| **Automatisch** | AGPLv3 + EE | JS 3.9MB | ~ | — | — | — | pushed 2026-02 | **REJECT** (AGPL) |
| **DolphinScheduler** | Apache-2.0 | Java 10.5MB | ✗ | ✓ | có | có | vừa | **REJECT** (Java, không approval gate, data-DAG focus) |

---

## Chi tiết + graft analysis (top candidates)

### Temporal — MIT, Go, ~700k LOC [dep-candidate, KHÔNG fork]
- **Có sẵn**: durable execution engine chuẩn công nghiệp (event-sourced history, retry, timers), web UI observability, namespaces = multi-tenant first-class, Schedules, Python SDK MIT first-class. Approval = pattern chính thức qua Signals/`wait_condition` (docs.temporal.io/design-patterns/approval). Production: dùng rộng ở scale lớn (Stripe, Doordash, Netflix...) [vendor claim — case studies temporal.io].
- **Graft moat**: `TaskRequest`→workflow input; `WorkRun`→workflow execution (`workflow_id = workrun_id`); approval→Signal; grant→interceptor bọc mọi activity call (fail-closed trước invoke); VerificationManifest→activity cuối ghi artifact+hash vào store; per-workrun LLM key→activity context per-run.
- **Giá**: server Go riêng + persistence (Postgres/Cassandra; SQLite chỉ cho dev) + UI service → **phá ràng buộc on-prem zero-service** (demo-council chọn uvicorn+SQLite+VPS đơn). Không có audit log OSS; SSO qua Cloud.
- **Verdict**: dep tại G3 khi falsifier kích hoạt (kernel council đã ghi: "nếu journal+reconciler không đủ durable-wait → DE engine được kéo ra tại G3"). Fork = không (Go, 700k LOC, theo upstream không nổi).

### StackStorm — Apache-2.0, Python, ~150k LOC [reference/dep-no]
- **Có sẵn**: duy nhất có **RBAC + LDAP + audit logs trong OSS** (donated từ Extreme Networks vào Linux Foundation — docs.stackstorm.com/latest/rbac.html), inquiries = approval thật, rules→workflows (Orquesta), packs catalog (Exchange), Python đúng stack.
- **Vấn đề**: release cadence gần như abandonware — v3.8.1 (2023-12) → v3.9.0 (2026-01), ~2 năm trống [GitHub releases]. Deploy nặng: MongoDB + RabbitMQ + Postgres + nhiều service (st2auth/st2api/st2stream/rulesengine/notifier) → vi phạm zero-service on-prem. Grant-per-workrun không có khái niệm tương đương (datastore global) — moat vẫn phải viết ngoài.
- **Verdict**: không fork (inherit dependency hell + cadence chết). Học `core.ask` inquiry schema cho HumanDecision; học cách họ làm RBAC file-based.

### Kestra — Apache-2.0, Java, ~300k LOC [reference]
- **Có sẵn**: flow YAML declarative + UI đẹp + Pause/onResume inputs + plugin ecosystem + scheduler/triggers + self-host dễ (docker, Postgres/H2). Active v2.0.4.
- **Vấn đề chí mạng cho moat**: đúng phần governed — **audit logs, SSO/RBAC/SCIM, multi-tenancy, worker isolation — tất cả nằm trong Enterprise Edition** (kestra.io/docs/oss-vs-paid). OSS = basic auth, single tenant. Fork OSS Kestra = lấy engine+UI nhưng vẫn tự viết tenant/auth/audit — tức phần ta cần nhất không được miễn phí. Java stack lệch team.
- **Verdict**: không fork. Copy Pause/onResume input-schema pattern + YAML-declarative spec cho OutcomeSpec.

### Activepieces — MIT core (+ ee dirs proprietary), TypeScript, ~1M+ LOC [fork-candidate duy nhất có điều kiện]
- **Có sẵn trong MIT**: flow builder UI hoàn chỉnh, ~400 pieces connectors (MIT), Todos = approval inbox, embed SDK, self-host docker. Đây là candidate "product-shaped" nhất trong license sạch.
- **Nằm trong `packages/ee` = proprietary, KHÔNG MIT** (verified repo tree): audit-logs, authentication EE/managed-authn, oauth-apps, scim, signing-key, platform admin, global-connections, secret-managers, embed-subdomain. → governance/identity/audit = phần trả phí.
- **Fork-cost**: ~1M+ LOC TS monorepo, stack lệch Python; flow model = linear steps + app triggers, không có verify-end-state/capability-gateway/per-run-grant → moat EWCP viết mới bên cạnh flow engine; phải strip `ee/` và tự viết authz/audit/admin.
- **Verdict**: **phương án fork duy nhất đứng được về license+shape** — nhưng thứ mua được là UI builder + connector catalog; moat + governance vẫn ~custom ở quy mô tương đương kernel hiện có. Chỉ hợp lý nếu founder chọn "platform-UI trước, governed sau" VÀ chấp nhận chuyển/dual stack TS. Ước tính fork+strip+custom-governed ≈ 1–2 session cho skeleton nhưng nợ maintain upstream-divergence vĩnh viễn [suy luận].

### Windmill — AGPLv3 + EE [reference cao, reject-fork]
- **Có sẵn**: feature coverage tốt nhất OSS trong nhóm (approval steps rất giàu: resume URL per-approver, N-of-M `required_events`, `user_auth_required`, timeout, form), workspaces, scheduler, hub scripts, audit (redacted CE), self-host "no feature gating" [vendor: windmill.dev/platform/self-host].
- **License**: backend+frontend **AGPLv3** — độc cho fork-base proprietary/resale per tiêu chí founder; Windmill EE còn bán đúng phần ta muốn graft (audit đầy đủ, SAML/SCIM).
- **Verdict**: không fork, không embed dep (AGPL network copyleft khi tích hợp chặt [suy luận về AGPL §13]). Copy design approval-step — đây là thiết kế approval giàu nhất trong nhóm, đáng clone *pattern*.

### Airflow — Apache-2.0, Python, ~1.5M LOC [reject]
- Điểm cộng duy nhất: **FAB OAuth/LDAP + RBAC + event log trong OSS** + HITLOperator mới (3.1+, state `awaiting_input`). Nhưng: batch-DAG scheduler — sai paradigm so với per-TaskRequest governed execution; 1.5M LOC; cần scheduler+webserver+triggerer+metadb; multi-tenant yếu; "verification" trong Airflow = tự task (self-report) — ngược invariant 3.
- **Verdict**: không fork, không dep. HITL operator mới chứng minh approval đã commodity kể cả trong data-engineering world.

### Prefect — Apache-2.0, Python, ~500k LOC [dep-weak/reference]
- `pause_flow_run(wait_for_input)` typed-input HITL thật; flows/tasks Python thuần; self-host server sqlite-able. Nhưng OSS server **không có auth/RBAC/audit/multi-tenant** (tất cả trong Prefect Cloud); model = data-pipeline pull-based; kéo theo nhiều service khi scale.
- **Verdict**: yếu hơn Temporal cho governed execution; tham khảo typed-input resume.

### Camunda 7 / Flowable — Apache-2.0, Java [reject, nhưng là gold-standard semantics]
- Camunda 7 CE **đã EOL 2025-10** (repo archived; chỉ EE sống tới 2030 — camunda.com/blog 2025-02-28). Camunda 8 = Camunda License v1 source-available → độc. Flowable còn sống, Apache, nhưng Java engine-embed.
- Giá trị thật: **BPMN userTask semantics** (assignment, candidate groups, escalation timer, delegation) là mô hình approval/decision chuẩn nhất tồn tại → copy *semantics* cho HumanDecision (đặc biệt expiry/escalation — khớp mục decision-expiry của kernel council).

### n8n / Inngest / Airbyte / Automatisch / ToolJet / Budibase / Camunda 8 — reject vì license
- n8n Sustainable Use: cấm offer cho third-party — đúng điều EWCP định bán. Inngest server SSPLv1. Airbyte ELv2 (connectors MIT = tham khảo catalog). Automatisch/ToolJet AGPL. Budibase NOASSERTION/GPL. Camunda 8 proprietary.

### Còn lại — Dagster (data-asset paradigm, không approval gate), Node-RED (không approval/audit/tenant), DolphinScheduler (Java DAG, không HITL gate), Trigger.dev (Apache+TS, self-host cắt giảm — reference waitpoint-token pattern), Hatchet (MIT — dep-backup nhẹ, cộng đồng nhỏ 8k★, durable event log checkpoint hay).

---

## Phân tích phương án "fork platform rồi ghép moat" — trung thực

**Fork mua được gì**: UI builder, scheduler, connector catalog, approval UX, self-host packaging. Đây là ~60-70% khối lượng code của một platform [suy luận].

**Fork KHÔNG mua được gì** (và đây là moat):
1. Verify end-state bằng independent state-checks (invariant 3) — không platform nào làm; mọi "completion" đều là self-report của task.
2. Tamper-evident/sealed evidence — không có, kể cả EE.
3. Capability-gateway fail-closed per-workrun grants — không có; credential model của mọi platform là **connection-level global** (piece connection, n8n credential, Airflow connection), không phải per-run scoped grant.
4. Per-workrun virtual LLM key + budget cap — không có; LLM nodes gọi credential workspace-level.
5. Phần governance-adjacent (SSO/RBAC/audit đầy đủ/tenant isolation) — chính là phần mọi platform open-core **bán tiền**, nằm trong ee/ dirs không fork được.

**Chi phí fork thật** [suy luận, từ số liệu trên]: base tốt nhất về license+shape (Activepieces) = ~1M+ LOC TS lệch stack + strip ee/ + upstream divergence vĩnh viễn + moat vẫn custom ~quy mô kernel hiện có. StackStorm hợp stack nhưng kế thừa mongo+rabbitmq+~10 service và cadence ~1 release/2 năm. → **Fork tối ưu cho câu hỏi "ai có UI+connector sẵn", sai cho câu hỏi "đâu là base cho governed-execution control plane"** — vì phần khác biệt (moat) không nằm trong platform nào để kế thừa, còn phần commodity (UI/scheduler) lại rẻ hơn khi lấy dep/copy-pattern.

**Kết luận**: founder đúng ở "đừng vẽ lại bánh xe" cho commodity — áp dụng bằng **dep + copy-pattern**, không phải fork-base. Founder sai nếu nghĩ "định giá/governed đã có sẵn" — chưa có, và đó là lý do kernel custom nhỏ vẫn đúng hướng.

---

## Đề xuất kết hợp (combine)

| Lớp | Chọn | Lý do 1 dòng |
|---|---|---|
| Kernel governed | **Giữ custom** (~3k LOC hiện có + 3 cụm repair kernel council) | Moat không repo nào có; chi phí đã trả |
| Durable execution | **Defer → G3: Temporal OSS (MIT) hoặc Hatchet (MIT) làm dep** | Đúng falsifier kernel council; chỉ pull khi journal+reconciler thiếu durable-wait — tránh phá zero-service sớm |
| Approval/decision semantics | **Copy pattern** (không fork): Windmill suspend+N-of-M+user_auth_required; Kestra Pause.onResume; StackStorm core.ask schema; Temporal approval-signal; Airflow HITL options; Camunda/Flowable userTask escalation | Thiết kế đã proven, Apache/MIT docs là tài liệu — clone ý tưởng không clone code |
| Connectors (sau, cho domain packs) | Tham khảo catalog: **Airbyte connectors (MIT)**, Activepieces pieces (MIT), n8n nodes (SUL — chỉ đọc pattern, không copy code) | Không viết connector framework sớm |
| SSO/identity tại khách (sau) | **Keycloak hoặc Authentik (Apache-2.0)** làm dep khi khách đòi SSO | Đừng tự viết SSO — commodity đúng nghĩa |
| Admin UI nội bộ (optional) | **Appsmith (Apache-2.0)** nếu cần internal ops UI nhanh | Thin UI demo vẫn custom (demo-council); chỉ pull khi ops dashboard phình |
| Tamper-evident reference | `GoCodeAlone/workflow-plugin-audit-chain`, `KaushikKC/AgentAudit` (pattern: hash-chain + Merkle anchor + offline verifier) | Đúng hướng cụm-1 seal của kernel council; chỉ học pattern (repo cá nhân nhỏ) |

## Risks

- **Temporal-dep-early**: pull Temporal/Hatchet trước khi falsifier G3 kích hoạt = phá on-prem zero-service (thêm server process + Postgres/Cassandra) — giữ defer.
- **Ảo giác "fork có sẵn governance"**: phần governed (audit/SSO/RBAC/tenant) là đúng phần EE-paywalled của mọi platform; fork OSS không giải quyết được — ai đề xuất fork "để có sẵn audit/SSO" là sai premise.
- **Activepieces-fork trap**: nếu chọn đường fork, nhớ audit-logs/authz/platform trong `packages/ee` là proprietary — phải strip và tự viết; đừng nhầm "MIT core" = toàn bộ.
- **StackStorm abandonware-risk**: Apache+Python duy nhất đủ governance OSS nhưng cadence ~1 release/2 năm — dep vào = nhận nợ bảo trì.
- **Copy-code từ license độc**: pattern n8n (SUL)/Windmill (AGPL) đọc được nhưng không copy code — vi phạm license; chỉ clone *ý tưởng*.
- **Camunda 7 CE đã EOL (2025-10, repo archived)** — loại khỏi mọi bảng so sánh tương lai; ai đề xuất nó là chọn repo chết.

## Falsifiers (khi nào đổi verdict)

- Demo cho thấy khách mua vì no-code builder UI chứ không phải governed evidence → cân nhắc lại Activepieces/embedded builder.
- G3 chứng minh journal+reconciler thiếu durable-wait → pull Temporal/Hatchet dep (đã ghi trong kernel council falsifiers).
- Auditor/khách regulated đòi "engine battle-tested" như điều kiện mua → Temporal dep trở thành selling point, pull sớm hơn.

---

## Sources chính

- Licenses (verified qua `api.github.com/repos/{}/license` + file content): windmill-labs/windmill (AGPL+EE), n8n-io/n8n (SUL+EE), kestra-io/kestra (Apache-2.0), activepieces/activepieces (MIT core + `packages/ee`), StackStorm/st2 (Apache-2.0), temporalio/temporal + temporalio/sdk-python (MIT), hatchet-dev/hatchet (MIT), inngest/inngest (SSPLv1), triggerdotdev/trigger.dev (Apache-2.0), airbytehq/airbyte (ELv2+MIT connectors), apache/airflow, dagster-io/dagster, PrefectHQ/prefect, camunda/camunda-bpm-platform, flowable/flowable-engine, node-red/node-red (Apache-2.0), automatisch/automatisch (AGPL+EE), appsmithorg/appsmith (Apache-2.0), ToolJet/ToolJet (AGPL).
- Approval docs: windmill.dev/docs/flows/flow_approval · kestra.io/plugins/core/flow/io.kestra.plugin.core.flow.pause · docs.stackstorm.com/latest/inquiries.html · docs.prefect.io/v3/advanced/interactive · airflow.apache.org/docs/apache-airflow-providers-standard/stable/operators/hitl.html · docs.temporal.io/design-patterns/approval · docs.hatchet.run/v1/durable-event-waits · trigger.dev/docs/wait-for-token · community.activepieces.com/t/9206
- OSS-vs-EE: kestra.io/docs/oss-vs-paid · windmill.dev/docs/core_concepts/audit_logs · docs.stackstorm.com/latest/rbac.html · `activepieces/activepieces/packages/server/api/src/app/ee` (repo tree)
- EOL/license khác: camunda.com/blog/2025/02/camunda-7-enterprise-end-of-life-extension · docs.camunda.io/docs/reference/licenses/
- Release cadence: GitHub releases API từng repo (st2: v3.8.1 2023-12 → v3.9.0 2026-01)
- Tamper-evident niche: github.com/GoCodeAlone/workflow-plugin-audit-chain · github.com/KaushikKC/AgentAudit · github.com/sekacorn/AIAuditLog
