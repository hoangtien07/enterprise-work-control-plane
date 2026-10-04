# Council 2 synthesis — mature-base direction (2026-10-01)

5 reviewers, độc lập, adversarial mandate. Câu hỏi: có nên build
product trên base repo trưởng thành (OpenClaw) + customize, như founder
đề xuất?

## Verdict tổng

**Hướng founder đúng ở feature level, sai ở repo level.**
"Đứng trên vai người khổng lồ" = clone *features/patterns đã proven*
(specialist identities, approval UX, channel-native notify, scheduled
work, official channel SDKs) — **không phải fork codebase người ta**.
Ngay cả anchor case đảo ngược: OpenAI không adopt OpenClaw để làm
Dots — họ build in-house (own model, own cloud). Data point đó ủng hộ
"build moat, clone pattern".

## Phát hiện hội tụ (≥2 reviewer độc lập → confidence cao)

- **C1 — Zalo Bot không mang được file.** Bundled plugin chỉ
  text/image/sticker in, text/photo out (verify code:
  `extensions/zalo/src/monitor.ts`, `api.ts`). Invoice .xlsx phải đi
  in-app upload + email — hoặc Zalo OA (`user_send_file` webhook có
  thật, nhưng OA gửi file chỉ PDF/DOC/DOCX/CSV ≤5MB, KHÔNG xlsx →
  vẫn phải link). File-capable path `zalouser` = unofficial, ban risk.
- **C2 — Kernel vẫn custom.** Không base nào carry được governance:
  OpenClaw "one trust boundary per gateway", per-agent profiles —
  không map được per-call lease bound `workrun_id`, fail-closed deny,
  manifest-bound verification. ~95% codebase phải tắt/bypass.
- **C3 — Product-on-OpenClaw bị bác 4/5** (base-eval adopt-chassis vs
  architect+red-team deferred-adapter; base-eval fallback tự hội tụ:
  "in-app/email là file path duy nhất — wedge đã cho phép").
- **C4 — Channel thật của kế toán = email + Excel + phần mềm kế toán**,
  không phải chat (vn-researcher). Concierge A/B email-vs-chat là
  falsifier rẻ của toàn bộ channel bet.
- **C5 — Security record OpenClaw disqualifying trên máy khách**:
  ClawHub 341/2,857 skill malicious (Koi), ~17% early samples
  (Bitdefender), Unit 42, Imperva injection→code exec, sandbox off by
  default, 2 CVE dashboard CVSS 9.3 (7/2026), self-rated 68% "Alpha".

## Phát hiện mới quan trọng

- **Đụng tên**: Microsoft **Agent 365** GA $15/user/mo + ServiceNow AI
  Control Tower + OpenClaw Enterprise → "control plane" là danh mục
  của vendor lớn. Định vị phải là "governed outcome cho người non-IT
  VN", không phải agent governance chung.
- **Thesis được frontier validate**: OpenAI benched GPT-6.1 Astra vì
  scope overreach + self-report sai (boundary failures 8.6%→19.7% theo
  độ dài chain) — chính xác lý do VerificationManifest tồn tại.
- **Competitor trong wedge**: Bizzi (mid-market VN), MISA AVA (AMIS
  users) đã làm "AI đối soát" → khác biệt phải là governed evidence +
  cross-stack + UX cho chủ DN, không phải "AI recon" chung chung.
- **Zalo Bot getUpdates polling chạy được sau firewall khách** — không
  cần public endpoint (duy nhất ưu điểm khớp customer-side deploy).
- **Clone-list đáng giá** (news-scout, ranked): specialist-per-tenant
  identities (Dots pattern → map `tenant_id`+grants), approval UX
  (Anthropic Managed Agents 'auto' policy = per-tool-call approve
  server-side — đúng `before_tool_call` pattern), agent-inbox-style
  email intake (Instinct), scheduled/cron work, persona nhẹ.

## Bất đồng còn lại

| Vấn đề | Bên A | Bên B | Trọng chứng |
|---|---|---|---|
| OpenClaw ngay bây giờ? | base-eval: adopt channel chassis | architect+red-team: deferred adapter | B thắng: single-channel wedge, file gap, security record, sequencing rule (substrate pull-based) |
| Zalo có đáng làm V1? | vn: notify/QA only | architect: thin adapter ~500-800 LoC | Trung dung: Zalo adapter thin làm OPTION sau S8; không commit platform |

## Founder deltas đề xuất → `DECISIONS_2026-10.md`

- **Q12 (mới) — Base strategy**: clone features/patterns + official
  SDKs; KHÔNG adopt repo làm base. OpenClaw → `03_DECISION_ATLAS`
  DEFERRED L0 adapter, pull triggers: ≥2 tenant đòi channel thứ 2 /
  S8 fail / cần Control UI cho tenant admin.
- **Q6 amend — Channel V1**: in-app upload + **email ingest là kênh
  file chính** (council: kế toán sống ở email+Excel); Zalo Bot DM =
  notify/Q&A OPTIONAL qua thin adapter (~500-800 LoC, official Zalo
  SDK), KHÔNG qua OpenClaw; OA/ZNS đánh giá khi có tenant thật.
- **Định vị**: bỏ "control plane" khỏi messaging ngoài (đụng Agent
  365); giữ trong code/docs kỹ thuật.
- **S8 spike** (mới, ~1 session): tạo Zalo bot thật → send .xlsx →
  verify round-trip + OA `user_send_file` webhook + OA file-send
  limits. Kết quả quyết kênh notify cuối cùng.
- **Concierge A/B** (mới, founder-executable): 1 kỳ recon qua email
  attachment, 1 kỳ qua chat — đo artifact-open + correction-return.
  Kill-switch cho toàn bộ chat-channel bet.

## Không đổi

Kernel roadmap M-0.5→M-2 giữ nguyên (NEXT.md queue chỉ thêm S8 +
Zalo-adapter-option + concierge items). DECISIONS Q1–Q11 đứng.
