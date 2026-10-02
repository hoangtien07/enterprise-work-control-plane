# Scout Report: Fork/Clone agent runtime hay kết hợp OSS cho EWCP?

Ngày: 2026-10-02 · Chuyên gia: Agent runtime / control-plane fork scout
Repo nền: `hoangtien07/enterprise-work-control-plane` @ `devin/1790962706-demo-council`

## Verdict tóm tắt

**Không fork repo nào làm base.** Giữ kernel custom (~3k LOC Python, chứa toàn bộ moat),
**kết hợp OSS theo từng layer**: OpenHands SDK (MIT) làm adapter target cho
FOUNDATION_AGENT khi gate G4 có evidence; in-toto/DSSE (Apache 2.0) làm shape cho
VerificationManifest v1.1; LiteLLM cho provider layer. Mọi license verify bằng
file `LICENSE` thật trên repo — 3 reject bất ngờ: **Suna = ELv2**,
**AutoGPT Platform = PolyForm Shield**, **immudb = BSL 1.1**.

Trả lời thẳng câu hỏi riêng của founder: **không production OSS nào implement
"verify end-state chứ không tin self-report" hay "prevention > proof" theo
nghĩa EWCP đang build.** Gần nhất: CaMeL của Google Research (capability
policies, Apache 2.0 — nhưng là research artifact, chính README nói "might
not be fully secure") và in-toto (verify end-state của *build*, Apache 2.0).
Trong các agent runtime chín, thứ gần nhất là OpenHands *goal judge* — nhưng
đó là LLM judge trên transcript (tức judge tin self-report hơn là đo state).
Khoảng trống này vừa là tin tốt (moat còn trống) vừa là tin xấu (phần founder
muốn clone thực ra chưa ai mở source).

## Founder claim được kiểm chứng

Founder nói: *"phần định giá sản phẩm cũng không phải chưa có sẵn trong
opensource"*. Evidence cho thấy claim đúng **một nửa**:

- Product *surface* (UI, sandbox, agent loop, đăng nhập) có sẵn OSS —
  OpenHands, Suna, AutoGPT Platform. Phần này founder đúng: không cần tự vẽ.
- Governed-execution layer (verify end-state, capability lease per run,
  sealed evidence, outcome registry) **không repo nào mở** — và có pattern
  thị trường rõ: các vendor giữ đúng phần này lại để bán tiền. CrewAI giữ
  AMP Suite closed (HITL management, self-hosting), LangGraph giữ Platform
  closed, OpenHands giữ Cloud closed, Suna đóng kín bằng ELv2, AutoGPT đóng
  bằng PolyForm Shield. [suy luận] Tức "phần định giá" của một
  governed-execution product *đúng là* thứ mọi nhà đều không mở — moat của
  EWCP nằm đúng chỗ phải tự viết.
- License độc chặn 2/3 surface "đẹp nhất" (Suna, AutoGPT Platform) —
  fork chúng là không hợp pháp cho product proprietary bán lại.

## Primitive matrix

EWCP primitives lấy từ kernel code (`src/ewcp/kernel/models.py`, `run.py`,
`gateway.py`, `evidence.py`, `persistence.py`, `runtime/llm_gateway.py`):

| Primitive | Ý nghĩa |
|---|---|
| persistent run | WorkRun + attempts + recover() từ store |
| approval gate | HumanDecision bất biến, bind vào manifest |
| per-run capability | CapabilityGrant scoped, TTL, bound workrun_id, fail-closed |
| sealed evidence | VerificationManifest.seal sha256 canonical JSON |
| tenant partition | tenant_id partition key mọi persistence |
| budget ledger | BudgetGuard + SpendEntry fail-closed |
| outcome packs | OutcomeRegistry + required_checks |

| Candidate | License (file verify) | Stack / LOC (đo) | run | approve | cap-per-run | sealed | tenant | budget |
|---|---|---|---|---|---|---|---|---|
| OpenHands SDK + agent-server | MIT | Py ~129k prod + 244k tests | ✓ | ~ | ✗ | ✗ | ✗ | ~ |
| OpenClaw | MIT | TS ~201k LOC | ✓ | ~ | ✗ | ✗ | ✗ | ~ |
| Kortix/Suna | **ELv2** | Py+Next.js | ✓ | ~ | ✗ | ✗ | ✗ | ~ |
| CrewAI | MIT | Py ~308k (lib/) | ✓ | ~ | ✗ | ✗ | ✗ | ~ |
| AutoGPT Platform | **PolyForm Shield** | Py+Next.js | ✓ | ✗ | ✗ | ✗ | ✗ | ~ |
| LangGraph (lib) | MIT | Py framework | ✓ | ~ | ✗ | ✗ | ~ | ✗ |
| Letta (letta-code) | Apache 2.0 | TS | ✓ | ~ | ✗ | ✗ | ✗ | ~ |
| Google ADK | Apache 2.0 | Py/Java/Go/TS | ~ | ~ | ✗ | ✗ | ~ | ~ |
| AgentOps | MIT | Py SDK (OTel) | ✗ | ✗ | ✗ | ✗ | ✗ | ~ |
| A2A SDK | Apache 2.0 | protocol SDK | ✗ | ~ | ✗ | ✗ | ✗ | ✗ |
| CaMeL | Apache 2.0 | Py research | ✗ | ✗ | ~ | ✗ | ✗ | ✗ |
| in-toto | Apache 2.0 | Py lib | ✗ | ✗ | ✗ | ~ | ✗ | ✗ |
| OPA / Cedar | Apache 2.0 | Go / Rust | ✗ | ✗ | ~ | ✗ | ~ | ✗ |
| sigstore | Apache 2.0 | Go | ✗ | ✗ | ✗ | ~ | ✗ | ✗ |
| immudb | **BSL 1.1** | Go | ✗ | ✗ | ✗ | ~ | ✗ | ✗ |
| Temporal | MIT | Go server + SDK | ✓ | ✗ | ✗ | ✗ | ✗ | ✗ |
| Daytona | **AGPL-3.0** | Go/TS | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ |

"~" = có ở dạng khác/bộ phận (giải thích từng dòng bên dưới).

## Từng candidate — chi tiết

### 1. OpenHands — ADAPT (không fork), adapter target tại G4

- License: MIT — <https://github.com/OpenHands/OpenHands/blob/main/LICENSE> và
  software-agent-sdk cùng MIT. Repo mới tách: runtime/agent-server/sandbox/tools
  trong `OpenHands/software-agent-sdk`; UI (Agent Canvas) là repo TS riêng
  (`OpenHands/OpenHands`, React/TS, theo AGENTS.md của repo đó).
- Stack/LOC: probe `git clone --depth 1` đếm ~129k LOC prod Python
  (openhands-sdk 76k + agent-server 33k + tools 17k + workspace 3k) + ~244k
  test LOC. ~86k stars, created 2024-03.
- ĐÃ CÓ: conversation/event persistence + resume; Docker sandboxed workspace;
  confirmation policy `AlwaysConfirm`/`NeverConfirm`/`ConfirmRisky(threshold)`
  (`openhands-sdk/openhands/sdk/security/confirmation_policy.py`); security
  analyzer LLM + **deterministic policy rails** (fetch-to-exec, raw-disk-op,
  catastrophic-delete → `SecurityRisk.HIGH`, `defense_in_depth/policy_rails.py`);
  `max_budget_per_task`; LiteLLM multi-provider; remote agent-server;
  secrets manager + OAuth token store; MCP tools.
- THIẾU: tenant partition (agent-server là single-node control plane);
  verify end-state (goal judge = LLM chấm transcript,
  `sdk/conversation/goal/judge.py` — audit *events*, không đo artifact);
  scoped capability grant bound-to-run (confirmation là per-action,
  không phải lease); sealed manifest; outcome packs; budget ledger bền
  (chỉ cap + metrics, không SpendEntry bất biến).
- GRAFT MOAT: thiếu sạch — ontology của họ là conversation/events, không phải
  TaskRequest/WorkRun. Muốn graft VerificationManifest vào thì vẫn phải viết
  outcome layer mới trên codebase họ; tức moat vẫn tự viết, chỉ đổi chỗ viết.
- Chi phí fork [suy luận]: học-để-sửa ~129k LOC Python + phải rip/đục tenant,
  auth, conversation-model → ≥1 session chỉ để map, chưa kể UI canvas TS
  phải viết lại thành business views. Lợi duy nhất ngay: sandbox + durable
  conversation + LLM plumbing — những thứ EWCP chưa cần đến G4.
- **Verdict**: ADOPT AS DEPENDENCY sau này — khi evidence G4 mở
  FOUNDATION_AGENT, viết adapter sang OpenHands SDK thay vì tự viết agent
  loop. CLONE để nghiên cứu agent-server + defense_in_depth + confirmation
  policy patterns.

### 2. OpenClaw — CLONE để học, REJECT fork

- License: MIT (©2026 OpenClaw Foundation) —
  <https://github.com/openclaw/openclaw/blob/main/LICENSE>.
- Stack/LOC: TypeScript monorepo ~201k TS LOC, checkout ~900MB; ~389k stars
  (proxy — nhiều nhưng là consumer attention); created 2025-11.
- ĐÃ CÓ: local Gateway = control plane cho sessions/tools/events/channels,
  Control UI, SQLite state, 20+ chat channel adapters — tức "định giá sản
  phẩm" theo nghĩa assistant-surface có sẵn đủ.
- THIẾU: toàn bộ governance: không outcome/verify, không scoped capability,
  không sealed evidence, không tenant ledger; HITL = chat-ops, không phải
  approval-of-record.
- Maturity thật: dự án trẻ (<1 năm tới created 2025-11), security posture
  consumer-grade — CVE-2026-25253 "ClawJacked" (CVSS 8.8, WebSocket localhost
  hijack, patched v2026.1.29/v2026.2.25) và 341/2.857 skill độc hại (~12%)
  trong supply-chain incident trên ClawHub/OpenClawDir. → Founder nói "độ
  trưởng thành rất cao" theo stars: evidence ngược lại cho bài toán
  enterprise/on-prem. [đã kiểm chứng qua NVD + báo cáo supply-chain]
- **Verdict**: REJECT fork (sai product shape + stack TS + posture bảo mật).
  CLONE để học 2 thứ: (a) gateway-local + channel adapters — pattern cho
  HumanDecision delivery qua Zalo/chat khi tới M-x; (b) ClawJacked CVE là
  cautionary tale cho API surface của EWCP intake (`src/ewcp/api/app.py`).

### 3. Kortix/Suna — REJECT (license), study-only

- License: **Elastic License 2.0** —
  <https://github.com/kortix-ai/suna/blob/main/LICENSE>. ELv2 cấm offer
  managed/hosted competing service — độc cho fork-base của product
  proprietary managed-deploy. (Brief đoán "Apache?" — sai, file thật là ELv2.)
- Stack: FastAPI + Supabase + Next.js + per-session Daytona sandbox
  (Daytona = AGPL-3.0, thêm 1 lớp độc).
- ĐÃ CÓ: product surface đẹp nhất danh sách — agents, sessions, "change
  request a human approves" (approval gate thật sự), connectors, auth.
- THIẾU: verify end-state/sealed evidence/capability lease/tenant ledger;
  infra nặng (Supabase, Daytona) vi phạm on-prem zero-service.
- **Verdict**: REJECT. Clone chỉ để đọc approval UX pattern.

### 4. CrewAI — REJECT (framework ≠ control plane), evidence cho moat

- License: MIT — <https://github.com/crewAIInc/crewAI/blob/main/LICENSE>.
- Stack/LOC: probe đếm ~308k LOC Python trong `lib/` (crewai 127k +
  crewai-core 135k + tools 26k + cli 19k).
- ĐÃ CÓ: flows/crews, `@human_feedback` decorator cho Flows — HITL ở tầng
  framework.
- THIẾU + quan trọng: phần *management/HITL-ops/monitoring* nằm trong AMP
  Suite = closed/paid. Tức CrewAI chính là ví dụ vendor mở framework,
  giữ governed-control-plane để bán — xác nhận moat EWCP không có sẵn OSS.
- **Verdict**: REJECT fork. Không cần clone trừ khi muốn đọc
  `@human_feedback` semantics.

### 5. AutoGPT Platform — REJECT (license + infra)

- License: `autogpt_platform/` = **PolyForm Shield**, phần còn lại MIT —
  <https://github.com/Significant-Gravitas/AutoGPT/blob/master/LICENSE>.
  Shield cấm competing offering — độc tương đương ELv2 cho use-case này.
- Stack: FastAPI + Next.js + Postgres + Redis + RabbitMQ — 3 service bắt
  buộc, vi phạm "data lưu tại doanh nghiệp / zero required service".
- ĐÃ CÓ: builder UI, marketplace blocks, OAuth integrations, executor.
- **Verdict**: REJECT. Study pattern UI/blocks nếu cần — không copy code.

### 6. LangGraph — DEP-eval (pattern), không phải fork base

- License: MIT cho `libs/langgraph` —
  <https://github.com/langchain-ai/langgraph/blob/main/LICENSE>.
  LangGraph Platform (API server/deploy/UI) là proprietary riêng —
  <https://langchain-ai.github.io/langgraph/concepts/langgraph_platform/>.
- ĐÃ CÓ: durable wait + HITL tốt nhất OSS: `interrupt()` + checkpointer
  (incl. SQLite backend) → resume sau human input; đây đúng primitive
  "persistent run + wait-for-decision" mà kernel EWCP tự viết trong
  `persistence.py`/`run.py`. Production users: Klarna, Replit, Elastic
  [vendor claim trên docs].
- THIẾU: verify end-state, capability gateway, sealed evidence, tenant
  ledger — LangGraph là *framework graph*, không phải control plane.
- **Verdict**: KHÔNG fork; borrow pattern interrupt+checkpoint nếu/when
  spike chứng minh `SqliteStore` durable-wait thiếu. Trùng vai kernel →
  dep vào thì phải bọc lại ontology EWCP phía trên [suy luận: gain < cost].

### 7. Letta / MemGPT — REJECT fork, borrow message shape

- License: Apache 2.0, repo `letta-ai/letta-code` (code hiện hành, TS) —
  <https://github.com/letta-ai/letta-code/blob/main/LICENSE>. Repo
  `letta-ai/letta` nay chỉ là landing page; V1 server Python retired sang
  branch `archive` (AGENTS.md của repo nói thẳng cấm reuse).
- ĐÃ CÓ: `requires_approval` tool rule + luồng message
  `approval_request`/`approval_response` + client tools; App Server + ADE UI;
  self-host được.
- THIẾU: scope theo run/TTL cho grant (approval là per-tool-call), evidence
  sealing, tenant partition, budget ledger; stack TS.
- **Verdict**: REJECT fork. Borrow duy nhất: shape của approval-request
  message flow cho HumanDecision contract.

### 8. AgentOps — DEP-eval (telemetry/cost), không phải base

- License: MIT — <https://github.com/AgentOps-AI/agentops/blob/main/LICENSE>.
- Là OTel instrumentation SDK: auto-track LLM calls + cost estimate;
  dashboard là SaaS (dùng không-sửa hoặc tự host OTel stack).
- Cover EWCP: chỉ phần *cost accounting* — có thể feed vào SpendEntry.
- **Verdict**: không clone làm base. Optional dep/pattern cho ledger
  enrichment; dashboard SaaS vi phạm residency nếu bật.

### 9. A2A SDK — REJECT làm base (protocol, không phải runtime)

- License: Apache 2.0 — <https://github.com/a2aproject/A2A/blob/main/LICENSE>.
- Là spec + SDK cho agent↔agent interop; task lifecycle có state
  `input-required` — hữu ích cho HITL-over-wire nếu sau này cần expose EWCP
  cho agent ngoài.
- **Verdict**: không fork. Để vào backlog khi có nhu cầu interop thật —
  invariant "LLM qua gateway / model output là lựa chọn" vẫn giữ.

### 10. Google ADK — DEP-eval, không phải base

- License: Apache 2.0 —
  <https://github.com/google/adk-python/blob/main/LICENSE>.
- ĐÃ CÓ: `require_confirmation` trên tool + `LongRunningFunctionTool` (HITL
  chính thống), session services (in-memory/SQLite/DB), REST server, web UI,
  eval framework.
- THIẾU: verify end-state, capability lease, tenant partition, sealed
  manifest — ADK là *framework* giống vai kernel của mình.
- **Verdict**: không fork (trùng vai; adoption = viết lại kernel trên ADK).
  Borrow confirmation + session-state patterns nếu M-2 cần.

### 11. CaMeL — STUDY, prior-art xác nhận hướng đi

- License: Apache 2.0 —
  <https://github.com/google-research/camel-prompt-injection/blob/main/LICENSE>.
- **Đây là OSS gần nhất với "prevention > proof"**: capability policies
  enforce trên dataflow của agent (trusted/untrusted taint, policy-eval
  bằng interpreter) — đúng hướng deny-before-effect. Nhưng repo tự ghi
  "research artifact, might not be fully secure, not a Google product" —
  không production.
- **Verdict**: REJECT adopt; cite làm prior-art trong `docs/brain/` +
  capability.md (kernel-council đã phân tích ocap-lite). Củng cố kết luận:
  concept đã có người chứng minh, implementation production chưa ai mở.

### 12. HumanLayer — REJECT (deprecated + SaaS)

- License: Apache 2.0 nhưng SDK đã deprecated, superseded bởi CodeLayer;
  `require_approval`/`human_as_tool` phụ thuộc hosted service → vi phạm
  residency + lộ trình phụ thuộc bên thứ ba.

### 13. Portia SDK — DEP-eval nhỏ (MIT, theo PyPI metadata)

- Repo GitHub không resolve được (404 tại thời điểm probe) — PyPI báo MIT.
  Có structured Plan + PlanRun state + clarifications (HITL) — shape đáng
  tham khảo cho WORKFLOW executor sau M-2. [giả định: repo đổi tên/đóng]

## Evidence/attestation infra — phần founder hỏi riêng

| Tool | License | Cover "sealed verification manifest"? |
|---|---|---|
| **in-toto** | Apache 2.0 | Gần nhất + đúng mô hình: layout định nghĩa checks bắt buộc, signed link metadata ghi lại artifact hash của từng step, `in-toto-verify` đo end-state artifacts thay vì tin functionary. EWCP manifest = cùng semantic, khác domain (outcome ≠ build). **Adopt shape** — đúng quyết định kernel-council: in-toto-lite profile (DSSE envelope + Statement + `predicateType: ewcp.dev/verification/v1`), `docs/reviews/kernel-council-2026-10/evidence.md` §b. |
| SLSA provenance | Apache 2.0 (spec+generators) | Sai ngữ nghĩa (build attestation). Chỉ borrow field-level: `builder`, `materials`, timestamps nếu cần. |
| sigstore | Apache 2.0 | Rekor transparency log + Fulcio CA — self-host nặng; public Rekor = egress vi phạm residency. DEFER đúng quyết định council: DSSE envelope giữ đường mở, anchor qua email/print trước, Rekor khi auditor đòi. |
| OPA | Apache 2.0 | General policy engine — "prevention" primitive nhưng không agent/run semantics. Council đã CẮT embed (over-infra trên máy khách). Chỉ giữ borrow Rego-shape reference. |
| Cedar | Apache 2.0 | PARC policy language (principal-action-resource-context) + formal analysis — đúng shape council đã chọn cho `check()` signature. Rust runtime → không nhúng. |
| **immudb** | **BSL 1.1** | Tamper-evident DB gần khái niệm nhất với sealed ledger, nhưng BSL + Additional Use Grant cấm embedded/competitive hosted offering → độc cho EWCP (paid product có audit-immutability overlap). REJECT — SQLite + hash-chain tự viết đủ ở quy mô này [suy luận]. |
| Temporal | MIT | Durable execution đúng primitive persistent-run/durable-wait nhất OSS; nhưng là Go server + DB — council đã quyết pull-based, chỉ pick khi SQLite không đủ. Giữ verdict đó: DEFER, MIT nên cửa vẫn mở. |
| Daytona | AGPL-3.0 | REJECT. |

## Trả lời câu hỏi trung tâm

**Phương án "fork platform rồi ghép moat" — đánh giá trung thực:**

1. Candidate duy nhất qua được lọc license + stack là **OpenHands SDK**
   (MIT, Python, runtime+sandbox+security rails). Nhưng ontology của nó là
   *conversation/agent*, không phải *outcome/work*. Ghép moat = viết layer
   governed-outcome mới trên ~129k LOC người khác + rip-out phần không cần
   + viết lại UI business. Chi phí ròng [suy luận]: 1–2 sessions chỉ để
   hiểu đủ codebase để sửa an toàn; lợi ích nhận lại (sandbox, durable
   convo, LLM plumbing) là thứ EWCP chưa cần đến G4 — và vẫn phải tự viết
   toàn bộ 3 thứ là moat thật.
2. Ngược lại kernel hiện có ~3k LOC chứa đúng 3 moat đó, đã qua 2 council
   review có verdict "đúng hình thiếu răng" — tức giá trị nằm ở repair
   enforcement, không phải ở volume code. Fork bây giờ = bỏ phần khó nhất
   đang có, trả giá để lấy phần commodity chưa cần.
3. Kết luận **không thay đổi Q12-resolved** trong `DECISIONS_2026-10.md`
   (clone-features-as-patterns, kernel custom) — nhưng cập nhật chiến lược
   combine: clone-list/adopt-list cụ thể bên dưới thay vì "patterns mơ hồ".

**Combine list đề xuất (thay vì fork):**

| Layer | Adopt/borrow | Khi nào | License |
|---|---|---|---|
| Agent loop + sandbox (FOUNDATION_AGENT) | OpenHands SDK qua adapter | sau gate G4 evidence | MIT |
| Sealed manifest shape | in-toto DSSE envelope + Statement/predicate | manifest v1.1 (đã council-chốt) | Apache 2.0 |
| LLM provider layer | LiteLLM (đã nằm trong contract ModelClient) | M-2 | MIT |
| Durable-wait reference | LangGraph interrupt+checkpoint pattern | chỉ khi S3 spike falsify SqliteStore | MIT |
| Policy shape | Cedar PARC (borrow schema, không runtime) | harden `check()` (đã council-chốt) | Apache 2.0 |
| Approval message shape | Letta approval_request/response; HumanLayer semantics (không dep) | HumanDecision channel M-x | Apache 2.0 |
| Channel delivery | OpenClaw gateway/channel patterns (study) | Zalo/chat delivery | MIT |
| Cost accounting | AgentOps/OTel pattern → SpendEntry | optional enrichment | MIT |
| Interop ra ngoài | A2A task lifecycle (input-required) | chỉ khi có demand thật | Apache 2.0 |

**Không clone/adopt:** Suna (ELv2), AutoGPT Platform (PolyForm Shield),
immudb (BSL), Daytona (AGPL), CrewAI AMP / LangGraph Platform / OpenHands
Cloud / Letta Cloud (closed SaaS), HumanLayer SDK (deprecated+SaaS), OPA/
Cedar runtime (council CẮT), sigstore Rekor self-host (defer), Temporal
(defer — chỉ nếu SQLite falsify).

## Risks / caveats

- Report kết luận "không fork" có thể đọc như defensive — counter-evidence
  đã cân: đã evaluate 10 runtime + 7 evidence-infra, đo LOC thật, verify
  license file thật; rejection của OpenClaw dựa trên CVE + supply-chain
  evidence chứ không theo stars.
- OpenClaw "maturity" của founder là attention-maturity (389k stars), không
  phải enterprise-readiness — CVE-2026-25253 + 12% malicious skills là
  bằng chứng ngược cho bài toán governed/on-prem.
- Nếu founder vẫn muốn fork OpenHands: path khả thi là fork
  software-agent-sdk (không phải UI repo), nhưng cần accept cost ~1–2
  sessions mapping + moat-vẫn-tự-viết; khi đó nên fork có chủ đích làm
  executor-substrate thay vì "product base".
- Reading patterns từ Suna/AutoGPT code được; **copying code** từ repo
  ELv2/PolyForm vào EWCP là rủi ro pháp lý — chỉ học ở mức ý tưởng.
- OpenHands SDK repo mới tách (đang chuyển cấu trúc) — pin version nếu
  adopt sau này.
- Mọi number LOC/stars đo ngày 2026-10-02; stars là proxy attention,
  không phải maturity.
- CrewAI src-LOC đo trên `lib/` (~308k) — có thể lệch nhẹ nếu layout đổi.

## Appendix — evidence URLs chính

- OpenHands LICENSE MIT: https://github.com/OpenHands/OpenHands/blob/main/LICENSE ; SDK README/structure: https://github.com/OpenHands/software-agent-sdk
- OpenClaw LICENSE MIT: https://github.com/openclaw/openclaw/blob/main/LICENSE ; CVE-2026-25253 (ClawJacked): NVD/https://nvd.nist.gov/vuln/detail/CVE-2026-25253 ; malicious-skills incident: ClawHub/OpenClawDir supply-chain report 2026
- Suna LICENSE ELv2: https://github.com/kortix-ai/suna/blob/main/LICENSE
- AutoGPT master/LICENSE (PolyForm Shield block): https://github.com/Significant-Gravitas/AutoGPT/blob/master/LICENSE
- CrewAI LICENSE MIT: https://github.com/crewAIInc/crewAI/blob/main/LICENSE
- LangGraph LICENSE MIT: https://github.com/langchain-ai/langgraph/blob/main/LICENSE ; Platform (proprietary): https://langchain-ai.github.io/langgraph/concepts/langgraph_platform/
- letta AGENTS.md (repo retired → letta-code): https://github.com/letta-ai/letta/blob/main/AGENTS.md ; letta-code LICENSE Apache 2.0
- AgentOps LICENSE MIT: https://github.com/AgentOps-AI/agentops/blob/main/LICENSE
- A2A LICENSE Apache 2.0: https://github.com/a2aproject/A2A/blob/main/LICENSE
- ADK LICENSE Apache 2.0: https://github.com/google/adk-python/blob/main/LICENSE
- CaMeL LICENSE Apache 2.0 + non-production disclaimer: https://github.com/google-research/camel-prompt-injection
- in-toto LICENSE Apache 2.0: https://github.com/in-toto/in-toto/blob/master/LICENSE
- OPA/Cedar LICENSE Apache 2.0: github.com/open-policy-agent/opa ; github.com/cedar-policy/cedar
- immudb LICENSE BSL 1.1: https://github.com/codenotary/immudb/blob/master/LICENSE
- Temporal LICENSE MIT: https://github.com/temporalio/temporal/blob/main/LICENSE
- Daytona COPYRIGHT/AGPL: https://github.com/daytonaio/daytona
- HumanLayer deprecation: repo docs + npm registry notice
