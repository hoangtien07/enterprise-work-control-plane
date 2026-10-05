# Council vòng 2 — governed backend mà mọi agent gọi vào

Researcher note · 2026-10-05 · đối tượng: EWCP (governed execution, SME VN).
Nghiệm định hướng council A: "EWCP định vị như Claudeforce ngược — lớp governed
execution cho các agent khác". Mọi claim có nguồn ở ## Sources hoặc gắn nhãn
[suy luận] / [vendor claim] / [giả định].

**TL;DR verdict:** Hướng governed-backend **có chỗ thật và đang được chuẩn hoá
ở tầng protocol** (IETF SCITT receipts, AGTP-LOG, AP2 mandates, Microsoft
agent-governance-toolkit OSS). Nhưng "sealed evidence + verify public" đã có ở 3
chỗ: spec (IETF drafts), startup mới (GaaS, Walko/Sift), và payment mandates
(AP2). White space của EWCP = **receipt trên kết quả nghiệp vụ (outcome
oracle)**, không phải receipt trên action/policy — cộng on-prem residency mà
các SaaS governance không cho. Moat khi bị "tool hoá" qua MCP nằm ở
**vị thế người ký receipt + registry verify**, không nằm ở interface. Định vị:
với SME VN bán "agent làm nghiệp vụ có bằng chứng"; với investor/platform bán
governed-backend — Delve/Vanta chứng minh tiền chảy vào outcome-có-evidence,
chứ không vào layer trần.

## Landscape governed-backend

### Tầng 1 — "governance-as-a-service" cho agent khác (gần EWCP nhất)

| Product | Làm gì | Sealed evidence? | Public verify? | Khác EWCP |
|---|---|---|---|---|
| **GaaS** (gaas.is) | External layer check mọi action của agent trước khi execute: allow/fix/hold/block theo policy | Hash-chained record, timestamp hằng ngày vào Bitcoin, "proof token anyone can check" [vendor claim, patent filed 2026-03] | Có — proof token ai cũng check | Receipt ở tầng **action verdict**, không phải end-state của deliverable; SaaS-hosted, không outcome oracle |
| **Walko Systems / Sift** | Deterministic governance layer giữa agent và execution; 1 POST → risk score 0–1 + allow/deny; fail-closed, không LLM trong loop | ed25519-signed request + signed receipt mỗi decision | Receipt per decision (chưa rõ public permalink) | Govern **hành động**; không verify **sản phẩm công việc**; có tier on-prem/white-label |
| **AgentV** (agentvos.ai) | Behavioral verification OS: pre-deploy adversarial sim (NIST AI RMF), GRC gate, SIEM streaming | "Cryptographically secure Verification Certificates" [vendor claim] | Không thấy | Verify **agent** trước deploy (safety cert), không verify từng workrun output |
| **TRACE / AgentRust** | Hardware-attested governance record: bind model/code/runtime/policy/data class vào 1 signed artifact rooted in silicon attestation (RATS/EAT RFC 9711) | Có — signed artifact verifiable offline | Có (offline verify bất kỳ ai) | Root-of-trust = silicon/TEE; nặng infra; không phải outcome oracle |
| **Microsoft agent-governance-toolkit** (OSS) | ACS: deterministic fail-closed policy engine (Rust); AgentMesh: identity Ed25519 + ML-DSA-65 post-quantum, ephemeral creds, bridge A2A/MCP/IATP, trust score, map EU AI Act/SOC2 | Audit trail nội bộ | Không | Miễn phí, framework-agnostic — sẽ commoditize phần "plumbing" policy enforcement |

### Tầng 2 — AI governance platforms truyền thống (khác loại)

