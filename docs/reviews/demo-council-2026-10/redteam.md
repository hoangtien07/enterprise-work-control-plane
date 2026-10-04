# RED-TEAM — Phản biện chiến lược "demo cloud trước, local sau" + 3 expert reports

**Reviewer:** epistemic red-team · **Ngày:** 2026-10-02
**Code base đọc:** `enterprise-work-control-plane@devin/1790931539-m1-intake` (`cebe22d`)
**Reports bị phản biện:** cf-sandbox, demo-deploy, product-egress (đầy đủ, đã đối chiếu code + web)

## Verdict trước

**GO-with-conditions.** Hướng "ship hosted demo trước" đúng và không phá moat — *miễn là* demo được định vị eval-only trên data synthetic. Nhưng có **một khoảng trống quyết định founder chưa lấp**: verbatim 2026-10-02 chấp nhận *đổi deployment model*, chưa chấp nhận *business data của khách chạy trên cloud vendor*. Ba report đều tự suy ra ranh giới "synthetic-only" — đúng, nhưng đó là **suy luận hộ founder, không phải decision đã record**. Cho tới khi ghi vào `DECISIONS_2026-10.md`, mọi session code đều có thể build sai.

Chất lượng 3 report: cao, convergent, ~90% claim load-bearing verify đúng. Lỗi tìm được: 1 anchor giá stale (Hetzner tăng giá 2026-06), 1 số liệu sai (subrequest limit), 1 cite văn bản sai (TT09-BTC), và — quan trọng hơn — **2 gap kỹ thuật cả 3 đều bỏ sót** có thể giết hosted demo ngay ngày đầu public.

---

## (a) Demo cloud có mâu thuẫn moat không — và founder đã chấp nhận gì

Tách moat thành 3 phần và chấm từng phần:

| Phần moat | Hosted demo phá không? | Bằng chứng |
|---|---|---|
| Governed outcomes (kernel semantics) | Không — deploy-agnostic | Kernel không biết nó chạy ở đâu; seal/verify path không đụng infra |
| Sealed evidence | Không — ngược lại là demo piece mạnh nhất | `seal()` reject empty checks, manifest hash bind input+deliverable+approver (`src/ewcp/kernel/evidence.py:65-83`, `app.py:90-114`) — tamper-1-byte→FAIL demo được ở bất kỳ host nào |
| **Data residency** ("Data lưu tại doanh nghiệp") | **CÓ — đây là chỗ phá tường minh** | Constraint ghi 3 nơi: `AGENTS.md:19-21`, `CONSTRAINT_SHEET.md:12-13`, `DECISIONS_2026-10.md` Q5 ("business data do khách quản lý — không rời tenant"). Hosted demo = code + data nằm trên infra vendor → constraint bị nới |

**Founder đã chấp nhận phần nào?** Đọc kỹ verbatim:

