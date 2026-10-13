# 04 — Traps: anti-patterns của dự án này + checklist

Hai nhóm: (A) bẫy của chính project v1 — thứ đã làm ta chệch hướng;
(B) bẫy của agent sessions — thứ founder đã nêu thẳng phải chống.

## A. Project traps (đã mắc phải — đừng lặp lại)

1. **Research-as-deferral.** "Cần research thêm" trở thành cách hoãn
   quyết định khó. 835 nguồn nhưng không có judgment. → Rule: không
   research wave mới khi chưa có câu hỏi quyết định cụ thể mà canon
   + spike hiện tại không trả lời được (M11, M12).
2. **Framework-shopping.** Đánh giá substrate theo feature checklist
   thay vì theo constraint đo được. FT9 chọn OpenHands sớm → sau
   phải rút về "replaceable dependency". → Rule: substrate = DEFERRED
   trong atlas, chỉ kéo ra ở gate với evidence spike.
3. **Abstraction-đẩy-xuống.** Viết FoundationPort + outcome plugin
   trước khi có implementation thật → seam đoán sai, vẽ lại 3 lần.
   → Rule: interface nặng chỉ tồn tại sau ≥1 implementation thật
   (M9). Seam nhẹ (enum/dispatch) được phép ngày-1.
4. **Outcome-universalization.** Gắn mọi thứ vào Outcome entity →
   không diễn tả được exploratory/conversational task. Founder đã
   sửa: TaskRequest là root, Outcome chỉ là một TaskMode. → Rule:
   trước khi universalize một concept, kiểm nó có đè được case
   "đơn giản nhất" (hỏi-đáp) không.
