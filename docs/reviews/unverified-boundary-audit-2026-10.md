# Boundary audit — UNVERIFIED lane vs governed seal (2026-10)

Verify bằng test/code: exploratory lane (lead_agent của deer-flow, repo
`hoangtien07/ewcp-product`) không thể lọt vào governed evidence/seal của
kernel; badge/firewall đúng spec `ewcp-product:docs/ewcp/PA_A_LAYOUT.md:62-68`
("no promote endpoint; re-submit through POST /api/ewcp/tasks"; badge =
provenance, không phải verification).

**Verdict tổng: 3 PASS / 1 GAP-đã-fix / 1 GAP-test-đã-fix.** Hai GAP fix
trong cùng PR này, commit riêng (xem "GAP found & fixed" dưới mỗi claim).

| # | Claim | Verdict |
|---|-------|---------|
| 1 | Exploratory artifacts không có path vào VerificationManifest/evidence.zip/seal | **PASS** |
| 2 | UNVERIFIED badge chỉ render khi exploratory artifact thật tồn tại; không render trên governed run view | **PASS** (caveat client-side storage — xem dưới) |
| 3 | Seal chỉ attest governed inputs; supply-inputs và direct-run đi qua cùng seal path | **GAP** — direct-run bỏ qua ask-back; **fixed** (commit riêng) |
| 4 | MCP shim không cho mutate decisions/uploads | **PASS** |
| 5 | Scheduler fire không resolve clarify của người | **GAP (test thiếu)** — code đúng; **pinned** (commit riêng) |

---

## Claim 1 — không có path exploratory → seal — **PASS**

Trace mọi đường ghi vào `work_dir/<task_id>` và vào manifest:

- File vào `work_dir/<task_id>/input` chỉ qua `_write_uploads`/`_write_slot`
  (`src/ewcp/api/app.py:726-753`), nguồn duy nhất là `_collect_uploads`
  (`app.py:670-724`) — iterates `_input_reqs()` (`app.py:606-613`), tức chỉ
  các field multipart **được spec của outcome khai báo**; field lạ bị bỏ qua.
  Callers: `run_outcome` (`app.py:1175-1178`), `create_task` (`app.py:1874`),
  `supply_inputs` (`app.py:1930`). Không có caller nào khác.
- Deliverable chỉ được append qua callback `candidate_complete` bên trong
  pack executor (`src/ewcp/kernel/run.py:82-90`, `135-141`) — HTTP surface
  không có endpoint nhận artifact tự do.
- Manifest tạo duy nhất trong `engine.close()` (`run.py:170-204`), từ chối
  `TaskMode.EXPLORATORY` (`run.py:174-177`). Không endpoint nào tạo
  exploratory task (cả 3 intake path hardcode `GOVERNED_OUTCOME`:
  `app.py:953`, `1169`, `1837`).
- `evidence`/`evidence_zip` (`app.py:2030-2088`) chỉ phục vụ deliverables đã
  khai báo + containment check trong `task_dir` — artifact lạ không tồn tại
  trong work_dir thì không thể nằm trong evidence.zip.
- Context form bị lọc qua `_context_keys` (`app.py:615-624`) +
  `_validate_context` (`app.py:629-668`) — chỉ key spec khai báo, có type.
- Product fork: `extensions/ewcp-packs` chỉ proxy nguyên văn `/api/ewcp/*`
  về kernel (`ewcp-product:extensions/ewcp-packs/ewcp_packs/plugin.py:97-124`,
  header allowlist `:28-33`, router `:131-142`) — **không có promote
  endpoint**. Thread/message/file từ lead_agent chỉ vào governed khi con
  người re-upload như một declared input = re-intake đúng spec.
- Test pins: `tests/test_kernel_hardening.py::test_exploratory_run_cannot_close`
  (:57-61); `tests/test_cli.py::test_exploratory_run_is_not_verified` (:57-67);
  `tests/test_api.py::test_rejected_upload_leaves_no_files` (:461).

## Claim 2 — UNVERIFIED badge đúng chỗ — **PASS**

- Badge chỉ render trong section "Lane khám phá (không governed)" và chỉ khi
  `handoffs.length > 0` (`ewcp-product:frontend/src/app/ewcp/page.tsx:232-237`);
  governed run view (`task-thread.tsx:394-522`) không chứa UnverifiedBadge.
- Handoff record chỉ được ghi **sau khi `createThread` thành công**
  (`ewcp-product:frontend/src/ewcp/exploratory.ts:103` trước `:124`);
  `recordHandoff`/`readHandoffs` có shape guard — badge không render từ
  state rỗng/giả.
- Entry duy nhất để tạo handoff là nút trên clarify card
  (`task-thread.tsx:217-233`, trigger `:377-385`).
- Test pins: `ewcp-product:frontend/tests/unit/ewcp/exploratory.test.ts`
  (:66-101 — ordering createThread→draft→recordHandoff + anonymous
  fallback), `task-thread.dom.test.tsx` (:36-100 — clarify→handoff→record).
- **Caveat [đã xem xét]**: handoff state nằm trong `sessionStorage`
  (`page.tsx:46`, key `ewcp_exploratory_handoffs`) — client có thể tự chèn
  record giả. Không phải GAP theo spec: badge là nhãn provenance "không
  governed", chiều rủi ro chỉ là *thừa* nhãn UNVERIFIED, không thể *thiếu*
  nhãn trên governed surface (run view không render badge) và không thể
  nâng artifact lên governed (claim 1).

## Claim 3 — seal chỉ attest governed inputs, cùng path cho 2 entry — **GAP → FIXED**

