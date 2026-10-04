# RED-TEAM — Hướng "deer-flow 2.0 làm repo base + EWCP governance sidecar"

**Ngày:** 2026-10-03 · **Đối tượng bị phản biện:** founder direction (adopt deer-flow 2.0 as repo base, graft EWCP governance as sidecar, ship frontier-looking demo) + verdict của repo-base council (`docs/reviews/repo-base-council-2026-10/`).
**Đã verify trực tiếp:** clone `bytedance/deer-flow@main` (99MB, depth-1) — đọc `AGENTS.md`, `backend/AGENTS.md`, `clarification_tool.py`, gateway routers, frontend artifact components; đọc EWCP `devin/1791044240-repo-base-council` (`src/ewcp/api/app.py`, `static/index.html`, kernel, specs 001–002, toàn bộ council docs).

## VERDICT: **NO_GO** (cho topology "deer-flow làm base, EWCP làm sidecar")

Không phải vì deer-flow xấu — nó là super-agent harness tốt, MIT, 83k★, extension seam thật như council verify. NO_GO vì **3 lý do cấu trúc**:

. **Graft đảo ngược layering của thesis.** `REBUILD_THESIS_V1.md` đặt agent runtime ở **L6 dưới kernel**, pull qua `ExecutionStrategy.FOUNDATION_AGENT` khi workload ép (seam đã tồn tại trong code, `src/ewcp/kernel/strategy.py`). "deer-flow làm front-door owner, governance làm sidecar" đặt runtime của người khác *trên* và *chủ sở hữu* vòng đời — moat (governance) trở thành optional plugin trong release cadence của ByteDance. Đây là đảo ngược quyết định Q13 đã ghi (`DECISIONS_2026-10.md`: "kernel-thin + deps, không fork platform nào làm base") mà không có evidence mới chống lại evidence cũ (30-repo verify: governed layer không repo nào mở — vẫn đúng).
. **Thứ deer-flow bán là thứ EWCP phải cấm.** Super-agent = bash + file ops + web + subagents + sandbox — tức ungoverned write paths chạy tự do. Invariant 2 (prevention>proof, mọi action qua Capability Gateway) + invariant 6 (model output = lựa chọn, không phải code) nghĩa là để dùng base này đúng chuẩn governed, ta phải *cắt/muzzle* đúng phần làm nên giá trị của nó. Adopt một agent harness rồi phải bịt agent của nó = sai base.
. **Demo frontier-feel không đến từ base nào — nó đến từ surfaces phải tự viết dù chọn ai.** Council đã thừa nhận ("Không có base nào cho ta manifest/verify miễn phí — đó là moat"). Nếu mọi thứ khác biệt đều custom, câu hỏi duy nhất là base mua được gì cho demo — và phần nó mua (general agent loop) đúng là phần làm *loãng* claim governed (xem §1).

**Đường thay thế đề xuất (flattest viable):** giữ EWCP làm spine; build workbench UI mỏng trên chính FastAPI hiện có (thay `index.html` 314 dòng); deer-flow nếu muốn thì là **channel/skin optional** gọi EWCP API — quyết sau bằng 1 spike, không phải bằng adoption. Chi tiết §2.

---

## 1. Chat-agent shell: phục vụ governed outcome hay làm loãng moat?

### Moat gồm gì — và base mua được phần nào

Thesis §11 + DECISIONS ghi moat = VN domain validators + correction/evidence data + enterprise integrations + approval UX + $/verified-outcome. deer-flow mua: agent loop, chat UX, thread persistence, upload pipeline, auth (OIDC/PAT — verify: `app/gateway/auth_*`, `test_oidc_auth.py`), artifact preview CSV/MD/code, skills/subagents/sandbox. **Trùng 0/5 mảnh moat.** Phần trùng duy nhất — "approval UX" — thì deer-flow chỉ có `ask_clarification` (per-thread, không cross-run inbox, không file field — verify `clarification_tool.py`: types = text/textarea/number/select/multi_select/checkbox/date).

### Kế toán trưởng approve sealed manifest cần gì?

Bảng này là câu trả lời sắc nhất của report — so sánh surface mà frontier *business* products cho người duyệt thấy (nguồn: `demo-council-2026-10/01-frontier-demo-patterns.md`):

