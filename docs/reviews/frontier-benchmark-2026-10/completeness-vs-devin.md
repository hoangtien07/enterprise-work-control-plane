# EWCP — Product-completeness review vs Devin

**Reviewer:** independent completeness review (session devin-95f360757b0143a6b8348631e6d79d5e)
**Scope:** `hoangtien07/enterprise-work-control-plane` @ `main` (kernel) + `hoangtien07/ewcp-product` @ `ewcp/main` (product shell)
**Method:** đọc toàn bộ `src/ewcp/api/`, kernel (`models.py`, `run.py`, `evidence.py`, `gateway.py`), hai outcome pack, toàn bộ `frontend/src/ewcp/`, extension mount, và chạy e2e thật trên kernel demo (dossier ask-back → approve → seal → `/verify` PASS; tamper file → `/verify` FAIL đúng file).
**Quy ước:** works-e2e = đã verify chạy được đầu-cuối trong code/test hoặc tay; partial = chạy được nhưng hổng có hậu quả demo-visible; claimed-not-wired = doc/spec nói có, code không nối.

---

## 0. Verdict một câu

Kernel là một execution layer **thật, có răng** — ask-back chain, HMAC seal, verify-by-them đều chạy được e2e (tôi tự chạy). Nhưng **product surface còn là demo shell**: golden path chỉ trọn vẹn trong happy-path dev-mode; vượt ra ngoài là chuỗi dead-end (không entry point, nút verify chết trong auth-mode, nhãn tiếng Anh trái AC5, nhãn "CSV/XLSX" nhưng chỉ đọc CSV, không có kênh giao hàng nào). Đây là sản phẩm "2 lane + verify" đã chứng minh được claim kỹ thuật, chưa chứng minh được claim *product*.

---

## 1. Surface inventory — EWCP hôm nay có gì

### 1a. Kernel API (`src/ewcp/api/app.py`, static UI `src/ewcp/api/static/index.html`)

| # | Surface | Trạng thái | Bằng chứng |
|---|---------|-----------|------------|
| 1 | Static demo UI `GET /` (tiếng Việt, intake + ask-back + approval + verify card) | works-e2e | `app.py` mount static; tôi boot uvicorn, `GET /` → 200; UI có nhãn VN đầy đủ cho approval ("Duyệt & niêm phong"/"Từ chối"/"Yêu cầu sửa") |
| 2 | `POST /tasks` — intent intake, LLM router (Gemini) + keyword fallback, ask-back `missing_input`/`option_choice`/`anomaly_confirm` | works-e2e | `app.py` POST /tasks; `src/ewcp/runtime/router.py`; tôi POST dossier intent thiếu file → `awaiting_input` + câu hỏi VN đúng |
| 3 | `POST /tasks/{id}/inputs` — nộp file bù → resume pipeline | works-e2e | `app.py` ~inputs handler; spec AC có test |
| 4 | `GET /tasks/{thread_id}` — thread view | works-e2e (API), **unused**: không UI nào gọi | `app.py`; `frontend/src/ewcp/api.ts` không export hàm tương ứng |
| 5 | `POST /outcomes/invoice_recon/run` — chạy recon trực tiếp, bypass router | works-e2e | `app.py`; dùng bởi e2e tests |
| 6 | *(absent)* `POST /outcomes/dossier_check/run` — dossier chỉ đi qua `/tasks` | **absent** | `app.py` chỉ đăng ký invoice_recon; dossier không có endpoint riêng — asymmetry nhỏ nhưng vô lý |
| 7 | `GET /workruns` — list runs theo tenant | works-e2e | `app.py` |
| 8 | `GET /workruns/{id}` — run view `{status, step_label, counts, pending_questions, error}` | works-e2e | `app.py` `_run_view`; **không có timestamp/created_at nào** — run list không biết run nào mới hơn trừ thứ tự insert |
| 9 | `POST /workruns/{id}/decisions` — trả lời ask-back + approve/reject/request_changes | works-e2e | tôi POST `{"decided_by":"reviewer","answer":"approve"}` → status `verified` + manifest_hash |
| 10 | `GET /workruns/{id}/manifest` — VerificationManifest JSON | works-e2e | `src/ewcp/kernel/evidence.py` |
| 11 | `GET /workruns/{id}/deliverables/{did}` — tải artifact | works-e2e | tải được dossier-xlsx/json/md thật |
| 12 | `GET /workruns/{id}/outcome` — structured result cho studio card | works-e2e | `app.py` + contract tests |
| 13 | `GET /workruns/{id}/evidence` — export evidence.json | works-e2e | tải được JSON có manifest+deliverables+sha |
| 14 | `POST /verify` — public verify (no auth), per-artifact sha check | works-e2e | PASS với file nguyên; FAIL + flag đúng file khi đổi 1 byte |
| 15 | `DELETE /workruns/{id}` — retention delete | works-e2e (theo code + tests) | `app.py` |
| 16 | `GET /workruns/{id}/receipt` hoặc audit trail endpoint | **absent** | kernel có receipt events nội bộ (`run.py`) nhưng API không expose; chỉ last error lộ ra |
| 17 | Cancel/abort run đang chạy | **absent** | `TaskStatus.CANCELLED` tồn tại trong `models.py` nhưng không endpoint nào set; không ai huỷ được run kẹt |
| 18 | `awaiting_approval` state | **claimed-not-wired** | enum + `_STEP_LABELS` có, không code path nào transition vào (`models.py:33`, grep toàn repo = 0 setter) |
| 19 | Tenant auth `X-Api-Key` / `EWCP_TENANT_KEYS`, `EWCP_REQUIRE_AUTH`, rate-limit | works-e2e | `app.py` auth middleware; `EWCP_REQUIRE_AUTH=1` thiếu `EWCP_SEAL_KEY` → refuse boot |
| 20 | Quarantine + reconcile-on-boot cho run chết giữa chừng | works-e2e | `run.py` `reconcile_interrupted`; tests cover |
| 21 | LLM spend tracking (SpendEntry) | persisted-not-exposed | store ghi, không endpoint/UI đọc — hóa đơn token vô hình với người vận hành |
| 22 | Email file-ingest (spec M-1: "kênh file-ingest chính") | **claimed-not-wired** | `docs/NEXT.md` + `DEVELOPMENT_STRATEGY.md` nói email là kênh chính; `rg "email\|smtp\|imap\|zalo\|notify" src/` = 0 kết quả code |
| 23 | Zalo Bot DM deliverer | **claimed-not-wired** | cùng trên; 0 code |
| 24 | CLI `ewcp run` | works-e2e | `src/ewcp/cli.py` |

