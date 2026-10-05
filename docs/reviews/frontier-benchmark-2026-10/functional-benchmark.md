# EWCP Functional Benchmark — báo cáo độc lập

Ngày: 2026-10-05. Bench trên kernel `hoangtien07/enterprise-work-control-plane` @ `0b10a10` (main) + product shell `hoangtien07/ewcp-product` @ `99c52035` (branch `ewcp/main`). Kernel boot standalone:

```
EWCP_REQUIRE_AUTH=1 EWCP_TENANT_KEYS='ewcp-demo-7f3a:demo[,ewcp-beta-9x1:beta]' \
EWCP_SEAL_KEY=$(openssl rand -hex 32) EWCP_LLM_API_KEY=$GEMINI_API_KEY \
.venv/bin/uvicorn app.main:app --port 8080
```

Suite test: `206 passed, 1 warning in 4.68s` (`.venv/bin/python -m pytest -q`).

## 1. End-to-end — golden batch (đo thật qua API)

Flow đo được: intent → ask-back (thiếu input) → upload fixtures → 2 câu hỏi hỏi-lại → approve (có tên người duyệt) → seal → evidence.json + 4 deliverables → /verify PASS.

| Bước | Lệnh | Kết quả | Thời gian |
|---|---|---|---|
| 1. Intent (chưa file) | `POST /tasks -F intent="đối soát hóa đơn tháng 9/2025" -F mst_doanh_nghiep=... -F ky=2025-09` | `status=awaiting_input`, qua router (`router_via=keyword` — LLM call thất bại, fallback keyword đúng), missing_input: "Thiếu đầu vào: Zip chứa file hóa đơn (xml/pdf), Sổ kế toán kỳ này (csv export)" | 3795 ms |
| 2. Upload inputs | `POST /tasks/{wr}/inputs -F invoices_zip=@inv.zip -F books=@misa_export.csv` | `candidate_complete`, counts `{invoices:5, book_rows:6}`, 4 deliverables có sha256, 2 câu hỏi: option_choice "3 dòng lệch…" + anomaly_confirm "2 hóa đơn giá trị bất thường…" | 34 ms |
| 3. Trả lời option_choice | `POST /workruns/{wr}/decisions {"decision_id":…,"answer":"giữ nguyên và trình duyệt"}` | 200, còn anomaly_confirm pending | 14 ms |
| 4. Trả lời anomaly_confirm | `POST /decisions {"answer":"xác nhận đúng"}` | 200 | 8 ms |
| 5. Approve | `POST /decisions {"decided_by":"Nguyễn Văn Kế Toán","answer":"approve"}` | `status=verified`, `manifest_hash=030084d1…` — seal HMAC có trong manifest | 10 ms |
| 6. /verify public | `POST /verify -F evidence_json + 4 files` (không cần key) | `{"verdict":"PASS","manifest_ok":true,"seal_ok":true}` — 4/4 artifact `ok:true` | 9 ms |

**Tổng: 6 tương tác người dùng** (1 intent + 1 upload + 2 trả lời + 1 duyệt + 1 verify). Nếu gộp upload vào intent ban đầu thì còn 5. Recon đúng: 5 hóa đơn → MATCHED / AMOUNT_MISMATCH ("invoice 2200000 vs book 2255000") / DUPLICATE ("2 book rows share key") / NEEDS_REVIEW / MISSING_BOOK — khớp golden.json.

Dossier lane (outcome thứ 2) cũng chạy thật: `POST /tasks intent="kiểm tra hồ sơ chứng từ lô hàng" + dossier.zip 9 file` → `candidate_complete` (9 docs, 0 pending — hồ sơ pass), approve → verified, `/outcome` trả `verdict: pass`. Router đi qua LLM (`router_via=llm`).

## 2. Corrupt batch — quarantine ask-back

`POST /tasks` với `invoices_corrupt.zip` (6 file, trong đó `inv_corrupt_006.xml` bị cắt giữa chừng) → `candidate_complete` với `ingest_errors: ["0005-inv_corrupt_006.xml: XML parse error: no element found: line 13, column 0"]` và câu hỏi quarantine đúng: `"1 file không đọc được (…) — xử lý thế nào? → [tiếp tục bỏ qua file lỗi | dừng lại sửa file rồi chạy lại]"`. Chọn "tiếp tục bỏ qua" + 2 câu hỏi còn lại + approve → verified; manifest vẫn ghi `input_partition` covered 11/11 (file hỏng được khai báo trong partition, không giả vờ đọc được). **PASS — error-depth đúng thiết kế.**

