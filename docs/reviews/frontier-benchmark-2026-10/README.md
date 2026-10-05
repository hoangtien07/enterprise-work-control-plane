# Frontier benchmark council — tổng hợp + chiến lược phát triển

Ngày: 2026-10-05. Synthesizer: parent session (theo giao của founder).
Nguồn: 4 council độc lập chạy song song — reports đầy đủ trong thư mục này:

- `completeness-vs-devin.md` (CouncilA) — inventory 49 surface vs Devin, golden-path walk
- `completeness-vs-genspark.md` (CouncilB) — completeness vs Genspark, workspace-chrome gap table
- `functional-benchmark.md` (BenchC) — đo thật trên API live: golden path, break tests, rubric 36 điểm
- `business-coverage.md` (BenchD) — độ phủ nghiệp vụ vs ~16 workflow SME VN + MISA/Fast/KiotViet/Base

Mọi claim dưới đây trace về 1 trong 4 report (cite tên file); claim mới của
synthesizer được gắn nhãn [suy luận].

---

## 0. Verdict chung — 3 sự thật độc lập hội tụ

1. **"Nghiệp vụ mỏng" là ĐÚNG — và mỏng hơn cả số lượng.** BenchD: 2/16
   workflow tuần-của-kế-toán-VN, cả hai ở demo-depth. Fatal hơn: XML parser
   sai schema QĐ1450 thật (`NLap`/`DSHHDVu` chứ không `NgayLap`/`LHHDon`) —
   mọi file XML tải từ cổng thuế sẽ quarantine; books chỉ đọc CSV snake_case
   trong khi MISA xuất xlsx header có dấu + preamble; `mst_doanh_nghiep` và
   `ky` thu vào context nhưng recon không dùng; dossier chỉ hàng không —
   thiếu B/L đường biển (đa số XNK VN [suy luận phổ biến]).
2. **Product surface = demo shell, kernel = thật.** CouncilA: 204 test xanh,
   ask-back→seal→verify chạy e2e; nhưng golden path có 5 điểm gãy (không
   entry point, label Anh trên approval card — trái AC5, verify auth
   dead-end, sync 120s, không evidence bundle). CouncilB đồng thuận:
   ~6–7 sessions tới "self-serve demo".
3. **Moat được confirm từ cả 4 phía.** BenchC rubric: integrity/verify/
   tenant-isolation = 3/3. BenchD: không incumbent VN nào làm
   cross-doc consistency + public verify. CouncilB: Genspark không thể
   seal LLM artifacts — verify-by-them là whitespace cấu trúc, không phải
   feature gap. CouncilA: trên outcome-proof EWCP *better* Devin.

## 1. Chiến lược — "copy chrome, own the core" (đúng định hướng founder)

Founder cho phép giống frontier vì tự chủ core. Phân rã thành rule:

- **Copy surfaces, không copy substance.** Mượn từ frontier: entry point +
  onboarding narrative (Gemini/Genspark), permalink evidence (artifact
  sharing), governed-override grid (Hebbia-style cell interaction nhưng
  của ta ghi vào manifest), run timeline + spend chip (Devin worklog),
  sample data (mọi frontier demo đều có).
- **Không copy**: model-autonomy mở (agent tự do làm mọi thứ) — đó là thứ
  ta *đảo ngược*; studio sáng tạo breadth (Canva/slides — đua thua và
  không có oracle để seal); conversational BI (KiCi đã chiếm).
- **Điều kiện governed-override (CouncilB + A đồng thuận):** user đánh dấu
  cell/row → **re-run có overrides được ghi vào manifest** — không bao giờ
  edit trực tiếp artifact. Giữ seal semantics: "sealed" = hệ thống + các
  override đã khai báo, không phải "đúng mãi mãi".

## 2. Horizons — cụ thể, có effort (1 session ≈ 1–2 engineer-week throughput)

### H0 — "Không chết trong 10 phút" (~2.5–3 sessions) — chặn mọi trust-break ngay demo đầu