### 1b. Product shell (`ewcp-product`, branch `ewcp/main`)

| # | Surface | Trạng thái | Bằng chứng |
|---|---------|-----------|------------|
| 25 | Extension mount `ewcp_packs` — ASGITransport in-process, `/api/ewcp/*` → kernel | works-e2e | `extensions/ewcp-packs/ewcp_packs/plugin.py`, `__init__.py` `install()`; header allowlist `{content-type, accept, x-ewcp-api-key}`; timeout 120s |
| 26 | `/ewcp` workbench — creds strip (API key + tenant + Người duyệt), intent textarea, 3 file slots | works-e2e | `frontend/src/app/ewcp/page.tsx`, `components/task-thread.tsx`; apiKey chỉ memory (đúng rule repo) |
| 27 | Ask-back render — clarify banner, option cards, file-slot nộp bù | works-e2e | `task-thread.tsx`, polling 2s |
| 28 | DecisionCard approval — 3 nút | partial: **label tiếng Anh thô** (`approve`/`reject`/`request_changes`) — vi phạm AC5 "mọi nhãn tiếng Việt" của chính spec `docs/specs/002-demo-request-agent.md` | `components/decision-card.tsx` render `opt` nguyên bản; kernel UI static thì đã dịch — pane regress so với kernel |
| 29 | Status pill | partial: hiển thị raw enum `candidate_complete`/`awaiting_input` (VN `step_label` có nhưng pill vẫn English) | `task-list.tsx`, `task-thread.tsx` |
| 30 | StudioCard — recon exceptions + dossier checklist, read-only | works-e2e | `components/studio-card.tsx`; nhưng không drill vào source doc (xem #44) |
| 31 | ManifestCard — seal badge, checks, link `/ewcp/verify?run=` | works-e2e | `components/manifest-card.tsx` |
| 32 | `/ewcp/verify` — upload evidence+artifacts → PASS/FAIL từng artifact | partial: **auth dead-end** — trang đọc `apiKey` từ sessionStorage `CREDS_KEY`, nhưng main page chỉ persist `{tenant, decidedBy}` → apiKey luôn `""` → "Tải evidence export" 401 trong auth-mode; **và không có ô nhập key trên trang** | `app/ewcp/verify/page.tsx`; `page.tsx` persistence chỉ ghi 2 field |
| 33 | History rail `TaskList` | works-e2e | `components/task-list.tsx`; không sort/filter/date (vì API không trả timestamp) |
| 34 | LAST_RUN restore qua sessionStorage | works-e2e | `page.tsx` |
| 35 | UnverifiedBadge / VerifiedSealBadge | **claimed-not-wired (đúng nghĩa nguy hiểm)** | component tồn tại (`components/unverified-badge.tsx`) nhưng chỉ render **một strip tĩnh** ở đáy `/ewcp`; không gắn vào artifact chrome thật của lane khám phá (upstream chat). Claim "exploratory lane carries UNVERIFIED badge" hiện chỉ là prop diễn |
| 36 | Entry point → `/ewcp` | **absent** | `UPSTREAM_TOUCH.md`: 0/8 file upstream sửa; không nav/menu/link nào trong product dẫn tới `/ewcp` — user phải gõ URL tay |
| 37 | Lane khám phá (upstream chat) | works-e2e *như stock deer-flow*, nhưng zero EWCP chrome | không file upstream nào đụng |
| 38 | Frontend tests cho EWCP | stub | duy nhất `frontend/tests/unit/ewcp/api.test.ts` (mock fetch, không render/e2e); không Playwright/rstest nào cho 6 component |
| 39 | Evidence bundle one-shot (zip gồm evidence.json + tất cả artifacts) | **absent** | verifier phải tự thu thập từng file rồi re-upload — friction lớn cho "verify-by-them" |
| 40 | Public verify permalink (người ngoài mở link xem manifest) | **absent** | `/verify` bắt buộc upload lại; không `GET /verify/{hash}` read-only |

### 1c. Deployment / ops

| # | Surface | Trạng thái | Bằng chứng |
|---|---------|-----------|------------|
| 41 | Public demo `ewcp-demo.fly.dev` | **down at review time** | `fly.toml` có `app="ewcp-demo"`; `dig` trả NXDOMAIN (2026-10-05) — public demo hiện không tồn tại |
| 42 | Deploy secrets trong `fly.toml [env]` | works nhưng plaintext | tenant key `ewcp-demo-7f3a` nằm trần trong `[env]` — có comment "demo-grade", nhưng bất kỳ ai đọc repo đều có key của demo deploy |
| 43 | Product deploy (`make up` docker) | config tồn tại, không có public instance | docker-compose stock deer-flow; EWCP prod deploy chưa thấy instance |

### 1d. Ingest/pipeline internals có hậu quả demo

| # | Surface | Trạng thái | Bằng chứng |
|---|---------|-----------|------------|
| 44 | Books parser | partial: FileSlot ghi "Sổ kế toán (CSV/XLSX)" nhưng `parse_books_csv` **chỉ parse CSV** (alias cho MISA export) | `outcomes/invoice_recon/ingest/books.py` vs `task-thread.tsx` label — demo trap: user upload .xlsx thật → fail/quarantine |
| 45 | Input-doc preview (mở lại hóa đơn/chứng từ gốc từ exception row) | **absent** | không endpoint serve input file; traceability là hash claim, không phải link navigable |
| 46 | Pipeline chạy synchronous trong POST + pane proxy timeout 120s | works-e2e nhưng fragile | `plugin.py` `timeout=120.0`; zip lớn → pane 504 trong khi kernel vẫn chạy → user thấy "lỗi" dù run thật tiếp tục (recover qua history rail, nhưng đã mất trust) |
| 47 | Progress giữa run | stub | `step_label` chỉ map theo *status* coarse (`Đang xử lý…`), không per-step; không SSE |
| 48 | `decided_by` = free-text | works-e2e nhưng **identity theater** | `app.py` nhận `decided_by: str` nguyên văn; ai cũng gõ tên bất kỳ → "approval binding" chỉ mạnh ngang quyền sở hữu API key, chưa bind identity thật |
| 49 | Receipt/audit-trail UI | **absent** | (xem #16) |

---

## 2. Gap table vs Devin

Grade: absent / stub / functional / comparable / better. Devin-side quan sát trực tiếp từ platform đang chạy session này.

| Devin surface | Devin có | EWCP | Grade | Evidence |
|---|---|---|---|---|
| **Task intake** | chat box + attachment + repo scope + playbook + API + Slack/Teams/Linear/Jira trigger + automation/schedule + voice | textarea VN + 3 file slot + `POST /tasks` | **functional (hẹp)** | `app.py` `/tasks`; `task-thread.tsx`. Thiếu: mọi kênh ngoài web, scheduled intake, multi-outcome routing chỉ 2 pack |
| **Work visibility** | stream tool-call sống, plan/todo hiển thị, shell/browser/file pane, recording | status pill + `step_label` + `counts` + last-error | **stub** | `_run_view` (`app.py`); pipeline là blackbox giữa submit và result. Devin cho nhìn *quá trình*; EWCP chỉ cho nhìn *trạng thái* |
| **Artifact preview** | inline diff, file preview, screenshot/video, browser preview app đang chạy | download link + StudioCard (JSON render có cấu trúc) | **stub→functional** | `studio-card.tsx` render tốt outcome riêng (điểm cộng domain), nhưng không preview xlsx/pdf/input-doc |
| **Interruption/recovery** | interrupt mid-run, steer, queue message, sleep/wake, session persist, VM snapshot/reconcile | ask-back pause/resume + reconcile-on-boot + run persist | **partial** | `run.py` resume/reconcile; **không cancel** (#17), không steer mid-run, POST sync chặn UI (#46) |
| **Approvals** | không có governed approval first-class (human steer live; MCP/secret approval prompts) | decision card + `decided_by` bound trong seal | **better (về concept) — nhưng cái răng chưa thật** | `evidence.py` seal nhét `decided_by`+`answer` vào manifest — differentiator thật; nhưng approver là free-text (#48) nên "binding" ở mức claim |
| **Evidence/audit** | full event stream (`devin_session_events`), worklog, PR trail | manifest + sha + HMAC + `/verify` public — proof end-state **mạnh hơn Devin**; còn audit *quá trình* (receipt, decision log, spend) **kém hơn Devin** | **mixed: better trên outcome-proof, stub trên process-audit** | `evidence.py`, `/verify` (chạy thật); vs #16/#21 không expose |
| **Org features** (users/roles/IdP, secrets UI, integrations, knowledge, billing tags, network policy) | đầy đủ | chỉ env `EWCP_TENANT_KEYS` map + apiKey memory | **absent** | `app.py` auth; không role, không user object, không secrets UI |
| **Delivery channels** | webapp + Slack + Teams + email + PR + API | web only | **stub** | spec nói email là kênh ingest chính (#22) → 0 code; run `awaiting_input` chờ im lặng, không notify |
| **Multi-work / queue** | child sessions, workflow fanout, boards | nhiều run song song được, nhưng UI single-run, không queue/priority | **partial** | `task-list.tsx` chỉ là history rail |
| **On-prem / data residency** | SaaS (+ outpost BYOB enterprise) | single-process sqlite, chạy được hoàn toàn trong môi trường khách | **better (cho segment VN)** | `AGENTS.md` constraint; `fly.toml` + docker-compose — đúng chiến lược, và là thứ Devin không bán được cho khách quản chế |
| **Verify-by-them** | không có đối trọng | `/verify` public + seal | **better — là differentiator** | đã chạy e2e |

**Điểm trung thực:** EWCP không thua Devin ở mọi mặt — nó thắng ở *verify-by-them* và *approval-seal*, hai thứ Devin không có. Thua ở *visibility quá trình*, *kênh giao hàng*, *org surface* — ba thứ khiến demo "product" chứ không phải demo "kernel".

---

## 3. Golden path 10 phút — các điểm gãy niềm tin (mental walk trên `/ewcp` dev-mode)

Giả sử kế toán trưởng mở product lần đầu:

1. **Phút 0 — không vào được.** Mở app → thấy upstream deer-flow chat. Không có nút/menu nào tới `/ewcp` (#36). *Trust-break đầu tiên: phải được kể URL.* [code: `UPSTREAM_TOUCH.md` 0/8]
2. **Phút 1 — jargon.** Creds strip hỏi "API key tenant / Tenant / Người duyệt". User business không biết điền gì; placeholder nói "để trống = dev mode" — được, nhưng từ "tenant", "apiKey", `workrun_id` hiện khắp UI. Chấp nhận được cho demo nội bộ, gãy cho demo khách. [suy luận mức độ gãy]
3. **Phút 2 — intake chạy tốt.** Gõ "đối soát hóa đơn tháng 9" thiếu file → router keyword/LLM → `awaiting_input` + câu hỏi VN đúng slot. Đây là đoạn demo mạnh nhất. [đã chạy thật]
4. **Phút 3 — trap đầu tiên.** Slot ghi "Sổ kế toán (CSV/XLSX)". User quăng file `.xlsx` MISA thật → parser chỉ đọc CSV → ingest error/quarantine. *Demo die ngay tại input nếu không chuẩn bị CSV.* (#44)
5. **Phút 4 — sync hang.** POST `/tasks` chạy pipeline synchronous; zip lớn quá 120s → pane proxy timeout → UI hiện lỗi trong khi kernel vẫn chạy xong. Không có progress chi tiết ("Đang xử lý…"). (#46, #47)
6. **Phút 5 — approval card tiếng Anh.** Lúc quyết định niêm phong — *money moment của cả pitch* — 3 nút hiện `approve` / `reject` / `request_changes` thô, status pill `candidate_complete`. Trái AC5 của chính spec. Kernel static UI đã dịch đúng → pane regress. (#28, #29)
7. **Phút 6 — "Người duyệt" là ô text.** User gõ "sếp" cũng được — seal ghi `decided_by:"sếp"`. Nếu khách biết về security hỏi "ai xác thực đó là sếp?" → câu trả lời hiện tại: không ai. (#48)
8. **Phút 7 — deliverables tải được.** xlsx/json/md download OK. Nhưng không preview trong browser; exception row không click ngược được về chứng từ gốc (#45). Với pitch "traceability" — chỉ là hash text, chưa là trải nghiệm.
9. **Phút 8 — verify demo bằng tay.** ManifestCard link sang `/ewcp/verify?run=` — trang này **không có ô nhập key**, apiKey persist không gồm key → nút "Tải evidence export" 401 trong auth-mode; dev-mode thì phải tự tải từng artifact rồi re-upload (không bundle). FAIL khi tamper hoạt động đúng — nhưng đường tới đó lắp ghép. (#32, #39)
10. **Phút 9–10 — kết thúc mở.** Run `verified` rồi… không có next step: không "gửi evidence cho auditor", không permalink public, không notify. Và nếu deploy fly hiện tại: `ewcp-demo.fly.dev` **đang NXDOMAIN** — link public gửi khách là link chết. (#41)

**Golden path thật:** phút 2–7 đẹp; phút 0, 3(nếu xlsx), 5–6, 8 gãy. Tổng: demo được cho người kiên nhẫn theo script, chưa demo được cho khách lần đầu tự đi.

---

## 4. Top 10 completeness gaps — xếp theo demo impact

Effort: 1 session ≈ 1–2 engineer-week throughput.

| # | Gap | Demo impact | Effort (session) |
|---|-----|-------------|------------------|
| 1 | **Không entry point → `/ewcp`** — 0 upstream touch; user phải gõ URL | Demo bắt đầu bằng "mở app lên" → ngay lập tức cần giải thích | **0.1** (1 link trong nav/home — chấp nhận 1 upstream touch có chủ đích, hoặc redirect) |
| 2 | **Approval + status label tiếng Anh** trên pane (trái AC5; kernel UI đã đúng) | Money moment của pitch hiển thị `approve`/`reject` — trust-break trực tiếp với user VN | **0.1** (map label trong `decision-card.tsx`/`task-list.tsx`) |
| 3 | **Verify page auth dead-end** — không ô nhập key, "Tải evidence" 401 trong auth-mode | Tính năng kill-shot (verify-by-them) bị lỗi đúng lúc demo cho auditor | **0.3** (key input + persist key đúng chỗ, hoặc signed evidence token) |
| 4 | **`decided_by` free-text** — seal bind identity tự khai | Câu hỏi đầu tiên của bất kỳ CISO/kiểm toán nào | **0.5–1** (key→identity roster per tenant; IdP thật thì multi-session) |
| 5 | **Sync POST + 120s proxy timeout, không progress** | Zip thật của khách → pane 504 giữa demo | **0.5–1** (async submit → 202 + poll; hoặc SSE step events từ pipeline) |
| 6 | **UNVERIFIED badge là prop diễn** — không gắn lên artifact lane khám phá thật | Technical reviewer inspect sẽ thấy "2 lanes" claim chỉ có 1 lane có chrome | **1** (cần artifact-chrome hook vào upstream hoặc chấp nhận upstream touch) |
| 7 | **Nhãn XLSX nhưng parser CSV-only** | Upload file MISA thật → fail ngay input | **0.25** (hoặc thêm xlsx parse — openpyxl đã là dep cho output; hoặc sửa label) |
| 8 | **Không kênh giao hàng/notify** — spec nói email là kênh ingest chính, code = 0 | Run chờ input im lặng; "deliverer" không tồn tại → demo chỉ là web app | **1** (email ingest+deliverer tối thiểu); Zalo spike thêm ~1 |
| 9 | **Không permalink/bundle evidence** — auditor phải xin từng file + re-upload | "verify-by-them" thực tế nghĩa là "gửi zip qua email" — friction hạ thấp differentiator | **0.5** (`GET /workruns/{id}/evidence.zip` one-shot + `GET /verify/{hash}` read-only view) |
| 10 | **Không audit-trail/receipt UI** — receipt event tồn tại nội bộ, không expose | Product bán "evidence" nhưng không cho xem "hệ thống đã làm gì" — đúng câu chuyện đang bán | **0.5** (`GET /workruns/{id}/receipt` + timeline đơn giản) |

**Ngoài top-10 (nêu để không bị mất):** public demo `ewcp-demo.fly.dev` đang down (0.2 session redeploy + giữ sống); retention xoá manifest sau 7d trên fly (verify sau hạn → FAIL khó hiểu); `awaiting_approval` enum chết; `GET /tasks/{thread_id}` API không ai dùng; clarify response không có nút "chuyển sang lane khám phá" (dead-end thay vì route); dossier pack không đọc `.docx`/`.xlsx` source (chỉ txt/pdf/xml — `dossier_check` ingest); không idempotency key trên `POST /tasks` (double-submit → 2 run — UI disable nút nên minor); không e2e frontend test; PDF chỉ đọc text-layer (scan → ingest error, không OCR); history rail không ngày tháng (API không trả timestamp).

---

## 5. Nói thẳng phần tốt (để không thành one-sided)

- **Kernel không phải toy.** 204 tests pass; ask-back chain, seal, verify-by-them, quarantine, reconcile-on-boot, tenant isolation, upload cap — tôi chạy e2e được hết. Phần "governed" là thật, hiếm ở stage này.
- **Contract discipline tốt** — `counts`/`verdict` wire shapes có contract test pin; vendor-fork boxed (0 upstream touch, `UPSTREAM_TOUCH.md` honest về nó — chính file này ghi rõ entry-point absent là *quyết định*, không phải quên).
- **Differentiator có răng thật** — `/verify` FAIL đúng file khi tamper (tôi đổi 1 byte → FAIL + flag đúng artifact). Devin không có gì tương đương.
- **Chiến lược hai-lane đúng** về mặt khái niệm — governed có seal, exploratory không promote. Vấn đề chỉ là lane exploratory chưa thật sự mang badge (#35).

## 6. Kết luận

**Completeness score theo tôi chấm:** kernel ~70% của cái nó claim làm (thiếu audit surface, cancel, thật sự multi-outcome); product shell ~35% của cái pitch "Devin for business" cần (thiếu entry point, channels, org surface, in-app verify trọn vẹn). Khoảng cách lớn nhất không nằm ở engine — nằm ở **mọi thứ quanh engine mà một business user nhìn thấy trước**: vào app, nhận kết quả, tin người duyệt, gửi bằng chứng đi.

Fix theo thứ tự top-10: items 1–4 tổng ~1 session mà thay đổi hẳn cảm giác "đây là product hay là demo script". Items 5–10 quyết định nó sống được với file thật của khách hay chỉ sống với fixture.

*Phương pháp: mọi claim về code cite đường dẫn; [suy luận] chỉ dùng ở đánh giá mức độ trust-break chủ quan. E2E verify chạy tay trên kernel demo port 8090 (uvicorn `app.main`), dossier zip từ `fixtures/recon/real_anonymized`, tamper test bằng đổi byte trong `dossier_result.json`.*