| Product | Người duyệt thấy | Shape |
|---|---|---|
| Sierra | Experience Manager — QA annotate queue, knowledge-gap flag | **Domain work queue** |
| Decagon | Autopilot diffs + versioned approval + health report | **Domain review surface** |
| Harvey | Review Table: hàng=doc, cột=câu hỏi, cell=verify status | **Domain grid** |
| Hebbia | Matrix grid = chính UI | **Domain grid** |
| Moveworks/Aisera | Approve/Deny card trong Slack/Teams | **Approval card in-context** |
| Devin/Manus | Plan + step log + computer view | General agent workbench — *user = engineer/generalist* |

Không một frontier business product nào cho business user xem "general agent workbench". Pattern chung: **surface được đúc theo domain** (inbox của quyết định, bảng của chứng từ, card của lần niêm phong). Kế toán trưởng của founder cần: decision inbox (N run chờ duyệt), preview `reconciliation.xlsx`, manifest card có hash + người duyệt, trang verify công khai. deer-flow có 0/4 — và nó sẽ không bao giờ có, vì đó là moat của ta, đúng thiết kế.

### Cơ chế làm loãng (không phải khẩu hiệu)

. **Fake-breadth trap** (demo-council `README` đã cảnh báo): general agent trả lời được mọi câu → khán giả infer độ phủ nghiệp vụ. Nhưng EXPLORATORY trong thesis = **UNVERIFIED vĩnh viễn** — demo lead bằng lane không verify được là tự phá claim "verify end-state" đúng lúc pitch.
. **Expectation mismatch:** agent tổng quát hứa năng lực governed layer không đăng ký (chỉ 1 outcome). Câu "đối soát ngân hàng giúp tôi" trên demo deer-flow → agent *trả lời hay* rồi không seal được gì — tệ hơn "tôi chỉ làm đối soát hóa đơn, nhưng có bằng chứng niêm phong".
. **Audience sai:** Q18 chốt audience = nhà đầu tư. Nhà đầu tư đã xem 100 demo chat-agent; differentiator duy nhất là sealed manifest + verify-by-them — mà cả hai đều phải tự build trong frontend của họ. Trả tiền fork để lấy phần commodity, vẫn tự trả phần moat.

**Kết §1:** deer-flow workbench không phải "developer toy" — nó là *generalist product* cho user khác. Với governed business outcomes, shell tổng quát phục vụ demo-theatre (trông như Manus) chứ không phục vụ người duyệt — và nó làm loãng moat theo cơ chế cụ thể ở trên.

## 2. Sidecar latency/complexity — đếm hops thật

### Hop count so sánh

**Hiện tại (EWCP single-proc):**
```
browser → FastAPI :8080 ──(1 LLM call capped, intake only)──> route_intent → kernel → SqliteStore
ask-back/approve: browser → POST /workruns/{id}/decisions → kernel → manifest
```
Boundaries trên governed path: **1** (browser→API). LLM trong path: chỉ intake router (capped, Q16). Mọi governed call = 1 HTTP RTT.

**deer-flow graft (theo seam recipe `03-architecture-fit` §3 + upstream verified):**
```
browser → nginx :2026 → Next.js :3000 → Gateway :8001 → LangGraph lead-agent
   └─ LLM turn 1: chọn tool → ewcp_start_outcome (middleware-declared) → httpx → EWCP :8080 → kernel
   └─ response ngược chuỗi → LLM turn 2: narrate → SSE → UI
ask-back: EWCP pending_questions → tool result → agent gọi ask_clarification → interrupt
   → UI form → user answer → resume → LLM turn → ewcp_send_decision → EWCP /decisions → …
```
Boundaries: **4** (nginx, frontend, gateway, EWCP) + **≥1 LLM turn mỗi governance interaction** (~1–3s + token cost mỗi lần kế toán bấm nút) + **hai system of record** (deer-flow thread/run/upload persistence ↔ EWCP WorkRun/manifest/CAS — phải consistent qua retry/restart).

**Frontiers làm thế nào:** approval = in-process/interrupt — LangGraph `interrupt()` chờ trong process (đúng là cơ chế ask_clarification của deer-flow); Devin = permission prompt trong session; Sierra/Decagon = action card → 1 POST. **Không frontier nào đặt một agent runtime thứ hai giữa user và quyết định governed.** LLM-turn latency trong demo nghe có vẻ "thinking UX" nhưng thực chất là nondeterminism đặt lên đúng chỗ phải scripted-perfect.