Credo AI ($41.3M raised; khách: Mastercard, PepsiCo, Cisco), Holistic AI,
Arthur, Fiddler, Monitaur, IBM watsonx.governance, Microsoft Purview,
ServiceNow AI Control Tower, Dataiku/Databricks Govern. Đây là governance của
**model/org lifecycle**: inventory, risk assessment, drift/bias monitoring,
compliance documentation (EU AI Act Art 9–17, 72). Audit trail cho admin nội
bộ — **không có sealed per-work receipt, không có endpoint verify-public cho
bên thứ ba**. Họ trả lời "AI của bạn có được quản trị không", EWCP trả lời
"việc này xong đúng chưa — tự kiểm đây".

### Tầng 3 — agent security/runtime (kề cận, không attest outcome)

Zenity, Noma, Lasso, Snyk/Invariant (mcp-scan → Agent Scan), Oligo (eBPF),
Straiker, Promptfoo, Guardrails AI; authz: Oso, Cerbos, Auth0 FGA, Pomerium.
Họ **chặn** action xấu (prevention); không ai **xuất chứng chỉ** kết quả đúng
cho bên thứ ba verify. MCP gateways (Composio gateway, Arcade.dev) govern
tool-call auth — Arcade làm "JIT authorization, credential không lộ LLM",
đúng slot cơ sở hạ tầng mà EWCP sẽ sống *dưới*, không phải competitor.

### Tầng 4 — chuẩn hoá đang kéo đến (quan trọng nhất dài hạn)

- **IETF SCITT profile for AI-agent action receipts**
  (draft-noa-scitt-ai-agent-receipt-01): signed, hash-chained, tamper-evident
  record per governed action, đăng ký vào Transparency Service → receipt
  verification có spec chuẩn. Claim của nó cố tình hẹp: "không claim agent
  đúng/an toàn" — đúng phần EWCP mạnh hơn (EWCP verify *end-state*).
- **AGTP-LOG** (draft-hood-agtp-log-02): transparency log kiểu Certificate
  Transparency (RFC 9162), COSE_Sign1 receipts (RFC 9943 SCITT). Chủ đích:
  "statements signed by the governance platform, not the agent — audited
  party cannot forge own trail" = đúng luận điểm separation của EWCP.
- **AP2** (Google, 2025-09): Intent/Cart/Payment **Mandates** ký bằng
  verifiable credentials — evidence chain cho giao dịch agent-initiated;
  extension chạy trên A2A và MCP. + x402, Skyfire KYA, Catena ACK.
- Net: cơ chế "signed receipt + verify lại" đang thành **commodity spec**.
  Cái chưa ai chuẩn hoá = *payload của receipt gắn vào outcome nghiệp vụ
  có oracle* — EWCP nên là early implementer của spec này thay vì format
  seal proprietary [suy luận — giữ interop = giữ moat ở đúng chỗ].

### Kết luận landscape

Có product làm governance-layer-as-service cho agent khác — GaaS và Walko/Sift
là gần nhất, đều verify **action verdicts**. **Chưa ai verify deliverable
end-state bằng oracle** (manifest state-check của EWCP = hóa đơn cân được,
đối soát khớp được), và chưa ai kết hợp on-prem residency + verify-public +
per-work. Đó là white space. Nhưng phải giả định GaaS/Walko/MS-AGT sẽ thêm
"outcome receipts" — cửa sổ ~1-2 năm trước khi spec/toolkit nuốt mechanism
[suy luận].

## MCP expose analysis

### Precedent agent-A-gọi-agent-B governed

- **Claudeforce chính nó** — Anthropic mượn harness governed của Salesforce
  (AIforce) thay vì build → demand-side signal mạnh nhất: frontier agent *sẵn
  sàng* gọi vào governed backend của bên thứ ba [suy luận từ council A +
  public docs].
- **Pattern chính thức của Microsoft**: orchestrator-host gọi specialist
  agents exposed như MCP tools (agents-as-tools), có elicitation/sampling cho
  human-in-loop mid-call; AgentMesh bridge A2A/MCP/IATP với unified trust
  model.
- **A2A protocol** (Google→Linux Foundation): thiết kế nguyên cho
  agent-agent task delegation; AP2 extend nó thành governed transaction
  (signed mandates). "Mandate" của AP2 ≈ "TaskRequest có policy" của EWCP.
