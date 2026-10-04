# Red-team: hướng "complete workspace — chat front-door → domain studios"

**Đối tượng bị attack:** direction mới của founder — EWCP = workspace hoàn chỉnh cho người dùng thường không-code; chat là cửa chính, mỗi domain mở ra "studio" riêng (kiểu Gemini app-spawning); evidence phân tầng (creative = light provenance, business = seal); wedge enterprise + breadth prosumer.

**Verdict: `SCOPE_CREEP`** — kèm thành phần phụ `WRONG_PERSONA` (tier prosumer). Phần direction *giữ được* cũng được nêu rõ vì nó đã nằm trong thesis FROZEN, không phải ý mới.

Lưu ý phạm vi: `docs/specs/` và `src/ewcp/api/app.py` (trong danh sách đọc được giao) chưa tồn tại trên `main` — spec 001 chờ port vào `docs/specs/` ở M-0.5, FastAPI intake là item M-1. Repo hiện tại = M-0 scaffold.

---

## 1. Tách direction thành 3 thành phần — verdict khác nhau từng phần

| Thành phần | Đánh giá |
|---|---|
| Chat front-door làm intake | **ĐÃ CÓ trong thesis** — TaskRequest là universal root, L0 intake nhận free-form; EXPLORATORY mode tồn tại đúng cho việc này (`REBUILD_THESIS_V1.md` ontology). Đây là *demo shell* của L0, rẻ, aligned. |
| Tiered evidence (light vs seal) | **ĐÃ CÓ, FROZEN-E** — ExecutionReceipt → EvidenceBundle → VerificationManifest (`03_DECISION_ATLAS.md` FROZEN-E, thesis §root). "Creative=light, business=seal" chỉ là phát biểu lại evidence tiers đã chốt. Aligned. |
| Mỗi domain một "studio" kiểu app-spawning + prosumer breadth | **MÂU THUẪN trực tiếp**: `REBUILD_THESIS_V1.md` §"Không build" ghi nguyên văn "**No-code outcome builder / Studio trước V1**". Adopting direction này = override non-goal FROZEN-A — theo rules của chính project (`03` §quy tắc atlas) cần ADR + falsifier kích hoạt, không được đổi lặng. |

Phần lớn cái "đúng" của direction mới là phần đã chốt sẵn. Phần *mới thật* (studio platform, prosumer tier) là phần đáng ngờ.

## 2. Vector 1 — "Genspark nhưng tệ hơn"?

**Có, và tệ hơn nhiều.** Genspark AI Workspace 6.0 hiện đã là đúng thứ direction này mô tả: chat → Super Agent → spawn Design/Code/AgentBase (Build Suite), Slides/Sheets/Docs/GenMail (Office Suite), Image/Video/Music (Content Suite); SecondBrain memory, dedicated sandbox, skills reusable, file 1GB, frontier models built-in [nguồn: genspark.ai/blog/genspark-ai-workspace-6 + helpcenter, 2026]. Gemini có Canvas/Gems spawn mini-app tương tự; Canva Magic Studio có domain studio mạnh nhất thị trường creative. Trên mặt trận "chat sinh workspace theo domain" ta vào đúng lãnh địa của họ với ~1-2 session/tuần — không có cách nào "studio EWCP" đọ UX với suite của họ.

**Cái EWCP làm được mà họ không:** không phải studio — là (a) sealed evidence: manifest hash bind input+validator+approver, verify được bởi bên thứ ba mà không cần tin vendor; (b) deploy vào infra khách / business data không rời tenant (DECISIONS Q5); (c) VN domain validators + packs (recon theo bậc khóa, cổng thuế, MISA) + correction flywheel (BELIEF-020). Industry map đã xác nhận whitespace hẹp của ngành nằm ở "runtime acceptance + sealed evidence manifest chạy cùng execution chưa có chủ" (`01_INDUSTRY_MAP.md` bảng kỳ phát triển) — KHÔNG nằm ở workspace. Studio-spawning là surface mà frontier + Genspark đã commoditize; BELIEF-019 ghi "frontier sẽ làm substrate tốt hơn mình" — đua surface tổng quát = đua đúng chỗ ta từng kết luận thua.

