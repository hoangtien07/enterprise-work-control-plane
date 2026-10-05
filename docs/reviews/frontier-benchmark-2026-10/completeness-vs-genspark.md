# EWCP vs Genspark — đánh giá độ hoàn thiện sản phẩm

**Reviewer**: Devin session `devin-a2673f5341f54c1daf5d8f74ff3c6da8` (independent completeness review, giao bởi parent session devin-80566fd29ad04a9c9fdb2d34e4462141), ngày 2026-10-05.
**Phạm vi verify**: `~/repos/enterprise-work-control-plane` (branch `main` @ `0b10a10`) + `~/repos/ewcp-product` (branch `ewcp/main` @ `90176d36`). Mọi claim "works-e2e" dưới đây đều đã được chạy thật trong session này trừ khi ghi "code-verified" (đọc code, không chạy) hoặc gắn nhãn suy luận.

---

## 0. Verdict

**EWCP không chơi cùng môn thể thao với Genspark — và repo của founder đã tự nói điều đó** (`docs/reviews/competitive-council-2026-10/02-competitive-map.md`: Genspark = consumer/prosumer SaaS, cloud-only, no audit trail; wedge của EWCP = sealed evidence + deploy-in-customer-infra + VN domain packs). So từng surface thì EWCP thua gần như toàn bộ — vì EWCP hôm nay là **kernel + pane demo**, không phải product. Nhưng đúng một surface EWCP hơn hẳn — verify-by-them với HMAC seal — là thứ Genspark về cấu trúc không thể có (artifact LLM-generate không seal được). Câu hỏi chiến lược đúng không phải "EWCP thiếu gì so với Genspark" mà là "EWCP cần mượn bao nhiêu chrome của Genspark cho wedge governed-outcome". Câu trả lời của tôi: cần ở tầng workspace UX (đường vào, onboarding, permalink, cost chip, governed-override grid); **không** cần 15 studio sáng tạo.

Điều đã verify được trong session này (không chỉ đọc code): boot kernel → `POST /tasks` "đối soát hóa đơn tháng 9/2025" + `inv.zip` + `books.csv` → LLM router route đúng `invoice_recon` (`router_via=llm` trong `var/ewcp/runs.db`) → run `candidate_complete` với 2 ask-back pending → trả lời `option_choice` + `anomaly_confirm` → approve → `verified` + `manifest_hash 4af272d7…` → download đủ 4 deliverables + evidence → `POST /verify` **PASS** → sửa 1 byte trong `reconciliation.xlsx` → verify lại **FAIL đúng file đó**. Tamper-evidence backbone hoạt động thật.

---

## 1. Surface inventory — EWCP thực tế có gì hôm nay

### 1a. Kernel (`enterprise-work-control-plane`, `src/ewcp/api/app.py` — 14 endpoints)