## 3. Break tests (đo thật)

| Test | Lệnh / cách làm | Kỳ vọng | Kết quả |
|---|---|---|---|
| Tamper deliverable | `printf 'x' >> reconciliation.xlsx`, re-verify bundle cũ | FAIL đúng artifact | **PASS**: `verdict:FAIL`, `recon-xlsx ok=false missing=false`, 3 file còn lại ok |
| Thiếu file trong bundle | /verify thiếu `reconciliation.json` | FAIL missing | **PASS**: `verdict:FAIL`, `recon-json missing=true` |
| Sai API key | `POST /tasks -H "X-Api-Key: sai-key-123"` | từ chối | **PASS**: `401 {"detail":"missing or invalid X-Api-Key"}` (không key cũng 401) |
| Kill giữa run → restart | Insert row `running` vào sqlite + attempt `running`, kill -9 server, boot lại | reconcile FAILED trung thực | **PASS** (2 lần): `GET /workruns/wr-killed888` → `status:failed`, label "Lỗi", receipt `{"type":"throw","error":"interrupted by process restart"}` → `{"type":"terminal","status":"failed"}`; attempt → failed. Run `verified` sống sót restart |
| Cross-tenant | key `beta` đọc run của `demo` | từ chối | **PASS**: 404; `beta` list thấy 0 run, `demo` thấy 4-7 run |
| Seal key rotate | boot lại với EWCP_SEAL_KEY mới, verify evidence cũ | fail-closed | **PASS** đúng kỳ vọng bảo mật: `verdict:FAIL, manifest_ok:true, seal_ok:false` — nhưng là operational gotcha: rotate/mất seal key làm mọi evidence cũ không verify được [ghi nhận vận hành] |
| Intent vô nghĩa | `POST /tasks intent="xin chào"` | hỏi lại, không crash | **PASS**: `status:clarify` + câu hỏi tiếng Việt đúng (via keyword, 13.9s — LLM fail) |
| Submit trùng | cùng intent POST 2 lần | idempotent/dedup? | **FAIL**: tạo run mới `wr-666a330fec2a` — không có idempotency |
| Upload từng phần | intent → upload chỉ invoices_zip | run phải tiếp tục chờ books | **FAIL (bug thật)**: intake `_write_inputs` được gọi với `bbytes` raw (b""), ghi file `books.csv` **0 byte** → check `have` trong `supply_inputs` thấy file tồn tại → bỏ qua gate chờ-books → run chạy luôn với sổ rỗng → quarantine hỏi "1 file không đọc được (books.csv: empty file / no header)" thay vì hỏi "thiếu sổ". Upload books qua `/inputs` lúc này → `409 run is candidate_complete`. Phục hồi được nhưng phải đi đường ingest-error ("dừng lại sửa file rồi chạy lại" → upload books → resume, counts 5/6 đúng). Hậu quả: hỏi sai câu, đường input chuẩn bị khóa |

## 4. Rubric coverage (0–3)