**Ý tưởng phụ:** sidecar pattern hợp lý khi sidecar *thêm* capability (observability, policy). Ở đây sidecar *là* moat — cấu trúc "moat ở sidecar, commodity ở core" là ngược.

### Flattest viable topology (đề xuất)

```
browser → EWCP FastAPI :8080
   ├─ GET  /            → workbench SPA (static, mount cùng process — 0 proc thêm)
   ├─ POST /tasks       → route_intent (LLM capped, đã có) → kernel
   ├─ GET  /inbox       → list pending decisions across runs (store đã có API nội bộ)
   ├─ GET  /threads/{id}→ thread view từ persisted runs (đã có /tasks/{thread_id})
   ├─ POST /decisions, GET /manifest, /evidence, POST /verify  (đã có)
   └─ SSE/poll 2s cho progress (đã có poll)
→ kernel → SqliteStore + FileCAS   [1 process, 1 source of truth, 0 LLM ngoài router]
```

- UI = workbench 3-pane (queue+inbox | thread+timeline | artifact+governance+verify) — static SPA hoặc Chainlit mount vào FastAPI (demo-council estimate 1.5–2 sessions; không cần Node toolchain).
- Agent runtime nếu sau này cần (EXPLORATORY chat lane, multi-step open tasks) → plug qua `ExecutionStrategy.FOUNDATION_AGENT` — **đúng chiều** thesis thiết kế, pull-based, replaceable.
- Kết quả: demo đẹp + governed path deterministic + 1 proc deploy + managed-deploy vào infra khách giữ nguyên shape (Q5).

## 3. Frontier demo sẽ show gì mà deer-flow shell vẫn không cho

| Surface demo cần | deer-flow có? | Ghi chú verify |
|---|---|---|
| xlsx artifact preview (`reconciliation.xlsx` render in-browser) | **Không** — preview = markdown/CSV-TSV/code/image; upload Excel bị auto-convert sang `.md` cho agent đọc | `frontend/src/components/workspace/artifacts/*`, `routers/uploads.py` |
| Decision inbox cross-run (N run chờ duyệt) | **Không** — clarification là per-thread card, không có approval queue | grep `workspace/` không có inbox/decision-queue component |
| Sealed-manifest card (hash + checks + approver + validator_ref) | **Không** — đây là moat, không base nào có | council cũng thừa nhận |
| Public verify page (drop evidence.json + artifact → PASS/FAIL + chỉ digest lệch) | **Không** — `/showcase/[thread_id]` là read-only replay, không phải verify-by-them | EWCP đã có `POST /verify` + UI section |
| Governance card (grant denies, budget ledger) | **Không** — console có run/cost stats nhưng dev-facing, không phải governance evidence | `routers/console.py` |
| VN labels / domain terms | **Không** — i18n chỉ en-US + zh-CN | `frontend/src/core/i18n/locales/` |
| Quarantine/error display ("197/200 xử lý được") | **Không** | phải custom cả hai phương án |
| Kênh VN (Zalo OA, email) | **Không** — channels = Feishu/Slack/Telegram/Discord/DingTalk | `backend/app/channels/` |
| Thread persistence + streaming narration + upload UX + auth + polish | **Có** — đây là phần base thật sự mua | verified |

**Đọc bảng:** toàn bộ thứ làm demo "không phải toy" theo định nghĩa moat đều là custom work trong mọi phương án. Base quyết định bạn build chúng *trong* Next.js monorepo của người khác (2.0 rewrite, contract mới) hay *trên* API của chính mình.

## 4. Kill conditions — khi nào bỏ fork quay về custom UI trên FastAPI

Nếu founder vẫn duyệt spike S (1 session), kill ngay khi một trong các điều kiện sau đo được:

