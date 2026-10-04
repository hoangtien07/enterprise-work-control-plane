# Spec 002 — Demo: request-agent (gửi yêu cầu → hệ thống hoàn thành)

Status: ACCEPTED — founder chốt 5 OPEN 2026-10-02 (§6). Implement.
Parent spec: `001-mvp0-invoice-recon.md` (outcome pack đầu tiên).
Decision inputs: `docs/strategy/DECISIONS_2026-10.md` (Q14 license waived,
Q15 public demo = eval-only, exit = dedicated instance).

## 1. Mục tiêu demo

Chứng minh dự án khả thi ở **đúng thứ khác biệt**: một người dùng
non-IT gửi yêu cầu bằng tiếng Việt, hệ thống *tự hoàn thành việc* —
hỏi lại khi thiếu đầu vào, xác minh kết quả trước khi xin duyệt, và
niêm phong bằng chứng. "Devin cho doanh nghiệp": cùng một vòng đời
request → execute → verify → human decision → evidence, nhưng domain
là nghiệp vụ doanh nghiệp thay vì code.

Demo KHÔNG chứng minh: độ phủ nghiệp vụ (V1 chỉ 1 outcome), LLM
reasoning (V1 deterministic-only), hay production hardening.

## 2. Kịch bản chính (golden path)

Actor: người dùng non-IT (vai trò "kế toán trưởng" của tenant demo).

1. Vào trang → nhập demo key → thấy **một ô yêu cầu** (không phải
   form nhiều trường). Gõ tiếng Việt tự do, ví dụ:
   "đối soát hóa đơn tháng 9 với sổ sách" + kéo zip hóa đơn + sổ CSV
   (có thể gửi thiếu — xem bước 3).
2. `POST /tasks {intent, files[]}` → tạo `TaskRequest(mode=GOVERNED_OUTCOME)`
   → **router** map intent → outcome đăng ký + kiểm tra input bắt buộc
   của outcome đó (mỗi outcome spec khai báo `requires_inputs`).
   - Router = LLM (Gemini qua `LLMGateway` seam, budget-capped + ledger;
     egress = chỉ intent text, file bytes không bao giờ ra ngoài —
     xem DECISIONS batch 4). Output router phải nằm trong outcome
     registry (invariant 6) — parse JSON schema cứng, không được
     thì rơi về keyword-match, cuối cùng là hỏi lại user.
3. **Ask-back** (khác biệt với upload-form): nếu thiếu input bắt buộc,
   task vào `AWAITING_INPUT` — UI hiện câu hỏi trong thread của task:
   "Thiếu sổ kế toán (.csv) — upload tại đây". User bổ sung file →
   resume → chạy tiếp. Ask-back đủ 3 loại (founder chốt):
   `missing_input` (thiếu file), `anomaly_confirm` (giá trị bất
   thường — vd hóa đơn lệch lớn so với sổ → "xác nhận đúng?"),
   `option_choice` (có lệch → chọn: giữ và trình duyệt / sửa sổ
   chạy lại / bỏ qua dòng lệch).
4. Chạy governed run (đã có): ingest → recon → export. UI poll
   status — hiển thị mức summary: "Đang đọc 5 hóa đơn…", "Đang đối
   soát với sổ…" (step-name mapping, không hiện raw log).
   (founder chốt summary-level cho non-IT, không step-trace).
5. `CANDIDATE_COMPLETE` → hiện kết quả + **validator checks**
   (đã có) + nút Duyệt / Từ chối / Yêu cầu sửa (đã có 3 answer).
   - `request_changes` + note → quay lại bước 3 (user sửa file,
     re-run, giữ cùng thread task — new: run attempt #2 linked).
6. `approve` → niêm phong manifest → task VERIFIED → hiện evidence:
   manifest_hash + danh sách checks + link tải deliverable.
7. **Verify-by-them** (kill-shot, từ council demo-strategy):
   `POST /verify` public — khách upload manifest + file bất kỳ →
   trả PASS/FAIL kèm lý do. Khách tự sửa 1 ô trong xlsx → FAIL.
   Đây là câu bán: "khách tự kiểm chứng, không cần tin phần mềm".

## 3. Phạm vi V1 — làm / không làm

LÀM:
- `POST /tasks` intake tự do (intent + file tuỳ chọn), tenant-scoped.
- Router LLM qua LLMGateway seam (egress = intent text only; fallback
  keyword → hỏi lại user khi không map được).
- `AWAITING_INPUT` + `POST /tasks/{id}/inputs` (bổ sung file → resume).
- UI task-thread: ô yêu cầu → câu hỏi ask-back → progress summary →
  kết quả + checks → quyết định → evidence card.
- `POST /verify` public (manifest + artifact → PASS/FAIL + reason).
- Re-run sau `request_changes` (attempt linkage cùng task_id).

KHÔNG LÀM (ghi rõ trong demo là phase sau):
- LLM ngoài router (summary writer, đề xuất lệch tự sinh…) — chỉ
  router call trong demo; nới rộng egress là decision riêng.
- Multi-outcome (outcome pack #2 = bank↔GL, chờ spec + fixture sao kê).
- Live step-log streaming (SSE) — poll 2s đủ cho demo.
- Concurrent multi-user UX, RBAC chi tiết.

## 4. Thay đổi kernel/API cần

- `TaskStatus.AWAITING_INPUT` (new enum value) + transition rules:
  RUNNING/RECEIVED → AWAITING_INPUT → RUNNING; không là trạng thái
  terminal; retention sweep tính theo updated_at như hiện có.
- `Decision` mở rộng: `kind: input_request` hoặc bảng `task_inputs`
  riêng — chọn nhẹ hơn, ghi ADR-mini trong PR.
- `OutcomeSpec.requires_inputs: tuple[InputReq]` (name, accept, label_vn)
  để router + UI render câu hỏi ask-back tự động.
- Endpoint resume: validate file-type/size như POST run (dùng lại caps).
- Public verify: đọc manifest (đã persist), hash lại artifact upload →
  so sánh manifest.outputs digests — không cần store access → có thể
  là pure-function endpoint.

## 5. Acceptance criteria

- AC1: submit intent text + đủ file → run hoàn chỉnh → approve →
  manifest sealed; không tương tác nào ngoài task-thread.
- AC2: submit thiếu sổ → task AWAITING_INPUT + câu hỏi VN; upload sổ
  → run hoàn chỉnh trong cùng thread.
- AC3: recon có lệch → request_changes + note → user sửa file →
  re-run → pass → seal (attempts link được trong manifest/task view).
- AC4: /verify public: manifest+xlsx nguyên → PASS; xlsx sửa 1 byte →
  FAIL + chỉ rõ digest nào lệch.
- AC5: toàn bộ UI dùng được bởi người không biết kỹ thuật: không JSON,
  không status code, mọi nhãn tiếng Việt.
- AC6: demo kịch bản chạy hết < 3 phút trên instance Fly shared-cpu.

## 6. RESOLVED (founder, 2026-10-02)

- OPEN-1 → **LLM router ngay** (egress decision DECISIONS batch 4;
  key repo-scoped, chỉ intent text ra ngoài).
- OPEN-2 → **Đủ 3 loại**: missing_input + anomaly_confirm +
  option_choice (bỏ qua / sửa sổ / xử lý thủ công).
- OPEN-3 → **Summary-level labels** (non-IT), không step-trace.
- OPEN-4 → **Nhà đầu tư**: storytelling mạnh, manifest/evidence
  hiển thị nổi bật.
- OPEN-5 → **Đủ 1 outcome** — show vòng đời governed; outcome #2 sau.
