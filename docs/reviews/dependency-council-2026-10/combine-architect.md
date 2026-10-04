# COMBINE-ARCHITECT — Quyết định: clone/fork gì hay kết hợp gì cho phần đầu EWCP

Ngày: 2026-10-02 · Repo: `hoangtien07/enterprise-work-control-plane` @ `devin/1790962706-demo-council` (d4b9fd6)
Đầu vào: 3 scout report (agentbase-fork, erp-domain, platform-fork) + đọc lại `AGENTS.md`, `src/ewcp/` (đo thật), `docs/reviews/kernel-council-2026-10/`, `docs/reviews/demo-council-2026-10/README.md`, `docs/strategy/DECISIONS_2026-10.md`.

## 0. Verdict một câu

**Chọn B: kernel custom mỏng giữ nguyên + deps mature cho commodity + copy-pattern.** Không fork platform nào làm base — vì sau khi verify license file + đo LOC + check từng primitive, mọi candidate đều rơi vào 1 trong 3 lỗi: license độc đúng phần cần (Suna ELv2, AutoGPT Shield, Windmill/n8n/Activepieces-ee), sai ontology (conversation/flow/BPMN ≠ TaskRequest→WorkRun→VerificationManifest), hoặc kéo infra phá ràng buộc zero-service (Postgres/Redis/Mongo/RabbitMQ/Go-server). Founder đúng ở "đừng vẽ lại bánh xe" — nhưng evidence cho thấy phần *định giá* (verify end-state, sealed evidence, per-run grants) **không nằm trong repo OSS nào**: mọi vendor giữ đúng phần đó closed/EE để bán. Moat phải custom; commodity lấy dep/pattern. Đây không phải bảo vệ code đang có — là kết luận sau khi đối chiếu trung thực (§2).

Đo thật trên nhánh: kernel moat = **1.203 LOC** (`src/ewcp/kernel/*.py`), tổng `src/ewcp` = **3.032 LOC** (kernel + api 335 + outcomes 1.161 + policy 46 + runtime 148 + cli 139). Founder nói "~1.2k LOC" và scout nói "~3k LOC" — **cả hai đúng ở hai phạm vi khác nhau**; con số cần giữ là kernel = ~1.2k.

## 1. Ba scout hội tụ ở đâu (và điểm tôi sửa)

Consensus mạnh của cả 3, độc lập nhau:
- **Approval gate = commodity** — ~11 platform có sẵn (Windmill, Kestra, StackStorm `core.ask`, n8n, Activepieces Todos, Prefect `pause_flow_run`, Airflow `HITLOperator`, Temporal signal-pattern, Hatchet, Trigger.dev, Camunda/Flowable `userTask`). → Không viết lại thiết kế, copy semantics.
- **Tamper-evident/sealed governed evidence = không có sẵn**, kể cả EE trả phí (Kestra audit = EE và chỉ append-only DB rows; Windmill OSS audit redacted 14d; Temporal event-sourced history vẫn là DB rows không hash-chain). Chỉ có repo cá nhân nhỏ làm đúng hướng (hash-chain + Merkle + anchor). → Moat EWCP vẫn trống trên thị trường OSS.
- **Per-run scoped capability grant + virtual LLM key/budget per run = không có** — credential model của mọi platform là connection-level global.
- **VN domain (NĐ123 XML, MISA/Fast/BRAVO, TT200 CoA, TCT tracuu) gần như trống OSS** — không có gì mature để copy; phần này bắt buộc custom và *chính là moat domain*.
- Pattern thị trường xác nhận 2 lần độc lập: CrewAI mở framework giữ AMP closed; LangGraph mở lib giữ Platform closed; OpenHands mở SDK giữ Cloud closed; Suna/Kortix đóng bằng ELv2; AutoGPT đóng bằng PolyForm Shield. "Phần định giá có sẵn" chỉ đúng cho *commodity surface*.