. **Ask-back file không express được.** `missing_input` của EWCP đòi upload file (sửa sổ → re-run). `ask_clarification` không có file field. Nếu flow đàm thoại buộc dạng "upload vào chat → bấm continue" 2-bước mà không patch upstream → governed UX bị degrade ngay trên golden path → kill (council tự đặt kill criteria này).
. **Agent không deterministic trên golden path.** Nếu ≥1/10 VN intent scripted x5 lần mà lead-agent trả lời thay vì gọi `ewcp_*` tool (hoặc gọi sai args) → demo investor = tung đồng xu; fix bằng middleware hard-route = vô hiệu hóa lý do adopt agent loop → kill.
. **Dual-truth divergence.** Kill -9 gateway giữa governed run → restart: nếu thread deer-flow và WorkRun EWCP lệch trạng thái (manifest sealed mà UI còn pending, hoặc retry tạo duplicate run) → không fix được trong budget spike → kill.
. **Cần >0 patch upstream.** Premise của council là "0 dòng sửa upstream"; nếu seam không đủ (auth bridge, file ask-back, artifact render) → premise chết → kill.
. **Tenant bridge rò credential.** deer-flow user → EWCP `X-Api-Key` phải resolve server-side; nếu cách duy nhất là đưa API key vào tool args/LLM context → injection surface + secret leak → kill (hoặc chuyển sang "verify sau" model — không đáng).
. **Trigger chiến lược (không cần chờ spike):** nếu demo phải show ≥2 governed surfaces custom (manifest card + verify page — chắc chắn phải) và effort custom-frontend trong monorepo Next.js của họ ≥ effort build nó trên API mình → fork không còn lý do tồn tại. [suy luận: ngưỡng này gần như chắc chắn đạt — xem §5]

## 5. Effort estimate (đơn vị: Devin session ≈ 1 ngày agent)

| | (a) deer-flow graft → frontier demo | (b) custom workbench trên API hiện có | (c) ii-agent thay deer-flow |
|---|---|---|---|
| Graft/spike | 1 (council estimate, kèm kill criteria) | — | ~1.5 (seam mỏng hơn: toolkit decorator + middleware patch, không extension contract) |
| Custom governed surfaces (manifest card, decision inbox, xlsx preview, verify page, governance card, VN i18n) | 2–2.5 (trong Next.js app của họ, design system lạ) | 1.5–2 (SPA static trên FastAPI hoặc Chainlit; 2–3 nếu CopilotKit/AG-UI) | 2–2.5 (React app của họ, domain lệch) |
| Tenant/auth bridge + deploy | 0.5–1 (4 proc: nginx+gateway+frontend+EWCP) | ~0 (đã deploy: 1 proc + tenant keys + rate limit + retention đã có) | 0.5–1 |
| Demo hardening + error-depth (quarantine, async 202) | 0.5–1 | 1 | 0.5–1 |
| **Tổng tới frontier-feel demo (1 outcome)** | **≈ 4.5–6, variance cao** (contract drift 2.0, agent nondeterminism, dual-truth bugs) | **≈ 3–3.5, variance thấp** | **≈ 5–7** + rủi ro maintain-fork (3.4k★, last push 7 tuần trước council) |
| Outcome packs thêm (dossier_check, bank_gl…) | +1–1.5/pack — *EWCP-side, giống nhau mọi phương án* | giống | giống |

