# Breadth council vòng 2 — verify verdict + ordering (2026-10-05)

4 sessions độc lập grill vòng 1 (PR #57): `05` verify verdict/metric · `06`
verify ordering vs precedent · `07` red-team synthesis · `08` governed-backend
landscape. File này là **synthesis sửa**, thay phần verdict + ordering trong
README v1.

## Verdict sau verify

**Vòng 1 đúng trục, sai tử số (05).** Industry north-star cho bounded-domain
agents (Fin "automation rate = involvement × resolution", Agentforce 3-bucket,
Copilot resolved/escalated/abandoned, Moveworks "automation coverage", Sierra
outcome-pricing) luôn là **tích hai nhân tử** — không phải "% được route":

```
governed_resolution_rate = involvement_rate × in_lane_success
  involvement_rate  = % intent route vào governed lane   (= 1 − fall-through)
  in_lane_success   = % governed runs kết thúc sealed manifest AND được approve
```

- Fall-through đơn độc = containment metric — họ bị game nhiều nhất ngành; trong
  EWCP còn phá moat (nới router → sealed-cho-việc-sai, kiểu Air Canada). Giữ nó
  làm **diagnostic** (P1.5), không north-star.
- **Guard metrics bắt buộc**: misroute rate (seal xong nhưng deliverable bị
  reject/re-submit — chống nới router); clarify→governed conversion; %
  first-intent đạt governed (TTFV metric — demo bị judge ngay contact đầu);
  per-pack acceptance; coverage trajectory (unmapped→pack conversion, mẫu Fin
  Unresolved questions).
- **Perceived-breadth ≠ coverage**: complaint của founder là cảm giác chọn lựa —
  bài toán perception (Manus proof-gallery), đo riêng ("viewer kể được X,Y,Z
  sau 30s"), không gộp vào coverage.
- **Buyer-weighted**: coverage đo trên phân phối intent của buyer đã đặt tên
  (Sierra per-customer outcome defs, Moveworks readiness assessment) → củng cố
  Q29, không thay nó.

**Red-team vòng 2 trên chính synthesis (07):** facts vòng 1 verify đứng — và
hardcode còn nhiều hơn đếm (7 nhánh `body.answer ==` tiếng Việt buộc decision
vocab vào control flow + router.py 4 chỗ). Nhưng: metric circular (đo intent
team tự viết, gate >30% không thể fail → đem gate xuống), kill conditions nửa
slogan (sửa: validator mỏng → **không ship pack**; thêm falsifier thesis),
ordering re-litigate Q24 đã đóng (founder đã chốt exploratory lane trong demo —
cái thiếu là *wiring*, không phải lane thứ 3), currency-blind match là **bug
correctness** không phải depth option, effort estimates lạc quan ~30-50% vì
quên router/frontend/decision-vocab.

**Positioning (08):** slot "governed backend" có thật — IETF SCITT receipts +
AGTP-LOG + AP2 mandates + Microsoft AGT đang chuẩn hoá primitive "signed
receipt + verify". White space EWCP = **receipt trên outcome oracle** (chưa ai
verify deliverable end-state) + on-prem + verify-public. Moat khi bị tool-hoá
qua MCP = **vị thế người ký receipt + registry verify** (AGTP-LOG: audited
party không ký trail của mình) + oracle IP trong pack + residency + verify
permalink = distribution ngược. Định vị 2 tầng: SME VN "agent làm nghiệp vụ có
bằng chứng tra cứu" (VN e-invoice đã normalize portal tra cứu); investor "governed
backend mọi agent gọi vào" (Claudeforce precedent, Vanta/Delve chứng minh tiền
vào outcome-có-evidence chứ không vào layer trần). KPI moat: verify permalink
traffic.

## Ordering đã sửa (hợp nhất 05+06+07+08)

