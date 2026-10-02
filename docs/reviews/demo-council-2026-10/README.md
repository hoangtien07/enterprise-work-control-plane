# Demo Strategy Council 2026-10 — "Cloud demo trước, local sau có ổn không?"

Council 4 chuyên gia (3 expert + red-team tổng hợp + verify), sau pivot của
founder (2026-10-02):

> "giai đoạn đầu chưa triển khai local được. cứ tập trung ship sản phẩm
> hoàn thiện trước. AI llms sẽ cho phép kết nối multi provider, sandbox có
> thể nghiên cứu dùng máy ảo từ gói $5 cloudflare worker."

- `cf-sandbox.md` — verify Cloudflare Workers $5 làm sandbox
- `demo-deploy.md` — deployment shapes cho demo tại VN regulated
- `product-egress.md` — demo product surface + LLMDataPolicy design
- `redteam.md` — phản biện + verdict (đối chiếu code + fact-check từng report)

## Verdict: GO-with-conditions

Chiến lược hosted-demo **đúng hướng** — với 5 điều kiện tối thiểu (không đủ
→ NO-GO cho public demo, chỉ demo qua máy/mạng riêng của founder):

1. **Ghi decision trước khi code.** Amend `DECISIONS_2026-10.md`: hosted
   demo = eval-only trên data synthetic/anonymized-irreversible; real
   prospect data → dedicated-instance hoặc on-prem, *không bao giờ* shared
   demo; production vẫn giữ Q5 managed-deploy. Founder đã accept đổi
   deploy-model nhưng **chưa explicit accept** customer-real-data-on-cloud.
2. **P0 trước public demo**: tenant auth (credential → derive tenant, bỏ
   `tenant_id` param — hiện là IDOR công khai), async run (202+poll — sync
   `engine.run` block event loop), surface exceptions/ingest_errors,
   DELETE+retention, upload size cap + rate limit (zip-bomb/RAM vector),
   TLS.
3. **Data path deterministic-only trong demo.** LLM egress chỉ mở sau khi
   M-2 đủ 5 điều kiện — "không byte nào rời boundary" chính là pitch cho
   CTCK. *Egress được phép ≠ LLM_STEP ship sớm* (permission vs schedule).
4. **Host = VPS ~$5-11/tháng** giữ nguyên stack uvicorn+SQLite+FileCAS.
   CF Containers/Sandbox → backlog cho untrusted-exec sau.
5. **Viết exit-criteria ngay**: trigger "prospect muốn data thật" →
   dedicated-instance (provision ~30 phút), KHÔNG nhét tenant vào box demo
   — cơ chế chống drift demo-cloud→prod-cloud.

## Trả lời thẳng 3 ý của founder

**"CF Workers $5 làm máy ảo sandbox?"** — Premise sai component: Workers là
V8 isolates, **không phải máy ảo** và không chạy được kernel Python. Thứ
giống máy ảo là **Containers + Sandbox SDK** (GA 2026-04), tính tiền
metered riêng trên plan $5 — hiệu quả ~$5/tháng chỉ ở quy mô demo nhỏ, và
CF always-on (~$6.7-27+) không còn lợi giá sau khi Hetzner tăng giá.
EWCP không cần "sandbox cho LLM code" (invariant 6 cấm output→code) — nhu
cầu thật là hosting demo + per-tenant isolation + cách ly file upload
không-tin → VPS đơn giản hơn; CF/E2B/Modal/Fly Sprites benchmark khi có
untrusted-exec thật.

**"LLM multi-provider được phép?"** — Được phép, nhưng thiết kế chuẩn là
`LLMDataPolicy` tiers {OFF|REDACTED|FULL} per tenant, default OFF
fail-closed, tenant-admin quyết qua consent persisted, enforce tại
LLMGateway trước client call; provider allowlist = API trả phí có
no-train terms. SDK-direct cho demo/V1; LiteLLM self-host pull khi
managed-deploy nhiều key.

**"Demo như này có ổn?"** — Ổn nếu giữ moat làm centerpiece: kịch bản
demo mạnh nhất = **cho prospect tự sửa 1 byte trong xlsx → re-verify
FAIL** (verify-by-them, không phải show-by-us). Hosted shared demo chỉ
synthetic/anonymized; real data = dedicated instance.

## Fact-check của red-team (sửa lỗi trong các report)

- "TT 09/2020/TT-BTC" không tồn tại — VBSE thuộc SSC, frame đúng là
  TCCS 01:2021/UBCK.
- CF subrequest limit = 10.000/request (không phải 1.000).
- Hetzner đã tăng giá 2026-06: CX23 ~€5.99, CX33 ~€8.99 — CF always-on
  không còn rẻ hơn VPS.
- Sandbox SDK GA đã có workspace backup/restore (chỉ Containers thuần
  chưa có snapshot).
- Cả 3 report bỏ sót: upload không cap size (đọc toàn bộ body vào RAM) +
  không rate limit; sync `engine.run` trong async handler đóng băng
  event loop của shared demo.

## 3 việc tuần này (thứ tự)

1. **Decision doc PR**: amend `DECISIONS_2026-10.md` (pivot + boundary
   eval-only + real-data=dedicated) + DEVELOPMENT_STRATEGY don't-build
   amend cho thin UI + tenant auth + ghi verdict CF research. Làm trước
   mọi session code.
2. **Backend demo-blocking**: tenant API-key auth; async run
   (POST→202+workrun_id, poll `GET /workruns/{id}`); expose
   `ingest_errors`/`skipped` + exceptions; `DELETE /workruns/{id}` +
   retention sweep; upload size cap + rate limit.
3. **Thin UI + hosted bring-up**: trang upload→progress→exceptions→
   approve→manifest→download; VPS + Caddy TLS + cron retention + seed
   anonymized fixtures; demo = sửa 1 byte xlsx → re-verify FAIL.
