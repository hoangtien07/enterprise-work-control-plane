<!-- council2-2026-10 · child session devin-1c14f583… report (verbatim; JSON appended inline by child). -->

# governed-architect

GOVERNED-ARCHITECT REVIEW — EWCP × OpenClaw chassis question

VERDICT: Adopt the pattern, not the codebase. **Recommended architecture: \"Channel-as-Adapter\"** — EWCP kernel + thin Zalo Bot API adapter (~500-800 LoC Python) for M-1, with a `ChannelAdapter` Protocol seam that makes an OpenClaw bridge plugin a drop-in alternative. Deploying OpenClaw as the product base is founder hype; deploying it as a replaceable transport adapter is legitimate — but not yet justified for a single-channel wedge.

WHY NOT OPENCLAW-AS-CHASSIS (verified):
- OpenClaw is a single-operator personal-assistant gateway — \"personal assistant on a laptop or shared team deployment; configuration is the only difference\" [docs.openclaw.ai]. No tenant model, no per-tenant isolation; tenant_id/grants/evidence are all custom anyway.
- Its center of gravity is the LLM agent turn (AgentHarnessV2 = Claude/Codex-style runtimes [docs.openclaw.ai/plugins/sdk-agent-harness]). EWCP's M-1 wedge is deterministic — you'd bypass the agent machinery via `before_dispatch`/`before_agent_reply` hooks [docs.openclaw.ai/plugins/hooks/messages], i.e. pay for ~95% of a codebase you must keep switched off.
- Repo created 2025-11-24, ~389.8K stars verified, hooks API still evolving (\"experimental\" Zalo plugin), two CRITICAL stored-XSS CVEs in the Dashboard (CVE-2026-66418, EUVD-2026-51309, CVSS 9.3, 2026-07-30) — that CVE stream lands inside whatever you ship to customers.
- Node 24.16+/26 gateway + Python kernel = two runtimes on customer infra forever (managed-deploy+handover is founder's ops burden), versus Zalo Bot API which is Telegram-shaped with an official Python SDK [docs.zaloplatforms.com/zalo-bot].

WHAT OPENCLAW GENUINELY BUYS (verified): durable webhook accept (200 only after durable store), DM pairing/allowlist, media normalization, multi-account, cron/CLI delivery, future channels free. Value = plumbing, not governance. Kept alive via the adapter seam at ~300-500 LoC TS.

SEAM CONTRACT (same either path):
Zalo DM (file/text) → adapter normalizes {tenant_id, sender_id, msg_id, attachments[{name,checksum,size,url}]} → POST /workruns → kernel (deterministic, no LLM) → exceptions → AWAITING_APPROVAL/HumanDecision → VERIFIED manifest → deliverable out via Zalo file + email. Every accountant edit = correction record → EvidenceBundle → only anonymized telemetry egresses via DataExportPolicy, consent-gated.

KEY ADVERSARIAL FINDINGS:
- R1: **Data-boundary contradiction** — invoice .xlsx transits Zalo servers regardless of adapter. If \"data stays at customer\" is strict, file-in moves to tenant-local web upload; Zalo = notify+approve only. FOUNDER DECISION.
- R3: **Zalo surface mismatch** — OpenClaw's plugin covers Bot Creator/Marketplace bots, explicitly NOT Official Accounts [docs.openclaw.ai/channels/zalo]. VN business channel is OA. OA webhook DOES deliver `user_send_file` [docs.zaloplatforms.com OA docs]. If the accountant contact confirms OA → OpenClaw exits this channel entirely; thin OA adapter is the only path. → Run spike S8 (create bot, send real .xlsx, measure round-trip + which surface deploys) BEFORE committing.
- UX answer: Zalo DM carries counts/approve/quick-fix (interactive templates + file both ways verified); per-row correction capture needs Zalo Mini App or magic-link web — custom either way, OpenClaw ships neither.
- n8n rejected as chassis: Sustainable Use License — founder-operated per-tenant workflow hosting needs Embed/Enterprise [docs.n8n.io]; also adds the no-code canvas the roadmap explicitly don't-builds.

TOPOLOGY: one host per tenant: [Zalo cloud]\u2194[adapter]\u2194[ewcp-api+kernel+SQLite+FS-CAS]; only anonymized telemetry egresses. Shared multi-tenant kernel REJECTED (violates Q5). Onboarding ≈ tenant registers bot (they own token), env = TENANT_ID/ZALO_BOT_TOKEN/CONSENT_TELEMETRY/ALLOWED_SENDERS, smoke-run fixture, handover doc.

ALTERNATIVES: (a) thin Zalo+FastAPI — RECOMMENDED, fastest to M-1, owned coupling, near-zero churn; (b) n8n — reject (license + fit); (d) OpenClaw bridge — valid option B, promote on triggers: ≥2 tenants demand second channel / S8 shows direct API broken / Control UI wanted as tenant admin.

Full structured output JSON below (also saved locally at /home/ubuntu/council-governed-architect.json — note: your filesystem is not shared with the parent session; the JSON inline here is the deliverable).

```json
{
  \"role\": \"governed-architect\",
  \"verdict\": {
    \"one_line\": \"Adopt the interaction pattern, not the codebase: EWCP runs its own Zalo Bot API adapter (thin-custom, ~500-800 LoC Python) for M-1, keeping a ChannelAdapter seam that makes an OpenClaw bridge plugin a drop-in alternative; OpenClaw-as-product-chassis is founder hype.\",
    \"recommended_architecture_name\": \"Channel-as-Adapter (OpenClaw-as-dumb-pipe variant preserved)\",
    \"confidence\": \"medium-high\",
    \"reversal_triggers\": [
      \"≥2 pilot tenants demand a second channel (WhatsApp/Facebook)\",
      \"S8 spike shows Zalo Bot API file send/receive broken/rate-limited\",
      \"Per-tenant bot provisioning proves unacceptable\",
      \"OpenClaw stabilizes (API freeze, clean security ≥2 quarters) AND Control UI wanted as tenant admin\"
    ]
  },
  \"seam_contract\": {
    \"data_flow\": [
      \"IN: accountant DMs bot .xlsx; Zalo cloud → adapter via getUpdates long-poll (no public ingress, NAT-friendly [docs.openclaw.ai/channels/zalo])\",
      \"ADAPTER: normalize {tenant_id, sender_zalo_id, msg_id (idempotency), attachments[{name,checksum,size,url}], text} → POST /workruns multipart\",
      \"INTAKE: validate tenant/consent, magic-byte sniffing, reject .xlsm, zip-bomb caps, FS-CAS store, mint TaskRequest(GOVERNED_OUTCOME, invoice-recon, tenant_id)\",
      \"KERNEL: deterministic recon → exceptions → AWAITING_APPROVAL → HumanDecision → VERIFIED manifest; zero LLM on this path\",
      \"OUT: exceptions summary + quick-reply decisions to Zalo DM; deliverable via Zalo file send and/or tenant-local signed link + email (Q6)\",
      \"CORRECTIONS: each edit = HumanDecision/correction record in EvidenceBundle; DataExportPolicy gates anonymized telemetry egress only\"
    ],
    \"boundaries\": {
      \"tenant_infra\": \"ewcp-api (all business semantics + data at rest) + adapter (transport only; deletes file bytes after CAS sha256 ack); optional consent-gated telemetry forwarder\",
      \"zalo_cloud\": \"transport only — file bytes transit Zalo (risk R1, founder decision)\",
      \"founder_infra\": \"anonymized telemetry sink only; tenant runtime never depends on it (egress fails dead-letter, not open)\"
    },
    \"interfaces\": {
      \"ChannelAdapter\": \"poll()→InboundEvent{tenant_id,channel,sender_id,msg_id,attachments[],text}; deliver(tenant_id,target,{text|file|buttons})→DeliveryReceipt\",
      \"intake\": \"POST /workruns multipart; GET /workruns/{id}; POST /workruns/{id}/decisions{exception_id,approve|fix|skip,value}; GET /deliverables/{id}\",
      \"openclaw_variant\": \"ewcp-bridge plugin: before_dispatch→InboundEvent→HTTP→ewcp-api→{handled:true,text:ack}; outbound via reply_payload_sending; plugins.allow hard-lists only @openclaw/zalo+bridge; NO model credentials configured = agent path dead by construction\"
    },
    \"hard_rule\": \"no openclaw import under ewcp/ — adapter depends on intake contract, never reverse (invariant 8, pulled abstraction)\"
  },
  \"build_vs_config\": {
    \"always_custom\": \"kernel (registry/validators/manifest/grants/tenant_id/DataExportPolicy), FastAPI intake + file hardening, email+in-app deliverers (OpenClaw has no email channel in core), correction capture, tenant onboarding tooling\",
    \"openclaw_config_only\": \"zalo plugin (dmPolicy=allowlist, groupPolicy=disabled, mediaMaxMb\u2191≥20MB, long-poll), gateway loopback 127.0.0.1:18789, update.checkOnStart=false, plugins.allow hard-list, all agent/model providers disabled\",
    \"openclaw_build\": \"ewcp-bridge ~300-500 LoC TS\",
    \"thin_build\": \"ZaloBotAdapter ~500-800 LoC Python (getUpdates offset-persist/dedupe/backoff, file fetch, sendMessage/sendDocument 2000-char chunking, quick-reply keyboards, allowlist)\",
    \"never_built\": \"agent loop, memory/compaction, multi-agent, skills — none serve M-1\"
  },
  \"deployment\": {
    \"unit\": \"one host per tenant, single-tenant always; founder telemetry endpoint optional and non-blocking\",
    \"onboarding\": \"tenant creates bot in Bot Creator (owns token) or founder pilot bot in concierge → ship compose/systemd bundle w/ TENANT_ID/ZALO_BOT_TOKEN/CONSENT_TELEMETRY/ALLOWED_SENDERS → kernel config (registry+grants+export policy) → fixture smoke run → handover doc (~2-4h first time, scripted after)\"
  },
  \"alternatives\": {
    \"thin_zalo_fastapi\": \"RECOMMENDED — 1-2 sessions, owned ~600 LoC coupling, near-zero churn, perfect fit to Q5/Q6\",
    \"n8n\": \"REJECT — SUL requires Embed/Enterprise for founder-operated per-tenant chassis; adds no-code canvas on don't-build list; no native Zalo node [community unverified]\",
    \"openclaw_bridge\": \"OPTION B — 1-2 sessions + permanent Node ops surface; promote only on reversal triggers\"
  },
  \"risk_register_top\": [
    \"R1 data-residency contradiction: invoices transit Zalo servers (channel-inherent) — strict residency \u21d2 file-in via tenant-local upload, Zalo=notify/approve [founder decision]\",
    \"R2 OpenClaw-as-base drags ungoverned agent loop + ClawHub/npm plugin supply chain onto customer data — mitigate: adapter-only, hard plugins.allow, no model creds\",
    \"R3 Bot-vs-OA surface mismatch: plugin covers Marketplace bots only; VN businesses may need OA → S8 spike decides; OA needs thin adapter regardless\",
    \"R4 injection via invoice/chat content — harmless while deterministic; hard gate before any LLM_STEP (S4 threat model + 5 conditions)\",
    \"R5 file boundary: magic-byte sniff, reject xlsm, zip-bomb caps, size-cap reply w/ web-upload fallback\",
    \"R6/R7 ops+churn: second runtime + young hooks API = per-tenant upgrade treadmill; pin versions, bridge is only ~400 LoC worst case\",
    \"R8 Control UI exposure = crit-XSS surface (CVE-2026-66418/66421): loopback+Tailscale only or don't ship it\",
    \"R9 shared founder bot = cross-tenant routing risk: concierge-only, per-tenant chat binding + tests, tenant-owned bot at handover\"
  ],
  \"required_verification\": [
    \"S8 spike: Bot Creator bot → send real .xlsx DM → verify inbound file fetch + outbound sendDocument + size/rate limits + which surface (Bot vs OA) accountant contact can deploy\",
    \"Bot API attachment URL auth/expiry semantics (OA delivers url+MD5 checksum; Bot presumed similar [giả đ\u1ecbnh])\",
    \"If OpenClaw path: confirm media refs fetchable without double-storing bytes, and agents disableable in config\"
  ],
  \"honest_answer\": \"OpenClaw is right as a *reference* and wrong as a *base*: its proved pattern (chat-native, durable, paired, multi-channel intake) is worth cloning; its codebase centers on the one thing EWCP deliberately excludes from M-1 (the LLM agent turn). The 'Dots repackages harnesses' example argues for reusing patterns, and a ~390K-star repo is not evidence it fits THIS product — fit is decided by the seam contract and S8 channel facts, not by stars.\"
}
```",
  "timestamp": "2026-10-01T10:41:29.977000Z"
}
