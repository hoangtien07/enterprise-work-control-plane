# Workspace Council 2026-10 — spec "chat front-door → domain studios" có đi được không, đi như nào

**Câu hỏi founder:** sản phẩm = không gian làm việc hoàn thiện cho user non-code (Canva/Genspark-slides/clex-legal/Google-Flow/ScientistTwo/MISA-AI). Đi theo đường nào: super-app platform, vertical studio, hay chat-hub orchestrate ecosystem?

**Spec đã grill-chốt:** chat front-door → mỗi nghiệp vụ mở studio riêng (kiểu Gemini spawn apps); hybrid studios + governance workbench phía sau; tiered evidence (creative = provenance nhẹ, nghiệp vụ = seal đầy đủ); enterprise wedge + prosumer breadth.

**Method:** 4 expert sessions. Reports: `01` studio archaeology (15+ products), `02` super-app patterns (9 platforms + postmortem GPT Store/Alexa/Messenger), `03` fit analyst (map lên code + moat thật), `04` red-team.

---

## 0. Verdict tổng hợp

| Agent | Câu hỏi | Verdict |
|---|---|---|
| Studio archaeology (`01`) | Studio cho business artifacts nặng không? | **Toàn bộ commodity** — đối soát = Harvey-lite grid (~3/5 weight), dossier = doc-viewer+form (~2), manifest = card (~2); chỉ surgical-edit + cell-provenance là khó — trùng đúng moat |
| Super-app patterns (`02`) | Super-app / vertical studio / chat-hub? | **Vertical studio + kiến trúc platform-shaped** — super-app frame sớm (mọi platform thắng đều có distribution TRƯỚC platform); min viable platform = shared data plane + 1 invocation contract + scoped execution |
| Fit analyst (`03`) | Spec map lên moat/code ra sao? | **Tương thích thesis** — studio ≈ governed pack surface; chat front-door = `POST /tasks` đã có; tiered evidence = evidence tiers đã FROZEN; lane exploratory là work mới 100% và là hinge PA-A/PA-B |
| Red-team (`04`) | Direction này có đúng không? | **SCOPE_CREEP + WRONG_PERSONA** (prosumer) — "Studio trước V1" là non-goal FROZEN trong thesis; nhưng steelman: legibility cho demo là điểm mạnh thật |

**Synthesis:** hướng workspace **đi được nhưng phải reframe** — "studio" không phải editor tổng quát kiểu Canva (đua thua chắc với Genspark/Canva hàng trăm kỹ sư), mà là **màn hình nghiệp vụ được đúc theo outcome pack**: grid đối soát có citation, dossier viewer có form duyệt, manifest card có seal-hash. Frontier pattern hội tụ: *chat = intent router; studio = surface theo artifact-type; artifact = durable object có ID/version/export.* EWCP thêm primitive không ai có: **mỗi cell/card/field gắn manifest-attested provenance**.

## 1. Tách spec — phần nào mới, phần nào đã có

| Thành phần spec | Trạng thái |
|---|---|
| Chat front-door | ✅ Đã có — `POST /tasks` + `route_intent` (L0 intake trong thesis) |
| Tiered evidence | ✅ Đã có FROZEN — EXPLORATORY→Receipt only (close() raise), GOVERNED_OUTCOME→Manifest seal. Chỉ thiếu `ProvenanceRecord` per-artifact (~20 LOC) + label "UNVERIFIED" ở render |
| Studio = surface theo domain pack | 🟡 Reframe cần thiết — registry thứ hai `StudioSpec` bọc `OutcomeSpec` (intent mapping, surface id, evidence tier, ask-back schema) |
| Platform N studios / prosumer tier | 🔴 Scope creep — non-goal FROZEN ("Studio trước V1"); nếu founder giữ → cần ADR + falsifier ghi vào DECISIONS |

## 2. Bằng chứng then chốt từ 4 report