**Workspace ambition có dilute moat không?** Có, theo 2 cơ chế:
. Moat đo bằng correction data + validators + approval UX trong *một* domain sâu (BELIEF-011 conf 0.8 → council đã demote thành [founder hypothesis], BELIEF-021 conf 0.5 — moat chưa chứng minh, càng không được phép pha loãng resource chứng minh nó).
. Studio tổng quát là horizontal surface — ta vừa mất 2 tuần council để kết luận whitespace nằm ở verification seam; quay lại horizontal workspace = trap "latest-source-wins" (T9) + "framework-shopping" ở cấp product.

## 3. Vector 2 — persona: "workspace cho người thường" ≠ "người chịu trách nhiệm giải trình"

Buyer đã chốt: **kế toán trưởng / kiểm soát nội bộ**, khách đầu nhắm VBSE (CTCK — regulated), người dùng cuối = kế toán non-IT.

- Bà ấy cần: inbox exceptions cần phê duyệt, manifest card cầm ra giải trình kiểm toán/quản lý, verify page cho bên thứ ba, file xlsx gửi sếp. Đúng surface product-strategist đã spec: FastAPI upload + GET manifest + deliverable + HumanDecision in-app/email (Q6 — Slack bị cấm).
- Bà ấy **không** cần spawn studio, canvas kéo-thả, hay "mở app theo domain". Với khách regulated, "mọi nhân viên spawn app từ chat" là *điểm trừ* governance — họ mua vì workflow hẹp + approved + audit được.
- "Complete workspace" phục vụ vision của founder, không phục vụ need của buyer. Khi 2 cái lệch, buyer thắng — BELIEF-017: M-0 không tạo value với design partner = thesis sai ở gốc.

Verdict phụ: tier prosumer là **WRONG_PERSONA** — prosumer không ký PO enterprise, không đem correction data enterprise-grade, chọn công cụ theo free tier nơi Genspark/Gemini/Canva thắng tuyệt đối. "Enterprise wedge + prosumer breadth" là hedge né câu hỏi khó "ai trả tiền trước", không phải strategy — ship tới 2 audience bằng 1/2 effort mỗi bên, cả 2 đều dưới ngưỡng.

## 4. Vector 3 — engineering reality

Số đo trên repo (`wc -l`): toàn bộ product = **~465 LoC src + ~233 LoC test** sau ~1 tuần sessions. Enforcement (AGENTS.md §M-0, council verified): 12/13 PoC bypass thành công — status forge được, `seal([])` rỗng vẫn VERIFIED, budget fail-open, zero persistence, `AWAITING_APPROVAL` unreachable. Queue M-0.5 đã có **16 items** (`NEXT.md`) trước khi nghĩ tới intake UI.

Ước lượng [giả định — không có số đo velocity chính thức]:
- FastAPI intake + form upload tĩnh (đã spec): ~1 session.
- "Studio không giống đồ chơi" cho MỘT domain — chat + upload + run status + exceptions inbox + manifest card + verify page: 4–10 sessions frontend nặng.
- N studios + app-spawning runtime + canvas editor + prosumer self-serve + billing: nhiều tháng — vượt kill condition "8 tuần không có user thật chạm artifact" của chính thesis, đốt BELIEF-018 (founder bottleneck = rủi ro nền lớn nhất).

Kết luận: **một** domain surface chất lượng demo được là khả thi nếu "studio" = "workspace governed của wedge domain" (upload → run → inbox → manifest → verify). "Platform N studios" không khả thi ở velocity này, chấm dứt câu hỏi.

## 5. Vector 4 — two-tier prosumer+enterprise

Hedge, không phải strategy: 2 sales motion (self-serve vs concierge+handover), 2 quality bar (toy-OK vs audit-grade), 2 support model. Ở scale 1 founder + agent sessions, tier prosumer chỉ tồn tại nếu **miễn phí về effort** — dùng chung đường governed + receipt tier, không build gì riêng. Nếu prosumer cần một dòng code riêng, nó cạnh tranh session-budget với wedge mà wedge mới là thứ có buyer thật.

## 6. Steelman — lập luận MẠNH NHẤT ỦNG HỘ