| # | Capability | Grade | Evidence |
|---|---|---|---|
| 1 | Free-form intent routing | **2** | Router LLM-first + keyword fallback + clarify; registry validate LLM output (app.py:1094, router.py). Cả 2 outcome route đúng. Trừ: LLM path flaky — 2/5 call rơi về keyword (`router_via` trong `workruns.task_json`), latency tới 20.5s |
| 2 | Multi-pack dispatch | **1** | Registry có 2 outcome (invoice_recon, dossier_check), cả hai chạy thật; nhưng 1 intent = 1 outcome — gửi đồng thời `invoices_zip`+`dossier_zip` → 400 "chỉ nhận một zip mỗi yêu cầu". Không fan-out/chaining |
| 3 | Ask-back quality | **2** | 4 loại ask-back đúng chỗ: missing_input, option_choice exceptions, anomaly_confirm, ingest-error quarantine — câu hỏi tiếng Việt rõ, options đúng. Trừ: bug partial-upload hỏi sai câu (mục 3); stale `option_choice` của attempt trước còn lộ trong pending khi run vừa chuyển awaiting_input [quan sát — run view snapshot] |
| 4 | Human approval với identity thật | **1** | `decided_by` là **string tự khai** (`DecisionIn` chỉ là `{decided_by:str, answer:str}`) — mọi holder của tenant key khai tên tùy ý; không có user account/SSO/OIDC. Ghi nhận: tên + answer được kẹp vào manifest qua `human_approval` check (hash trong evidence_hash) — đúng là "được niêm phong", nhưng danh tính không chứng minh được |
| 5 | Sealed evidence integrity | **3** | manifest sha256 canonical + HMAC seal (EWCP_SEAL_KEY); declared digests lấy từ **manifest đã seal** chứ không lấy mảng rời trong evidence.json (verify code comment) → không substitute được declaration; `deliverable_integrity` check re-hash file trên URI; input partition attests cả file bị loại trừ (commit 0b10a10) |
| 6 | Public verification | **3** | `/verify` không auth, recompute manifest_hash + HMAC + per-artifact sha; FAIL đúng artifact khi tamper/missing; seal_ok fold vào verdict. Trừ nhỏ: file tampered hiển thị là "chưa upload" (name-or-sha match) — verdict đúng nhưng lý do hiển thị không phân biệt missing vs tampered |
| 7 | Error recovery | **2** | Quarantine ask-back hoạt động (đo thật); rerun paths: "bỏ qua dòng lệch và chạy lại" (exclude_sources re-run cùng run), "sửa sổ rồi chạy lại" (re-upload), request_changes → attempt mới cùng workrun, dossier "bổ sung chứng từ"; reconcile-on-boot FAILED trung thực. Trừ: partial-upload gate hỏng (bug mục 3), rerun retry là re-upload nguyên slot — không retry riêng lẻ 1 file |
| 8 | Run restore/history | **2** | Sqlite persistence, run sống sót restart (đo thật), `GET /workruns`, `GET /tasks/{thread}` thread-view, `GET /workruns/{id}`. Trừ: không phân trang/thấy limit, không expose receipt events |
| 9 | Exploratory lane separation | **1** | Kernel có `TaskMode.EXPLORATORY` + `close()` từ chối exploratory (run.py:157); product có `UnverifiedBadge` concept; nhưng **không có API path nào tạo exploratory task** — lane separation là conceptual, chưa reachable |
| 10 | Tenant isolation | **3** | key→tenant map, `_load_scoped` chặn cross-tenant (404 đo thật), deliverable path boundary `relative_to(work_dir)`, outcome bound theo task dir, header allowlist ở extension forwarder (chỉ `x-ewcp-api-key`) |
| 11 | Observability (receipts, audit trail, spend) | **1** | Receipt events + ledger (model/tokens/usd per LLM call) persist trong sqlite — nhưng **không endpoint nào expose** receipt/ledger/audit; audit surface chỉ có manifest + evidence.json. Không metrics/logging API |
| 12 | i18n | **2** | Toàn bộ user-facing strings tiếng Việt (prompts, options, step_label, UI pane), câu hỏi viết đúng nghiệp vụ kế toán/logistics. Trừ: hardcode VN, không i18n framework; vài remnant EN ("Validator checks" trong manifest-card); PDF/định dạng TCT thật chưa validate (ghi trong fixtures README) |

**Tổng điểm: 21/36.** Cao nhất là integrity/verification/tenant-isolation (phần "governed" lõi); thấp nhất là identity, observability, multi-pack, exploratory.

## 5. Latency & cost (đo thật)

| Hoạt động | Thời gian |
|---|---|
| Router LLM (Gemini `gemini-3.5-flash`, khi thành công) | ~20.5 s (2 lần đo: 20797, 20509 ms — gồm cả pipeline nhưng pipeline chỉ ~35 ms) |
| Router khi LLM fail → keyword | 3.8 s / 13.9 s (timeout chờ LLM rồi fallback) |
| Pipeline deterministic (upload → candidate, 5 inv + 6 book rows) | 34 ms |
| Quyết định ask-back / approve+seal | 8–14 ms / 10–13 ms |
| /verify 4 artifacts | 9–10 ms |
| pytest suite | 4.68 s (206 tests) |

Cost: ledger ghi `gemini-3.5-flash` 1245 tok → $0.000498 và 982 tok → $0.000393 → **~$0.0004–0.0005/llm router call**, cap $0.50/task (`EWCP_LLM_BUDGET_USD`). Pipeline deterministic không tốn LLM — $/verified-outcome gần như chỉ là router call [+ LLM nếu executor LLM thật được gắn sau này].

Ghi nhận: LLM router **fail silently 2/5 lần** trong môi trường này (fallback keyword đúng intent — kết quả vẫn đúng nhờ keyword regex, nhưng "LLM-first" trong demo có thể lâu/không ổn định); 20.5s dead-wait không streaming là rủi ro first-impression.

## 6. 10 functional gaps đắt nhất cho demo