| # | Việc | Nguồn | Effort |
|---|------|-------|:------:|
| 1 | XML parser theo schema QĐ1450/QĐ-TCT thật (`NLap`, `NDHDon/NBan`, `DSHHDVu/HHDVu{THHDVu,SLuong,DGia,ThTien,TSuat}`, `NDHDon/TToan`) — dual-schema detect | BenchD §2.1 [fatal] | 0.5 |
| 2 | Books: đọc `.xlsx` (openpyxl đã là dep) + alias header tiếng Việt có dấu + skip preamble rows | BenchD §2.1 [fatal]; CouncilA #44 | 0.5 |
| 3 | Label Việt trên approval card + status pill (`decision-card.tsx`, `task-list.tsx` — kernel static UI đã dịch đúng) | CouncilA #28–29 [AC5 violation] | 0.1 |
| 4 | Entry point → `/ewcp` (1 upstream touch có chủ đích — ghi UPSTREAM_TOUCH; hoặc redirect) | CouncilA #36; CouncilB | 0.1 |
| 5 | Verify auth dead-end: ô nhập key trên `/ewcp/verify` (key chỉ memory — không persist), fix "Tải evidence" 401 | CouncilA #32 | 0.3 |
| 6 | Evidence bundle one-shot `GET /workruns/{id}/evidence.zip` + permalink `GET /verify/{hash}` read-only | CouncilA #39–40; BenchC §6.7 | 0.5 |
| 7 | Idempotency trên `POST /tasks` (Idempotency-Key header hoặc intent-hash dedupe trong TTL) | BenchC break-test FAIL | 0.3 |
| 8 | Wire `mst_doanh_nghiep` → buyer-MST check + `ky` → out-of-period flag trong recon | BenchD §2.1 | 0.25 |
| 9 | Sample data: nút "Dùng dữ liệu mẫu" nạp golden + corrupt fixture | CouncilB | 0.5 |
| 10 | Đổi label "Sổ kế toán (CSV/XLSX)" → đúng format hỗ trợ (xóa khi xong #2) | CouncilA #44 | 0.05 |

### H1 — "Frontier-feel workspace" (~4–5 sessions) — biến demo thành product

| # | Việc | Nguồn | Effort |
|---|------|-------|:------:|
| 11 | **Governed override (ReconGrid)**: cell-mark → re-run `overrides` → manifest ghi nhận — studio khác biệt duy nhất | CouncilB §iteration; CouncilA #30 | 2–3 |
| 12 | Async submit 202 + step-progress (giết dead-wait 20.5s của router LLM + 120s proxy hang) | BenchC §5; CouncilA #46–47 | 0.5–1 |
| 13 | Receipt/audit-trail: `GET /workruns/{id}/receipt` + timeline UI + spend chip (ledger đã persist — chỉ thiếu mặt tiền) | BenchC #11; CouncilA #16/#21/#49; CouncilB spend | 0.5–1 |
| 14 | Approver roster per tenant (`EWCP_TENANT_ROLES`/key→identity map) — thay `decided_by` free-text; seal bind identity thật của demo-grade | BenchC #4; CouncilA #48 | 0.5–1 |
| 15 | Dossier: thêm `DocType.BL` + sea-freight fields — đường biển là đa số XNK VN | BenchD §2.2 [cao] | 0.5 |
| 16 | UnverifiedBadge wire lên artifact chrome lane upstream (1 upstream touch nữa, ghi sổ) | CouncilA #35; CouncilB | 1 |
| 17 | Approval-card 409 guard — không render approve khi còn pending questions | CouncilB | 0.2 |
| 18 | Onboarding narrative + jargon strip (ẩn tenant/apiKey/workrun_id với user business) | CouncilA §3-phút-1; CouncilB | 0.5 |

### H2 — "Độ phủ nghiệp vụ" (~3–5 sessions) — thứ tự theo BenchD §4 (demo-impact × moat-fit × effort)

| Rank | Pack | Lý do |
|:---:|---|---|
| 19 | **bank_recon** — sao kê NH ↔ sổ tiền gửi | Tái dùng match engine gần nguyên vẹn; pain phổ biến nhất sau invoice; oracle deterministic → seal có nghĩa |
| 20 | **vat_deduction_check** — điều kiện khấu trừ VAT đầu vào (≥5tr phải CK theo NĐ181/2025, MST checksum mod-11, đúng kỳ, không trùng) | "Tra MST trên TCT" nâng `UNVERIFIED_SOURCE` từ stub → thật; pain tuân thủ thật |
| 21 | dossier deep-extract: tờ khai hải quan đủ field (mã HS, trị giá tính thuế, thuế NK/GTGT) + check CI↔trị giá khai báo (under-invoicing) | BenchD §2.2 [cao] — check giá trị nhất hiện đang thiếu |
| 22 | **congno_doi_chieu** — bảng đối chiếu công nợ 2 chiều | Cùng pattern match+exceptions; effort thấp |

**Không build** (BenchD §4 — seal/verify không thêm giá trị vì không có oracle):
CV screening, soát hợp đồng dạng nhận xét, HSMT đấu thầu, BI "chat với số
liệu" (KiCi chiếm rồi), helpdesk/marketing, POS chốt ca.

### H3 — Distribution/ops (defer tới khi founder mở deploy)

- Deploy Fly.io 3-proc topology (đã có Dockerfile/fly.toml; chờ `fly secrets
  set` + approve) — kèm note: seal-key rotation làm evidence cũ không verify
  được (BenchC §3) → runbook phải ghi "không rotate key của instance đã seal".
- Email ingest + delivery channel (spec M-1 ghi email là kênh chính — code = 0;
  CouncilA #22–23, BenchC §6.8).
- E-invoice connector spike (kéo XML thẳng từ provider/portal thay vì user zip)
  — **đây là quyết định positioning**, xem §4.

## 3. Positioning — câu trả lời "cạnh tranh frontier bằng gì"

BenchD §3 + CouncilB hội tụ:

- **Không** pitch "AI kế toán" cho user MISA/Fast — họ có auto-hạch toán từ
  nguồn gốc, bank recon, tờ khai in-system. Thua rõ.
- **Pitch đúng**: *lớp kiểm chứng độc lập* — (a) DVKT/dịch vụ kế toán xử lý
  cross-client cross-ERP-export nơi không có "in-system truth" và khách của
  họ cần bằng chứng; (b) chứng từ XNK/logistics (không incumbent nào làm
  cross-doc consistency); (c) `/verify` public — "không cần tin phần mềm"
  là câu bán duy nhất không đối thủ nào có.
- Frontier-copy về workspace (CouncilB): user business cần "app mở ra là
  biết làm gì" — không phải chat box. Pane `/ewcp` là sản phẩm; chat
  upstream là lane phụ (UNVERIFIED).

## 4. Quyết định mở cho founder (chặn H2+)

- **Q26 — đường input**: chấp nhận "file-export-only, pitch = lớp kiểm chứng
  độc lập" (rẻ, đúng wedge) hay đầu tư connector e-invoice/sao kê trực tiếp
  (đắt, mở mass-market). BenchD gọi đây là chỗ mỏng nhất của hệ thống —
  quyết định này định hình H3.
- **Q27 — dossier scope**: sea freight ưu tiên mức nào (B/L + container +
  consolidation)? Nếu wedge là XNK thì đây là H1 phải có, không phải "có
  thời gian thì làm".
- **Q28 — identity**: approver roster per tenant (demo-grade, H1) hay IdP
  thật (multi-session, chờ khách enterprise đầu tiên)?

## 5. Cái tôi tự chốt (trong quyền hạn "small decisions" founder đã cấp)

- Thứ tự pack H2 theo BenchD §4 (bank_recon trước — reuse match engine).
- Override = governed re-run ghi manifest, không direct-edit.
- Parser fix schema-thật = P0 trước mọi mỹ thuật UI khác (fatal hơn chrome).
- Copy chỉ surfaces đã liệt kê; mọi surface khác phải qua council trước.

## 6. Kill conditions (theo dõi)

- Nếu parser thật (XML TCT + MISA xlsx) đạt <90% trên 2–3 batch thật sau H0
  → dừng pack-breadth, chuyển sang e-invoice connector (đường input chuẩn
  thay vì parse đoán) — tránh perfection trap.
- Nếu governed override (H1.11) không giữ được seal semantics sạch → hạ
  xuống "mark-for-review" không re-run (flag trong manifest, không override
  compute) thay vì bỏ hẳn.
- Nếu sau H0+H1 demo vẫn cần narrator → chưa frontier-feel; audit lại
  CouncilA §3 golden-path walk.
