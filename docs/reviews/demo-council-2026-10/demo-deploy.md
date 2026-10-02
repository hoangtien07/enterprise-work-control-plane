# Demo Deployment Strategy — EWCP kernel trên hosted/cloud

> Section của chuyên gia "Demo deployment strategist" — council vòng 2026-10-02.
> Câu hỏi chính: *"chiến lược ban đầu demo như này có ổn không?"*
> Code base đọc: nhánh `devin/1790931539-m1-intake` @ `cebe22d`.

## Verdict ngắn

**Đổi hướng "không on-prem ngay, ship cloud demo trước" là đúng — nhưng chỉ khi demo chạy trên data synthetic/đã-ẩn-danh, và founder cần biết 2 điều chỉnh cụ thể:**

1. **Cloudflare Workers $5 KHÔNG chạy được EWCP.** Workers là V8 isolate JS/WASM: 128MB RAM, bundle 64MiB, không filesystem/SQLite ([giới hạn chính thức](https://developers.cloudflare.com/workers/platform/limits/)). Cái founder hình dung ("máy ảo $5") là sản phẩm khác: **Cloudflare Containers / Sandbox SDK — GA 2026-04-13**, chạy trong gói Workers Paid $5 ([changelog GA](https://developers.cloudflare.com/changelog/post/2026-04-13-containers-sandbox-ga/)). Containers chạy được EWCP, nhưng *disk ephemeral hoàn toàn* → sai dụng cho app stateful kiểu SQLite hiện tại (chi tiết §4). VPS $4–7 vẫn đơn giản và rẻ hơn cho demo hôm nay.
2. **"Data lưu tại doanh nghiệp" trong AGENTS.md/DECISIONS vừa bị nới thầm lặng.** Constraint này được ghi là moat (`AGENTS.md:19-21`, `DECISIONS_2026-10.md` Q5). Pivot không xóa moat — nó chuyển moat sang *sealed evidence + managed-deploy-làm-sau*. Phải ghi decision mới vào `DECISIONS_2026-10.md`, nếu không các session sau sẽ đọc doc cũ và xây lại on-prem-first.

## 1. (a) Bốn hình dạng deploy cho demo — trade-off

Mục tiêu đo: "demo thuyết phục VBSE / DN nhỏ" = người xem *tin vào* sealed evidence + non-IT dùng được, trong ≤30 phút, không cần infra của họ.

| Hình dạng | Ưu | Nhược | Verdict |
|---|---|---|---|
| **1. Full-cloud SaaS demo** (1 instance dùng chung, data synthetic/ẩn danh) | Rẻ nhất ($4–8/tháng), demo được ngay, không cần gì từ khách | Không chạm data thật khách → chỉ thuyết phục ở mức *xem*, chưa *thử* | **Demo track chính — chọn** |
| **2. Hybrid** (control-plane cloud + data-plane tại khách) | Đúng narrative "data không rời khách" | Cần agent cài tại khách trước cả khi họ quyết mua; debug latency/trust ngay trong buổi demo; trùng vai trò với `DataExportPolicy` seam đã có (telemetry egress có consent — `src/ewcp/policy/export.py`) | **Over-engineering cho demo** — hybrid thực chất là "managed deploy + kênh telemetry", vốn đã là hình dạng production (Q5). Để cho pilot+, không build riêng cho demo |
| **3. Tenant-isolated cloud** (multi-tenant, partition cứng) | Gọn ops, scale nhiều prospect trên 1 infra | **Code hiện tại không thể multi-tenant an toàn**: `GET /workruns?tenant_id=X` không có authn — ai biết tenant_id đọc được data tenant đó (`src/ewcp/api/app.py:229-231`); `decided_by` là string tự khai (`app.py:51,289`). IDOR trần trụi trước mặt đội infosec CTCK | Chỉ khả thi *sau* khi thêm authn + bind tenant từ credential. Trước đó, "isolation" = instance riêng per prospect (option 4) |
| **4. Managed-VPS/instance per prospect** | Đúng tinh thần managed-deploy + handover (Q5); teardown = xóa VPS; story "data của anh nằm trong instance của anh" | ~$4–10/tháng/prospect; DNS/TLS mỗi instance; ops thủ công | **Pilot track chính** — tier giữa demo shared và production on-prem |

**Khuyến nghị 2-track:**
- **Demo track** (option 1): 1 instance hosted, data synthetic + fixture `real_anonymized` đã có, nhiều "tenant" ảo cho nhiều prospect nhưng **tuyệt đối không data thật của prospect**.
- **Pilot track** (option 4): khi prospect muốn chạy data của họ → dedicated instance (VPS riêng họ thuê hoặc mình quản lý), hoặc on-prem Docker tại chỗ họ — đây là bản demo của chính deployment model cuối cùng.

## 2. (b) Pháp lý: demo bị ràng buộc gì, cái gì ép on-prem ngay cả demo

**Phạm vi áp dụng** — quan trọng nhất: các quy định dưới ràng buộc *bên xử lý dữ liệu* và *hệ thống thông tin của tổ chức*, tức chủ yếu là **nghĩa vụ của khách (VBSE/CTCK) chứ không phải EWCP-vendor**. Vendor ăn hậu quả gián tiếp qua questionnaire/procurement.

| Văn bản | Trigger | Nội dung liên quan demo | Nguồn |
|---|---|---|---|
| **NĐ 13/2023/NĐ-CP** | Xử lý *dữ liệu cá nhân* | Consent; hồ sơ đánh giá tác động xử lý DLCN từ khi bắt đầu xử lý (Đ24); **chuyển DLCN ra nước ngoài → nộp hồ sơ đánh giá tác động cho Bộ Công an trong 60 ngày** (Đ25, mẫu 06a/06b, Đ25-DLCN-04) | [congbao.chinhphu.vn](https://congbao.chinhphu.vn/van-ban/nghi-dinh-so-13-2023-nd-cp-39228/44543.htm), [baovedlcn.gov.vn](https://baovedlcn.gov.vn/thu-tuc-hanh-chinh/ho-so-danh-gia-tac-dong-chuyen-du-lieu-ca-nhan-ra-nuoc-ngoai) |
| **TT 09/2020/TT-NHNN Đ33–34** | TCTD/TGTT dùng dịch vụ bên thứ ba cho **hệ thống cấp độ 3+ hoặc hệ thống xử lý thông tin cá nhân khách hàng** | Phải đánh giá rủi ro CNTT; với cloud: phân loại nghiệp vụ, phương án dự phòng, **bên thứ ba phải là doanh nghiệp có chứng nhận quốc tế còn hiệu lực về an toàn thông tin** (Đ34.1-2 — tức ISO 27001 class); thuê quản trị toàn bộ hệ thống cấp 3+ → báo cáo NHNN | [vbpl.vn](https://vbpl.vn/nganhangnhanuoc/Pages/vbpq-toanvan.aspx?ItemID=144532), [Đ33](https://hethongphapluat.com/thong-tu-09-2020-tt-nhnn-quy-dinh-ve-an-toan-he-thong-thong-tin-trong-hoat-dong-ngan-hang-do-ngan-hang-nha-nuoc-viet-nam-ban-hanh/dieu-33), [Đ34](https://hethongphapluat.com/thong-tu-09-2020-tt-nhnn-quy-dinh-ve-an-toan-he-thong-thong-tin-trong-hoat-dong-ngan-hang-do-ngan-hang-nha-nuoc-viet-nam-ban-hanh/dieu-34) |
| **NĐ 53/2022/NĐ-CP Đ26** | DN trong nước cung cấp dịch vụ trong danh mục (viễn thông, **lưu trữ/chia sẻ dữ liệu trên không gian mạng**, TMĐT, thanh toán…) | Dữ liệu cá nhân người dùng + dữ liệu quan hệ phải lưu trong VN | [congbao](https://congbao.chinhphu.vn/van-ban/nghi-dinh-so-53-2022-nd-cp-39253.htm), [mst.gov.vn](https://mst.gov.vn/van-ban-phap-luat/24998.htm) |
| **CTCK (VBSE)** | QĐ 379/QĐ-UBCK (TCCS 01:2021/UBCK), TT 134/2017/TT-BTC | Chuẩn kỹ thuật cho *hệ thống giao dịch trực tuyến* — recon back-office **ngoài perimeter** đó; nhưng VBSE = CTCK thuộc VietinBank ([vbse.vn](https://www.vbse.vn/), [đổi tên 11/2025](https://vietnambiz.vn/chung-khoan-cong-thuong-chinh-thuc-doi-ten-thanh-chung-khoan-vietinbank-2025111814855504.htm)) → văn hóa procurement bank-grade | [dulieuphapluat](https://www.dulieuphapluat.vn/van-ban/linh-vuc-khac-van-ban/quyet-dinh-379qd-ubck-nam-2021-ve-tieu-chuan-co-so-ky-thuat-he-thong-cong-nghe-thong-tin-trong-hoat-dong-cung-cap-dich-vu-giao-dich-chung-khoan-truc-tuyen-tren-thi-truong-chung-khoan-do-uy-ban-chung-khoan-nha-nuoc-ban-hanh-9217.html) |

**Suy ra (phần này là phân tích):**

- **Demo trên cloud nước ngoài với data synthetic/ẩn-danh-thật-sự: không chạm trigger nào ở trên.** Synthetic data không phải DLCN; anonymized-thật-sự (irreversible) cũng ra ngoài phạm vi NĐ13 [suy luận từ định nghĩa DLCN tại Điều 2 NĐ13 — dữ liệu phải "giúp xác định một con người cụ thể"; lưu ý *de-identified còn re-identify được* thì vẫn là DLCN]. Demo của vendor không phải "hệ thống thông tin của tổ chức" theo TT09.
- **Hóa đơn thật (kể cả đã ẩn danh theo kiểu che-tên) vẫn cẩn trọng**: hóa đơn chứa DLCN khi bên bán/mua là cá nhân/hộ kinh doanh; "ẩn danh" nếu còn trace ngược được (giữ MST thật, số HĐ thật) chưa chắc đã thoát NĐ13. Fixture `real_anonymized` hiện có ổn cho demo nội bộ; với data prospect: phải làm anonymize-irreversible hoặc giữ on-prem.
- **Cái duy nhất ép on-prem/self-host ngay cả ở demo: prospect đòi chạy data thật của họ.** Không phải luật — là chính sách phân loại dữ liệu nội bộ CTCK + NĐ13 nếu có DLCN [suy luận từ khung trên]. Trả lời: đúng lúc đó track-4 (dedicated instance) hoặc managed on-prem tỏa sáng — "muốn thử data thật? cài trên máy của anh, 30 phút".
- **Pilot trên real data**: lúc này khách *phải* chạy quy trình Đ33 (đánh giá rủi ro, tiêu chí bên thứ ba Đ34). Hệ quả thực dụng: **giữ tính "chạy được mọi nơi"** (Docker single-container, zero external service bắt buộc — đúng code hiện tại, `app.py` không gọi external nào) là bảo hiểm rẻ nhất cho câu hỏi infosec. Nếu pilot chấp nhận cloud: host ở region VN/SG của provider có ISO 27001 (Hetzner có ISO 27001 cho ops DC [vendor claim, verify khi điền questionnaire]) để khách tick ô Đ34.
- **LLM egress (founder vừa cho phép)**: gỡ được xung đột Q5 ở tầng engineering, nhưng tạo câu hỏi procurement sắc nhất: "business data có rời tenant về OpenAI/Gemini không?" → với CTCK, LLM provider = "bên thứ ba" theo Đ33-34 [suy luận]. **Mitigation rẻ: demo invoice_recon hiện tại deterministic 100% — không gọi LLM** (`pipeline.py` + `DeterministicExecutor`, `llm_gateway.py` chưa wire). Nói thẳng trong demo: "pipeline này không gửi byte nào ra ngoài; evidence verify bằng hash, không cần model". Đó là *điểm mạnh compliance*, không phải thiếu sót. LLM egress chỉ mở khi M-2 ship — lúc đó cần story provider-allowlist/region-pinning.

## 3. (c) demo→pilot→production: phải đúng ngay vs được nợ

**Phải đúng ngay cho demo** (thiếu = mất uy tín hoặc mất luôn demo):

| Hạng mục | Trạng thái code | Cần làm |
|---|---|---|
| **Sealed evidence end-to-end** | ĐÃ CÓ: `seal()` reject empty/failed checks; manifest hash bind input hashes (traceability `evidence_hash`) + deliverable re-hash at close (`deliverable_integrity`) + approver sealed (`_approval_check` ghi `decided_by` vào evidence hash) | **Đừng đụng.** Kịch bản demo mạnh nhất: sửa 1 byte trong xlsx → re-verify → FAIL. Đây là moat, phải là khoảnh khắc trung tâm của buổi demo |
| **Authn + tenant isolation** | **KHÔNG CÓ**: zero auth trên mọi endpoint; `tenant_id` là form/query param → IDOR (`app.py:168-231`); `decided_by` string tự khai, không identity binding | Demo-blocking fix tối thiểu: API key per tenant, tenant derive từ credential (không nhận từ param), approver = authenticated principal. ~1-2 ngày dev, là câu trả lời duy nhất được khi infosec hỏi "ai đọc được data tenant khác" |
| **Durability** | CÓ: SqliteStore + FileCAS, recoverable sau restart (`_rebuild_pipeline`) | Đủ cho demo |
| **TLS + UI shell** | KHÔNG: uvicorn 127.0.0.1, chỉ REST | Non-IT users (kế toán) không đọc được JSON — cần trang upload→run→approve→manifest→download tối giản + Caddy/reverse-proxy TLS. Cái này *đứng trước* mọi quyết định hosting |
| **Retention/GC** | KHÔNG CÓ job dọn `work_dir`/CAS (grep không thấy cleanup/retention trong `src/`) | Cron xóa run >N ngày; nếu không demo chết vì đầy disk vài tuần |

**Được nợ có chủ đích (ghi nợ rõ, không giấu):**

- SSO/RBAC/MFA, audit-log append-only, key rotation → pilot+.
- Postgres, HA, multi-region, backup SLA → production. SQLite + WAL đủ đến vài chục run/ngày [suy luận từ single-writer semantics — đo lại khi có load thật].
- `DataExportPolicy` transport + consent UX — seam đã có (allowlist scrub fail-closed); wire khi có tenant thật đầu tiên (đã là nợ ghi ở Q5).
- SOC 2/ISO 27001 của chính EWCP → chắc chắn bị hỏi ở pilot với CTCK thuộc ngân hàng; chưa có → câu trả lời bridge là "deploy vào infra của anh, không cần tin vendor" + cert của nhà cung cấp DC.
- Sandbox/isolated execution cho code không tin cậy (FoundationAgent/LLM_STEP mới cần) → defer; lúc đó Cloudflare Sandboxes/Containers mới là candidate hợp lý cho per-tenant isolation, không phải hôm nay.

**Trật tự sai lầm cần tránh**: polish dashboard/multi-user trước khi moat (manifest) được demo trọn vẹn. Demo bán *evidence*, không bán UI đẹp.

## 4. (d) Infra tối giản + $/tháng + số tenant + điểm gãy

**Stack**: 1 Docker container (uvicorn + FastAPI + SqliteStore + FileCAS + static UI shell) + Caddy TLS + cron retention. Deps tối thiểu đã verified trong `pyproject.toml` (fastapi, uvicorn, pypdf, openpyxl, multipart — Python 3.11).

| Option | Giá/tháng (đã verify) | Persistence | Fit cho demo |
|---|---|---|---|
| **Hetzner CX23** 2vCPU/4GB/40GB | €3.49 ≈ $3.8, 20TB traffic, có SG | Đĩa thật, persistent | **Chọn** — rẻ nhất/mạnh nhất; 1 box chứa cả demo fleet; per-prospect pilot = VPS riêng €3.49 mỗi cái |
| **Fly.io** shared-cpu-1x 512MB + 1GB volume | ~$3.3–4.2 (SG ×1.269) + volume ~$0.15/GB → **~$4.5–5** | Fly Volume persistent, encrypt-at-rest, snapshot hàng ngày (5 ngày) — nhưng single-server, volume gắn 1 machine | Tốt — nhanh nhất ra URL công khai; lưu ý volume = SPOF, chấp nhận được cho demo |
| **Render** Starter 512MB | $7 + disk $0.25/GB → **~$7.5**; free tier 512MB ngủ sau 15 phút idle → cold start giữa buổi demo = không dùng được | Disk persistent | Được nhưng đắt hơn, yếu hơn |
| **Cloudflare Containers** (trong gói Workers Paid $5) | always-on `lite` ≈ **$6.7–7.5** (over mem ~$1.42 + disk ~$0.32 ngoài 25 GiB-hr/200 GB-hr included); `basic` 1GiB ≈ $12 | **Disk ephemeral hoàn toàn** — container sleep → disk fresh từ image; snapshot "coming soon"; chỉ persist qua FUSE→R2 (chậm) hoặc external | **Sai dụng hôm nay**: EWCP cần SQLite/work-dir sống qua restart — phải viết shim R2/Litestream trước. Đúng dụng *sau này* cho untrusted-code sandbox per-tenant. Worker-mediated ingress only (không TCP/UDP inbound) |
| **Cloudflare Workers thuần** | $5 min | — | **Không chạy được app này**: V8 isolate, 128MB, 64MiB bundle, 30s–5min CPU, không FS/SQLite; Python-via-Pyodide không chạy nổi pypdf+sqlite+FS |

Nguồn giá: [Cloudflare Containers pricing](https://developers.cloudflare.com/containers/platform/pricing/) + [Workers limits](https://developers.cloudflare.com/workers/platform/limits/) + [Containers architecture (ephemeral disk)](https://developers.cloudflare.com/containers/platform-details/architecture/), [fly.io/pricing](https://www.fly.io/pricing/) + [volumes](https://fly.io/docs/reference/volumes/), [render.com/pricing](https://render.com/pricing.md), [Hetzner CX lineup](https://systemadministration.net/hetzner-shakes-up-cloud-pricing/).

**Số tenant demo tối đa trên 1 box $4–8** [suy luận từ stack, không benchmark — ghi falsifier: đo lại bằng load test 10 run đồng thời]:
- Disk-bound: ~10–50MB/run (input zip + invoices + artifacts trong `work_dir`+CAS) → 40GB ≈ 800–3000 run trước khi đầy (chưa có retention → cần cron).
- CPU-bound: mỗi recon run CPU-bound vài giây với batch ~100 docs [giả định từ pypdf/openpyxl profile]; người-xem-demo-paced traffic → 20–50 tenant/prospect chia sẻ 1 box là realistic; số run/ngày chịu được ~50–200.

**Điểm gãy đầu tiên (thứ tự):**
1. **Không authn → IDOR** — gãy *uy tín* trước khi gãy load; fix trước mọi demo public.
2. **Single-process serialization**: `app.state.pipelines` in-memory + 1 uvicorn worker → 2 upload lớn đồng thời = queueing nhìn thấy được; demo pace thì OK, 512MB→1GB RAM cho an toàn parse.
3. **Disk đầy** vì không có GC/retention.
4. SQLite single-writer contention + restart mất pipeline map (đã có rebuild path nhưng `decide()` chậm hơn sau restart).
5. Đến khi có nhiều prospect: ops-thủ-công per-instance của option 4 → automate sau, đừng automate trước khi có demand.

## 5. Phản biện trực tiếp từng ý founder

- **"Giai đoạn đầu chưa triển khai local được, ship sản phẩm hoàn thiện trước"** — Đồng ý, có điều kiện: demo cloud chỉ đứng khi (i) data synthetic/ẩn-danh-irreversible, (ii) có authn tối thiểu, (iii) "sản phẩm hoàn thiện" cho non-IT = có UI upload/download chứ không phải REST. Nếu "hoàn thiện" nghĩa là polish rộng → sai thứ tự, moat là manifest.
- **"LLM multi-provider được phép"** — Đồng ý engineering-wise (gỡ conflict Q5), nhưng ghi rõ: với CTCK, mỗi provider = "bên thứ ba" chịu Đ33-34 gate của khách; demo invoice hiện tại không cần LLM — giữ deterministic-only ở data path như *tính năng bán hàng compliance*.
- **"Sandbox = máy ảo từ gói $5 Cloudflare Worker"** — Ý đúng về giá trị (isolated env rẻ), **sai về sản phẩm**: Workers không phải máy ảo và không chạy được EWCP; Containers (GA 2026-04) mới là máy chủ-container — nhưng disk ephemeral làm nó sai dụng cho app stateful hôm nay. Kết luận: **VPS $3.8–7 cho demo; Cloudflare Sandbox/Containers để research lại khi cần untrusted-code isolation (FoundationAgent era), lúc đó ephemeral + backup/restore API mới là feature**. Ước tính $5/mo vẫn đúng bậc giá — không phải breakthrough so với VPS.
- **"Chiến lược ban đầu demo như này có ổn không?"** — Ổn, nếu demo = hosted-synthetic + track dedicated-instance cho real data, và nếu ghi pivot vào DECISIONS_2026-10.md trước khi code session sau đọc doc cũ.

## 6. Đề xuất ghi decision mới (cho founder, để orchestrator/sau hợp nhất)

1. Demo deploy model: **hosted shared demo (synthetic-only) + dedicated-instance-per-pilot + managed on-prem ở production** — thay constraint "data lưu tại doanh nghiệp" thành "business data của khách không lưu trên shared demo cloud; demo public chỉ chứa data synthetic/anonymized".
2. Demo-blocking work item: authn tối thiểu + tenant-bind + UI shell + retention job (xếp trước M-1 polish khác).
3. Cloudflare: kết luận research — Workers ≠ VM; Containers/Sandbox ghi vào backlog "untrusted execution" (M-3+), không dùng cho demo.
4. LLM egress: demo data path deterministic-only; LLM egress khi M-2 kèm provider-allowlist story cho regulated prospects.

## Nguồn chính

- Code: `src/ewcp/api/app.py`, `src/ewcp/kernel/evidence.py`, `persistence.py`, `runtime/llm_gateway.py`, `policy/export.py`, `outcomes/invoice_recon/spec.py` trên `devin/1790931539-m1-intake@cebe22d`.
- Pháp lý: [NĐ13/2023](https://congbao.chinhphu.vn/van-ban/nghi-dinh-so-13-2023-nd-cp-39228/44543.htm) · [cổng BCA — hồ sơ chuyển DLCN](https://baovedlcn.gov.vn/thu-tuc-hanh-chinh/ho-so-danh-gia-tac-dong-chuyen-du-lieu-ca-nhan-ra-nuoc-ngoai) · [TT09/2020/TT-NHNN](https://vbpl.vn/nganhangnhanuoc/Pages/vbpq-toanvan.aspx?ItemID=144532) · [Đ33](https://hethongphapluat.com/thong-tu-09-2020-tt-nhnn-quy-dinh-ve-an-toan-he-thong-thong-tin-trong-hoat-dong-ngan-hang-do-ngan-hang-nha-nuoc-viet-nam-ban-hanh/dieu-33) · [Đ34](https://hethongphapluat.com/thong-tu-09-2020-tt-nhnn-quy-dinh-ve-an-toan-he-thong-thong-tin-trong-hoat-dong-ngan-hang-do-ngan-hang-nha-nuoc-viet-nam-ban-hanh/dieu-34) · [NĐ53/2022](https://congbao.chinhphu.vn/van-ban/nghi-dinh-so-53-2022-nd-cp-39253.htm) · [TCCS 01:2021/UBCK](https://www.dulieuphapluat.vn/van-ban/linh-vuc-khac-van-ban/quyet-dinh-379qd-ubck-nam-2021-ve-tieu-chuan-co-so-ky-thuat-he-thong-cong-nghe-thong-tin-trong-hoat-dong-cung-cap-dich-vu-giao-dich-chung-khoan-truc-tuyen-tren-thi-truong-chung-khoan-do-uy-ban-chung-khoan-nha-nuoc-ban-hanh-9217.html)
- Infra: [CF Containers pricing](https://developers.cloudflare.com/containers/platform/pricing/) · [Workers limits](https://developers.cloudflare.com/workers/platform/limits/) · [Containers GA 2026-04-13](https://developers.cloudflare.com/changelog/post/2026-04-13-containers-sandbox-ga/) · [Container architecture](https://developers.cloudflare.com/containers/platform-details/architecture/) · [Sandbox SDK](https://developers.cloudflare.com/sandbox/) · [Fly pricing](https://www.fly.io/pricing/) · [Fly volumes](https://fly.io/docs/reference/volumes/) · [Render pricing](https://render.com/pricing.md) · [Hetzner CX](https://systemadministration.net/hetzner-shakes-up-cloud-pricing/)
- VBSE = CTCP Chứng khoán VietinBank (HOSE: CTS): [vbse.vn](https://www.vbse.vn/), [vietstock profile](https://finance.vietstock.vn/CTS/profile.htm)