1. **Approver identity là chữ ký tự khai** — `decided_by` free-text, không user account/SSO; câu chuyện "governed approval" sụp đổ ngay khi bị hỏi "ai là Nguyễn Văn Kế Toán?".
2. **Partial-upload gate hỏng** (bug đo thật): intake ghi `books.csv` 0-byte → upload chỉ-zip không chờ sổ, hỏi sai câu, upload sổ qua đường chuẩn 409. Fix 1-dòng (`bbytes or None`) nhưng demo flow "upload từng file" đang sai ngay tại bước đó.
3. **Router latency/flakiness**: 20.5s chờ không phản hồi + ~40% silent fallback — lần chạm đầu của demo có thể "đứng" hoặc rơi về keyword mà người xem không biết (không UI nào cho thấy router_via).
4. **Không multi-outcome**: 1 intent = 1 pack; "đối soát xong kiểm tra hồ sơ" không có; 2 zips → 400.
5. **Không idempotency**: double-submit tạo run thứ 2 (đo thật) — demo live ấn nút 2 lần là sinh rác.
6. **Không diff kỳ-vs-kỳ**: câu hỏi kinh doanh tự nhiên nhất ("tháng này khác tháng trước gì?") không trả lời được — không endpoint so sánh run/reconciliation.
7. **Evidence export UX thô**: verify cần người nhận tự tải evidence.json + từng file rồi upload lại — không có "1 link / 1 zip bundle" cho auditor; auditor không-tech không làm được.
8. **Không notification khi pending**: approver phải poll; có rate-limit/retention nhưng không webhook/email — demo "đi ngủ rồi sáng duyệt" không có cơ chế.
9. **Observability không có mặt tiền**: receipts/ledger/attempts chỉ nằm trong sqlite — demo "audit trail" chỉ show được manifest; không có run-timeline UI, không spend report.
10. **Exploratory lane + progress không reachable**: TaskMode.EXPLORATORY không có API path; status coarse (không step-progress mid-run) — khi executor non-deterministic xuất hiện sẽ thiếu cả quan sát lẫn phân lane.

Ghi nhận thêm (nhỏ): dossier result card hiển thị "0 hóa đơn, 0 dòng sổ" (recon-worded, cosmetic); verify báo file tampered là "chưa upload" thay vì "sai hash"; `_run_view.decision` lấy **decided đầu tiên** không phải mới nhất [suy luận từ `next(list_decisions)` — có thể hiển thị câu trả lời cũ]; retention delete xóa cả manifest (thết kế có chủ đích, nhưng auditor giữ evidence.json copy vẫn verify được offline nhờ /verify stateless — tốt).

## Phụ lục — lệnh đã chạy (rút gọn)

```bash
# boot
EWCP_REQUIRE_AUTH=1 EWCP_TENANT_KEYS='ewcp-demo-7f3a:demo' EWCP_SEAL_KEY=$(openssl rand -hex 32) \
  EWCP_LLM_API_KEY=$GEMINI_API_KEY .venv/bin/uvicorn app.main:app --port 8080
# zips
cd fixtures/recon && zip -j /tmp/inv.zip invoices/*.xml
zip -j /tmp/dossier.zip real_anonymized/*.txt
cd demo_corrupt && zip -j /tmp/invoices_corrupt.zip invoices/*.xml
# flow
curl -X POST :8080/tasks -H 'X-Api-Key: ewcp-demo-7f3a' -F 'intent=đối soát hóa đơn tháng 9/2025' [-F files]
curl -X POST :8080/tasks/{wr}/inputs -F 'invoices_zip=@…' -F 'books=@…'
curl -X POST :8080/workruns/{wr}/decisions -d '{"decision_id":…,"decided_by":…,"answer":…}'
curl :8080/workruns/{wr}/evidence > evidence.json ; curl :8080/workruns/{wr}/deliverables/{did}
curl -X POST :8080/verify -F 'evidence_json=@…' -F 'files=@…'   # không cần key
# break tests
printf 'x' >> reconciliation.xlsx && curl -X POST :8080/verify …   # FAIL recon-xlsx
curl -X POST :8080/tasks -H 'X-Api-Key: sai-key-123' …             # 401
# kill: insert workruns(status='running')+attempts('running') vào var/ewcp/runs.db, kill -9, boot lại → failed
# tenant: boot với 'ewcp-demo-7f3a:demo,ewcp-beta-9x1:beta'; beta key → 404/0 runs
```

Mọi con số ở trên là đo thật trên session này; mục nào từ code/test mà không chạy được đều ghi trong cột evidence; [suy luận] được gắn nhãn riêng.