Điểm tôi sửa ở scout (chi tiết §4): agentbase ghi "in-toto DSSE envelope + Cedar PARC đã council-chốt" — **overstated**: kernel-council redteam thực tế **defer** cả hai (redteam.md defer-table; README §Defer "pull khi auditor đòi"); cái được chốt là manifest v1.1 additive + `format_version`. ERP scout ghi authentik Apache-2.0 — thật ra **MIT OSS + EE proprietary** (goauthentik/authentik LICENSE). Agentbase ghi "Portia repo GitHub 404" — sai, `portiaAI/portia-sdk-python` tồn tại (MIT) nhưng stale (last push 2025-05, 137★) — verdict không đổi: shape tham khảo, không dep. Agentbase gán "~86k stars" cho OpenHands SDK probe — SDK repo chỉ ~1k★ (tách 2025-08); 86k là repo product `OpenHands/OpenHands`. Nuance CVE: CVE-2026-25253 (Mav Levin, patch v2026.1.29) và "ClawJacked" (Oasis Security, 2026-02-25, patch v2026.2.25) là **hai disclosure liên quan chứ không phải một** — scout gộp hơi gọn nhưng substance đứng.

## 2. Đối chiếu trung thực 3 phương án

### Phương án A — FORK-BASE: đánh giá từng ứng viên license-sạch

Chỉ 4 candidate qua được lọc license + stack:

| Candidate | License | Fork mua được | Fork KHÔNG mua được | Chi phí ròng [suy luận, Devin-throughput] |
|---|---|---|---|---|
| **OpenHands software-agent-sdk** | MIT (verify github.com/OpenHands/software-agent-sdk LICENSE; repo tách 2025-08, ~1k★) | durable conversation/events, Docker sandbox workspace, confirmation policy (`AlwaysConfirm/ConfirmRisky`), defense-in-depth policy rails, LiteLLM plumbing, secrets/OAuth store, MCP | tenant partition, verify end-state (goal judge = LLM chấm transcript = self-report variant), scoped grant bound-to-run, sealed manifest, outcome packs, budget ledger bền | ~1–2 session chỉ để map ~129k LOC Python + rip phần không cần; moat vẫn viết mới trên ontology *conversation* không phải *outcome*; UI canvas là TS repo riêng phải viết lại thành business views |
| **Activepieces** | MIT core + `packages/ee` proprietary (verify repo tree) | flow builder UI + ~400 connectors MIT + Todos approval inbox | đúng phần governed nằm trong ee/: audit-logs, authn EE, SCIM, platform admin → strip rồi tự viết; stack TS ~1M+ LOC lệch team | ~1–2 session skeleton nhưng nợ upstream-divergence vĩnh viễn + viết lại governance ~quy mô kernel |
| **StackStorm** | Apache-2.0 | duy nhất có RBAC+LDAP+audit trong OSS, `core.ask` inquiry, packs catalog | cadence ~1 release/2 năm (v3.8.1 2023-12 → v3.9.0 2026-01 = abandonware-risk), Mongo+RabbitMQ+~10 service vi phạm zero-service | kế thừa dependency hell + nợ bảo trì; không bù được tốc độ |
| **Odoo CE** | LGPL-3.0, module proprietary hợp pháp rõ (odoo.com/documentation/master/legal/licenses.html) | UI+GL+workflow+`l10n_vn` TT200 CoA+`l10n_vn_edi_viettel` SInvoice flow (đồng OSS permissive duy nhất cho VN accounting) | installed base sai — khách target chạy MISA/Fast/BRAVO chứ không Odoo; 1.5–2M LOC, Postgres+cron bắt buộc; OCA ecosystem AGPL contaminate; Approvals app = Enterprise-only | trở thành "Odoo implementation business" = pivot thị trường, không phải quyết định kỹ thuật |

**Đánh giá công bằng cho A:** Fork trả giá cao nhất để mua phần rẻ nhất. Câu hỏi fork trả lời được là "ai có UI+connector sẵn"; câu hỏi EWCP cần trả lời là "đâu là base cho governed-execution" — và phần khác biệt đó (verify end-state, sealed record, per-run grant) không tồn tại trong repo nào để kế thừa. Cộng thêm: fork phá tan 2 council đã trả giá (kernel-council verdict "đúng hình thiếu răng" → repair 3 cụm đã biết chính xác phải sửa gì; demo-council đã chốt thin UI + VPS). Chuyển sang codebase người khác = quên hết bản đồ defect đó và bắt đầu lại trên ontology sai.