- **Gap thật trong MCP spec** (discussion #2404, 2025): **chưa có chuẩn
  agent-to-agent authorization** — ai là agent, được cấp gì, chain ủy quyền
  về human nào. Proposal = delegation-proof trong `_meta.auth`. Nghĩa là EWCP
  ship MCP intake bây giờ là **early trên chuẩn** — lợi thế nhưng sẽ phải
  migrate khi spec chốt [giả định: spec sẽ chốt, mọi dấu hiệu là đang đi nhanh].

### Rủi ro "trở thành tool phụ thuộc" — phân tích thật

Rủi ro có thật, không phải lo hình thức: MCP tool call là swappable — caller
agent giữ quan hệ user, có thể multi-home backend (xem Composio 1000+
toolkits: mỗi tool bị commoditize). Tool-layer company (Composio, Nango,
Arcade) kiếm tiền bằng breadth + managed auth, không bằng irreplaceability —
và cả Arcade/Composio đều đang trèo lên "governance gateway". Nếu EWCP chỉ là
"1 tool trả JSON", moat = 0.

**Moat còn lại khi bị tool-hoá — theo thứ tự độ bền:**

1. **Vị thế người ký receipt / operator của verify registry.** Thiết kế
   AGTP-LOG nói thẳng: audited party không ký được trail của mình — người ký
   phải là governance platform. Ai giữ signing key + log operator position,
   người đó ôm accountability point — không thay thế được bởi caller agent.
   Analog: Stripe dưới merchant checkout, DocuSign envelope ID, CT log dưới
   TLS cert. Trust mark tích luỹ về **EWCP**, kể cả khi Claude gọi.
2. **Verify-public permalink = distribution ngược.** Mỗi seal là 1 URL trên
   domain EWCP mà verifier (kế toán, đối tác, auditor) phải mở → agent gọi
   càng nhiều, EWCP càng hiện diện. Đây là chỗ "tool phụ thuộc" đảo chiều
   thành "caller quảng bá callee" [suy luận — dựa trên pattern Stripe
   receipt/Manus replay link].
3. **Oracle IP trong pack.** Council round-1 đo: pack = 1.000–1.700 LOC
   validator. Luật thuế VN, match-engine, golden-free checks **không nằm trong
   MCP interface** — caller muốn thay EWCP phải viết lại oracle, không chỉ đổi
   endpoint.
4. **On-prem/data residency.** Ràng buộc founder (data ở DN) = agent gọi
   *vào* instance của chính khách hàng — frontier SaaS agent không offer
   được. Một governed backend nằm trong tường lửa khách chính là lý do caller
   tin nó.
5. **Demand telemetry.** Intake log cho thấy toàn bộ work distribution các
   agent gọi vào → data moat cho pack roadmap (council P1.5 đã nhắm).

**Khuyến nghị kỹ thuật cho MCP expose** [suy luận]:

- Chỉ expose TaskRequest intake + verify (đúng đề xuất council). Không expose
  oracle internals, validator list chi tiết, hay correction region spec —
  interface mỏng, implementation sâu.
- Caller-scoped virtual keys: mở rộng WorkRun virtual-key + budget cap
  (invariant #7) thành `caller_agent_id` — mỗi agent bên ngoài = 1 principal
  có grant riêng, giữ fail-closed (invariant #2). MCP delegation-proof khi
  spec chốt thì adopt, không tự phát minh wire format.
- Receipt format: canonicalize theo SCITT AI-agent receipt draft sớm —
  "seal" proprietary sẽ thua spec; "chúng tôi implement spec trước tiên" là
  câu chuyện bán được.
- Giữ UNVERIFIED/exploratory lane **ngoài** MCP intake — assist lane không
  có oracle, đưa lên MCP là loãng positioning ngay tại boundary [nhất trí
  với red-team 04].

## Positioning

### "Governance layer" sellable không?

Có — nhưng có điều kiện và có bằng chứng hai chiều:

- **Thị trường tồn tại và được đặt tên:** Gartner "AI Governance Platforms"
  market $309M (2025) → ~$4.8B (2034, CAGR 35.7%); Gartner mở **Market Guide
  for Guardian Agents** — category legitimation; Gartner dự đoán >40%
  agentic projects bị huỷ tới 2027 vì inadequate risk controls, và 70% org
  chạy agentic production sẽ có material incident do thiếu runtime control
  tới 2029 → runtime governance là pain được analyst xác nhận.
- **Nhưng standalone layer có lịch sử xấu:** Credo AI — leader được Gartner
  cite — raise tổng ~$41M sau 4 năm [khiêm tốn so với hype]; các player
  security/governance layer được **mua lại**, không scale độc lập: Robust
  Intelligence→Cisco AI Defense, Protect AI→Palo Alto, Invariant Labs→Snyk
  (2025-06), Prompt Security→SentinelOne. Pattern [suy luận từ M&A trail]:
  governance layer là **feature của platform / exit qua acquisition**, không
  phải IPO-scale standalone ở quy mô nhỏ.
- **Tiền đang chảy vào outcome-có-evidence, không vào layer trần:** Vanta
  $4.15B valuation (2025-07, +69% YoY) — bán "get compliant", core là agent
  tự thu thập evidence; Delve $300M (Series A 2025-07, Insight lead) — "AI
  agents that act like internal team members" cho compliance evidence, 500+
  khách trong ~6 tháng. Cả hai **không bán governance platform** — họ bán kết
  quả nghiệp vụ, evidence là cơ chế chứng minh.
- **Với SME VN cụ thể:** không có GRC budget line; buyer = chủ DN muốn việc
  xong. "Governance layer" không bán được trực tiếp [suy luận + ràng buộc
  founder: on-prem, multi-provider tối ưu chi phí]. Điểm mạnh địa phương: VN
  đã normalize verify-public — Nghị định 123/2020/NĐ-CP hóa đơn điện tử kèm
  portal tra cứu công khai của Tổng cục Thuế → mental model "chứng từ có
  chỗ tra cứu" tồn tại sẵn; `/verify/{hash}` của EWCP đi đúng rãnh đó.

### Precedent positioning rút ra

| Pattern | Bài học cho EWCP |
|---|---|
| Vanta/Delve | Đơn vị bán hàng = **outcome** (compliant, evidence collected); layer là margin nội bộ |
| DocuSign/Notarize | Sản phẩm giao dịch có proof embedded — "envelope ID" = trust mark vĩnh viễn gắn brand |
| Stripe/Twilio | Infra-layer giữ margin vì sở hữu primitive không thay thế (signature, network), không vì API |
| Claudeforce | Platform vendor **mượn** governed layer → channel/platform positioning có đất |
| VN e-invoice | Verify-public đã được nhà nước normalize → "bằng chứng tra cứu được" không cần giáo dục thị trường |

### Định vị khuyến nghị (hai tầng, không mâu thuẫn)

- **Front (SME VN, traction):** "agent làm nghiệp vụ có bằng chứng tra cứu
  được" — seal/verify là demo mechanism + trust mark, không phải SKU.
  Theo đúng ordering council: packs + fall-through rate trước, MCP/backend
  positioning là P4.
- **Infra narrative (investor/platform partner):** "governed execution
  backend mọi agent gọi vào" — hợp lệ vì (a) IETF/Google đang chuẩn hoá đúng
  primitive đó, (b) Microsoft đã OSS hoá plumbing → phần còn defensible là
  oracle + residency + registry, (c) Claudeforce chứng minh frontier vendor
  mượn thay vì build. Nói câu này với investor *và* với roadmap MCP — đừng
  nói với chủ shop SME.
- **Lá chắn "tool hoá":** định vị EWCP là *receipt issuer*, không phải
  *tool*. KPI tương ứng = số verify permalinks được tra (verifier-side
  traffic), không chỉ số tasks intake — metric này đo moat thật [suy luận].

## Sources

- GaaS — Governance as a Service for AI Agents: https://gaas.is/
- Walko Systems / Sift governance layer: https://walkosystems.com/
- AgentV behavioral verification: https://agentvos.ai/
- TRACE v0.2 spec (AgentRust): https://trace.agentrust-io.com/spec/trace-v0.2/
- IETF SCITT AI-agent action receipts: https://www.ietf.org/archive/id/draft-noa-scitt-ai-agent-receipt-01.html
- AGTP Transparency Log: https://datatracker.ietf.org/doc/draft-hood-agtp-log/
- Microsoft agent-governance-toolkit: https://github.com/microsoft/agent-governance-toolkit + https://microsoft.github.io/agent-governance-toolkit/packages/agent-mesh/
- MCP agent-to-agent delegation gap (spec discussion #2404): https://github.com/modelcontextprotocol/modelcontextprotocol/discussions/2404
- Agents-as-MCP-tools pattern (Microsoft): https://developer.microsoft.com/blog/can-you-build-agent2agent-communication-on-mcp-yes/
- AP2 — Agent Payments Protocol (Google): https://cloud.google.com/blog/products/ai-machine-learning/announcing-agents-to-payments-ap2-protocol ; https://github.com/google-agentic-commerce/AP2
- x402/A2A payment spec: https://github.com/google-agentic-commerce/a2a-x402
- Skyfire KYA / agent wallet: https://skyfire.xyz/ ; https://www.businesswire.com/news/home/20250626772489/en/
- Catena Labs — agentic finance stack + ACK: https://catena.com/blog/the-a-commerce-stack-building-the-financial-capabilities-for-ai-agents ; https://catena.com/blog/agent-commerce-kit
- Gartner press release (40% agentic cancelled): https://www.gartner.com/en/newsroom/press-releases/2025-06-25-gartner-predicts-over-40-percent-of-agentic-ai-projects-will-be-canceled-by-end-of-2027
- Gartner runtime-control gap: https://www.gartner.com/en/articles/agentic-ai-infrastructure-governance
- Gartner Market Guide for Guardian Agents: https://www.gartner.com/en/documents/7509053
- AI governance platform landscape (CIOPages buyer guide): https://www.ciopages.com/buyer-guides/ai-governance-platform
- EU AI Act tooling comparison (Credo/Arthur/Fiddler/W&B): https://sota.io/blog/eu-ai-governance-tools-comparison-finale-gdpr-cloud-act-2026
- Agentic security market map (ANSA): https://www.ansa.co/insight/agentic-security-market-landscape
- Agent/MCP security vendor list: https://guardion.ai/ai-security-index/alternatives/agentic-security ; https://securityopswire.com/best-ai-agent-security-platforms/
- Arcade vs Composio (tool-layer positioning): https://www.arcade.dev/compare/arcade-vs-composio/ ; https://composio.dev/mcp-gateway
- Vanta $4.15B valuation: https://www.reuters.com/business/wellington-led-funding-boosts-vantas-valuation-by-69-year-2025-07-23/
- Delve $32M/$300M (compliance agents): https://techcrunch.com/2025/07/22/21-year-old-mit-dropouts-raise-32m-at-300m-valuation-led-by-insight/ ; https://www.insightpartners.com/ideas/delve-raises-32m-series-a-to-build-ai-agents-for-compliance/
- Credo AI funding ($41.3M total) + Gartner AIGP market ($309M→$4.8B): https://aithority.com/machine-learning/credo-ai-announces-21-million-in-new-capital-grows-leadership-team-to-match-the-rapid-pace-of-ai-innovation/ ; https://www.credo.ai/blog/credo-ai-recognized-in-the-gartner-r-market-guide-for-ai-governance-platforms-2025
- EWCP council round-1 (context): docs/reviews/breadth-council-2026-10/{README,01-claude-ecosystem,03-gap-catalog,04-red-team}.md
