# GATE 1 — Human-in-the-loop / Approval Gates
## Frontier products: khi nào agent hỏi, khi nào agent làm?

**Phạm vi:** Devin, Claude Code, Claude Cowork, ChatGPT agent (Operator-era → Work), OpenAI Codex, Cursor, Manus, Genspark Super Agent, Microsoft 365 Copilot / Copilot Studio, Sierra, Decagon.
**Quy ước:** mọi claim về thế giới bên ngoài đều có URL nguồn; khi không có primary source sẽ gắn nhãn `[suy luận]` / `[vendor claim]` / `[giả định]`. Ngày truy cập: 2026-10-04.

---

## 0. Bản đồ nhanh

| Product | Layer quyết định | Gate UX | Grant scoping | "Always allow" | Defaults |
|---|---|---|---|---|---|
| Devin (CLI) | deny>ask>allow rules + mode + (Smart) fast-model classifier + OS sandbox (Autonomous) | Inline prompt; choose once/session/project | Rule: Read/Write/Exec/Fetch(glob/prefix/URL) + MCP tool | Có (per project, `.devin/config.json`) | Normal = reads auto, writes prompt |
| Claude Code | deny>ask>allow rules + 6 permission modes + `auto` classifier | Inline prompt + "don't ask again"; Ctrl+E risk explainer; plan-mode approve | Tool(specifier) per repo/session | Có (Bash→`settings.local.json` permanent) | `default` = reads only |
| Claude Cowork | Manual/Auto/Skip modes + per-connector-tool permission | Allow/Deny card; Auto = safety check per action | Per connector tool: Always allow/Needs approval/Blocked | Có, nhưng org có thể override | Manual; file-delete luôn prompt |
| ChatGPT agent | Confirmations cho "actions of consequence" + watch mode + takeover | In-chat confirm; takeover browser; blocklist site | Per-action; app-level enablement | Không có documented | Enterprise toggle default OFF |
| OpenAI Codex | OS sandbox × approval policy (2 layers tách biệt) | TUI prompt; `/permissions`, `/approve` | Sandbox mode + execpolicy + permission profiles | execpolicy rules | Auto cho git repo, read-only cho non-VCS |
| Cursor | Run Modes + allowlist + sandbox + Auto-review classifier | Approval prompt; agent thử path khác trước khi hỏi | permissions.json user/project + team dashboard | allowlist + NL instructions | Auto-review (khuyến nghị) |
| Manus | `waiting` status + typed confirm schema | Pause task; `task.confirmAction` / `sendMessage` | Per-action, structured schema (accept, save_draft…) | Không documented | External comms gate (gmailSendAction) |
| Genspark | "Hard to reverse" → explicit approval; silence = no | In-channel approval; waiting status | Per-action | Toggle "Approve for me" (mở rộng) | No answer = deny |
| M365 Copilot Studio | Designer-inserted gates (RFI, multistage approval, escalation node) | Outlook email to reviewer(s); first-response hoặc everyone | Per-flow; params typed (text/yes-no/date/file…) | Không — policy nằm trong flow def | Gates phải được thiết kế vào |
| Sierra | Supervisor agents (parallel review từng response) + input filter + output interceptor | Không phải user approval — escalate to human w/ summary | Per-topic/per-scenario guardrails | N/A | Supervisors luôn chạy [vendor claim] |
| Decagon | Escalation policy: confidence, sentiment, explicit request, policy topics | Handoff có context summary | Business-defined rules theo topic | N/A | Ngưỡng calibrated — over-escalate = mất ROI |

---

## 1. Devin (CLI + cloud)

Primary: https://docs.devin.ai/cli/reference/permissions — tài liệu canonical về permission system mới nhất của Devin.

**1. Gate taxonomy.** 5 permission modes: `Normal` (default), `Accept Edits`, `Smart`, `Bypass`, `Autonomous`. Read-only tools (file reads, grep, glob) auto-run ở mọi mode. Trong Normal: Fetch, Bash, file edits đều prompt. Smart mode dùng fast model judge "clearly safe" actions; nhưng một số category **không bao giờ** được auto-approve dù model nghĩ gì: package installs, mutating `git`, `rm`/`sudo`, `kubectl delete`, destructive cloud CLI (`aws/gcloud/az/terraform`), đọc/ghi dotenv, key material, git config, agent config. Autonomous mode chỉ tồn tại khi `--sandbox` bật — shell+fetch auto-approve vì OS sandbox contain được; riêng `edit`/`write` tool vẫn prompt vì chúng chạy ngoài sandbox.