**Nếu founder vẫn ép fork** — path ít tệ nhất: fork `OpenHands/software-agent-sdk` (không phải repo product/UI) làm *executor substrate* dưới kernel EWCP, chấp nhận ~1–2 session mapping + moat-vẫn-tự-viết. Nhưng không cần thiết trước G4 — xem phương án C.

### Phương án B — KERNEL-THIN + DEPS (= strategy Q12-resolved đã amend)

Giữ kernel ~1.2k LOC + 3 cụm repair đã định nghĩa (kernel-council redteam §2: seal integrity → grant enforcement + journal → lifecycle durability), mọi lớp commodity qua dep/pattern. Đây là phương án tôi chọn — evidence ở §1 + chi phí so sánh ở §A. Không phải default-defensive: nó cũng là phương án *ít rủi ro nhất về license* (mọi dep đều MIT/Apache/BSD/LGPL-data-only) và *rẻ nhất về effort* (bảng §3).

### Phương án C — HYBRID đáng giữ mở (không chọn hôm nay)

- **C1 — Kernel-trên / runtime-dưới:** kernel EWCP làm governance layer; khi gate G4 mở FOUNDATION_AGENT, viết adapter sang OpenHands SDK (MIT) thay vì tự viết agent loop/sandbox. Đây là "fork theo thời gian" — lấy runtime mature *đúng lúc cần*, không phải làm base từ đầu.
- **C2 — Outcome-pack-as-Odoo-module:** nếu founder chủ động pivot target sang DN-đang-dùng-Odoo, LGPL cho phép module proprietary đóng gói moat — đường nhanh nhất có UI+GL+workflow+VN-edi sẵn. **Đây là decision surface của founder về installed base, không phải quyết định kiến trúc tôi tự chọn.**
- **C3 — Frappe-framework-only** (MIT, không ERPNext/GPL): nếu thin UI + admin + auth + scheduler ngày nào đó phình quá khả năng custom — build trên frappe-thuần giữ license sạch. Defer; hôm nay FastAPI+SQLite đã chạy.

## 3. recommended_stack — có thứ tự, kèm effort

Thứ tự = thứ tự cần. Effort tính bằng **Devin-session** (anchor: 1–2 tuần human ≈ 1 session; council redteam đã estimate 3 cụm repair ≈ 1 session/cụm — tôi giữ).