- **Platform-first startup thua toàn tập** (`02`): GPT Store, Alexa Skills, Messenger bots, Cortana đều chết — store có trước demand. Thắng duy nhất (WeChat, Odoo) đều có distribution + shared hard asset trước. **EWCP không có distribution → không build platform frame.** Nhưng *kiến trúc* nên platform-shaped ngày 1: shared data plane (TaskRequest root — đã có) + invocation contract (typed, versioned — StudioSpec) + scoped execution (WorkRun/CapabilityLease — đã có). Khi studio 2,3 tới, "platform" đã có dạng contract.
- **Claude Cowork evidence**: Anthropic build mode riêng rồi *merge về 1 front door* — front door unified, studio = execution mode bên trong. Đúng ontology ta.
- **Studio surfaces cho 3 artifacts của ta đều commodity** (`01`): AG Grid/TanStack cho đối soát table; pdf.js + form panel cho dossier; card+version cho manifest. Phần khó thật — surgical-edit trên rich artifact + cell-level provenance truy về nguồn — **trùng đúng moat VerificationManifest**: đây là chỗ đầu tư, không phải surface chrome.
- **Buyer persona** (`04`): kế toán trưởng cần decision inbox + manifest card + verify page + xlsx — không cần spawn studio. "Mọi nhân viên spawn app" với khách regulated là *điểm trừ* governance. Prosumer tier chỉ đáng nếu **miễn phí effort** — dùng chung governed path, không build riêng.
- **Studio ranking** (`03`): `invoice_recon` (đã build, sunk) → **`dossier_check` (moat dày nhất: niche không ai phủ + founder là SME + batch Ningbo thật chính là 1 dossier)** → `bank_gl_recon` (wow cao nhất, chặn bởi data sao kê thật) → `three_way_match` → `payroll_bhxh` → `NĐ30` → `legal` deprioritize (CLEX chiếm).

## 3. Ảnh hưởng lên quyết định repo base (PA-A vs PA-B đang treo)

- Spec làm **PA-A (deep-fork deer-flow) hấp dẫn hơn**: lane exploratory (provenance nhẹ) từ "liability phải muzzle" thành "requirement có sẵn" — gắn nhãn UNVERIFIED là xong.
- Nhưng spec cũng đặt **file ask-back lên golden path** của mọi studio — gap đã verify của deer-flow (clarification không có file field) → phải patch upstream hoặc workaround xấu.
- **Hinge duy nhất:** demo đầu có cần lane creative/exploratory không? Enterprise-first → PA-B giữ (surfaces governed custom cả hai bên, deploy 1 proc, deterministic). Creative lane trong demo ngay → PA-A hợp lý (+~1.5 session).
- Đọc kỹ §4 của `03-fit-analysis.md` trước khi chốt.

## 4. Lộ trình đề xuất (tổng hợp 4 agents)

**Minimum honest product shape** — "một studio làm tốt + evidence" thắng "platform N studios nông":
1. **Studio đối soát** (~2–3 sessions): workbench 3-pane trên API hiện có — grid đối soát (AG Grid/TanStack, per-cell status+citation), exceptions inbox, manifest card + verify link. Commodity hết phần surface.
2. **`ProvenanceRecord` + UNVERIFIED label** (~0.5): boundary code cho 2 evidence tiers (fit §2 có dataclass sẵn).
3. **`StudioSpec` bọc `OutcomeSpec`** (~0.5): registry mở rộng cho spawn contract — platform-shaped từ đầu mà không phải platform.
4. **`dossier_check` pack** (~1): moat dày nhất — completeness checklist + cross-doc consistency trên batch Ningbo thật.
5. Demo story 30s: "chat → studio đối soát → kết quả có seal" — legibility là steelman đúng của direction này.

**Không build bây giờ:** marketplace/SDK/billing, N studios picker, canvas editor, prosumer self-serve, app-spawning runtime.

## 5. Kill conditions (red-team `04` §9 — ghi vào DECISIONS nếu go)

1. **Velocity**: studio đầu không xong sau ≤3 sessions → co về intake form + inbox + manifest card.
2. **Persona**: đưa 2 surface cho kế toán trưởng thật — bà engage inbox+manifest, bỏ qua studio-spawn → studios chết, workspace = 1 wedge domain.
3. **Commoditization**: Genspark/Gemini-class ship per-task workspace + verification đủ dùng trước khi ta xong → prosumer tier chết, direction co lại "chat front-door cho governed domains có seal".

## 6. Câu hỏi cho founder (chặn)

- **Q22:** "Studio" = *màn hình nghiệp vụ đúc theo pack* (khuyến nghị) hay *workspace tổng quát kiểu Canva/Genspark* (evidence: thua chắc)?
- **Q23:** thứ tự studio: polish đối soát → dossier_check (data sẵn, moat nhất) — đúng không, hay muốn đổi?
- **Q24 (hinge base decision):** demo đầu có lane creative/exploratory không? Có → PA-A deer-flow; không → PA-B workbench trên API ta.
- **Q25:** prosumer tier defer đến khi "miễn phí effort" (dùng chung kernel, không build riêng) — chấp nhận?

## 7. Nếu founder giữ studio-platform direction

Red-team đúng theo project rules: đó là override non-goal FROZEN → cần ADR trong `docs/adr/` + dòng `DECISIONS_2026-10.md` + falsifier (kill conditions §5). Không đổi lặng — T15 quiet-pivot áp cho cả founder direction.