Lưu ý quan trọng cho founder: **độ phủ nghiệp vụ** (complaint #1 của founder: "nghiệp vụ quá đơn giản") hoàn toàn độc lập với shell — deer-flow mua 0 pack. Tiền fork trả cho chat UX, không trả cho breadth.

## 6. Bảng "base buys vs costs" — trung thực

| deer-flow 2.0 MUA được | deer-flow 2.0 TỐN |
|---|---|
| Agent loop mature (plan, subagents, memory, tools, skills) — *nhưng là phần governed model phải muzzle* | 4 proc thay 1 (nginx+gateway+frontend+EWCP) → deploy weight xung đột Q5 managed-deploy/on-prem handover |
| Chat UI polished: threads, streaming, upload auto-convert, artifact list, clarification cards | Node 22 + pnpm + Next.js 16 + webpack build chain vào shop Python-only |
| Auth thật (session/OIDC/PAT, users table, per-thread isolation) — hơn council giả định | LLM turn trong mọi governance interaction: latency 1–3s + token cost + nondeterminism lên golden path |
| Extension seam designed-for-graft (routers/middlewares/observers/routers, 0 upstream patch) | 2 source of truth phải consistent (thread/run ↔ WorkRun/manifest) qua restart/retry |
| MIT, 83k★ momentum, deploy đơn giản tương đối | Extension-api mới ra cùng 2.0 rewrite (v1 bỏ hẳn — "shares no code"); contract churn risk cao đúng giai đoạn ta dựa vào nó |
| IM channels Feishu/Slack/Telegram/Discord/DingTalk — *không Zalo/email, kênh VN vẫn custom* | Fork-divergence: 99MB monorepo upstream ship nhanh; governed layer = extension ngoài — release cadence của họ quyết mình |
| | Không: xlsx preview, decision inbox, manifest card, verify page, VN i18n — toàn bộ moat-visible surface vẫn custom |

## 7. Ba failure mode spike dễ gặp nhất + early detection

| # | Failure mode | Tại sao dễ gặp | Early detection (trong 1 session spike) |
|---|---|---|---|
| 1 | **File ask-back không express được** → `missing_input` degrade thành 2-step manual | Verified: `ClarificationFormField.type` chỉ có text/textarea/number/select/multi_select/checkbox/date — không file | Giờ 1–2: thử render "Upload sổ đã sửa" qua ask_clarification; nếu phải "attach trong chat rồi continue" → ghi nhận friction; nếu file upload trong thread bị interrupt không forward được sang `ewcp_send_decision` → hard fail |
| 2 | **Agent nondeterminism trên golden path** → intent governed bị trả lời bằng chat thay vì gọi tool | Lead-agent là generalist VN-weak; governed tools chỉ là 1 trong nhiều option | Replay suite: 10 intent VN × 5 runs; metric = tool-selection accuracy. <100% → cần hard-route middleware (= bỏ lý do adopt loop) → kill |
| 3 | **Dual source-of-truth drift** trên restart/idempotency | WorkRun ↔ thread link là glue custom; EWCP seal/verify không biết deer-flow run state | Kill -9 gateway giữa run → restart → kiểm: resume đúng 1 lần, không duplicate `/tasks`, manifest seal phản ánh đúng ở thread. Bất kỳ drift nào > nửa session để fix → kill |

(Runner-up #4 — contract drift: `plugins:` extension không import được sau upstream bump. Mitigation rẻ: pin commit + 1 adapter file + contract test. Nằm ngoài spike scope nhưng rẻ để canh.)

## 8. Khuyến nghị cuối

. **NO_GO topology "deer-flow base + EWCP sidecar".** Giữ EWCP repo làm spine (kernel + API + governed surfaces). Đây là phần mà venture-level kill condition của thesis đã viết: moat không đặt ở chỗ không ai làm — nhưng cũng không đặt ở chỗ mình không kiểm soát release cadence.
. **Build theo flattest topology §2**: workbench SPA/Chainlit trên FastAPI hiện có (~3–3.5 sessions tới frontier-feel w/ 1 outcome) — rẻ hơn, deterministic hơn, deploy shape giữ nguyên, và mọi dòng code đi vào moat thay vì vào glue.
. **Nếu founder vẫn muốn agent-shell feel cho investor demo:** chạy spike S (1 session, kill criteria §4/#7) với deer-flow ở vai trò **channel/skin gọi EWCP API** — repo riêng, không phải base. Nếu spike pass, nó trả lời câu hỏi "có thêm chat lane không" với evidence; nếu fail, mất 1 session thay vì 5.
. **Ghi decision:** dù chọn gì, amend `DECISIONS_2026-10.md` — Q13 ("kernel-thin, không fork platform") hiện đang bị direction mới ghi đè ngầm; red-team trước (`demo-council` §(c)) cũng đã reject fork-path bằng lý do riêng. Decision chưa ghi = session sau build theo doc cũ.

---

*Nguồn chính: EWCP branch `devin/1791044240-repo-base-council` (code + docs đọc trực tiếp); `bytedance/deer-flow@main` clone 2026-10-03 (AGENTS.md, backend/AGENTS.md, `tools/builtins/clarification_tool.py`, `app/gateway/routers/uploads.py`, `frontend/src/core/i18n/`, `frontend/src/components/workspace/artifacts/`); DeepWiki deer-flow extension docs; estimate = [suy luận] từ effort figures trong `demo-council-2026-10/README.md` + cấu trúc seam đã verify.*
