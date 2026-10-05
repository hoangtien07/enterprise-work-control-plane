# Red-team vòng 2 — công kích synthesis breadth-council-2026-10

Base: `enterprise-work-control-plane@a64371c` (sau PR #57) + `ewcp-product@origin/ewcp/main`.
Mọi claim về code có citation `file:line`. [suy luận] = inference của red-teamer, không phải fact.

## Attack synthesis

### Phần verify trước: claims của council đứng hay sập?

Phần lớn đứng, và vài chỗ **thấp hơn thực tế** (claim còn nhẹ so với code):

| Claim | Verify | Kết quả |
|---|---|---|
| ~7 chỗ hardcode `outcome_type ==` trong app.py | `app.py:475,576,663,708,892,1032` (6 `==`) + dict dispatch `1385-86` + cả endpoint `POST /outcomes/invoice_recon/run` `744` | Đúng, còn thiếu sót: **7 dispatch theo chuỗi tiếng Việt** `body.answer == "..."` (`859,874,891,909,926,994,1008`) — hardcode sâu hơn `outcome_type` vì nó buộc *decision vocabulary* vào control flow. Router cũng hardcode: keyword regex `router.py:24-28`, prompt LLM liệt kê 2 outcomes `84-92`, whitelist `ot in {...}` `107`, câu clarify cứng `65-69`. |
| Clarify dead-end | `app.py:1149-55` trả `{"status":"clarify"}` rồi thôi; pane chỉ render card `task-thread.tsx:288-291` | Đúng |
| EXPLORATORY unwired | enum `models.py:25`; `POST /tasks` luôn mint `GOVERNED_OUTCOME` `app.py:1208`; `close()` raise cho EXPLORATORY `run.py:174-77` | Đúng — kernel semantic đã đúng, thiếu executor path |
| `description`/`requires_inputs` khai báo nhưng không endpoint expose | `outcome.py:18-35`; endpoint list không có `GET /outcomes` | Đúng |
| Pack ≈ 1000–1700 LOC | invoice_recon ≈ 1694, dossier_check ≈ 1019 (đếm `src/ewcp/outcomes/*`) | Đúng |
| dossier tờ khai extract 4 field | `_customs_decl` `extract.py:102-114`: hawb_no/ci_no/gross_kgm/pieces | Đúng |
| currency parse nhưng match không đọc | `xml_parser.py:167`, `model.py:43`; không ref trong `match.py` | Đúng — **đây là bug correctness**, USD match được sổ VND |
| `UNVERIFIED_SOURCE` không nơi emit | def `match.py:25`; chỉ được *đọc* ở `xlsx.py:95` + `app.py:511`, không dòng nào gán | Đúng |
| Static UNVERIFIED badge trên pane | `page.tsx:204-209` render `<UnverifiedBadge/>` không điều kiện | Đúng |

**Claims stretch/sai mức độ:**

1. **"~1 session" cho P0 pack contract — optimistic ~2×.** DoD ghi "0 dòng sửa app.py ngoài register()", nhưng hardcode không chỉ ở `outcome_type ==`: nó gồm (a) pipeline factory với ctor khác nhau (`_pipeline_for` 473-489), (b) grant scopes per-pack (`_grant` 707-723), (c) rebuild/re-ingest (`_rebuild_pipeline` 654-691), (d) post-run decisions per-pack (`_post_run_decisions` 519+), (e) **VN answer-string dispatch** — 7 nhánh match literal text nút bấm; để pack-generic phải chuyển `HumanDecision.options` sang slug/semantic id, đụng contract với `decision-card.tsx`, (f) direct-run endpoint per-pack, (g) router.py: keywords + prompt + whitelist — **pack #3 vẫn không route được dù app.py sạch**, vì router không đọc registry. DoD đo đúng file sai: boundary phải là "0 dòng sửa trong `app.py` + `router.py` + pane ngoài `register()`". Ước thực tế 1.5–2 sessions.

2. **`bank_gl_recon` ~2 sessions + "match-engine reuse gần nguyên" — stretch.** `match.py` là invoice↔books-shape: status vocabulary (`MISSING_BOOK/MISSING_INVOICE/DUPLICATE/AMOUNT_MISMATCH`), model hóa đơn↔sổ — bank recon cần vocab khác (in-transit, phí NH, timing diff T+1), model khác, fixtures synthetic per-bank. "Reuse" đúng ở *pattern* 2-tier + plumbing ask-back, không phải code. Report 03 §trade-off 5 tự thừa nhận ingest per-bank là "unknown lớn nhất roadmap". Range thật 2–3.

3. **Assist lane "~1.5–2" — under-scoped, và có thể là việc không cần làm.** Nó là *executor không-deterministic đầu tiên*: lần đầu test seam `ExecutionStrategy` + LLM call qua gateway grant (invariant 7) + terminal status mới — status mới chạm `TERMINAL_STATUSES`, status pill ở **2 UI** (kernel static + `labels.ts` pane), evidence/verify phải loại nó ra, watermark export. Cross-repo (kernel + ewcp-product) → thực tế 2.5–3. Nhưng xem §Missing — câu hỏi đúng là "có cần lane thứ ba không", không phải "lane này tốn bao nhiêu".

4. **`GET /outcomes` ~0.5 "mở khóa toàn bộ catalog UX" — đúng nửa kernel.** Pane generate slots/intents/clarify từ spec + xóa 3 FileSlot/3 nút cứng + clarify registry-driven là phần *lớn hơn* và nằm repo khác (ewcp-product) — không ai budget trong ordering.

5. Số liệu nhỏ: "~90/10 free-form:governed ở entry" (02) không có nguồn — [suy luận] được trình bày như quan sát; "manifest seal mạnh hơn replay Manus" đúng về *evidence-strength* nhưng replay video legible hơn cho viewer — hai thuộc tính khác nhau, conflate.

### Circularity — metric tự ăn đuôi

Có, ở 2 lớp:

- **Metric đo quần thể không tồn tại.** Không user thật → P1.5 instrument ~20 intent *do chính team viết* cho demo. Fall-rate trên tập đó không đo demand — nó tái phát hiện verdict README đã khẳng định ("đa số intent rơi vào clarify"). Tự ăn đuôi đúng nghĩa: đo demand bằng input tự sinh, rồi dùng nó chứng minh cần thêm pack.
- **Gate không thể fail.** Với 2 packs + EXPLORATORY unwired, mọi intent ngoài hóa đơn/hồ sơ *theo cấu trúc* đều fall-through — ">30%" sẽ fire triviall. Gate chỉ có nghĩa nếu có hướng ngược (<30% ⇒ gì?) — không có. Đây là license để làm P1 bất kể kết quả, khoác áo đo lường.
- Phần giá trị thật của instrumentation là **ranking per-intent** (pack nào được đòi nhiều nhất) — bị chôn dưới framing threshold. Giữ instrument, bỏ gate.

### Kill conditions — giết thật hay khẩu hiệu?

| Kill condition | Đánh giá |
|---|---|
| Pack #3 >2 sessions / validator mỏng → "dừng ở 3 packs" | **Nửa khẩu hiệu.** (a) "session" là đơn vị co giãn — scope session không chuẩn, ai cũng argue được "session đó không tính". (b) Validator mỏng mà vẫn ship pack #3 → vi phạm luật của chính council (04: "pack validator mỏng đọc như demo giả — phản tác dụng"). Kill đúng phải là *không ship*, không phải "dừng ở 3" với cục nợ vẫn trong catalog. (c) Đo build-cost chứ không đo value — pack 2.5 sessions đóng đúng nhu cầu VBSE vẫn đáng làm. |
| Gallery: >0.5 session → giết | OK là effort-kill. Nhánh phụ "user không kể được X,Y,Z sau 30s → vấn đề breadth thật" **không kèm action** — diagnostic đóng vai kill condition. Kể không được thì làm gì? Không ghi → slogan. |
| Fall-through >30% → thêm pack | Slogan (xem circularity). Ngược lại, "boundary breach → revert" mis-scoped: thứ để revert (kernel assist lane) chưa tồn tại; thứ đang breach-like (badge tĩnh `page.tsx:204`) không ai nhắc. |
| Skill extensibility NO_GO | Đây là decision, không phải kill condition — chấp nhận được, nhưng đừng trình bày như gate. |

**Và quan trọng nhất: không có kill condition nào cho chính thesis.** "Đủ dùng = % intent vào governed" là giả thuyết trung tâm; không ngưỡng nào test nó. Nếu pack #3 ship xong product vẫn đọc mỏng → không gì fire. 4 kill conditions đều ở tầng tactic; chiến lược không falsifiable.

### Strategy có trả lời đúng câu founder hỏi không?

**Không — nó trả lời câu bên cạnh.** Câu founder: "giống frontier cũng được vì ta tự chủ core" (frontier-benchmark README §1) + Q24 đã resolve "demo CÓ lane exploratory/creative" (DECISIONS_2026-10.md batch 5, 2026-10-04). Strategy trả lời "grow governed catalog rẻ thế nào" — và lặng lẽ **re-litigate một quyết định đã đóng**: defer "assist lane" tới P4 "sau có users", trong khi founder đã chốt exploratory lane nằm trong demo scope.

Defense cho council [phải nêu để công bằng]: lane đã tồn tại qua lead_agent của deer-flow — vậy kernel assist executor defer là defensible. Nhưng chính lập luận đó làm lộ lỗ hổng thật: **04 nói "lane đã tồn tại 2 lần — đừng build", rồi synthesis xếp lịch build lane thứ 3 ở P4.** Cái demo thiếu không phải kernel executor mà là *wiring*: clarify dead-end trên /ewcp không handoff sang lane lead_agent sẵn có, và badge UNVERIFIED tĩnh = đúng định nghĩa "catalog theater" mà council dùng để giết gallery (04: "mọi element trên UI phải sinh từ registry/sealed run sống"). Luật anti-theater áp cho gallery nhưng không áp cho chính badge của mình — internal inconsistency.

## Attack ordering

1. **Nghịch lý verdict↔ordering.** Verdict: "đừng đua breadth", wedge = governed backend (Claudeforce lesson — Anthropic *mượn* lớp govern). Ordering: P1–P3 là breadth (pack, gallery, intake combos); item duy nhất hiện thực wedge — MCP server expose TaskRequest+/verify — ngồi P4 chờ "có users". MCP shim trên REST đã có là plumbing rẻ [<1 session, suy luận] và nó *tạo* câu chuyện positioning cho investor thay vì chờ user. Defer wedge vì thiếu thứ mà wedge giúp có — circular defer.
2. **P0 đúng hướng, sai scope** (xem trên: router + VN-answer-dispatch + frontend nằm ngoài DoD). Nếu giữ nguyên DoD viết, pack #3 vẫn sửa 3 file ngoài `register()` — premise "pack-velocity" fail ngay lần test đầu mà không ai gọi là fail.
3. **Bug correctness bị xếp làm "depth item" tùy chọn.** Currency-blind match (`match.py` không đọc `currency`) là wrong-match bug của flagship pack — moat = oracle đúng; ship pack #3 trước khi sửa bug làm validator moat của pack #1 sai là đảo thứ tự moat-logic. `UNVERIFIED_SOURCE` emission cùng loại. Hai cái này phải *trước* P1, không phải "luân phiên khi rảnh".
4. **Contradicts gap-report của chính mình.** 03 §trade-off 6: "đừng để catalog work trì hoãn email-ingest" — founder Q6 đã chốt email là kênh ingest chính, BenchD gọi input path là structural gap lớn nhất. Synthesis xếp intake breadth sau **≥4 packs** (P3). Report tự cảnh báo, synthesis tự phớt lờ.
5. **P1 hostage to Q29/Q30 chưa trả** — acceptable vì đã escalate founder, nhưng ordering nên ghi default ngã (không trả lời → three_way_match, vì nó là falsification test sạch nhất cho pack-velocity: synthetic được, không phụ thuộc data founder chưa giao).

## Missing

- **Fix demo-visible trước fix kernel-side.** Sau P0+P1 (~3 sessions) product vẫn có clarify dead-end + badge tĩnh + 3 packs. Câu hỏi không ai đặt: "demo 5 phút sau mỗi P trông thế nào?" Investor story (Q18: audience = nhà đầu tư; Gates Q24 để mở đúng vụ này) cần *nhìn thấy* lane mở hoạt động — tức clarify → handoff lead_agent lane sẵn có + badge chỉ render khi artifact lane thật tồn tại. Đây là item rẻ nhất toàn bảng mà không nằm trong ordering.
- **Frontend effort vô hình.** Mọi pack mới cần StudioCard/labels/decision-copy trong ewcp-product; mọi số "sessions/pack" chỉ đếm kernel side. Bank estimate càng lạc quan hơn khi pane studio chưa vào sổ.
- **Không baseline/target cho fall-through.** % là "đủ"? Theo đơn vị gì (intent / session / tenant-day)? Không định nghĩa → không đo được.
- **Không kill cho thesis** (xem trên) — và không falsifier kiểu "pack #3 ship mà product vẫn đọc mỏng ở demo kế → mở lại thesis".
- **Không tính giá "đủ dùng".** Founder verdict đầu vào là về *cảm giác chọn lựa*; metric được chọn (% governed) là proxy của analyst, chưa validate lại với founder là proxy đúng. Nếu pain thật là "demo nhìn nghèo trước investor", metric đúng là "viewer kể được hệ thống làm được gì" — gần với gallery/proof hơn governed-rate.

## Verdict

**Synthesis sai ở tầng kiến trúc chiến lược, không phải tầng fact.** Facts verify gần hết (hardcode thật — còn nhiều hơn họ đếm; clarify dead-end thật; EXPLORATORY unwired thật). Nhưng:

1. Metric trung tâm tự ăn đuôi (đo input tự sinh, gate không thể fail), kill conditions nửa slogan + không cái nào giết được thesis.
2. Trả lời sai câu founder: re-litigate Q24 đã đóng thay vì wire lane đã mua (PA-A), và defer chính artifact implement wedge (MCP/governed backend) sau thứ verdict nói đừng đua (breadth).
3. Effort estimates lạc quan hệ thống ~30–50% vì đếm kernel-side bỏ router/frontend/decision-vocab.
4. Mâu thuẫn nội bộ: cảnh báo email-ingest rồi defer nó; luật anti-theater giết gallery nhưng tha badge tĩnh; bug correctness xếp làm depth tùy chọn.

**Đề xuất thay thế (nếu strategy này sai):**

- **P0 giữ, rescope thành contract thật** (~1.5–2): spec owns pipeline/grants/decisions/checks + **router đọc registry** (keyword patterns & prompt build từ spec; whitelist = registry) + `GET /outcomes` + pane generate slots. DoD: "0 dòng sửa `app.py`/`router.py`/pane ngoài `register()` khi thêm pack #3".
- **Trước P1**: currency-match fix + `UNVERIFIED_SOURCE` emission (~0.5–1) — moat-integrity, không phải depth option.
- **Thêm P0.5 demo-visible**: clarify card → handoff lead_agent lane (exists) + badge UNVERIFIED chỉ render với artifact thật. Rẻ, đóng câu "giống frontier" bằng thứ đã sở hữu.
- **P1 default `three_way_match`** (synthetic, test velocity sạch); settlement_recon nếu VBSE confirm; bank_gl chỉ khi có sao kê thật. Kill thật: validator mỏng → **không ship pack** (không "dừng ở 3").
- **MCP/governed-backend shim lên P2** — nó là wedge story, không phải hậu-users. Proof-gallery links + kernel assist executor giữ P4.
- **Instrument fall-through giữ nguyên, bỏ gate 30%**; output = ranking per-intent. Thêm falsifier thesis: "sau pack #3 + lane handoff, demo vẫn đọc mỏng → thesis sai, re-open".

Confidence: cao trên verify phần code; trung-bình trên phần ordering (phụ thuộc 2 câu founder chưa trả — nhưng chính việc ordering không ghi default ngã là điểm attack).