**2. UX.** Approval prompt tại chỗ; mỗi lần approve user chọn: allow once / for session / permanently for project. Trong Autonomous, prompt theo *capability* chứ không theo command: "commands prompt you when they try to connect to network resources"; grant `Write(...)` mid-session expand sandbox dynamically.

**3. Grant scoping.** Rule syntax: `Read(glob)`, `Write(glob)`, `Exec(prefix)`, `Fetch(url-pattern)`, tool-name rules, `mcp__server__tool`. Precedence: deny → ask → allow (deny luôn thắng). Config layers: project `.devin/config.json`, user `~/.config/devin/config.json`, local `.devin/config.local.json`. Org-level (Team Settings) deny/ask rules **không thể bị override** bởi Smart/Bypass/Autonomous.

**4. Defaults + direction.** Default = Normal (prompt cho writes/shell). Direction 2025-2026: thêm Smart (classifier) + Autonomous (sandbox) = giảm prompt fatigue nhưng giữ hard lines. Bypass không bao giờ override org rules.

**5. Learning/policy.** "Permanently for project" persist vào config — rule accumulation có. Admin layer tách biệt user layer.

(Cloud product: approvals hiện dạng card trong session — secrets request, automation create/update, blueprint change; automations đòi `run_as` identity + org permissions: https://docs.devin.ai/api-reference/v3/automations/post-organizations-automations, https://docs.devin.ai/product-guides/automations)

## 2. Claude Code

Primary: https://code.claude.com/docs/en/permissions, https://code.claude.com/docs/en/permission-modes

**1. Gate taxonomy.** 6 modes: `default` (reads only, label "Manual"), `acceptEdits` (file edits + `mkdir/touch/mv/cp/rm/sed` trong working dir), `plan` (read-only + propose plan), `auto` (classifier review từng call, v2.1.83+, research preview), `dontAsk` (deny-all trừ pre-approved — cho CI), `bypassPermissions`. Hard lines trong mọi mode trừ bypass: protected paths (`.git`, `.claude`) không auto-approve. Ngay cả bypass vẫn prompt `rm -rf /` và `rm -rf ~` (circuit breaker chống model error), vẫn tôn trọng explicit `ask` rules, org-set `ask` connectors, MCP `requiresUserInteraction`.

**2. UX.** Inline prompt với "Yes / don't ask again". Ctrl+E mở explanation do model sinh: what/why/could-go-wrong + nhãn Low/Med/High risk — chỉ sinh khi user bấm, không phải mọi prompt. Plan mode: khi approve plan, user chọn luôn downstream mode (auto / acceptEdits / manual) — plan-approval là gate chuyển phase, không chỉ yes/no.

**3. Grant scoping.** Rule `Tool` hoặc `Tool(specifier)`: `Bash(npm run build)` exact, `Bash(rm *)` glob, `WebFetch(domain:host)`, `Read(./.env)`, và param-matching `Tool(param:value)` (`Agent(model:opus)`, `Bash(run_in_background:true)`). Bare-name deny (`Bash`) xóa tool khỏi context hoàn toàn. Persistence: "don't ask again" cho Bash → save vào `.claude/settings.local.json`, permanent per repo (kể cả worktree); file-edit approvals chỉ tới hết session.

**4. Defaults + direction.** `default` = prompt per tool first-use. Direction: lịch sử từ hỏi-nhiều → acceptEdits → auto (classifier) — nới thông minh, đồng thời thêm org kill-switch (`disableBypassPermissionsMode`, `disableAutoMode`). Trên cloud/remote-control surfaces, bypass bị ẩn hoàn toàn.

**5. Learning/policy.** "Don't ask again" = rule accumulation rõ rệt nhất trong toàn bộ set: Bash rules permanent per repo, file edits session-scoped. Org managed settings enforce được.

## 3. Claude Cowork (agentic knowledge work, claude.ai/desktop)

Primary: https://support.claude.com/en/articles/13345190-get-started-with-claude-cowork, https://support.claude.com/en/articles/13364135-use-claude-cowork-safely, https://claude.com/resources/tutorials/claude-cowork-enterprise-administrator-guide

**1. Gate taxonomy.** 3 modes: **Manual** (default, trước đây "Ask before acting") — prompt mỗi action; **Auto** — automated safety check review từng action (đặc biệt data exfiltration + prompt injection), block unsafe, fallback hỏi user khi bị block lặp; **Skip all approvals** — không check gì. Per-connector-tool states: "Always allow" / "Needs approval" / "Blocked". Hard line: **permanent file deletion luôn cần explicit "Allow" trong MỌI mode, kể cả Skip**. Computer use: hỏi permission trước khi truy cập từng application.

**2. UX.** Mode selector trong composer; Allow/Deny card per action. Auto mode có degradation path: nếu Claude liên tục bị block → tự chuyển về hỏi từng bước.

**3. Grant scoping.** Per connector tool type (persistent "Always allow"). Connectors two-gate: admin enable org-wide → user OAuth link tài khoản; admin restrict action-level trong connector (read được, write tắt). Roles additive (union), spend limit lấy most-restrictive.

**4. Defaults + direction.** Manual default. Team/Enterprise: admin quyết Auto có xuất hiện không; org có thể bắt per-task approval cho write-capable connector tools → override luôn "Always allow" của user. Code execution sandboxed kernel-isolated.

**5. Learning/policy.** "Always allow" per tool — accumulation có nhưng bị org policy chặn trên. Pre-approve plugins trong private marketplace.

## 4. ChatGPT agent (Operator → agent mode → ChatGPT Work / cloud browser)

Primary: https://help.openai.com/en/articles/11752874-chatgpt-agent/, https://openai.com/index/introducing-chatgpt-agent/, https://openai.com/index/buy-it-in-chatgpt/

**1. Gate taxonomy.** "ChatGPT requests permission before taking actions of consequence" [vendor claim — launch post]. Lớp gate: (a) user confirmation cho high-impact actions; (b) **watch mode** — bắt user giám sát trên một số site nhất định; (c) **takeover mode** — login/payment/nhập sensitive data thì user điều khiển virtual browser, screenshots tắt; (d) website blocklist (virtual browser + connectors); (e) refusal patterns cho disallowed tasks. Instant Checkout: user "explicitly confirm each step", payment token chỉ valid cho amount + merchant cụ thể — grant scoped-to-transaction.

**2. UX.** Confirmation inline trong chat; interrupt/steer mid-task không mất progress; pause → summary → stop → partial results; push notification khi xong. Takeover là pattern đặc thù: agent pause, user tự nhập, agent resume — tách *quyết định* khỏi *nhập liệu nhạy cảm*.

**3. Grant scoping.** Per-action confirm; apps/connectors enable theo task; enterprise: workspace toggle (default OFF), RBAC theo role, app controls. Không thấy cơ chế "always allow this action type" trong docs.

**4. Defaults + direction.** Enterprise agent-mode toggle mặc định OFF — hướng siết ở lớp org trước khi nới ở lớp user. "Best practices" khuyên user chỉ enable apps cần cho task hiện tại.

**5. Learning/policy.** Không có rule accumulation documented — mỗi consequential action confirm lại. `[suy luận]` OpenAI cố tình không build accumulation cho consumer agent vì threat model prompt injection.

## 5. OpenAI Codex

Primary: https://developers.openai.com/codex/agent-approvals-security.md, https://developers.openai.com/codex/cli/reference.md, https://learn.chatgpt.com/docs/agent-approvals-security, https://developers.openai.com/codex/permissions

**1. Gate taxonomy.** Thiết kế 2 lớp tách biệt — đây là mẫu sạch nhất trong set:
- **Sandbox mode** (capability — Codex *có thể* làm gì): `read-only`, `workspace-write`, `danger-full-access`; network default OFF; writable = workspace + /tmp; protected paths trong writable root vẫn chặn.
- **Approval policy** (decision — Codex *phải hỏi* khi nào): `on-request` (hỏi khi cần vượt sandbox/network), `on-failure`, `never`, `untrusted` (đã retire — config cũ chặn start luôn).
- Destructive app/MCP tool calls (tool advertise destructive annotation) **luôn** cần approval. Codex cloud: 2-phase — setup phase có network+secrets, agent phase offline-by-default, secrets bị remove trước agent phase.

**2. UX.** TUI prompt; `/permissions` đổi mode giữa session (Auto ↔ Read Only); `/approve` retry đúng 1 lần action bị auto-review deny — grant hẹp nhất có thể: retry-once, không phải allow-forever. `codex delete` cho named session vẫn confirm.

**3. Grant scoping.** `--add-dir` mở rộng read/write scope thay vì nhảy sang danger-full-access — mẫu "narrow before elevate". Network: domain allowlist `network_proxy.domains`, deny luôn thắng allow, `allow_local_binding=false` chặn private/loopback, DNS-rebind check. Managed `requirements.toml` (admin) + `allowed_approval_policies` + permission profiles (thay sandbox_mode cũ; 2 hệ không compose).

**4. Defaults + direction.** Phát hiện git repo → recommend `Auto` (workspace-write + on-request); non-VCS → read-only; thư mục chưa trusted → read-only tới khi user trust. Direction: retire `untrusted` nhưng thêm execpolicy rules + permission profiles + managed allowlists — từ "hỏi nhiều" sang "policy-gated deterministic".

**5. Learning/policy.** execpolicy rule files (preview), permission profiles, managed config — accumulation ở dạng policy file chứ không phải UI-click lưu rule.

## 6. Cursor

Primary: https://cursor.com/docs/agent/security/run-modes, https://cursor.com/docs/cli/using, https://cursor.com/docs/cli/reference/parameters

**1. Gate taxonomy.** 3 Run Modes: **Auto-review** (khuyến nghị "safest useful") — allowlisted calls chạy ngay; shell commands khác chạy trong sandbox nếu contain được; cái không sandbox được → classifier nhỏ (Gemini Flash Lite, fallback Haiku) review; **Allowlist** — chỉ actions trong list, deterministic; **Run Everything** — không prompt (= yolo, CLI `-f`/`--yolo`). Agent/ask/plan modes tách: ask/plan không sửa file. Protected paths (`.git/config`, hooks, `.vscode`, `.cursorignore`) + network default blocked trong sandbox.

**2. UX.** Khi classifier block, agent được thử approach khác trước; nếu agent vẫn thấy hợp lệ → approval prompt — tức gate là *last resort* sau khi hệ thống tự tìm đường an toàn. Docs tự ghi "Auto-review is not a security boundary" — minh bạch về giới hạn classifier.

**3. Grant scoping.** `permissions.json` 2 tầng (user `~/.cursor` + project, project file commit được); team dashboard config **ghi đè** cả hai. Đặc biệt: `allow_instructions`/`block_instructions` viết **tiếng Anh tự nhiên** ("Every AWS CLI command should go through approval first") — policy-as-prose cho classifier, khác với glob/prefix rules của Claude/Devin. `sandbox.json` tách riêng: network domains, extra paths — permission steering vs containment là 2 file khác nhau.

**4. Defaults + direction.** Hướng mặc định khuyến nghị Auto-review thay vì binary ask/yolo — Cursor từng nổi tiếng yolo mode, giờ docs đẩy classifier+sandbox. Linux fallback: kernel không đủ Landlock → về prompt-approval (graceful degradation về gate, không về auto).

**5. Learning/policy.** Allowlist persist; NL policy files; không có per-click "always allow" accumulation rõ như Claude Code.

## 7. Manus

Primary: https://open.manus.ai/docs/v2/task-lifecycle, https://open.manus.ai/docs/v2/task.confirmAction, https://www.manus.im/docs/features/cloud-browser

**1. Gate taxonomy.** `agent_status` machine: `running` / `stopped` / `waiting` / `error`. `waiting` chia 3 loại: (a) action confirmation — `waiting_for_event_type` như `gmailSendAction` (external comms = gate rõ); (b) agent questions (`messageAskUser`, `cascadeAskUser`) → reply qua `sendMessage`, KHÔNG confirmAction; (c) config/OAuth waits → cần Manus UI. Docs khuyên integrator: "do not automatically confirm unrecognized waiting types" — fail-closed cho unknown gate.

**2. UX.** Task pause; consumer xem `waiting_description` + target event (tool params + result) rồi quyết. `confirmed: false` nghĩa là input hợp lệ nhưng action không consume — tách "confirm submitted" khỏi "operation succeeded" (honest UX về mức độ đảm bảo).

**3. Grant scoping.** Per-action với **typed schema**: `confirm_input_schema` cho biết input cần gì — vd gmailSendAction có `{accept: bool, save_draft: bool}` → approver không chỉ yes/no mà chọn *biến thể* được duyệt. OAuth client scopes (`create_task`, `manage_all_tasks`).

**4. Defaults.** External comms (send email) là confirmable event mặc định. `[giả định]` phía consumer app, Manus mặc định gate các side-effect ra ngoài.

**5. Learning/policy.** Không thấy rule accumulation trong docs API.

## 8. Genspark Super Agent / GenTeam

Primary: https://www.genspark.ai/helpcenter/genteam, https://www.genspark.ai/helpcenter/super-agent, https://superapp.genspark.ai/, https://www.genspark.ai/blog/genspark-super-agent

**1. Gate taxonomy.** Help center GenTeam: "agents ask for explicit approval before doing anything **hard to reverse** — and treat no answer as 'no'". Tiêu chí gate = irreversibility, không phải tool class — khác với dev tools (gate theo tool type). Silence-as-deny là fail-closed default hiếm gặp được viết thành docs.

**2. UX.** Approval trong channel (agents hoạt động trong team chat như member); status "waiting for your response"; "Approve for me" toggle xuất hiện trong Super App UI [vendor claim — UI element]. Agents mặc định chỉ reply khi @mentioned trong group channel — gate cả ở chiều *initiation* (không tự ý vào việc).

**3. Grant scoping.** Per-action approval; per-channel reply mode; "Approve for me" tựa grant rộng hơn (chi tiết scope không documented).

**4. Defaults.** No-answer = no; @mention-required trong group. Direction: New Super Agent chuyển sang dedicated sandbox environment (browser riêng, filesystem riêng) — containment trước, autonomy sau.

**5. Learning/policy.** Skills/workflow reuse được quảng bá; policy-learning về permissions không documented. `[giả định]` thiếu tài liệu enterprise governance.

## 9. Microsoft 365 Copilot / Copilot Studio (enterprise agent approvals)

Primary: https://learn.microsoft.com/en-us/microsoft-copilot-studio/flows-request-for-information, https://learn.microsoft.com/en-us/microsoft-copilot-studio/flows-advanced-approvals, https://learn.microsoft.com/en-us/microsoft-copilot-studio/agent-node-workflow

**1. Gate taxonomy.** Khác hẳn dev agents: gate là **designer-inserted**, không auto-trigger theo tool. (a) **Request for Information (RFI)** action — pause execution, gửi tới human reviewers, output thành params cho step sau; (b) **Multistage approvals** — trộn manual stages + AI approval stages + conditions; (c) agent node "Request human assistance when unsure" — agent tự escalate khi bí.

**2. UX.** Qua **Outlook email** (hiện tại chỉ Outlook; không gửi ngoài tenant). Request có title/message/assigned-to; inputs typed (text, yes/no, date, number, file upload…) — giống Manus: structured decision thay vì yes/no trần. First-to-respond mode: response đầu tiên thắng, các response sau bỏ qua; Everyone-must-approve mode cho quorum.

**3. Grant scoping.** Per-flow, per-stage. AI stage sinh Approve/Reject + rationale rồi human stage sau review lại — **AI là first-line triage, human là authority**. Đây là mẫu duy nhất trong set có quorum (everyone must approve) first-class.

**4. Defaults.** Gates không tự có — designer phải đặt vào; escalation khi unsure là opt-in toggle. `[suy luận]` Microsoft để default mở vì flow designer là IT/pro, khác consumer agents.

**5. Learning/policy.** Policy = flow definition (versioned artifact), không phải accumulated rules từ click. Governance nằm ở lớp design-time.

## 10. Sierra (enterprise CX agents)

Primary: https://sierra.ai/blog/confidence-in-every-conversation, https://sierra.ai/blog/enterprise-grade-agents, https://sierra.ai/product/agent-sdk

**1. Gate taxonomy.** Không dùng user-approval cards — dùng **supervisor agents**: agents chạy song song review từng response khi sinh ra, verify facts, enforce policy, redirect khi lệch, escalate to human khi cần. Input-filtering supervisor chặn threat vectors (multi-turn context poisoning, jailbreak); output-interception supervisors audit mọi action/response — high-risk topics: supervisor chuyển observe → intercept, có thể escalate hoặc end conversation. Nguyên tắc: "agent should have much less autonomy on sensitive topics or when someone is trying to exploit it."

**2. UX.** Gate không phải prompt tới end user — là handoff: "routes the conversation to the right team member, automatically generating a detailed summary for a smooth handoff."

**3. Grant scoping.** Per-scenario/per-topic guardrails; mỗi supervisor "controlled individually, improved independently" — policy modular, không phải 1 rule list phẳng.

**4. Defaults.** Layered supervisors là kiến trúc mặc định của Agent OS [vendor claim].

**5. Learning/policy.** Monitors = continuous quality eval tách khỏi supervisors (in-the-moment). Policy qua AOP-style goals+guardrails.

## 11. Decagon (enterprise CX agents)

Primary: https://decagon.ai/blog/designing-layered-guardrails-for-reliable-ai-agents, https://decagon.ai/glossary/what-is-an-ai-escalation-policy, https://decagon.ai/product/aop

**1. Gate taxonomy.** Escalation policy với trigger types documented rõ nhất trong set: (a) **confidence threshold** — AI tự đánh giá confidence, dưới ngưỡng → escalate; (b) sentiment threshold (negative/distress sustained); (c) **explicit customer request — luôn được honor ngay**, "blocking explicit escalation requests creates compliance and trust risks"; (d) policy topics unconditional: legal, fraud, regulated financial decisions, medical.

**2. UX.** Handoff kèm context summary + routing tới đúng queue.

**3. Grant scoping.** Per-topic rules do business define qua AOPs (natural-language SOPs).

**4. Defaults + cảnh báo direction.** Docs cảnh báo 2 phía: over-escalation giết automation ROI; under-escalation để user kẹt. "Calibrated threshold measured by outcomes" — gate density là *tuning target*, không phải càng nhiều càng an toàn.

**5. Learning/policy.** Guardrails separate fine-tuned models; policy authored, không accumulated.

---

## 12. Tổng hợp — hội tụ & phân kỳ

### Ai cũng gate (convergent)

1. **Writes ngoài scope + shell/execute + network egress** — Devin, Claude Code, Codex, Cursor đều auto-reads nhưng gate writes/shell/fetch khi vượt workspace/sandbox.
2. **Irreversible/destructive actions** — Cowork xóa file vĩnh viễn luôn prompt kể cả Skip mode; Claude prompt `rm -rf /` kể cả bypass; Devin Smart không bao giờ auto installs/rm/git-mutation; Manus gate gửi email; Genspark gate "hard to reverse".
3. **External comms + money** — gửi email/message, mua hàng, payment đều confirm (Manus gmailSendAction, ChatGPT Instant Checkout per-step confirm, M365 approval flows).
4. **Credentials/sensitive input** — takeover pattern (ChatGPT agent) hoặc per-app permission (Cowork computer use); dotenv/key material never-auto (Devin Smart).
5. **Org/admin layer trên user layer** — Devin org deny/ask thắng Bypass; Claude org `ask` connectors + `disableAutoMode`; Cursor team dashboard override local; Cowork admin tắt Auto; ChatGPT workspace toggle OFF.
6. **Deny > ask > allow precedence** — Devin, Claude Code, Codex (network deny wins), Cursor (hardcoded rules trên cùng) giống hệt nhau.
7. **Reads/planning không bao giờ gate** — mọi product auto-approve read-only trong scope.

### Ai cũng KHÔNG gate

- Đọc file/search trong workspace; plan/analysis; in-scope file edits (giờ là default auto ở acceptEdits/Auto-review/Auto preset mọi nơi); [suy luận] vì blast radius nhỏ + reviewable sau (git diff).
- Internal reasoning/research — không product nào gate "thinking".

### Phân kỳ đáng chú ý

| Trục | 2 cực | Ai ở đâu |
|---|---|---|
| Gate theo tool-class vs theo semantics | Tool rules (glob/prefix) ↔ NL policy + classifier + irreversibility | Claude/Devin (syntax) ↔ Cursor (NL instructions), Genspark (irreversibility), Decagon (topic/confidence) |
| Rule accumulation | Persist "don't ask again" ↔ mỗi lần hỏi lại | Claude Code (settings.local.json) ↔ ChatGPT agent, M365 (policy ở design-time) |
| Ai review | Human mọi thứ ↔ classifier first-line, human last-resort | Manual modes ↔ auto/Auto-review/Smart |
| Decision shape | Binary approve/deny ↔ structured options | Claude/Devin prompt ↔ Manus confirm_input_schema, M365 typed inputs, Cowork per-tool states |
| Timeout | [ít ai document] ↔ silence=no | — ↔ Genspark explicit "no answer = no" |
| Quorum | Single approver ↔ first-to-respond / everyone | hầu hết ↔ M365 multistage |
| Gate ở run-time vs design-time | Agent tự quyết khi hỏi ↔ designer đặt gate trước | dev tools ↔ Copilot Studio, Decagon AOP, Sierra |

### Evidence về direction (2025→2026)

- Tất cả dev tools hội tụ về **3 lớp**: mode (baseline) + rules (deterministic) + classifier (judgment) + sandbox (containment). Claude thêm `auto`/`dontAsk`; Devin thêm Smart/Autonomous; Cursor từ yolo → Auto-review; Codex giữ 2-layer sandbox×policy sạch nhất.
- Containment thay cho hỏi: sandbox biến "có được phép không" thành "không thể làm" — approval chỉ cần cho phần vượt contain được.
- Enterprise: mọi vendor thêm org-layer override — governance flows top-down, user loosening chỉ trong phần admin cho phép.
- Consumer/browser agents: gate theo domain/site sensitivity (watch mode) + takeover — khác biệt lớn nhất với dev tools.

---

## 13. Map sang EWCP

EWCP hiện có: `CapabilityLease` (grant + attenuation, per-workrun binding), `HumanDecision` (approve/reject/request_info/choose_option/clarify), `AWAITING_*` states, Capability Gateway fail-closed, VerificationManifest, AutonomyRecommendation.

### Đã có — frontier-equivalent hoặc tốt hơn

- **Per-workrun scoped grant (CapabilityLease)** ≈ Cursor allowlist + Codex `--add-dir` + Devin `Write(...)` scope nhưng chặt hơn: lease bind vào run, hết run hết quyền. Frontier tools grant theo session/project — EWCP hẹp hơn = đúng hướng cho regulated wedge.
- **Structured decision (`HumanDecision` 5 options)** ≈ Manus `confirm_input_schema` + M365 typed RFI inputs + Claude plan-mode choose. Đa số frontier chỉ binary — EWCP đã vượt.
- **AWAITING_*** ≈ Manus `waiting` status machine — event-targeted resume.
- **Fail-closed gateway** ≈ sandbox-as-capability của Codex/Devin-Autonomous ("prevention > proof" là đúng mẫu mạnh nhất frontier đang hội tụ).

### Còn thiếu / chưa rõ so với frontier

1. **Lớp phân loại rủi ro trong gate card** — Claude Ctrl+E (Low/Med/High + why), Cursor Auto-review, Devin Smart, Cowork Auto đều có judgment layer giảm prompt fatigue. EWCP cần tương đương nhưng chỉ để *triage/route*, không để auto-approve action có accountability.
2. **Escalation-on-unsure** — M365 "Request human assistance when unsure", Decagon confidence threshold, Genspark ask-when-stuck: EWCP cần policy cho việc agent tự escalate khi confidence thấp, không chỉ khi rule bắt.
3. **Takeover pattern** — ChatGPT takeover + Cowork per-app permission: EWCP chưa có cơ chế human tự làm 1 bước sensitive (nhập credentials, ký xác nhận) rồi agent resume, với segment đó ghi vào evidence là human-action.
4. **Quorum/multi-approver** — M365 everyone-must-approve: regulated wedge VN (kế toán trưởng + giám đốc) sẽ cần; `HumanDecision` hiện giả định single approver [giả định].
5. **Timeout policy cho AWAITING_*** — Genspark "no answer = no" là fail-closed chuẩn; EWCP cần ghi explicit timeout→reject + re-route sang approver dự phòng, chưa thấy trong spec.
6. **Org-layer precedence minh bạch** — mọi frontier đều "admin deny thắng mọi grant"; EWCP cần thể hiện tương đương trong policy model (admin capability floor mà session/user không nới được).

### TRAPS — frontier patterns KHÔNG nên copy cho non-IT VN enterprise

1. **"Don't ask again" → settings.local.json accumulation (Claude Code).** Với kế toán-approver, rule accumulate theo click = governance bào mòn âm thầm: mỗi "always allow" là một audit gap vĩnh viễn trong repo máy user. EWCP thay bằng: grant luôn scoped-lease; muốn lặp lại → đề xuất thành `AutonomyRecommendation` qua admin review, có version + owner + expiry. [suy luận — suy ra từ nguyên tắc sealed evidence của EWCP]
2. **Bypass/YOLO/Skip-all modes.** Cowork Skip, Cursor Run Everything, Claude bypass, Codex danger-full-access — hợp dev, tuyệt đối không ship cho regulated wedge; nếu cần unattended thì chỉ trong sandbox + chỉ cho action classes whitelist cứng.
3. **Classifier auto-approve (Cowork Auto, Cursor Auto-review, Devin Smart).** Cursor tự ghi "not a security boundary" — với accountant approver, model-judged auto-approve tạo illusion of control. Chỉ dùng classifier để *route/ưu tiên/rút gọn thông tin*, quyết định approve vẫn của human cho mọi action có externality.
4. **First-to-respond approvals (M365).** Tối ưu tốc độ, sai cho regulated: ai nhanh nhất thắng = approver yếu nhất quyết. EWCP nên role-bound approver + optional quorum.
5. **Approval bằng email-only (M365 RFI).** Email không phải sealed evidence; decision cần nằm trong VerificationManifest, không trong hộp thư Outlook.
6. **Prompt-by-default cho mọi thứ (Claude `default`).** Non-IT user sẽ approve-all sau 10 prompt đầu (prompt fatigue) — gate phải *ít mà chắc*: gate theo action-class + irreversibility, exempt phần lớn.

---

## 14. Kết luận cho EWCP — 8 khuyến nghị thiết kế gate

1. **Taxonomy 3 trục: irreversibility × externality × blast-radius**, không theo tool-name. Default-gate = tiền/thanh toán, comms ra ngoài (email/Zalo/SAP submit), credential access, writes ngoài correction region, delete/durable-state change. Exempt = reads + in-region writes. (Evidence: Genspark gate "hard to reverse"; Cowork file-delete luôn prompt; Codex destructive-MCP luôn approve; mọi dev tool exempt reads.)
2. **Giữ lease-only grants — không "always allow" accumulation.** Grant bind WorkRun + expiry + attenuation; pattern lặp lại → promote thành versioned policy (`AutonomyRecommendation`) qua admin, có audit trail. Đây là điểm EWCP *mạnh hơn* frontier — đừng hy sinh. (Trap #1; counter-evidence: Claude settings.local.json.)
3. **Silence = deny + timeout explicit.** AWAITING_* hết hạn → fail-closed reject hoặc re-route alternate approver; never auto-approve on timeout cho regulated classes. (Genspark "no answer = no"; Manus khuyên không auto-confirm unknown waits.)
4. **HumanDecision card hiển thị: action, diff/evidence, blast radius, why-flagged, risk tier** — + option `approve_with_narrowed_scope` (attenuation tại chỗ) ngoài approve/reject/request_info/choose_option/clarify. (Claude Ctrl+E explainer; Manus confirm_input_schema typed variants; Devin capability-scoped prompt trong Autonomous.)
5. **Thêm layer "escalate-when-unsure" vào agent policy** — confidence/topic trigger tự đưa WorkRun về AWAITING_*; không chờ rule bắt. (Decagon confidence threshold + explicit-request-always-honored; M365 request-assistance-when-unsure.)
6. **Takeover/human-step primitive**: approver tự thực hiện bước sensitive (nhập credential, ký số, bấm xác nhận ngân hàng) trong supervised window, agent resume sau; segment ghi vào VerificationManifest là `human_executed`. (ChatGPT takeover browser, screenshots paused; Cowork per-app permission.)
7. **Quorum + role-bound approver cho money/regulated classes**: `HumanDecision` cần `required_role` + optional `everyone_must_approve`; không first-to-respond cho high-risk. (M365 multistage — cả everyone-must-approve và cảnh báo first-to-respond.)
8. **Admin floor bất biến**: org deny/ask rules thắng mọi session grant, thể hiện trong Capability Gateway policy — EWCP không có bypass mode tương đương frontier; unattended chỉ qua narrowed-lease + whitelist action classes. (Devin org deny/ask override Bypass; Claude `disableAutoMode`+org-ask; Cursor team dashboard override; Cowork admin per-task-approval override Always-allow.)

---

## Nguồn chính (primary docs)

- Devin: https://docs.devin.ai/cli/reference/permissions · https://docs.devin.ai/cli/essential-commands · https://docs.devin.ai/product-guides/automations · https://docs.devin.ai/api-reference/v3/automations/post-organizations-automations
- Claude Code: https://code.claude.com/docs/en/permissions · https://code.claude.com/docs/en/permission-modes · https://code.claude.com/docs/en/agent-sdk/permissions
- Claude Cowork: https://support.claude.com/en/articles/13345190-get-started-with-claude-cowork · https://support.claude.com/en/articles/13364135-use-claude-cowork-safely · https://claude.com/resources/tutorials/claude-cowork-enterprise-administrator-guide · https://claude.com/blog/cowork-for-enterprise
- ChatGPT agent/Operator: https://help.openai.com/en/articles/11752874-chatgpt-agent/ · https://openai.com/index/introducing-chatgpt-agent/ · https://openai.com/index/buy-it-in-chatgpt/ · https://developers.openai.com/commerce/specs/checkout
- Codex: https://developers.openai.com/codex/agent-approvals-security.md · https://developers.openai.com/codex/cli/reference.md · https://developers.openai.com/codex/permissions · https://learn.chatgpt.com/docs/agent-approvals-security · https://learn.chatgpt.com/docs/enterprise/agent-security
- Cursor: https://cursor.com/docs/agent/security/run-modes · https://cursor.com/docs/cli/using · https://cursor.com/docs/cli/reference/parameters
- Manus: https://open.manus.ai/docs/v2/task-lifecycle · https://open.manus.ai/docs/v2/task.confirmAction · https://www.manus.im/docs/features/cloud-browser
- Genspark: https://www.genspark.ai/helpcenter/genteam · https://www.genspark.ai/helpcenter/super-agent · https://superapp.genspark.ai/ · https://www.genspark.ai/blog/genspark-super-agent
- Microsoft: https://learn.microsoft.com/en-us/microsoft-copilot-studio/flows-request-for-information · https://learn.microsoft.com/en-us/microsoft-copilot-studio/flows-advanced-approvals · https://learn.microsoft.com/en-us/microsoft-copilot-studio/agent-node-workflow
- Sierra: https://sierra.ai/blog/confidence-in-every-conversation · https://sierra.ai/blog/enterprise-grade-agents · https://sierra.ai/product/agent-sdk
- Decagon: https://decagon.ai/blog/designing-layered-guardrails-for-reliable-ai-agents · https://decagon.ai/glossary/what-is-an-ai-escalation-policy · https://decagon.ai/product/aop
