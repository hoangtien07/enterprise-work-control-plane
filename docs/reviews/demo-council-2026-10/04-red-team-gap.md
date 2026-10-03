# Red-team report — vì sao demo đọc như "toy" và đường lên frontier

**Ngày:** 2026-10-03 · **Base đọc:** `devin/1791034226-request-agent` @ `2657881` (PR #15) · Đã chạy demo thật end-to-end trên máy (intent → ask-back → run → 2 câu hỏi ask-back → approve → seal → evidence → /verify tamper → FAIL đúng chỗ). 146 tests xanh.

**Verdict của founder đúng ở bản chất, nhưng chẩn đoán cần tách 2 lớp.** "Đơn giản" không nằm ở kernel (kernel thật sự chứa các khái niệm frontier: verify end-state, sealed evidence, fail-closed grant, ask-back typed). "Đơn giản" nằm ở **độ phủ nghiệp vụ (1 outcome), chiều sâu xử lý lỗi (hỏi người là chính, tự sửa gần như không), và UI (form + chat log, không phải workbench)**. Đây là 3 trụ cột tạo cảm giác "agent frontier" — và cả 3 đều không đòi fork platform.

---

## 1. Gap analysis — từng điểm cụ thể đọc như "toy"

### 1a. Độ phủ nghiệp vụ — hẹp tới mức router phải thừa nhận

- **1 outcome duy nhất** (`invoice_recon`). Registry có đúng 1 spec; router LLM được prompt hardcode "Outcomes khả dụng: invoice_recon" (`src/ewcp/runtime/router.py:77`). Hỏi bất cứ việc gì khác → "Hiện hệ thống hỗ trợ: đối soát hóa đơn với sổ sách" — câu clarify chính là confession "tôi là một script đối soát có gắn LLM".
- **Domain hẹp trong chính outcome đó.** Recon chỉ 2 tier match: exact (MST+serial+số) và candidate (MST+tiền+ngày±3) — `match.py:69-168`. Không supplier master-data, không fuzzy-name match, không xử lý ngoại tệ — trong khi fixture thật của founder (`real_anonymized/`, batch Ningbo) chứa debit note USD/CNY, CI/PKL ngoại tệ, HAWB, tờ khai HQ. Classifier đã nhận 7 loại chứng từ (`classify.py`) nhưng chỉ 2 loại (VAT_INVOICE, DEBIT_NOTE) đi vào recon — phần còn lại chỉ bị đếm "skipped".
- **Data demo là 5 XML synthetic + 1 CSV.** Một kế toán trưởng thật mang tới 300–2000 hóa đơn đủ 4 schema (Bkav/VNPT/Viettel/MISA export) — parser hiện chỉ nhận 1 shape NĐ123-xấp-xỉ. `fixtures/recon/README.md` tự ghi: "format đúng của cổng thuế/TCT cần file thật" — tức chưa verify trên file thật.
- Đối chiếu frontier: demo agent nghiệp vụ giỏi (Manus-style task gallery, Devin session list, OpenHands demo set) luôn show **nhiều loại việc** trong 1 surface — không phải vì breadth = chất lượng, mà vì nó chứng minh *intake tổng quát* không phải form cứng. Founder nhìn đúng: "độ phủ" là thứ khán giả dùng để extrapolate.

### 1b. Error handling — "số lượng lỗi được fix" thực tế = 3 câu hỏi, còn lại là chết

Liệt kê thẳng những gì hệ thống **phục hồi được** vs **chết terminal**:

| Failure | Hành vi hiện tại | Frontier sẽ làm |
|---|---|---|
| Thiếu file đầu vào | ✅ AWAITING_INPUT + ask-back, resume đúng | đúng chuẩn |
| Dòng lệch/anomaly trong recon | ✅ option_choice + anomaly_confirm → re-run | đúng chuẩn, nhưng là *người* sửa, không phải agent |
| request_changes | ✅ re-upload → attempt #2 cùng thread | đúng chuẩn |
| Router LLM chết/hết budget | ✅ degrade keyword → clarify (egress fail-safe tốt) | đúng chuẩn |
| **1 XML hỏng trong zip 200 file** | ❌ `parse_invoice_xml` raise → cả run FAILED terminal (`pipeline.py:90`) — không quarantine file lỗi, không partial result | quarantine + báo "3/200 file lỗi, đã xử lý 197" + hỏi cách xử lý phần lỗi |
| CSV sổ lỗi 1 dòng (date/row_id dup) | ❌ `BooksParseError` → run FAILED, terminal không retry được (Q3: FAILED sticky) | skip dòng lỗi + list vào exceptions + chạy tiếp |
| PDF scan không text-layer | ⚠️ vào `skipped` nhưng chỉ là con số — không đề xuất đường xử lý (OCR/ask-back "gửi file khác?") | escalate có hướng giải quyết |
| Run chết giữa chừng (kill -9) | ❌ run mãi `RUNNING` trong DB — `recover()` tồn tại nhưng không code path nào gọi cho run non-terminal | reconcile_on_boot đã nằm trong NEXT.md §3 nhưng chưa build |
| LLM call lỗi mạng | ❌ không retry, chỉ catch → fallback | retry + backoff |
| Task dài chạy | ❌ **không tồn tại** — request HTTP block tới khi pipeline xong (`run_in_threadpool` awaited). Không 202-persist-before-dispatch (ghi nợ kernel-council cluster 3) | async job + progress stream |

Tổng: **agent tự phục hồi được ~0 loại lỗi**. Mọi "recovery" đều là hỏi người. Frontier agent demo khác ở đúng chỗ này: viewer thấy agent *tự* retry/alternate-path/quarantine trước khi làm phiền người — self-correction visible in-stream. Founder nói "số lượng lỗi được fix" — hiện tại số đó là: 3 loại ask-back + 1 degrade. Còn lại = chết.

### 1c. UI — chat 1 cột vs workbench

`static/index.html` = 314 dòng, 1 cột 820px: login card + textarea + 2 file inputs + thread bubbles + verify card ở cuối. So với hình mẫu workbench của frontier agent (Devin session UI, OpenHands Agent Canvas, Manus replay — [đối chiếu public UIs]):

| Thành phần workbench | EWCP có? |
|---|---|
| Task queue / inbox (danh sách threads, filter theo status, badge "2 run chờ duyệt") | ❌ `/workruns` endpoint tồn tại nhưng **UI không bao giờ gọi** — không có list view |
| Persisted thread view | ❌ thread chỉ sống trong JS memory — **F5 là mất sạch** (sessionStorage chỉ giữ key+tên) |
| Plan/step timeline (ingest → recon → export → checks, step nào đang chạy) | ❌ chỉ status pill tổng quát (founder đã chốt summary-level — nhưng không có nơi nào drill xuống) |
| Artifact preview in-pane | ❌ deliverables = download links; không preview xlsx/exceptions, không recon-table view |
| Event stream / receipt (ExecutionReceipt events đã được persist!) | ❌ receipt có events dispatch/candidate/terminal/throw — **không UI nào đọc** |
| Parallel tasks | ❌ gửi 1 request/lần; không có khái niệm nhiều run cùng lúc trên màn hình |
| Decision inbox | ❌ câu hỏi chôn trong thread — không có "3 run đang chờ anh duyệt" |
| Cost/budget meter | ❌ SpendEntry ledger persist rồi nhưng không hiện |
| Kết quả thật vật lý (recon rows render ra bảng) | ❌ chỉ "N hóa đơn, M dòng sổ" + link tải |

Cú giết (`/verify` — tamper-evidence do người xem tự tay làm) bị chôn cuối trang, đòi tải evidence.json + tự sửa xlsx + upload lại 3 bước — friction giết chết wow-moment.

### 1d. Autonomy signals — đọc như batch script, không phải agent

- Toàn bộ công việc deterministic chạy **<2 giây** trong một HTTP request. Không retry, không self-correction của chính agent (mọi correction là người yêu cầu), không planning visible, không tool-use ngoài 1 LLM call router. Đây là *workflow có HITL* — mạnh, nhưng bán là "trợ lý nghiệp vụ" thì khán giả kỳ vọng thấy agency.
- Không long-running: spec AC6 tự giới hạn <3 phút — đúng cho wedge, nhưng cắt luôn tín hiệu "agent cày việc 20 phút rồi tự xong".
- Thứ khán gi��� *không thấy* dù nó tồn tại trong code: grant deny (prevention>proof), budget cap kicking, manifest seal reject khi check fail — **phần moat chưa từng được demo**. Investor xem demo không biết hệ thống này khác Zapier-bot ở đâu.

---

## 2. Kịch bản demo 5 phút "frontier-feel" — founder chạy được trước prospect/investor

Giả định đã build option (a) ở §3 (workbench UI + 3 outcome packs). Đánh dấu `[có sẵn]` phần chạy được ngay hôm nay; `[build]` phần phải làm.

Bối cảnh kể: **"cuối tháng của một forwarder"** — dùng đúng batch `real_anonymized/` (hóa đơn GTGT + debit note + CI/PKL + HAWB + tờ khai HQ + hồ sơ thanh toán). Domain này là của chính founder → tin được ngay.

| Giờ | Hành động trên màn hình | Nói gì | Trạng thái build |
|---|---|---|---|
| 0:00–0:30 | Mở workbench: sidebar trái = thread queue có badge "2 chờ duyệt", pane giữa = thread, pane phải = artifacts/evidence | "Đây là nơi kế toán giao việc — mỗi dòng là một việc đang chạy hoặc chờ quyết định" | [build] workbench |
| 0:30–1:30 | Gõ intent tự do: *"đối soát chứng từ tháng 9 cho lô Ningbo"* → step timeline tick từng bước: đọc 11 file → phân loại 7 loại chứng từ (hiện icon từng loại) → đối soát → 5 checks | "Nó tự biết đây là việc đối soát, tự đọc đủ loại chứng từ — kể cả file nó không dùng cũng báo lại, không bỏ rơi" | [build] step timeline + dossier view; ingest+classify [có sẵn] |
| 1:30–2:30 | **Beat error-handling:** zip cố tình có 1 file hỏng + thiếu sổ → agent quarantine file lỗi, chạy tiếp phần còn lại, hỏi: "3 dòng lệch sổ — giữ/bỏ qua/sửa sổ?" → chọn "bỏ qua và chạy lại" | "File hỏng không giết cả batch — nó cách ly, xử lý phần lành, rồi hỏi đúng chỗ cần con người" | [build] per-file quarantine (hiện 1 file lỗi = chết cả run) |
| 2:30–3:15 | **Beat breadth:** task thứ hai trong queue: *"kiểm tra hồ sơ thanh toán chi hộ lô hàng X"* → outcome `dossier_check`: đủ invoice+debit+CI+PKL+HAWB+tờ khai chưa, MST/HAWB khớp nhau giữa các chứng từ không → bảng completeness + 2 thiếu sót flagged | "Cùng hệ thống, nghiệp vụ khác — check bộ chứng từ chi hộ, việc kế toán forwarder làm tay mỗi lô" | [build] outcome pack #2 — rẻ vì classify.py đã nhận đủ doc types |
| 3:15–4:00 | Kéo xuống pane phải: preview reconciliation.xlsx render thành bảng trong trang, exceptions list click được tới dòng nguồn | "Kết quả mở xem ngay, không phải tin lời — mọi dòng truy về file gốc kèm hash" | [build] artifact preview |
| 4:00–5:00 | **Kill-shot:** approve → manifest card nổi (hash + người duyệt + checks xanh) → đưa prospect điện thoại mở /verify, up evidence.json + file xlsx đã sửa 1 ô → **FAIL, chỉ rõ digest nào lệch** | "Khách không cần tin chúng tôi — bằng chứng tự kiểm được. Sửa 1 ký tự cũng bị bắt" | [có sẵn] /verify — chỉ cần đưa lên mặt trên |

**Beat phụ nếu còn giờ (30s, moat-reveal):** mở "governance card" — show một action bị grant deny + budget ledger per run. Một câu: "phần mềm không thể tự ý làm gì ngoài quyền được cấp — quyền ở tầng dữ liệu, không phải câu prompt". Đây là thứ **không demo nào trên thị trường có** [đã verify qua dependency-council: sealed-evidence + per-run grant trống trên OSS] — và hiện demo không show nó.

---

## 3. Ba phương án tới đó

### (a) Giữ kernel + build workbench UI + 3–4 outcome packs — **khuyến nghị**

- **Effort (Devin sessions):** workbench UI (queue sidebar + step timeline + artifact preview + decision inbox + verify lên mặt trên + poll/SSE progress) ≈ **1.5–2**; outcome pack mỗi cái (spec + pipeline + golden-free validators + fixtures + tests) ≈ **1–1.5**. Lấy 3 packs khả thi sớm: `dossier_check` (completeness bộ chứng từ — classify.py đã có sẵn doc types), `bank_gl_recon` (đã nằm trong spec 002 như outcome #2, chờ data sao kê), `supplier_check`/`expense_pack` tùy data founder có → **tổng ≈ 5–7 sessions**.
- **Rủi ro:** thấp. Nghiệp vụ breadth phụ thuộc data thật từ founder (Q11 channel đã có) — rủi ro duy nhất là packs cạn ý tưởng validator; giải pháp: mỗi pack sinh ra kèm golden-free checks ngay từ spec (như spec 001 đã làm).
- **Được:** giữ nguyên moat + ontology; UI/UX là thứ tạo 80% cảm giác frontier; mỗi pack thêm bằng chứng "governed outcome tổng quát hóa được".
- **Mất:** chậm hơn fork về mặt "nhìn choáng" tuần đầu; UI custom cần frontend skill.

### (b) OSS agent-UI repo cho frontend, giữ kernel+API backend — khả thi, coi như chân (a)

- **Candidates (license đã tra):** **Chainlit** (Apache-2.0 — Python-native, mount được vào FastAPI, có Steps/TaskList/AskUserMessage/file elements: fit nhất stack này); **CopilotKit + AG-UI** (MIT — React, HITL interrupts + generative UI chuẩn mới, nhưng kéo Node/React build chain + phải viết AG-UI event adapter cho backend poll-model); **assistant-ui** (MIT — primitives đẹp nhưng chat-first, thiếu queue/artifact notion); **agent-chat-ui** (MIT — buộc implement LangGraph protocol surface); **OpenHands Agent Canvas** (MIT — full workbench nhưng couple chết vào Agent Server event protocol, adapt = giả mạo server của họ).
- **Effort:** Chainlit ≈ **1–2 sessions** (map pending_decisions → ask-user, receipt events → steps, deliverables → elements, verify → custom page); CopilotKit ≈ **2–3** (adapter + build tooling + deploy khác).
- **Rủi ro:** paradigm mismatch — các UI này sinh ra cho *streaming LLM event stream*; EWCP emit status poll thô. HITL map tốt (ask-back ≈ interrupts), nhưng decision-inbox/evidence-card/verify vẫn phải custom bất kể framework nào. Thêm build-chain + dependency churn; một số cái nhìn "đẹp" nhưng chất là chatbot-thêm-sidebar.
- **Được:** chuyên nghiệp nhanh, streaming/HITL primitives sẵn, không phải viết CSS.
- **Mất:** keo adapter ~vài trăm LOC maintain; phần UI định giá (evidence/verify/decision inbox) vẫn custom — tức tiết kiệm được phần commodity thôi; phù hợp nếu muốn (a) nhưng ghét viết frontend tay.

### (c) Fork platform lớn hơn, graft governance — **không khuyến nghị** (đã có verdict riêng trong repo)

- Đây chính là câu hỏi dependency-council đã trả (Q13, `docs/reviews/dependency-council-2026-10/`): Suna=ELv2, AutoGPT Platform=PolyForm, n8n=SUL, Windmill=AGPL — loại vì license; **Activepieces** (MIT core) = ứng viên duy nhất nhưng governed-parts nằm EE + ~1M LOC TS; OpenHands product base đã reject (kernel-trên/runtime-dưới chỉ sau gate G4). Q14 waive license *cho demo* — nhưng demo fork xong thì product vẫn phải gỡ ra.
- **Effort:** **6–10+ sessions** variance cao — học foreign codebase, map ontology (TaskRequest/WorkRun/HumanDecision/VerificationManifest vào task model của họ), viết lại governed layer *bên trong* kiến trúc người khác.
- **Rủi ro:** cao nhất. Ontology mismatch làm invariants khó enforce (prevention>proof chui qua executor của họ thế nào?); moat vẫn phải tự viết — chỉ đổi chỗ viết; cadence phụ thuộc upstream; "đẹp nhanh" nhưng nghiệp vụ breadth vẫn phải tự build (platform nào cũng không cho VN invoice/debit/customs packs).
- **Được:** workbench + tool ecosystem ngay.
- **Mất:** kiểm soát roadmap, purity invariants, câu chuyện moat ("fork X + vài feature" = repackaging trước mắt investor hiểu biết), và **không giải quyết được gap thật** — founder chê "nghiệp vụ đơn giản", không phải "thiếu platform".

**Lựa chọn tổng hợp tối ưu:** (a) cho phần lõi + có thể dùng Chainlit làm chân (b)-lite cho workbench nếu không muốn viết frontend tay — nhưng evidence/verify/decision inbox vẫn custom. Founder nói "kernel riêng cũng được nhưng hiện tại quá đơn giản và thiếu sót" — đó chính xác là vote cho (a): kernel giữ, độ phủ + độ sâu + UI phải lên.

---

## 4. Phản biện — những gì làm demo "to" có thể phản tác dụng

1. **Fake breadth = tự bắn chân.** 4 packs mà 3 cái là parser keyword + golden data → prospect upload CSV ngân hàng thật là chết live trên sân khấu. Mỗi pack PHẢI có golden-free validator (như spec 001) — breadth không verify được = theater, và phá luôn claim "verify end-state". Một pack sâu + 1 pack vừa > 4 pack cẩu thả.
2. **Hallucination trên data nghiệp vụ thật.** Nếu thêm LLM vào chỗ chạm số liệu (summarize exceptions, đề xuất định khoản) để demo "AI hơn" — một con số sai trước mặt kế toán trưởng giết niềm tin nhanh hơn demo đơn giản. Q16 chỉ waive egress cho *intent text*; đưa nội dung chứng từ ra Gemini vì demo đẹp = tự phá constraint Q16 và rủi ro spook doanh nghiệp. LLM chỉ vào khi đủ 5 điều kiện M-2 (đã có gate cho điều này).
3. **Over-engineering trước design partner.** Workbench cho N outcomes + queue + preview trước khi có 1 khách chạy data thật = trap inventory-v2 (T22 trong brain của chính mình). Exit criteria của demo là "khách muốn đưa data thật" (PR #9/Q15) — build đúng mức để kích hoạt câu đó, không phải Devin-parity UI.
4. **Demo-day brittleness.** Public URL ai cũng chọc được: garbage upload → run FAILED hiện công khai; prospect tự ý sửa file rồi la "hệ thống sai". Cần seeded demo path + tenant key riêng cho stage, không để khán giả freestyle trước khi hiểu flow.
5. **Oversell "agent".** Nếu investor hỏi "AI nằm ở đâu" và câu trả lời thật là "chỉ router" → ngượng. Chống: hoặc frame thẳng "governed execution — AI vào đúng chỗ trả tiền được", hoặc thêm 1 LLM_STEP bounded (suggest định khoản theo candidate-set) đã pass 5-điều-kiện — không thêm LLM cho có.
6. **Data thật vs synthetic.** Khán giả nhạy sẽ hỏi "đây có phải data thật?" — synthetic làm con số recon vô nghĩa, nhưng data khách thật trên public demo vi phạm rule của chính mình (eval-only). Đường đi đã có: `real_anonymized/` + script anonymize có leak-check — dùng đúng nó, công khai nói "data thật đã ẩn danh bằng pipeline có kiểm chứng" — đó vừa là feature kể được.
7. **Fork đẹp → câu chuyện moat chết.** Nếu chọn (c) vì choáng: investor hiểu tech sẽ hỏi kiến trúc → "governance của các anh viết trong Activepieces" nghe yếu hơn "governance layer của chúng tôi — verify end-state, sealed evidence, per-run grant — phần không OSS nào mở" (đã verify qua 7-report council).
8. **Progress giả.** Nếu làm step timeline mà backend không có step-events thật, UI tick theo timer = fake autonomy → bị lật khi demo chậm/nhanh lạ thường. Phải emit receipt/step events thật (kernel đã có ExecutionReceipt — chỉ cần phình events per step + SSE/poll).
9. **Verify-by-them bị hiểu ngược.** Nếu prospect FAIL vì *thiếu file* (missing) thay vì *hash lệch* mà không phân biệt được — tưởng hệ thống broken. (Đã sửa 1 phần ở commit `2657881`: labels 'missing' vs 'hash lệch' — demo phải rehearsal đúng flow này.)

---

## 5. Kết luận

Founder đúng: demo hiện tại là *proof-of-kernel*, không phải *proof-of-product*. Nhưng gap là **breadth nghiệp vụ + độ sâu recovery + workbench UI** — cả 3 nằm trên kernel đã có, không cần repo base. Đường nhanh nhất tới demo frontier-feel: **(a)** — workbench ~2 sessions + 2–3 outcome packs lấy từ chính domain logistics/forwarder của founder (classify.py đã ăn sẵn 7 doc types) + đưa /verify và governance-card lên mặt sân khấu. Phần "lỗi được fix" founder đòi: build quarantine-per-file + exceptions-not-fatal — đó là thứ rẻ nhất mà thay đổi cảm giác nhiều nhất.

*Ghi chú honesty: effort estimates là [suy luận] từ độ phức tạp code đọc được; đánh giá OSS-UI candidates cite license từ repo/docs công khai tra 2026-10-03, trừ mục đã verify trong dependency-council của repo.*