| Surface | Trạng thái | Bằng chứng |
|---|---|---|
| Intent intake `POST /tasks` (multipart: intent + files + tenant) | **works-e2e** | chạy live session này; `app.py:1061` |
| LLM router (Gemini `gemini-3.5-flash` qua `LLMGateway` + `BudgetGuard` $0.50/call) | **works-e2e** | `router_via=llm` trong sqlite cho intent đối soát; `router.py`, `llm_gateway.py` |
| Keyword fallback + clarify khi không match | **works-e2e** | "xin chào, bạn là ai" → `{"status":"clarify"}` live; intent dossier → `router_via=keyword` |
| Ask-back `missing_input` + resume qua `POST /tasks/{id}/inputs` | **works-e2e** | pending question `missing_input` quan sát live (dossier_check thiếu zip); `app.py:1208` |
| Ask-back `option_choice` / `anomaly_confirm` qua `POST /workruns/{id}/decisions` | **works-e2e** | trả lời cả hai loại live, run tiến tiếp; `app.py:813` |
| Approve → seal (HMAC manifest) | **works-e2e** | `verified` + manifest_hash trả về; `app.py` `_post_run_decisions` |
| `request_changes` → `awaiting_input` re-upload cùng workrun | **works-e2e** (code-verified) | `app.py:986-999` tạo `missing_input` mới |
| Re-run loại trừ "bỏ qua dòng lệch và chạy lại" | **works-e2e** (code-verified) | `app.py` exclusion path: re-run same workrun với `exclude_sources` context |
| Dossier "vẫn trình duyệt kèm cảnh báo" → disposition vào seal | **works-e2e** (code-verified) | `dossier_check/spec.py` `dossier_disposed` flag |
| Supersede stale pending decisions khi re-run | works-e2e (code-verified) | `app.py` `_post_run_decisions` supersede logic |
| `invoice_recon` pack — 4 deliverables (xlsx, exceptions md, json, ingest) | **works-e2e** | download đủ 4 file live; `outcomes/invoice_recon/pipeline.py` |
| `dossier_check` pack — 4 deliverables + verdict | **works-e2e** | awaiting_input + flow verify qua skill + code; `outcomes/dossier_check/` |
| `GET /workruns`, `GET /workruns/{id}` | works-e2e | `app.py:779,788` |
| `GET /workruns/{id}/deliverables/{did}` | works-e2e | `app.py:792` |
| `GET /workruns/{id}/manifest` | works-e2e | `app.py:1037` |
| `GET /workruns/{id}/evidence` | works-e2e | `app.py:1348` |
| `GET /workruns/{id}/outcome` (result cho studio pane) | works-e2e (code-verified) | `app.py:1312`, bounded theo declared deliverables |
| `POST /verify` public (không auth) | **works-e2e** | PASS + tamper FAIL live; `app.py:1376` |
| `DELETE /workruns/{id}` (retention) | works-e2e (code-verified) | `app.py:1046`; **UI không expose** |
| Tenant auth `X-Api-Key` → tenant, IDOR closed | works-e2e (code-verified) | `EWCP_TENANT_KEYS`, `EWCP_REQUIRE_AUTH=1` refuse boot khi thiếu keys/`EWCP_SEAL_KEY` |
| Rate limit (slowapi), upload caps (50MB/10MB/1000 entries), reconcile-on-boot, retention sweep | works-e2e (code-verified) | `app.py`, `persistence.py` |
| Standalone demo UI `GET /` (`static/index.html`) | **works-e2e** | booted :8080, thread UI + verify card; `app.py:259` |
| Spend ledger (sqlite `ledger` table, `SpendEntry`) | **partial** | persisted nhưng **không có endpoint, không UI** — `persistence.py` `save_spend/load_ledger` |
| Run permalink / share URL | **absent** | không có route/token chia sẻ run |
| Cancel run (riêng, không phải delete) | **absent** ở UI; DELETE tồn tại | — |
| SSE/streaming tiến trình run | **absent** (spec loại trừ) | `docs/specs/002-demo-request-agent.md` KHÔNG-LÀM |
| Multi-user RBAC | **absent** (spec loại trừ) | decided_by là free-text |
| Clarify path persist | **absent** — stateless | `POST /tasks` trả clarify question nhưng không tạo run/thread; refresh mất |

### 1b. Product shell (`ewcp-product`, branch `ewcp/main`)

| Surface | Trạng thái | Bằng chứng |
|---|---|---|
| Extension `ewcp_packs` mount kernel in-process (`/api/ewcp/*`) | **works-e2e** | `GET /api/ewcp/_status` → `{"kernel_loaded":true}`, `workruns` → 200 live session này; `extensions/ewcp-packs/ewcp_packs/plugin.py` |
| Pane `/ewcp` (`frontend/src/app/ewcp/page.tsx`) | **partial** | render được (contract tests + merged PRs), nhưng **route orphan — không link nào trong app dẫn tới `/ewcp`** (grep toàn frontend: 0 reference ngoài `src/ewcp/` và `app/ewcp/`). Public route nằm ngoài `(auth)`/`workspace` layout |
| Pane `/ewcp/verify` (`?run=` param) | works-e2e (code-verified) | `app/ewcp/verify/page.tsx`, `verify-view.tsx` |
| `TaskList` history rail + restore `sessionStorage:ewcp_last_run` | works-e2e (code-verified) | `task-list.tsx`, `page.tsx` |
| `DecisionCard` ask-backs | **partial — có wart** | `task-thread.tsx` render approval card khi `candidate_complete` kể cả còn `pending_questions` → click approve được **409 "unanswered questions"** (standalone `index.html` ẩn approval đúng cách) |
| `StudioCard` (ReconStudio/DossierStudio) | **partial — read-only** | `studio-card.tsx`: chỉ render exception list / verdict + checklist. Không phải studio tương tác |
| `ManifestCard` | works-e2e (code-verified) | `manifest-card.tsx` |
| `UnverifiedBadge` trên exploratory artifacts | **claimed-not-wired** | component tồn tại nhưng chỉ render **static** trong section "Lane khám phá" của `/ewcp`; rule trong `docs/ewcp/PA_A_LAYOUT.md` ("any artifact surfaced from the exploratory lane carries UnverifiedBadge chrome") **chưa implement trên upstream chat artifacts**. `UPSTREAM_TOUCH.md`: 0/8 files touched |
| Exploratory lane = upstream deer-flow chat | works (upstream) | firewall đúng nghĩa kiến trúc: không promote endpoint — nhưng badge rule trên chỉ là chữ trên giấy |
| `DossierViewer` (pdf.js doc viewer) | **absent** | `frontend/src/ewcp/README.md` "Planned surfaces" — chưa build |
| `ReconGrid` (per-cell citation + user-override-wins) | **absent** | cùng README planned — chưa build |