| # | Item | Thay đổi so với vòng 1 |
|---|------|------------------------|
| **G0** | Founder trả lời Q29/Q30 trước P0 — identity pack #3 định hình contract. Default ngã nếu không trả lời: `three_way_match` | MỚI (06: contract cần 3 shapes; 07: ghi default ngã) |
| **P0** | **Pack contract thật** (~1.5–2 sessions, không ~1): dispatch theo spec trong `app.py` + **router đọc registry** (keywords/prompt/whitelist từ spec) + **decision options → slugs** (bỏ 7 nhánh `body.answer ==` VN-literal) + `GET /outcomes` + pane generate slots/intents từ spec + **spec spike pack #3**. DoD: "0 dòng sửa `app.py`/`router.py`/pane ngoài `register()`" | Scope mở rộng đúng chỗ vòng 1 bỏ sót (07); spec spike = Rule-of-Three guard (06) |
| **P0.5** | **Moat-integrity trước pack mới** (~0.5–1): currency-aware match (USD≠VND — bug correctness của flagship pack, không phải depth option) + `UNVERIFIED_SOURCE` emission | Từ P2 lên trước P1 (07) |
| **P0.5** | **Demo-visible wiring** (~rẻ): clarify card → handoff sang lane lead_agent đã có + UNVERIFIED badge chỉ render khi artifact lane thật tồn tại (bỏ badge tĩnh `page.tsx:204` — anti-theater áp cho cả badge mình) | MỚI (07): trả lời "giống frontier" bằng thứ đã mua qua PA-A — wiring, không lane thứ 3 |
| **P1** | Đúng 1 pack — criteria đảo: **named buyer > engine reuse > data > effort** (Palantir/CIA, Harvey×PwC, Sierra design partners, Hebbia user-pull). Kill thật: validator mỏng → **không ship** | Đảo criteria (06); kill sửa (07) |
| **P1.5** | Instrument fall-through **+ intake friction** + misroute rate; output = per-intent ranking (demand telemetry), **bỏ gate 30%** | Bỏ gate circular (05+07); +2 metrics |
| **P2a** | **Distribution wedge** (~1–1.5): verify share-link UX (giờ) + scheduler v1 (rẻ, nhịp kế toán tháng) + email-ingest spike → impl nếu ≤2 sessions | Rút từ P3 — nhân giá trị 2 packs hiện có, không phụ thuộc số packs (06); email-ingest là structural gap lớn nhất (03 §D — synthesis v1 tự phớt lờ) |
| **P2b** | **MCP governed-backend shim** (<1 session, plumbing trên REST có sẵn): expose chỉ TaskRequest intake + `/verify`; caller-scoped virtual keys; exploratory lane ngoài MCP; receipt canonicalize theo SCITT draft | Lên P2 — wedge story, không phải hậu-users (07 attack "circular defer" + 08 khuyến nghị) |
| **P2c** | Depth luân phiên + boundary audit UNVERIFIED | Giữ (07: tờ khai đủ field, hóa đơn điều chỉnh…) |
| **P3** | ≥4 packs → gallery **chỉ** auto-render từ registry; folder watch + intake còn lại | Giữ (anti-theater rule áp mọi UI element) |
| **P4** | Assist lane executor (có thể không cần — 2 lanes đã tồn tại, chỉ thiếu wiring P0.5) + proof-gallery links | Đúng như vòng 1 nói "sau có users" — nhưng xác nhận là *wiring đã giải quyết demo need*, không phải build lane |

## Metric framework (thay kill-conditions cũ)

- **North-star**: `governed_resolution_rate` (trên), đo per-tenant và trên
  buyer-weighted intent set.
- **Diagnostic**: fall-through rate, intake-friction rate, clarify→governed
  conversion, per-intent ranking.
- **Guards**: misroute rate; per-pack acceptance rate; first-intent governed %.
- **Moat KPI**: verify permalink verifier-side traffic (08).
- **Falsifier thesis** (07 — cái vòng 1 thiếu): "sau pack #3 + lane handoff
  wiring, demo vẫn đọc mỏng" → mở lại thesis "% governed = đủ dùng".

## Câu hỏi founder (giữ + bổ sung)

- **Q29** VBSE còn khách đầu? → `settlement_recon` là pack #3 bất kể effort
  (named-buyer-pull pattern).
- **Q30** Có sao kê NH thật? → `bank_gl_recon`; không → default `three_way_match`.
- **Q31** Luân phiên depth:breadth 1:1 hay breadth tới 4 packs?
- **Q32 MỚI** — founder có xác nhận "cảm giác mỏng" là vấn đề *perception*
  (demo/investor) hay *coverage thật* (dùng hàng ngày)? Quyết metric nào là
  north-star thật (07 Missing #5 — proxy của analyst chưa được validate).