1. **CUSTOM (giữ, repair trước)** — `src/ewcp/kernel/` + `api/` + `outcomes/invoice_recon/`: 3 cụm repair kernel-council (seal integrity / grant+journal / lifecycle) = **~3 sessions**; P0 demo-blocking của demo-council (tenant auth, async 202+poll, ingest_errors, DELETE+retention, upload cap+rate-limit, TLS) gộp cụm C ≈ **+1 session**; thin UI + hosted bring-up VPS+Caddy ≈ **1–2 sessions**. → demo-ready governed wedge ≈ **5–6 sessions**.
2. **DEP — giữ nguyên:** FastAPI + SQLite(WAL) + Pydantic + FileCAS (đã chọn, đúng zero-service).
3. **DEP M-2 — LiteLLM** (MIT ngoài `enterprise/`; verify LICENSE github.com/BerriAI/litellm): provider layer cho `ModelClient`; SDK-direct trước, self-host proxy khi managed-deploy nhiều key (council đã quyết). Lưu ý EE: SSO/virtual-key nâng cao nằm trong `enterprise/` — kernel-side BudgetGuard vẫn là enforcement chính.
4. **CLONE-PATTERN ngay — invoice2data** (MIT, github.com/invoice-x/invoice2data): template-per-issuer YAML + pluggable backend → scale ingest theo số issuer HĐĐT (Bkav/VNPT/Viettel/MISA/FPT). Viết VN templates tự (templates sẵn là EU/US). ≈ 0.5 session tích hợp.
5. **CLONE-DATA/SEMANTICS — odoo/odoo** (LGPL-3, chỉ đọc `addons/l10n_vn`, `l10n_vn_edi_viettel`, `account_reconcile_model` ~lines 194–323): VAS/TT200 CoA data + SInvoice EDI flow + recon-rule semantics cho spike S5. Không dep, không copy nguyên module — LGPL data+pattern OK, giữ cấm OCA-AGPL.
6. **COPY-PATTERN approval semantics (khi wire HumanDecision channel)**: Windmill suspend+`required_events` N-of-M+`user_auth_required` (docs, AGPL—ý tưởng only); Kestra `Pause.onResume` input-schema (Apache docs); StackStorm `core.ask` JSON-schema; Temporal approval Signal+`wait_condition`; Airflow `HITLOperator` options/default; Camunda/Flowable `userTask` assignment+escalation+delegation (cho decision-expiry cụm C). ≈ gộp trong cụm C.
7. **DEP pull-based — docling (MIT) + PaddleOCR (Apache-2.0)**: optional backend khi ingest gặp layout lạ / scan không text-layer (đã gặp 1/11 batch thật `fixtures/recon/real_anonymized/`). Vendor models kèm, pin version — hoặc giữ non-goal OCR.
8. **DEP pull-based — splink** (MIT, moj-analytical-services — UK MoJ/NHS production): Fellegi-Sunter scoring cho recon tier-2 khi deterministic miss + recall thật đòi. Explainable weights khớp evidence framing.
9. **SHAPE — in-toto Statement + DSSE envelope** (Apache-2.0) cho manifest v2: `predicateType: ewcp.dev/verification/v1`, `subject[]` = input+deliverable digests. **Defer đúng council** — `format_version` ở cụm A giữ đường mở miễn phí.
10. **SHAPE — Cedar PARC** (Apache-2.0): borrow schema cho `check()` khi có consumer thật (principal/tenant/on_behalf_of); không nhúng runtime — council CẮT.
11. **SHAPE — Letta `approval_request/response`** (Apache-2.0) + Temporal/Camunda semantics: HumanDecision contract cho channel seam.
12. **DEFER G3 — Temporal OSS (MIT) hoặc Hatchet (MIT)**: durable-execution dep **chỉ khi** spike S3 falsify journal+reconciler durable-wait. Pull sớm = phá zero-service (server Go + Postgres/Cassandra). DBOS (MIT) cùng ngăn — Python-native nhưng Postgres-backed.
13. **DEP khi khách đòi SSO — Keycloak (Apache-2.0) hoặc authentik (MIT OSS+EE)**: đừng tự viết SSO.
14. **OPTIONAL — Appsmith (Apache-2.0)** internal ops UI nếu thin-UI không đủ; **AgentOps/OTel pattern** (MIT) enrich SpendEntry; **A2A `input-required`** (Apache-2.0) khi có interop demand; **dedupe** (MIT) supplier dedup; **rezonia/invoice-processor** shape provider-adapter+XMLDSig VN CA (no license — tự viết, không copy).
15. **REFERENCE-ONLY:** openclaw/openclaw gateway+channel adapters (mẫu chat delivery Zalo-adjacent khi founder nới Q6; ClawJacked = cautionary tale cho API intake), Suna/AutoGPT UI patterns (đọc ở mức ý tưởng — license độc cấm copy).

**Tổng effort path B tới demo wedge: ~5–7 sessions** (kernel repair 3 + P0/demo 1–2 + thin-UI/host 1–2, domain pack đi kèm cụm). Fork-path tương đương ≈ 6–9 sessions **và** mất bản đồ defect đã trả giá + nợ divergence vĩnh viễn — strict-worse.

### Top-3 risks

1. **Fork-trap quay lại dưới dạng "adopt sớm":** kéo Temporal/DBOS/LangGraph/OpenHands trước falsifier (S3/G3/G4) = phá zero-service + chồng ontology. Mitigate: giữ gate discipline đã ghi trong kernel-council falsifiers + AGENTS.md invariant 8.
2. **License contamination khi học pattern:** Suna(ELv2)/AutoGPT(Shield)/Windmill(AGPL)/n8n(SUL) — đọc ý tưởng OK, copy code = vi phạm. Mitigate: rule "pattern từ repo độc = viết lại từ spec/docs, không paste"; audit OCA-AGPL nếu đi đường Odoo.
3. **Moat-đóng-kín là thị trường, không phải ngẫu nhiên:** mọi vendor giữ governed-layer closed → EWCP build đúng thứ người khác bán tiền; nhưng cũng nghĩa *không có chuẩn OSS để free-ride* — moat tự viết là chi phí cố định không né được. Rủi ro còn lại: underestimate effort verification nội sinh (VN domain trống OSS → tự viết parser/recon/template issuer). Mitigate: invoice2data + splink + Odoo-data donors bao phủ phần generic; phần VN-specific chấp nhận là build-cost, và nó *là* moat.