- **Legibility**: "sealed evidence manifest" là abstract — kế toán trưởng không mua manifest, bà mua "đối soát xong, có con dấu giải trình được". "Chat → studio đối soát → kết quả có seal" là câu chuyện demo 30 giây; control-plane narrative thất bại ở chỗ này (Microsoft Agent 365 đã chiếm cả tên gọi).
- Direction này có thể là câu trả lời của founder cho "polished hosted demo" (quyết định 2026-10-02): chat intake + một domain surface là shell demo rẻ nhất kể được story governed outcome.
- Prosumer/creative tier với receipt-only provenance có thể quay correction flywheel nhanh hơn enterprise-only (BELIEF-020 cần volume).

## 7. Lập luận MẠNH NHẤT CHỐNG

Workspace direction yêu cầu build đúng thứ thesis đã cấm ("Studio trước V1" là non-goal nguyên văn), vào đúng sân Genspark/Gemini/Canva đang đầu tư hàng trăm kỹ sư, phục vụ persona không phải buyer đã chốt, bằng velocity ~700 LoC/tuần — trong khi kernel bypass được 12/13 cách và moat (BELIEF-021) chỉ còn là [founder hypothesis]. Moat không nằm ở workspace; nó nằm ở seal + infra-khách + VN validators. Mỗi session cho studio chrome là một session rút khỏi correction flywheel — flywheel mới là moat sống.

## 8. Minimum honest product shape — demo tối đa credible

**Một domain sâu, không phải N studio nông.** Demo nên là:

. Chat/intake front door: text + file drop (bảng kê + sổ sách) — chính là L0 TaskRequest, FastAPI thin app đã spec (~1 session), không phải chat platform.
. Một domain workspace duy nhất ("studio đối soát"): run status → exceptions inbox → correction capture (mỗi sửa = moat record) → reconciliation.xlsx + manifest card với sealed hash + verify link công khai.
. Tiered evidence diễn **trong product**, không phải trong pitch: câu trả lời exploratory của chat chỉ mang ExecutionReceipt; run đối soát mang VerificationManifest. Một câu trong demo nói tier model — chứng minh hướng mới mà không build studio platform.
. Không show: app-spawning, canvas editor, multi-domain picker, prosumer self-serve, auth phức tạp.

"Một studio làm tốt + evidence" mạnh hơn "platform N studios nông" ở mọi khía cạnh: nó chứng minh được moat claim duy nhất có thể chứng minh (seal + validator + correction), khớp spec đã chốt (spec 001 AC6 end-to-end qua Product API), và là thứ duy nhất buyer thật sẽ trả tiền.

## 9. Ba kill conditions cho direction này

. **Velocity gate.** Nếu "studio không-toy" của domain đầu tiên không xong sau ≤3 sessions — hoặc việc nó đẩy các item NEXT.md kernel-hardening/persistence xuống sau — kill studio scope; demo = intake form + inbox + manifest card.
. **Persona gate.** Đem 2 surface đối chiếu trước buyer thật (kế toán trưởng qua kênh founder / contact VBSE): nếu bà ấy engage với approval inbox + manifest card và bỏ qua/hiểu nhầm studio-spawn surface → studios chết, "workspace" = đúng 1 wedge domain. (Nếu bà ấy chủ động đòi studio — falsifier của verdict này, mở lại.)
. **Commoditization gate.** Nếu một horizontal agent (Genspark/Gemini/Copilot class) ship per-task workspace + evidence/verification đủ dùng cho buyer VN — tức surface ta định build đã là feature của người khác trước khi ta xong — tier prosumer chết ngay lập tức và direction co lại thành "chat front door cho governed domains có seal", phần còn lại không build.

## 10. Đề xuất thao tác reconcile (theo đúng rules của project)

- Giữ nguyên phần aligned: chat front-door = L0 intake demo shell; tiered evidence = FROZEN-E tiers đã có. Không cần decision mới.
- Phần studio-platform + prosumer tier **là founder decision** (domain/GTM thuộc founder theo checklist `04`): report này = options + evidence. Nếu founder vẫn chọn studio platform → nó override non-goal FROZEN-A, cần ghi vào `DECISIONS_2026-10.md` + ADR nêu falsifier kích hoạt — không đổi lặng (T15 quiet-pivot áp cho cả founder direction).
- Ghi kill condition #2 vào beliefs.md như belief mới ("buyer cần governed inbox, không cần studio-spawning" — confidence thấp, falsifier = interview).
