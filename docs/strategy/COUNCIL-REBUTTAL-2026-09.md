# Council Rebuttal — phản biện từng điểm của chủ dự án (2026-09)

> Phản biện của chairman (Devin) đối với 20 corrections của chủ dự án lên
> `COUNCIL-REBUILD-2026-09.md`. Verdict từng điểm: **ACCEPT** /
> **ACCEPT-AMENDED** / **PUSHBACK**. Nguyên tắc: đúng kỹ thuật quan trọng hơn
> đồng thuận.

## Bảng verdict

| # | Correction của chủ dự án | Verdict | Ghi chú |
|---|---|---|---|
| 1 | Runtime replaceable ≠ commodity | **ACCEPT** | "Commodity" là over-claim của council; FT 98:0 chứng minh quality chưa commodity. Đổi beliefs thành "replaceable strategic dependency". |
| 2 | TaskRequest là universal root, không phải Outcome | **ACCEPT** | Correction sắc nhất — council đã universalize abstraction chỉ mạnh ở governed work. Fix ontology root. |
| 3 | Receipt/EvidenceBundle/Manifest tiering | **ACCEPT** | Khớp `verification_mode` enum council đã đề xuất; đi xa hơn bằng tách artifact tier. |
| 4 | FoundationPort vNext = SPEC trước, implementation khi spike ép | **ACCEPT** | Đúng "abstraction kéo từ implementations". Amend nhỏ: spec tồn tại ngay (rẻ, giữ seam), code chỉ khi workload đòi. |
| 5 | Substrate decision pull-based, không phải milestone | **ACCEPT** | Lỗi sequencing thật của council — mâu thuẫn với chính P8 (agentic là dial). |
| 6 | OpenHands = qualified reference, không phải permanent dep | **ACCEPT** | FT9 vẫn là evidence có giá trị; scope nó đúng: "nếu workload cần FOUNDATION_AGENT class-FT7". |
| 7 | Capability Gateway sớm hơn manifest signing | **ACCEPT** | "Ngăn chuyện không được phép" > "chứng minh chuyện đã xảy ra". Đưa L3 vào core + spike sớm. |
| 8 | pass^k → AutonomyRecommendation → policy decision | **ACCEPT** | Council đã có promote-chậm/demote-nhanh; chủ dự án siết đúng: performance ≠ authority. |
| 9 | Conflict-key serialization, không global mutex | **ACCEPT** | Đúng — Restate Virtual Objects keyed single-writer cũng là keyed, không global. |
| 10 | Product owns "what/allowed", Foundation owns "how fits" | **ACCEPT** | P4 của council viết mập mờ; boundary này chính xác và ngăn "harness thứ hai". |
| 11 | Whitespace claim không phải moat | **ACCEPT** | Moat = domain validators + correction data + integrations + approval UX + $/outcome. |
| 12 | Canon là JIT curriculum, không syllabus | **ACCEPT** | read→predict→build→compare per problem. |
| 13 | Spike order: governed-write/durability/cost/verif trước, loop-đồ-chơi educational | **ACCEPT** | S5/S3/S6/S4 lên đầu; S2 giữ như educational. |
| 14 | Repo mới sau G1, port tests-first không copy codebase | **ACCEPT** | Xem §14 detail — amend cách port. |
| 15 | Không shared package sớm | **ACCEPT** | Extract khi có 2 active consumers thật. |
| 16 | FoundationPort chỉ trên execution path khi FOUNDATION_AGENT | **ACCEPT** | Simplification lớn — xem amend nhỏ ở §16. |
| 17 | M-0 kiểm tra OCP thesis, không kiểm tra framework | **ACCEPT** | Siết thêm: M-0 là falsifier rẻ nhất của cả venture. |
| 18 | Gate graph thay 12-tuần calendar | **ACCEPT** | Pull-based xuyên suốt. |
| 19 | Không bắt ≥2 adapters để được chọn base | **ACCEPT-AMENDED** | Xem §19 — bỏ entry barrier, giữ conformance như regression infrastructure. |
| 20 | beliefs.md là artifact thiếu từ đầu | **ACCEPT** | Seed đi kèm PR này. |

## Chi tiết các điểm có amend / cần phản biện

### §4 — Port spec ngay, code khi ép (amend)

Đồng ý spec-first. Amend: **seam cấu trúc vẫn phải tồn tại ngày 1** — cụ thể
`ExecutionStrategy` dispatch (deterministic / LLM_STEP / workflow /
FOUNDATION_AGENT) cần interface thống nhất `execute(spec) → events/status`
ngay cả cho executor in-process. Nếu không có seam đó, khi FOUNDATION_AGENT
đến sẽ phải refactor call sites — lặp lại lỗi "port bị kéo dãn ngầm" (H-2).
Tức: **port interface nhẹ tồn tại; port spec đầy đủ viết khi có workload;
implementation adapters chỉ khi scorecard.**

### §14 — Repo mới + port tests-first (amend)

Đồng ý repo mới sau G1, port theo primitive, không copy `control_plane.py`.
Amend hai điểm:

1. **Conformance harness + FakeFoundationAdapter là port đầu tiên**, không
   phải code cuối — chúng là tài sản quý nhất của lab (đã bắt được drift
   thật ở H-2). "Tests first" ở đây nghĩa là: port `tests/conformance/` +
   fake adapter sang repo mới *trước* bất kỳ domain entity nào.
2. `AGENTS.md` invariants + `EVIDENCE_LABELS` discipline + `BlobStore`
   content-addressed semantics — port nguyên ý, viết lại tối thiểu.

### §16 — Amend nhỏ về L4

Sơ đồ đúng. Một nuance: `ExecutionStrategy` cần interface thống nhất ngay cả
khi executor là deterministic in-process — status enum + event emission
nhất quán từ ngày đầu (đó là thứ rẻ giữ seam mở). FoundationPort (external
substrate contract) chỉ instantiate khi strategy = FOUNDATION_AGENT.

### §19 — Bỏ entry-barrier 2-adapter, giữ regression (amend)

Đồng ý không universalize. Amend: conformance suite + fake adapter **vẫn chạy
định kỳ trên substrate đã chọn** (regression infrastructure, mẫu B-5:
tournament thành hạ tầng, không phải sự kiện). Lý do: replaceability không
cần chứng minh lại *tại thời điểm chọn*, nhưng cần giữ *sau khi chọn* —
substrate drift là sự thật thường trực (OpenHands version drift, API
changes). Khi runtime thứ hai thật sự được cân nhắc (pull event), adapter
thứ hai lúc đó mới viết — cheap vì contract đã freeze.

### Điểm council vẫn giữ nguyên (không bị correction nhưng cần nêu)

- M-0 deterministic invoice-recon như falsifier venture (§17 của chủ dự án
  đã chốt mạnh hơn council — giữ bản chủ dự án).
- Kill-signal framework (R1–R8) — giữ, thêm R9: *"không có validated
  workload cần FOUNDATION_AGENT sau N tuần → không sao, đó là feature"* —
  thị trường đã trả tiền cho deterministic+verification thì Foundation
  không bao giờ cần chọn (đó chính là kết quả tốt nhất của chiến lược này).