5. **Calendar-bound milestones.** Đặt mốc theo thời gian ("tuần 4
   chọn base") → ép quyết định khi chưa có evidence. Founder sửa:
   gate = điều kiện evidence, không phải ngày. → Rule: milestone
   gắn artifact/gate, không gắn ngày (trừ constraint ngoài, vd.
   runway).
6. **Auto-grant authority theo metric.** Thiết kế cũ cho đo pass^k
   rồi tự cấp quyền → metric bị game/contaminate là mất an toàn.
   Founder sửa: performance → recommendation → policy.
7. **Global-mutex writes.** Serial hóa mọi write → vừa chậm vừa sai
   semantics (hai tenant khác nhau không conflict). Sửa: conflict-key
   per resource.
8. **Tournament infra trước khi có quyết định cần nó.** Build
   conformance/arena khi chưa có adapter thứ hai để so. → Rule:
   infrastructure theo *sau* nhu cầu đo lường, không trước.
9. **Latest-source-wins.** Nguồn mới nhất/hot nhất được trọng số quá
   cao. → Rule: trong industry map, phân biệt convergent (nhiều
   lab độc lập đi tới) vs contested; contested thì DEFER.
10. **Syllabus-style canon.** Danh sách đọc kiểu giáo trình tách khỏi
    quyết định. Founder sửa: JIT theo decisions-depending.

## B. Agent-session traps (anti-sycophancy)

11. **Agreement-drift.** User nói ý → agent dựng lại ý đó thành
    "consensus" rồi viết như thể đã xác nhận. → Check: trước khi viết
    "chúng ta đã đồng ý", trích lại chính xác ý user + bằng chứng
    nào support.
12. **Softening verdict.** Dùng "có thể", "khá", "promising" để né
    verdict xấu (vd. số liệu yếu, scope quá lớn). → Check: nếu
    evidence cho phép verdict cứng, nói cứng.
13. **Steelman-the-user.** Tự động tìm lý do cho phương án user
    thích thay vì đánh giá đối xứng mọi phương án. → Check: liệt kê
    falsifier cho phương án được chọn, không chỉ cho phương án bị loại.
14. **Confident-forward-fill.** Điền gap bằng cái "nghe hợp lý" rồi
    trình bày như fact. → Check: quy tắc 00-1, cite hoặc gắn nhãn.
15. **Quiet-pivot.** Đổi plan/scope đã thông báo mà không nói lại.
    → Rule: đã message plan thì đổi phải message update.
16. **Success-reframing.** Kết quả yếu được viết lại thành "đạt một
    phần"/"bài học". → Rule: report số trước, diễn giải sau; fail
    ghi là fail.

## Checklist trước khi đồng ý (5 câu)

1. Evidence nào support ý này — có trong corpus/brain không?
2. Có falsifier nào cho ý này không — đã quan sát gì chưa?
3. Có nguồn nào mâu thuẫn mà tôi đang bỏ qua?
4. Nếu ý này sai, cái giá là gì — có đáng để pushback không?
   (giá cao → pushback bắt buộc; giá thấp + evidence yếu → gắn nhãn)
5. Tôi đồng ý vì đúng, hay vì êm?

## C. Epistemic-infrastructure traps (council 2026-10 — chính brain từng mắc)

17. **Citation-theater / dead-pointer citation.** Claim trông đã cite
    nhưng pointer không resolve được từ merge-state (tệ hơn không cite:
    tạo rigor giả). → Check: mọi citation resolve `repo@branch:path` —
    xem `docs/EVIDENCE_MAP.md` — hoặc gắn nhãn `[unverifiable-pointer]`.
18. **Falsifier-laundering.** Viết chuỗi có *hình dạng* falsifier nhưng
    không đo được ("linh hoạt hơn", "n/a"). → Check: falsifier phải nêu
    observable + threshold + ai quan sát, ở đâu.
19. **Frozen-by-authority confusion.** Quyết định founder/bet nằm chung
    bảng FROZEN với model evidence-backed → đọc authority như evidence.
    → Rule: tách FROZEN-E/FROZEN-A trong `03` (đã áp).
20. **Distillation drift.** Số liệu mất qualifier khi chưng cất
    digest→brain (NoLiMa "<50% baseline" → "<50% accuracy"; Google
    +80.9% + Anthropic 90.2% → gộp "+80–90% Google"). → Rule: số trong
    brain phải giữ qualifier của digest + provenance tag.
21. **Self-referential evidence.** Output của chính project (council
    synthesis, founder rebuttal) dùng làm evidence cho claim chiến
    lược (M10 moat). → Rule: council/founder = *hypothesis source*;
    claim load-bearing cần evidence ngoài hoặc nhãn [founder hypothesis].
22. **Brain-as-inventory v2.** Chính brain lặp lại bệnh v1: được đọc
    theo ritual, không có feedback đo được nó có ngăn drift không.
    → Rule (OPEN — Q10): cân nhắc meta-metric (số falsifier kích hoạt,
    số mâu thuẫn bị bắt mỗi quý).
23. **Checklist-compliance theater.** Trả lời checklist mà không thật
    sự tra atlas/corpus. → Rule: khi checklist hỏi tra cứu, dán kết quả
    cụ thể (dòng atlas, dòng digest) vào output.
24. **Verification-ceremony creep.** Áp governed ceremony
    (pack/contract/seal/manifest) lên ordinary workspace task — hoặc
    ngược lại, gọi workspace-lane close là "verified". → Check
    (PRODUCT_THESIS_V2 §3, ADR 0008): manifest chỉ khi elected governed;
    không verified label mà không manifest thật.

## Checklist trước khi quyết định (4 câu)

1. Trong `03_DECISION_ATLAS.md` nó đang ở trạng thái nào? DEFERRED
   mà trigger chưa xảy → trả lời "chưa quyết" + lý do.
2. Đây là quyết định của agent hay của founder? (G0/domain/quyền
   ghi/customer policy = của founder — trình bày options + evidence,
   không tự chọn.)
3. Có cần ADR không? (chỉ 4 thứ trong AGENTS.md #10 + đổi FROZEN.)
4. Artifact nào phải cập nhật cùng quyết định này? (beliefs.md,
   atlas, trap mới phát hiện.)