- *"giai đoạn đầu chưa triển khai local được"* + *"ship sản phẩm hoàn thiện trước"* → chấp nhận **đổi deployment model**: on-prem deferred, hosted first. Đây là thay đổi thật — Q5 "managed deploy + handover" không còn là mô hình duy nhất, nó thành mô hình *production*, còn demo là hosted eval. ✅ đã chấp nhận.
- *"AI llms sẽ cho phép kết nối multi provider"* → chấp nhận **LLM egress ra provider ngoài** — gỡ xung đột với Q5 ở tầng *được phép kỹ thuật*. ✅ đã chấp nhận (nhưng chỉ là permission — xem §d).
- **Chưa chấp nhận:** business data của khách nằm trên shared cloud của vendor. Verbatim nói về *đổi hướng deploy*, không nói *ai được upload data thật lên demo đó*. Cả 3 report đều tự suy "synthetic/anonymized only" — hợp lý, nhưng là [suy luận] suy rộng từ moat + luật, không phải chữ founder nói. **Đây là khoảng trống nguy hiểm nhất của toàn bộ pivot** — vì nếu founder hình dung "demo cloud" nghĩa là "prospect upload hóa đơn thật lên để thử", thì hosted demo ngay lập tức: (i) trigger NĐ13 (DPIA + hồ sơ chuyển DLCN nếu host ngoài VN — đã verify: nộp Cục ANM Bộ Công an trong 60 ngày, [dichvucong.bocongan.gov.vn/block/phieu-huong-dan/thu-tuc/54872](https://dichvucong.bocongan.gov.vn/block/phieu-huong-dan/thu-tuc/54872)); (ii) đặt khách regulated vào gate Đ33-34 TT09; (iii) phá narrative "không cần tin vendor" đúng lúc pitch moat.

**Điểm reports under-play:** moat thật không phải "code chạy ở đâu" mà là *"khách không phải tin vendor với data"*. Hosted demo trên synthetic data không phá moat đó — nó demo *cơ chế* (sealed evidence) chứ không demo *boundary*. Nhưng verbatim "chưa triển khai local được" tiết lộ friction thật: **install cho non-IT khách là khó** → managed-deploy = founder labor per customer. Residency promise sống sót pivot; cái không scale là **giờ của founder** — deployment model hiện tại là labor-bounded, không phải infra-bounded. Không report nào định giá bottleneck này [suy luận — xem §c].

---

## (b) "Máy ảo từ gói $5 Cloudflare Worker" — hype hay dùng được

**Đối chiếu founder claim vs report cf-sandbox vs docs đã verify:**

| Claim | Thực tế (đã verify) |
|---|---|
| Workers Paid $5 = "máy ảo" | **Sai sản phẩm.** Workers = V8 isolates, JS/Wasm, 128MB, 5-min CPU cap, không filesystem ([workers/platform/limits](https://developers.cloudflare.com/workers/platform/limits/), truy cập 2026-10-02). Không chạy được kernel Python. |
| Component "máy ảo" thật | **Containers + Sandbox SDK** — GA 2026-04-13 ([changelog](https://developers.cloudflare.com/changelog/post/2026-04-13-containers-sandbox-ga/) — verify đúng). Chạy trong gói $5, metered riêng: 25 GiB-hr mem + 375 vCPU-min + 200 GB-hr disk included ([containers/pricing](https://developers.cloudflare.com/containers/platform/pricing/) — verify đúng) |
| "~$5/tháng" | Đúng ở demo scale: recompute — standard-1 (4GiB) × 300s/run = 0.333 GiB-hr → mem quota 25 GiB-hr = **~75 runs/tháng** (report nói 75 — khớp). Always-on standard-1 idle ≈ $26 mem-overage + ~$1.4 disk ≈ **$27-32/tháng** (report khớp) |
| Disk ephemeral | Verify verbatim: "All disk is ephemeral" ([architecture](https://developers.cloudflare.com/containers/platform-details/architecture/)); snapshots "coming soon" — **nhưng** Sandbox SDK GA đã có *backup/restore workspace APIs* (changelog) → report hơi quá mức về "ephemeral" cho riêng sản phẩm sandbox |
| Isolation "own VM" | [vendor claim] đúng như report gán nhãn — docs nói "each container instance runs inside its own VM" |
| Egress interception | Đúng — Worker quyết sandbox có ra internet không (`enableInternet`, `globalOutbound` trong docs sandbox) |
| Subrequest limit | **Report sai nhỏ**: ghi "Paid: 1000/request" — thực tế 10,000/request (limits page) |

**Verdict (b):** Ý founder đúng về *giá trị* — isolated execution ~$5/tháng hiệu quả tồn tại; sai về *tên sản phẩm*; và — điểm cả 3 report nói đúng nhưng chưa nhấn đủ — **lợi thế giá đã bay màu**: sau đợt Hetzner tăng giá, always-on CF lite (~$6.7-7) ≈ VPS entry (~$5-7). CF Sandbox còn thắng ở per-ID isolation + scale-to-zero + egress gate, thua ở ephemeral disk + Worker-TS control plane + lock-in. Với use case EWCP thật (hosting demo + untrusted-file processing sau này), nó là công cụ cho **G4-era untrusted-exec**, không phải host demo hôm nay. Hype : thực ≈ 30 : 70.

---

## (c) Hidden cost / lock-in / drift "demo cloud → production cloud"

Xếp theo mức nguy hiểm. Những cái reports bắt được thì ghi ngắn; **in đậm** là cái reports bỏ sót hoặc đánh giá thấp:

1. **Real-data creep (nguy hiểm nhất).** Shared demo mở ra synthetic-only → prospect đầu tiên hỏi "chạy thử data của em" → ai đó bấm cho qua → NĐ13 DPIA + TT09 gate + moat narrative vỡ ngay trong buổi demo. Reports nêu rule nhưng **không có cơ chế kỹ thuật chặn**: rule phải enforce bằng code — upload flow bắt buộc consent record persisted + (nếu cho upload thật) anonymize-on-upload với **leak-check reject** (script `scripts/anonymize_real_docs.py` đã có leak-check; nếu leak → từ chối file, không "cảnh báo rồi cho qua").
2. **Founder-hours bottleneck.** Managed-deploy + dedicated-instance-per-pilot = mỗi prospect data-thật tốn giờ founder. Demo thành công *tạo ra hàng đợi ops*. Không report nào định giá: ~0.5-1 ngày founder/pilot [giả định]. Đây là drift mechanism sâu nhất: khi queue đầy, áp lực "nhét tenant vào shared demo cho nhanh" tự sinh ra.
3. **Demo-auth trở thành production-auth bằng quán tính.** P0 fix "API key tối thiểu cho demo" sẽ là cái pilot đầu tiên kế thừa → hardcode drift. Phải quyết ngay: auth demo build *để sống sót production* (tenant table + credential binding) hay *để vứt* — hai lựa chọn khác nhau về effort.
4. **Unbounded upload + không rate limit — cả 3 report bỏ sót.** `app.py:187,209`: `invoices_zip.read()` + `books.read()` đọc toàn bộ body vào RAM, không cap size; zip entries decompress hết (`z.read(name)`); không rate limit. Public hosted endpoint = zip-bomb/disk-fill/RAM-exhaustion vector tầm thường. Với demo public đây là P0 thật, không phải nit.
5. **Sync run block event loop cho MỌI tenant.** `engine.run` (sync, CPU-bound vài phút với batch lớn) chạy trong async handler (`app.py:221`) → 1 run chậm đóng băng *toàn bộ* traffic của shared demo kể cả approval endpoints. Reports xếp async là P0 cho UX; thực tế là availability issue của shared infra.
6. **CF lock-in (nếu dính vào).** Worker-TS control plane + DO + R2/FUSE persistence không portable sang on-prem handover (Q5) → rebuild đúng lúc khách regulated đầu tiên xuất hiện. Đây là lý do VPS-đơn-giản thắng *bất kể* giá.
7. **Cost drift trên CF.** Per-tenant always-on container ≈ $27-32/tháng/cái → mô hình "$5" vỡ ngay khi có >1 tenant thật.
8. **LLM-egress drift.** Founder *cho phép* egress ≠ *được ship* LLM feature. Demo deterministic 100% (`pipeline.py` + `DeterministicExecutor`; `LLMGateway` chưa wire vào outcome path — verified chỉ tests dùng) vừa là compliance selling point vừa giữ gate M-2. Cám dỗ "LLM suggest cho demo đẹp" trước 5 điều kiện M-2 là gate violation chờ xảy ra.
9. **Giá anchor stale trong 2 report** (epistemic, không flip verdict): cf-sandbox/demo-deploy quote Hetzner CX23 €3.49 / CX33 €5.49 từ nguồn 2025-11. Thực tế sau đợt tăng 2026-06 (+ IPv4 tách phí): CX23 ~€5.99 ≈ $7, CX33 ~€8.99 ≈ $10.6 ([hostmath 2026-09-28](https://hostmath.dev/guides/hetzner-price-increase-2026), [cloudtally](https://cloudtally.eu/blog/hetzner-june-2026-price-increase)). Kết luận "VPS rẻ" đứng, nhưng anchor lệch ~40-60%; OVH VPS-1 $4.54 / Vultr $5 / Lightsail $5 giờ ngang-giá-hoặc-rẻ-hơn entry Hetzner. Bài học: claim giá phải kèm ngày.
10. **Citation sai trong product-egress** (epistemic, credibility cost với khách regulated): §4.3 cite "TT 09/2020/TT-BTC" cho chứng khoán — **không tồn tại**; TT09/2020 là TT-NHNN (NHNN, banking). VBSE thuộc SSC — frame đúng là TCCS 01:2021/UBCK (QĐ 379) như demo-deploy cite. Gửi doc compliance sai số thông tư cho CTCK = tự bắn vào uy tín.
11. Nhỏ: product-egress thiết kế LLMDataPolicy tiers — đúng hướng, nhưng phải **dùng chung consent/persisted store với `DataExportPolicy`**; hai consent store song song = drift nguồn-sự-thật [suy luận].
12. Nhỏ: Fly Sprites — đúng là option duy nhất persistent disk + checkpoint + Python SDK (verify [fly.io/sprites](https://fly.io/sprites/)), nhưng là sản phẩm mới (docs.sprites.dev, S3 block-device còn early-access) → maturity caveat khi benchmark.

**Đã verify đúng trong reports (không tranh luận):** NĐ13 60-day dossier; TT09 Đ33-34 (cloud provider cần "chứng nhận quốc tế về ATTT" — ISO 27001 class, [vbpl.vn](https://vbpl.vn/nganhangnhanuoc/Pages/vbpq-toanvan.aspx?ItemID=144532)); VBSE = CTCP CK VietinBank HOSE:CTS ([vsd.vn](https://www.vsd.vn/md/7813), [vbse.vn](https://www.vbse.vn/)); OpenAI API no-train default; Gemini unpaid-trains/paid-doesn't ([ai.google.dev/gemini-api/terms](https://ai.google.dev/gemini-api/terms) — kèm caveat: paid vẫn log abuse-monitoring, "stored transiently or cached in any country" → residency-sensitive); OpenRouter 5.5% credit fee no-markup; E2B ~$0.009/5-min run; Modal $30/mo credits + sandbox rates.

---

## (d) Verdict — điều kiện tối thiểu

**GO-with-conditions.** Chiến lược hosted-demo đúng; tiếp tục mà không có 5 điều kiện này = tự phá moat hoặc tự tạo nợ.

1. **Record decision trước khi code.** Amend `DECISIONS_2026-10.md`: (i) hosted demo = eval-only, chỉ data synthetic/anonymized-irreversible; (ii) real prospect data → dedicated-instance hoặc on-prem, **không bao giờ** shared demo; (iii) production deployment model giữ nguyên Q5; (iv) amend don't-build cho thin UI + tenant auth (đó là boundary-safety, không phải dashboard); (v) LLMDataPolicy ownership = tenant admin; (vi) ghi kết luận CF research (Workers≠VM; Containers→backlog untrusted-exec). Chưa ghi → session sau đọc doc cũ build on-prem-first trái ý founder.
2. **P0 demo-blocking fixes:** tenant auth (credential → tenant derive, bỏ `tenant_id` param), async run (202 + poll — fix cả event-loop stall), surface exceptions + `ingest_errors`/`skipped`, DELETE + retention sweep, **upload size cap + rate limit** (gap reports bỏ sót), TLS. Không có authn → hosted demo là IDOR công khai (`app.py:229-231` verify).
3. **Data path deterministic-only trong demo.** LLM egress chỉ mở sau khi M-2 đủ 5 điều kiện; pitch tới CTCK: "không byte nào rời boundary" là feature.
4. **Host = VPS-class $5-11/tháng** (Hetzner CX23 ~$7 / OVH / Vultr / Lightsail — re-quote giá ngày chốt), giữ nguyên stack uvicorn+SQLite+FileCAS. CF Containers/Sandbox → backlog untrusted-exec (khi đó benchmark cả Modal/E2B/Fly Sprites — Python-driveable được).
5. **Viết exit-criteria của demo ngay từ đầu:** trigger "prospect muốn data thật" → dedicated-instance path (script provision ~30 phút), KHÔNG "thêm tenant vào box demo". Đây là cơ chế chống drift #1 và #2 ở §c.

Nếu founder không đồng ý điều kiện 2 (đặc biệt authn) → NO-GO cho *public* demo: chạy demo chỉ qua founder's laptop/mạng riêng tới khi auth có.

---

## (e) 3 việc tuần này (khớp giới hạn 5 session đồng thời)

1. **Decision doc PR** (~0.5 session, founder/orchestrator tự làm): amend `DECISIONS_2026-10.md` theo §d-1 + `DEVELOPMENT_STRATEGY.md` §4 don't-build + ghi CF research verdict vào backlog. **Blocker đầu — làm trước mọi session code.**
2. **Backend demo-blocking** (1 session): tenant API-key auth + credential-derived tenant; async run (`POST → 202 + workrun_id`, executor background, UI poll `GET /workruns/{id}`); expose `ingest_errors`/`skipped` + exceptions inline trong `_run_view`; `DELETE /workruns/{id}` + retention sweep; upload size cap + rate limit đơn giản.
3. **Thin UI + hosted bring-up** (1-2 session): trang upload→progress→exceptions→approve (nhập tên người duyệt)→manifest→download; deploy VPS + Caddy TLS + cron retention + seed `fixtures/recon/real_anonymized`; kịch bản demo = **cho prospect tự sửa 1 byte trong xlsx → re-verify FAIL** (mạnh hơn chỉ show — verify-by-them là moat). Khớp cap: 2-3 dev sessions + orchestrator.

---

## Phụ lục — bảng chấm chất lượng 3 report

| Report | Đúng | Lỗi/thiếu |
|---|---|---|
| cf-sandbox | Quota math (~75 runs), ephemeral disk, always-on ~$27-32, Worker-TS gap, alternatives ranking, "ghi decision là đổi deploy-model không phải chọn CF" | Subrequest limit sai (10,000 không phải 1,000); "snapshots coming soon" đúng cho Containers nhưng Sandbox SDK đã có backup/restore workspace APIs; Hetzner anchor stale |
| demo-deploy | 2-track model, IDOR+decided_by verify đúng, P0 list đúng, TT09/NĐ13/TCCS cite đúng, VBSE identity đúng | Hetzner €3.49/€5.49 stale (~€5.99/~€8.99); async chỉ xếp UX-P0 (thực tế là shared-infra availability); bỏ sót upload-size/rate-limit gap |
| product-egress | LLMDataPolicy tiers + tenant-admin consent + enforce tại gateway — thiết kế đúng; SDK-direct vs LiteLLM-vs-OpenRouter phân tích đúng; redaction field-allowlist>Presidio đúng; NĐ13 đúng | "TT 09/2020/TT-BTC" cite sai (là TT-NHNN); LLMDataPolicy cần chung consent store với DataExportPolicy; anonymize-on-upload phải kèm leak-check-reject; bỏ sót upload-size gap + founder-hours bottleneck |