## 4. Fact-check lẫn nhau giữa 3 scout — conflicts & corrections

| # | Claim | Kết quả verify |
|---|---|---|
| C1 | agentbase: "in-toto DSSE + Cedar PARC **đã council-chốt**" | **SAI/overstated** — redteam.md defer-table + README §Defer: DSSE/in-toto-lite defer tới manifest v2; PARC "borrow shape khi có consumer". Cái chốt là v1.1 additive + `format_version`. |
| C2 | Founder "~1.2k LOC" vs scouts "~3k LOC" | Cả hai đúng 2 phạm vi: kernel/ = 1.203 LOC, src/ewcp = 3.032 LOC (đo trên nhánh d4b9fd6). |
| C3 | platform: "authentik Apache-2.0" | SAI nhẹ — authentik OSS = **MIT** + `authentik/enterprise/` proprietary (verify LICENSE + README badges). Kết luận (dep được) không đổi. |
| C4 | agentbase: "Portia repo GitHub 404" | SAI — `portiaAI/portia-sdk-python` tồn tại, MIT, nhưng stale (last push 2025-05, 137★). Verdict shape-only không đổi. |
| C5 | agentbase: OpenHands SDK "~86k stars" | Gán nhầm — software-agent-sdk ~1k★ (tách 2025-08); ~86k★ là repo `OpenHands/OpenHands`. Maturity claim đứng cho product, SDK mới còn non-trivial-churn → pin version khi adopt. |
| C6 | agentbase: "CVE-2026-25253 ClawJacked" | Gộp 2 disclosure: CVE-2026-25253 (query-string gatewayUrl → token leak, Mav Levin, patch v2026.1.29) và "ClawJacked" (Oasis Security WS-hijack chain, patch v2026.2.25). Substance đứng: posture consumer-grade. |
| C7 | agentbase: "12% malicious skills (341/2857)" | ĐÚNG tại thời điểm audit Koi Security 2026-02; thực tế tệ hơn sau — ClawHavoc update 824+/10.700 skills (16/2) và CSA ghi ≥1.184 malicious skills qua các đợt tới 2026-05; Bitdefender early-sample ~17%. |
| C8 | Suna = ELv2 | ĐÚNG, verify trên repo + comms skill "Kortix ships under the Elastic License". |
| C9 | immudb = BSL 1.1 + Additional Use Grant | ĐÚNG — LICENSE master là BSL 1.1 (v1.9DOM.2+, 4y→Apache); production grant cấm offering cạnh tranh → reject đứng. |
| C10 | LiteLLM = MIT | ĐÚNG ngoài `enterprise/` dir (verify LICENSE); EE features (SSO/vault) là Commercial — dep SDK/proxy-core vẫn MIT. |
| C11 | DBOS = MIT, Postgres-required | ĐÚNG (pypi dbos MIT; README "built on top of Postgres") → đúng ngăn defer cùng Temporal. |
| C12 | platform: "~10/15 platform có approval gate sẵn" | ĐÚNG, docs verify từng cái (Windmill/Kestra/StackStorm/n8n/Activepieces/Prefect/Airflow HITL/Temporal/Hatchet/Trigger.dev/Camunda-Flowable). |
| C13 | erp: "Odoo proprietary module OK (LGPL), ERPNext module nhiễm GPL, OCA=AGPL" | ĐÚNG cho Odoo (official legal doc); ERPNext-derivative = [giả định pháp lý — FSF position, conservative, đúng cách scout flag]. |
| C14 | erp: "không có OSS mature cho NĐ123 XML; TCT tracuu không API chính thức" | Nhất quán Q7 UNVERIFIED_SOURCE; không tìm thấy counter-evidence. Chấp nhận. |
| C15 | erp: MISA Open API tồn tại (actopen OAuth2) | [vendor doc claim] — developer.misa.vn/actdocs; chấp nhận, kèm risk vendor-gate. |
| C16 | platform: Camunda 7 CE EOL 2025-10 | ĐÚNG (camunda.com blog 2025-02-28); loại khỏi bảng. |
| C17 | Activepieces MIT core, ee/ proprietary | ĐÚNG theo repo-tree claim của scout (audit-logs/authn-ee/scim/platform trong `packages/ee`) — chấp nhận, là candidate-fork-duy-nhất-nhưng-vẫn-sai (§2A). |
| C18 | agentbase: CrewAI AMP Suite closed / LangGraph Platform closed / OpenHands Cloud closed | [vendor claim] nhất quán publicly; đúng pattern open-core. Chấp nhận như dòng evidence phụ, không load-bearing. |