Cơ chế seal **một đường duy nhất** cho cả hai entry path (đúng):

- `decide()` (`app.py:1373-1571`): pending questions chặn approval
  (`app.py:1480-1486`) → `spec.build_checks` trên `pipeline.canonicals()` +
  `result` + `deliverables` + `CheckContext` (`app.py:1546-1562`) →
  `engine.close` (`app.py:1565`) → `VerificationManifest.create` bind
  `{deliverable_id,kind,sha256}` vào `manifest_hash`
  (`src/ewcp/kernel/evidence.py:76-123`) → HMAC-SHA256 seal
  (`evidence.py:126-131`).
- Inputs chỉ lọt qua declared-slot writer (claim 1); traceability check
  re-derive row→input sha256 (`src/ewcp/outcomes/invoice_recon/spec.py:284-315`,
  `evidence_hash` `:313`).
- Input đã loại trừ được attest bằng identity: `ingest_report.json`
  deliverable chứa `quarantined_files`/`skipped_files`/`excluded_sources`
  `{name,sha256}` (`src/ewcp/outcomes/invoice_recon/pipeline.py:237-264`),
  pinned `tests/test_invoice_recon_e2e.py:219-296`.
- `supply_inputs` gọi `_post_run_decisions` (`app.py:1957`) — ask-back sau
  resume vẫn gate trước seal.

**GAP (thật, đã fix trong PR này):** `run_outcome`
(`POST /outcomes/{t}/run`) trước đây **không** gọi `_post_run_decisions` —
`ingest_errors` và `spec.ask_back` ("rows needing a human eye before the
result can be sealed", `invoice_recon/spec.py:80-90`) không bao giờ được
post → approve mở ngay, không qua human gate. Chứng minh: cùng fixture,
`/tasks` bị chặn 409 (`test_ask_back_chain_then_approve`,
`tests/test_request_agent.py:121-162`) còn direct-run approve ngay
(`test_direct_outcome_run_counts_in_lane_not_intake` trước fix). Hệ quả:
entry path batch/programmatic (direct-run — đường của scheduler và mọi
batch caller) né được mọi câu hỏi spec khai báo; MCP shim không upload
được file nên không bị ảnh hưởng (run qua MCP luôn dừng ở awaiting_input
— `server.py:14-17`).

**Fix (commit riêng trong PR):** thêm `_post_run_decisions(run, pipeline)`
tại `app.py:1190` — một dòng, cùng seal path; run sạch (không question) đi
qua y hệt trước. Test:
- `tests/test_api.py::test_direct_run_posts_ask_back_like_intake` — pin
  parity: direct-run và /tasks cùng fixture → cùng `pending_questions`
  kinds; approve 409 cho tới khi trả lời.
- 5 test direct-run cũ cập nhật trả lời pending questions trước
  approve/reject (`_answer_pending` helper trong `tests/test_api.py:36-54`;
  `tests/test_intake_metrics.py::test_direct_outcome_run_counts_in_lane_not_intake`
  giờ trả lời rồi mới approve — chính nó minh họa parity).

## Claim 4 — MCP shim không cho mutate decisions/uploads — **PASS**

- `src/ewcp/mcp/server.py` TOOLS chỉ `{ewcp_submit_task, ewcp_get_run,
  ewcp_verify}` (`:260-372`), `_TOOL_FUNCS` (`:419-423`); docstring nêu rõ
  không expose exploratory lane, upload, decisions, delete (`:14-17`).
- `EwcpClient._request` chỉ gửi `data=form`, không bao giờ `files=`
  (`server.py:178-204`) — không đường upload qua MCP.
- Test pins: `tests/test_mcp_shim.py::test_tools_list_pins_governed_surface`
  (:77-91 — đúng 3 tools, tên không chứa decision/approve/input);
  `test_tools_never_hit_mutation_paths` (:267-295 — không
  /decisions /inputs DELETE); `test_unknown_method_and_tool_errors`
  (:327-336 — gọi `ewcp_decide` → `-32602`).

## Claim 5 — scheduler fire không resolve clarify của người — **GAP (test thiếu) → FIXED**

- Code đúng: `_fire_schedule` ghi intake event trực tiếp qua
  `store.save_metric_event` (`app.py:965-972`) với comment "a machine fire
  must not resolve a human's open clarify" — không gọi `_record_routed`
  (`app.py:435-464`), writer duy nhất của resolution event `"converted"`.
- Nhưng `#65` chỉ pin được `route_via=schedule`
  (`test_tick_records_intake_metric`, `tests/test_scheduler.py:432-439`) —
  **không có test pin hướng âm** (fire không đụng vào clarify đang mở).
- **Fix (commit riêng trong PR):**
  `tests/test_scheduler.py::test_tick_does_not_resolve_open_clarify`
  (:442-465) — mở clarify qua /tasks → tick fire → assert
  `clarify_resolutions == {}` và clarify vẫn open.

## Kết luận

Firewall exploratory→governed đứng bằng structure (không endpoint, không
writer), không chỉ bằng convention. Hai lỗ hổng tìm được đều ở lớp
*gate-đồng-nhất*, không ở lớp file-leak: (a) direct-run né ask-back — đã
fix một dòng + parity test; (b) pin âm thiếu cho scheduler/clarify — đã
thêm test. Không có path nào đưa artifact của lead_agent vào
VerificationManifest/evidence.zip/seal ngoài re-intake có chủ đích.

*Reproduce: `.venv/bin/python -m pytest -q` — 381 passed.*