**Ghi chú môi trường**: extension `ewcp_packs` được enable trong `config.yaml` nhưng package chưa cài vào `backend/.venv` trên box này → gateway crash `ExtensionLoadError` cho tới khi `uv pip install -e ../extensions/ewcp-packs`. Tức "cài extension" là bước thủ công ngoài blueprint — friction deploy [suy luận: snapshot chưa có bước này].

---

## 2. Gap table vs Genspark

Genspark facts (public): chat front door → Super Agent → studios (AI Slides, Sheets, Docs, Image, Video, Design, Code, Deep Research, Meeting Notes, Fact Check, AI Drive, Call for Me, Download Agent, AI Browser, AI Secretary, AI Pods); mixture-of-agents 80+ models auto-select; Free 100 credits/ngày, Plus $24.99/tháng, Pro $249.99, Team $30/seat [vendor claim + genspark.ai/helpcenter/*]; iteration UX: Select mode (click element → chat refine), Draw mode (markup → "Send N edits"), Edit mode manual, Save Point rollback, export PDF/PPTX/Google Slides, Make a Copy, Fact Check. 10M+ users [vendor claim].

| Surface | EWCP hôm nay | Genspark | Grade EWCP | So sánh fair? |
|---|---|---|---|---|
| Intent intake | Free-text VN + 3 file slot + creds strip thủ công; LLM router hoặc keyword | Một chat box; auto-route sang studio | **functional** | Fair ở UX chrome: EWCP là form kỹ thuật, không phải "front-door" |
| Studio spawning | "Studio" = `StudioCard` read-only trong thread; 2 outcome packs cố định | 15+ studio thật, mỗi cái một canvas | **stub** | Unfair về domain (EWCP cố ý chỉ 2 governed packs); **fair** về "artifact surface được spawn" — EWCP's là card tĩnh |
| Artifact quality & editability | xlsx/md/json tải về; không edit trong app | Live canvas + Select/Draw/Edit modes | **stub → absent** (edit) | Partially fair: deterministic xlsx không cần "edit canvas", nhưng user không có cách nào tương tác với kết quả trong app |
| Iteration loop | Re-run trên **input** qua option strings cố định; không free-text follow-up | Refine **output** bằng lời ("làm slide ngắn hơn") | **stub** | Fair — xem §3 |
| Sharing/export | Download file + `evidence.json` + `/verify` (khi self-host có URL) | Share link, export PDF/PPTX/GSlides, Make a Copy | **functional** cho niche | Mixed: export chuẩn consumer thua; verify-by-them thắng |
| Onboarding | **Không có**: không sample data, không empty-state guide, không hosted instance | Free tier, gõ prompt chạy ngay | **absent** | Fair — đây là chrome thuần túy |
| Cost transparency | Ledger sqlite tồn tại; không endpoint/UI | Credit counter, Standard 0.5× / Ultra 1.0×, quota rõ | **absent** | Fair |
| Trust/verification | HMAC seal + public `/verify` + tamper-evidence | Không có | **better** | — sân của EWCP |
| Deploy/data residency | Self-host in-process extension; data ở customer infra | Cloud-only SaaS | **better** cho segment | Unfair nếu chấm UX; fair cho positioning |
| Model breadth | 1 LLM call (router) + budget cap | 80+ models mixture-of-agents | không chấm | Unfair — khác scope hoàn toàn |

---

## 3. Câu hỏi iteration — trả lời thẳng

**Genspark**: "làm slide ngắn hơn" → artifact biến đổi trên chính output (Select mode: click element → attach vào chat → mô tả thay đổi; Save Point cho rollback).

**EWCP**: iteration = **sửa input data rồi re-run cùng workrun**, qua tập option strings cố định: "sửa sổ rồi chạy lại" (→ `awaiting_input` + `missing_input` cho books.csv mới), "bỏ qua dòng lệch và chạy lại" (→ exclusion re-run), "bổ sung chứng từ rồi chạy lại", "vẫn trình duyệt kèm cảnh báo" (→ `dossier_disposed` vào seal), `request_changes` (→ re-upload zip/csv). VERIFIED là terminal — không re-run nữa (code-verified: `models.py` TERMINAL_STATUSES + `app.py` decision handlers).

**Chấm trung thực: iteration loop = functional-but-narrow (stub theo thang Genspark).**

Hai điểm cần tách:

1. **Khác biệt này có chủ đích, và một phần là đúng.** Governed outcome cần determinism + tamper-evidence: "refine `recon.xlsx` bằng lời" sẽ phá seal semantics (output không còn là deterministic function của input đã declare). So sánh 1-1 với slide-refine là unfair.
2. **Nhưng gap thật vẫn tồn tại**: người dùng business cần "iteration trên verdict/exceptions" — ví dụ đánh dấu một dòng lệch là false-positive và cho hệ thống ghi override **có kiểm soát** (vẫn vào evidence, vẫn sealed). Đó chính là `ReconGrid` (per-cell citation + user-override-wins) đã nằm trong `frontend/src/ewcp/README.md` "Planned surfaces" mà **chưa build**. Hiện tại user chỉ có thể sửa file nguồn — không thể ghi override trong pane. Đây là fair gap: Genspark cho edit artifact; EWCP cho sửa nguồn; cái EWCP thiếu là tầng giữa — governed override.

**Khuyến nghị**: đừng copy Select/Draw mode của Genspark. Build "governed override" (ReconGrid cell-level mark → re-run với overrides vào context → sealed manifest ghi cả overrides). Vừa giữ evidence contract, vừa cho user vòng lặp refinement thật. Ước lượng ~2-3 Devin sessions (xem §5 #4).

---

## 4. 10 phút đầu của một business user — so sánh

### Genspark (10 phút đầu, desk research)

Mở genspark.ai → sign-up free (100 credits/ngày) → gõ prompt vào chat box → Super Agent tự chọn studio → artifact render trong canvas trong ~1-2 phút → click element → "làm ngắn hơn" → export PPTX. Friction thật: credits chạy nhanh, artifact thỉnh thoảng "AI slop" — nhưng **không có trust break nào ở bước vào**; user thấy giá trị trước khi phải hiểu hệ thống.

### EWCP (10 phút đầu, pane `/ewcp` trên workbench — theo code + session này)

1. **Không có hosted instance** — user phải tự deploy gateway + kernel + frontend (stack deer-flow + extension). Gate lớn nhất; founder demo bằng localhost. [verified: boot thủ công session này]
2. **Không có đường vào** — `/ewcp` là orphan route: không nav link, không landing card, không deep-link từ chat. User phải biết sẵn URL. [verified: grep 0 reference]
3. **Creds strip thủ công** — `/ewcp` hỏi `X-Api-Key` + `Tenant` + `Decided by` ngay đầu trang. Business user không biết "tenant" là gì; dev mode chấp nhận mọi string → cảm giác "tự khai tên mình cho máy". Trust break sớm. [verified: `page.tsx` creds strip, `sessionStorage:ewcp_creds`]
4. **Không sample data** — phải có sẵn `invoices.zip` + `books.csv` đúng định dạng mới demo được. Không "thử với dữ liệu mẫu" button. [verified: không fixture nào trong frontend; fixtures nằm trong repo kernel cho test]
5. Ask-back flow chạy được — điểm sáng: câu hỏi tiếng Việt rõ, upload slot gắn đúng decision.
6. **Approval card wart** — pane hiển thị nút approve trong khi còn câu hỏi pending → click → 409. Trust break ở đúng khoảnh khắc "seal". [verified: `task-thread.tsx` `showApproval` logic]
7. Verified + manifest hash hiển thị → download xlsx → mở Excel. Deliverable là file thật — OK.
8. `/ewcp/verify` public page hoạt động — kill-shot của demo, nhưng chỉ khi người verify truy cập được instance (localhost của founder thì ai verify?).
9. **Clarify stateless** — gõ intent lạ → nhận câu hỏi clarify → refresh → mất. [verified: `POST /tasks` clarify không persist]
10. **Không permalink** — F5 mất context run hiện tại (chỉ restore `ewcp_last_run` — last run duy nhất). Không "share run này cho sếp".
11. **Không cost visibility** — LLM router đốt tiền thật nhưng user không thấy gì; ledger chôn trong sqlite.
12. Lỗi hiển thị dạng raw text/JSON trong pane (fetch error passthrough) [suy luận từ `api.ts` error handling].

**Kết luận 10 phút**: Genspark cho user thấy value trong phút 1. EWCP cho user thấy form kỹ thuật trong phút 1 — và chỉ chạy được nếu người demo đã đọc `docs/specs/002-demo-request-agent.md`. Demo hiện tại là **founder-demo, không phải self-serve demo**.

---

## 5. Top 10 gaps xếp theo demo impact

(1 Devin session ≈ 1-2 engineer-weeks throughput)

| # | Gap | Demo impact | Effort |
|---|---|---|---|
| 1 | `/ewcp` orphan — không đường vào (nav entry, landing state) | Không có cửa → demo = "gõ URL lạ" | ~0.2 session |
| 2 | Không sample data / "chạy thử với dữ liệu mẫu" | User không có zip+csv đúng format là kẹt | ~0.5 |
| 3 | Creds strip dev-mode lộ trong UI (api key + tenant + decided_by tự khai) | Trust break ngay fold đầu | ~0.5 (auth session thật hoặc hide sau settings) |
| 4 | Artifact read-only — thiếu governed override (ReconGrid cell-mark → re-run) | Câu hỏi "sửa được không" = không | ~2-3 sessions |
| 5 | Không permalink/thread persistence rõ (clarify stateless, F5 mất context) | Không share được run cho approver khác | ~0.5-1 |
| 6 | Approval-card race → 409 khi còn pending questions | Trust break ở đúng lúc seal | ~0.2 |
| 7 | Spend ledger không surface (endpoint + cost chip trên run) | Founder không chứng minh được "multi-provider tối ưu $" — một recorded constraint | ~0.5 |
| 8 | `UnverifiedBadge` chưa mount trên upstream artifacts — "exploratory firewall" chỉ trên giấy | Câu chuyện governed-vs-exploratory không thấy trong UI | ~1 (cần upstream-touch policy call) |
| 9 | `/verify` không reachable bên ngoài (localhost-only) → "verify-by-them" chưa demo được cho bên thứ ba | Kill-shot của pitch bị trói vào laptop founder | ~0.5 (deploy + domain, ngoài code) |
| 10 | Không onboarding narrative (empty state, intent gợi ý, "10 phút hiểu EWCP") | Self-serve = 0 | ~0.5 |

**Tổng ~6-7 Devin sessions** để đưa EWCP từ "founder-demo" lên "demo self-serve được cho business user" — và đó vẫn là governed-outcome demo, không phải "Genspark cho business".

---

## 6. Kết luận

- **EWCP không chơi cùng môn thể thao** — xác nhận bằng cả code lẫn doc của chính repo (`02-competitive-map.md`). Ai kỳ vọng "Genspark cho business workflows" sẽ thất vọng: không studio sáng tạo, không refine-by-chat, không hosted SaaS.
- **Nhưng trên sân governed-outcome, kernel đã đủ cứng để demo**: intent→route→ask-back→seal→verify→tamper-FAIL đã chạy e2e thật trong session này. Đó là thứ Genspark về cấu trúc không làm được.
- **Gap nghiêm trọng nhất không nằm ở engine mà ở vỏ**: đường vào, onboarding, permalink, cost chip, badge firewall chưa wire, governed-override grid chưa build. Toàn bộ nằm trong ~6-7 sessions — tức là fixable, không phải khác biệt chiến lược.
- **Cạm bẫy cần tránh**: copy Genspark theo nghĩa đen (nhiều studio, refine-by-chat artifact) sẽ phá determinism/seal contract — chính wedge của EWCP. Mượn chrome (UX affordances), không mượn mô hình artifact.