**Không có conflict xoay chiều verdict.** Mọi sửa chữa là độ chính xác phụ (license variant, star attribution, CVE merging, "đã chốt" vs "defer"). Consensus 3-scout đứng.

## 5. Trả lời thẳng chỉ thị founder

- *"Ổn định và trưởng thành, không vẽ lại bánh xe"* — áp dụng cho commodity: LLM gateway (LiteLLM), ingest templates (invoice2data), doc-extract (docling/PaddleOCR), fuzzy-match (splink), SSO (Keycloak/authentik), durable-exec (Temporal/Hatchet khi falsifier). **Nhưng bánh xe governed-execution không tồn tại trong OSS để tránh vẽ lại** — 3 scout độc lập verify: verify-end-state, sealed evidence, per-run grants, VN e-invoice đều trống. Chỗ đó "tự viết" không phải NIH — là phần không ai mở.
- *"openclaw có lỗi nhưng là opensource tốt, trưởng thành cao"* — trái evidence cho bài toán này: 389k★ = attention-maturity (dự án 10 tháng tuổi, tạo 2025-11), CVE-2026-25253 + ClawJacked + ~12%→824+ malicious skills = posture consumer-grade. Và stack TS + ontology chat-assistant → không phải base; giá trị là 2 pattern học được (gateway/channel delivery, cautionary-tale cho API intake).
- *"phần định giá sản phẩm có sẵn trong opensource"* — đúng với *surface* (UI, sandbox, agent loop, approval UX), sai với *định giá governed* (verify end-state + sealed evidence + per-run grants + tenant ledger): phần đó bị giữ closed/EE/license-độc bởi mọi vendor — và đó chính là moat, nên giữ custom.
- *"kết hợp những gì"* — answer = recommended_stack §3: kernel custom + ~8 dep/pattern donors, không fork base; 2 hybrid mở (OpenHands-adapter tại G4; Odoo-module nếu founder pivot installed base — decision của founder).

## Nguồn chính

Licenses verify trên repo: github.com/openclaw/openclaw (MIT + THIRD_PARTY_NOTICES, 389k★, created 2025-11-24); github.com/kortix-ai/suna (ELv2, incl. `.claude/skills/comms` "ships under the Elastic License"); github.com/Significant-Gravitas/AutoGPT (PolyForm Shield platform); github.com/codenotary/immudb (BSL 1.1); github.com/OpenHands/software-agent-sdk (MIT, created 2025-08); github.com/BerriAI/litellm (MIT excl. enterprise/); github.com/goauthentik/authentik (MIT OSS + EE); github.com/portiaAI/portia-sdk-python (MIT, stale 2025-05); github.com/dbos-inc/dbos-transact-py (MIT, Postgres); odoo.com/documentation/master/legal/licenses.html (LGPL module proprietary OK).
Security/maturity: nvd.nist.gov/vuln/detail/CVE-2026-25253; koi.ai/blog/clawhavoc-341-…; labs.cloudsecurityalliance.org CSA notes (ClawJacked 2026-02-25 Oasis; ClawHub supply-chain 2026; 1.184+ malicious skills qua 2026-05); camunda.com/blog Camunda 7 EOL.
Repo nội bộ: `docs/reviews/kernel-council-2026-10/{README,redteam,evidence}.md`; `docs/reviews/demo-council-2026-10/README.md`; `docs/strategy/DECISIONS_2026-10.md`; LOC đo `src/ewcp` @ d4b9fd6.
