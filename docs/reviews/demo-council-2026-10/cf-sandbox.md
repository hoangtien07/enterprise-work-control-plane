# Verify: Cloudflare Workers $5 làm sandbox cho EWCP

**Chuyên gia:** Cloudflare sandbox verifier · **Ngày:** 2026-10-02 · **Repo:** `enterprise-work-control-plane@devin/1790931539-m1-intake`

## TL;DR — verdict trước

1. **Premise của founder đúng hướng nhưng sai component.** Gói $5/tháng (Workers Paid) **không phải "máy ảo"** — Workers là V8 isolates, không chạy được binary/kernel Python của EWCP. Thứ giống "máy ảo" là **Containers + Sandbox SDK**, vốn *đi kèm* gói $5 nhưng tính tiền theo usage riêng trên quota included. [nguồn: workers pricing, containers pricing]
2. **EWCP không cần "sandbox cho LLM-generated code"** — invariant 6 cấm model output thành code được thực thi (`AGENTS.md` #6). Nhu cầu sandbox thật là: (i) hosting demo, (ii) per-tenant isolation khi multi-tenant hosted, (iii) cách ly xử lý file upload không-tin (PDF parser là attack surface). CF Sandbox fit (ii)+(iii) nhưng **không phải đường rẻ/đơn giản nhất hôm nay**.
3. **Cho demo hiện tại: VPS €3.5–6.5/tháng thắng** — chạy nguyên stack Python/FastAPI/SQLite hiện có, disk persistent, và khớp hướng managed-deploy+handover (Q5). CF Sandbox chỉ nên kích hoạt khi có nhu cầu hosted multi-tenant hoặc untrusted-execution thật — và khi đó cân nhắc cả E2B/Modal/Fly Sprites (drive được từ Python trực tiếp) trước khi commit vào mô hình Worker-TS của Cloudflare.
4. **Trả lời "chiến lược demo này có ổn không":** hướng hosted-demo ổn; nhưng chọn "$5 CF Worker làm sandbox" như câu chữ hiện tại là chọn nhầm đơn vị hạ tầng — cần quyết *mục đích* của sandbox trước, rồi mới chọn substrate.

---

## (a) Gói $5 Workers Paid gồm gì THẬT

Nguồn: https://developers.cloudflare.com/workers/platform/pricing/ (truy cập 2026-10-02) — [vendor claim theo nghĩa "trang giá chính thức của vendor"].

| Component | Included trong $5/tháng | Overage |
|---|---|---|
| Requests | 10 triệu/tháng | $0.30/triệu |
| CPU time (Worker) | 30 triệu CPU-ms/tháng | $0.02/triệu CPU-ms |
| Wall-clock duration | Không tính tiền, không limit | — |
| CPU cap per invocation | **5 phút max** (default 30s); 15 phút cho Cron/Queue consumer | — |
| Durable Objects | Có quota riêng included trong plan | metered |
| Workers KV, Hyperdrive, Pages Functions | Có quota included | metered |
| Egress | Không tính tiền | — |

**Containers** (substrate mà Sandbox SDK chạy trên) — https://developers.cloudflare.com/containers/pricing/:

- Free tier: **N/A** — Containers *bắt buộc* Workers Paid ($5 tối thiểu).
- Included trong $5: **memory 25 GiB-giờ/tháng**, **CPU 375 vCPU-phút/tháng**, **disk 200 GB-giờ/tháng**, egress 1TB (NA/EU).
- Overage: mem $0.0000025/GiB-s · CPU $0.00002/vCPU-s · disk $0.00000007/GB-s · egress $0.025/GB.
- Billing per-10ms chỉ khi container *đang chạy*; scale-to-zero mặc định (sleep sau timeout).
- Sandbox SDK còn charge thêm: Workers requests + Durable Objects (mỗi sandbox = 1 DO) + Workers Logs nếu bật. https://developers.cloudflare.com/sandbox/platform/pricing/

**Sandbox SDK** — https://developers.cloudflare.com/sandbox/ + changelog:

- **Trạng thái: GA 2026-04-13** (cùng Containers) — https://developers.cloudflare.com/changelog/post/2026-04-13-containers-sandbox-ga/ ; blog https://blog.cloudflare.com/sandbox-ga/. SDK đang 0.8.x→1.0 preview (`@cloudflare/sandbox@next`) — API còn chuyển tiếp. GitHub README vẫn ghi "Beta" — doc GA mới hơn, tôi tin changelog.
- **Exec model:** `getSandbox(env.Sandbox, id)` → exec shell command tùy ý, file ops, background processes, code interpreter persistent (Python + JS contexts, rich output), preview URLs cho HTTP service trong sandbox, terminal WebSocket, git ops. **Arbitrary code — không chỉ Node:** container chạy Linux đầy đủ, Python có sẵn (docs demo pandas), custom Dockerfile image được hỗ trợ (image ≤ disk của instance).
- **Isolation:** "each container instance runs inside its own VM" — https://developers.cloudflare.com/containers/platform-details/ [vendor claim]. Chỉ linux/amd64.
- **Egress control:** block/allow/intercept outbound HTTP từ sandbox, inject auth headers từ Worker — https://developers.cloudflare.com/sandbox/ (mục "Handle outbound traffic").
- **Limits:** instance lite (1/16 vCPU, 256MiB, 2GB) → standard-4 (4 vCPU, 12GiB, 20GB); custom 1–4 vCPU, ≤12GiB, ≤20GB. Account caps: 6TiB mem, 1500 vCPU, 30TB disk concurrent; 50GB image storage. https://developers.cloudflare.com/containers/platform-details/limits/
- **Lifetime/persistence — điểm yếu lớn nhất:** idle ~10 phút (default, `sleepAfter` configurable; `keepAlive: true` tồn tại) → container stop → **disk mất hết** ("All disk is ephemeral"; snapshots "coming soon"; FUSE-mount R2/S3 có nhưng không phải perf native SSD). SIGTERM → SIGKILL sau 15 phút. Cold start 1–3s. Không inbound TCP/UDP — mọi request đi qua Worker→DO, HTTP only.
- **Subrequest limit:** HTTP transport: mỗi SDK op = 1 subrequest (Paid: 1000/request); RPC transport khắc phục.

---

## (b) Map vào nhu cầu EWCP

Nhu cầu lấy từ repo thật: kernel Python + FastAPI intake + SQLite entities + filesystem CAS (`DEVELOPMENT_STRATEGY.md` §3), pipeline deterministic openpyxl/pypdf (spec 001), `tenant_id` partition key (Q4), LLM output = lựa chọn không phải code (invariant 6), durable WorkRun + `AWAITING_APPROVAL` (M-H fix ở M-0.5).

| Nhu cầu | CF Sandbox SDK fit? | Bằng chứng / gap |
|---|---|---|
| Chạy pipeline Python (openpyxl/pypdf, pandas) | ✅ | Full Linux container, Python sẵn, custom Dockerfile cho deps; exec/runCode Python [docs] |
| Chạy kernel FastAPI + uvicorn | ⚠️ được nhưng đau | Kernel là Python — Sandbox SDK là **TypeScript API gọi từ Worker**. Hoặc (i) nhét cả FastAPI app vào container, expose qua preview URL/Worker route — được, nhưng control plane vẫn phải là Worker TS để điều phối; hoặc (ii) viết lại intake bằng Worker — re-architect. [suy luận từ mô hình Worker→DO→container] |
| Per-tenant isolation | ✅ | Mỗi sandbox ID = VM-container riêng [vendor claim]; pattern `getSandbox(env, \`tenant-${id}\`)` là documented use case |
| Persistent filesystem (WorkRun durable, CAS, SQLite) | ❌ **Gap cứng** | Disk ephemeral — sleep → mất hết. Phải route persistence ra ngoài: DO SQLite / R2 FUSE-mount (perf caveat) / external store. EWCP đã thiết kế state ra ngoài (SQLite + CAS seam) nên *không fatal*, nhưng là work thêm |
| Untrusted file processing (PDF/XML từ khách) | ✅ | Đúng use case isolation; egress interception map được vào tư tưởng capability-gateway (cho phép/deny outbound) |
| LLM-generated code execution | ✅ nhưng **EWCP không cần** | Invariant 6: model output không bao giờ thành code được thực thi — use case headline của Sandbox SDK không áp dụng |
| Long-running WorkRun (>5 phút) | ✅ trong container | Worker chỉ 5-min CPU cap — mọi compute dài phải ở container; WorkRun vài-phút-vài-nghìn-hóa-đơn (spec 001) fit container thoải mái |
| Managed-deploy/handover tới infra khách (Q5) | ❌ | CF là cloud của Cloudflare — ngược hướng "data lưu tại doanh nghiệp" (constraint 2026-10-01). Founder đã nới cho *demo phase*, nhưng đây là lựa chọn có hệ quả moat |
| Cost @ demo scale | ✅ rẻ | ~75 recon-runs 5-phút @standard-1/tháng trong $5 (tính: 25GiB-hr ÷ (4GiB×300s)); ~$0.006/run overage. Gần như free ở quy mô demo |

**Kết luận (b):** CF Sandbox *technically* chạy được pipeline Python và per-tenant isolation tốt; hai gap thật là (1) disk ephemeral đụng durable-state model và (2) control plane buộc Worker-TS trong khi kernel là Python — cả hai đều workaround được nhưng là chi phí kiến trúc thật, không phải "$5 mua máy ảo xong".

---

## (c) So sánh alternatives (cùng mục đích + cost)

Chuẩn hóa: **cost của 1 run 5-phút kiểu recon @ ~1vCPU/1GiB** + floor phí tháng; isolation; ops burden. Nguồn dưới bảng.

| Option | $/tháng floor | ~Cost/run 5-phút | Isolation | Ops burden | Fit EWCP |
|---|---|---|---|---|---|
| **CF Workers Paid + Sandbox SDK** | $5 | ~$0.006 (75–150 runs nằm trong quota) | Per-VM container [vendor claim] | Worker TS control plane + state ngoài | Khá nếu đã commit CF; TS-lock-in |
| **VPS (Hetzner CX23/CX33, Docker)** | €3.49–5.49 | $0 marginal (flat) | Process/container (shared kernel); thêm `runsc` gVisor nếu cần | Tự vận hành 1 máy — thấp nhất cho 1 app | **Cao nhất cho demo** — giữ nguyên stack, disk persistent, khớp Q5 |
| **E2B** | $0 hobby / $150 Pro | ~$0.0055 | Firecracker microVM | API/SDK (Python có), zero-ops | Cao cho untrusted-exec; Hobby cap runtime 1h, 20 concurrent |
| **Fly Sprites** | $0 (metered) | ~$0.0095 | Firecracker microVM | API/CLI/Python SDK | **Persistent disk + checkpoint** — khác biệt duy nhất vs CF ephemeral |
| **Fly Machines** | $0 (metered) | ~$0.0027/h≈$0.0002/run-equivalent khi on-demand | Firecracker microVM | Machines API + volumes | Cần tự build sandbox UX; volumes persistent |
| **Modal** | $0 ($30/mo credits) | ~$0.008 | gVisor (Sentry) | **Python-native SDK** | Cao — drive thẳng từ kernel Python, SOC2 |
| **Daytona Cloud** | $0 ($200 credits) | ~$0.0055 | Container (Docker-native; microVM/enterprise qua BYOC [vendor claim]) | API/SDK | Stateful filesystem preserved; mới, nhỏ |
| **gVisor/Firecracker tự host** | VPS €3.5–5.5 (gVisor) / bare-metal €50+ (Firecracker) | $0 marginal | gVisor mạnh / Firecracker mạnh nhất | Cao nhất — KVM/nested-virt, kernel ops | Sớm nhất khi đã có volume + compliance kéo; **premature hôm nay** |
| **Docker-on-VPS (multi-tenant mềm)** | €3.5–5.5 | $0 marginal | namespaces — yếu nhất cho untrusted code | Thấp | Đủ cho deterministic pipeline + trusted code |

Nguồn: CF pricing+limits (URLs trên) · E2B https://e2b.dev/docs/faq/calculate-sandbox-price + https://e2b.mintlify.app/docs/billing · Fly https://fly.io/pricing/ + https://fly.io/sprites/ · Modal https://modal.com/pricing + https://modal.com/docs/guide/sandbox · Daytona https://www.daytona.io/pricing · Hetzner https://www.hetzner.com/cloud/cost-optimized/ + systemadministration.net (2025-11) · E2B self-host reqs https://github.com/e2b-dev/infra/blob/main/DEV-LOCAL.md · Modal gVisor https://modal.com/resources/run-untrusted-code-safely · Firecracker https://github.com/firecracker-microvm/firecracker.

---

## (d) Verdict

**CF Workers $5 có đủ làm sandbox cho EWCP không?**

- **Không, nếu hiểu "máy ảo $5" theo nghĩa đen** — $5 mua Workers Paid + quota; sandbox là Containers metered trên đó. Nhưng ở quy mô demo (vài chục–trăm runs/tháng, run vài phút) thì usage nằm gọn trong quota → *hiệu quả* ~$5/tháng là đúng.
- **Có — cho use case hẹp: isolated execution của workload Python per-run/per-tenant ở quy mô demo–early.** Nó mạnh ở: isolation theo-ID, egress HTTP interception, scale-to-zero, gần-free quota.
- **Không — cho hosting toàn-bộ sản phẩm demo** nếu tiêu chí là ít thay đổi kiến trúc nhất: ephemeral disk + Worker-TS control plane + state phải đẩy ra ngoài = rewrite đáng kể so với `uvicorn + SQLite + CAS` trên một VPS.

**Gì đáng giá nhất theo phase [khuyến nghị của verifier — founder quyết]:**

1. **Bây giờ (demo phase):** 1 VPS €5.49 (Hetzner CX33 4vCPU/8GB) chạy nguyên stack + Docker. Rẻ, persistent, giữ câu chuyện "không SaaS hóa dữ liệu khách" cho moat, và deploy-model giống hệt managed-deploy/handover Q5 → ít rework khi đi on-prem sau. Thêm `runsc` (gVisor, open-source, chạy được trên VPS) khi bắt đầu nhận file không-tin từ khách thật.
2. **Khi cần hosted multi-tenant/untrusted-exec:** benchmark 3 cái Python-driveable trước — **Modal** ($30/mo credits, gVisor, Python-native), **E2B** (Firecracker, $100 credits, OSS self-hostable sau này), **Fly Sprites** (persistent disk + checkpoint — duy nhất có). CF Sandbox chỉ thắng khi đã quyết sống trong hệ CF (Worker+DO+R2) — lúc đó nó rất rẻ.
3. **Firecracker/bare-metal tự host:** DEFER — chỉ khi volume lớn hoặc compliance kéo (giống tinh thần "abstraction pulled, not pushed" + G3 substrate gating).

**Falsifier cho khuyến nghị này:** nếu thực nghiệm cho thấy (i) demo cần >150 run/ngày burst (quota + VPS đơn lõi nghẽn), hoặc (ii) khách demo yêu cầu isolation chứng-chỉ (gVisor/microVM) ngay từ đầu, hoặc (iii) team đã quyết hệ CF cho phần còn lại của stack → đổi xếp hạng.

## Risks / caveats

- [vendor claim] "own VM" của CF Containers chưa kiểm chứng độc lập; yêu cầu threat-model S4 xác nhận trước khi chạy dữ liệu khách thật trên đó.
- Egress interception của Sandbox ở mức HTTP — kênh exfil non-HTTP (DNS/raw socket trong container) chưa rõ có bị chặn không [chưa đủ dữ kiện — cần đọc docs sâu hơn hoặc test].
- Disk ephemeral: nếu team quên route persistence ra ngoài, WorkRun durable (M-H vừa fix) bị phá lặng lặng — worst failure mode là *im lặng mất state*.
- Always-on container đắt nhanh: standard-1 keepAlive idle ≈ **$27–32/tháng overage** (mem+disk) — không phải "$5".
- Data residency: VBSE/CTCK regulated — invoice data tài chính chạy qua edge-cloud US-controlled sẽ là câu hỏi procurement/compliance (PDPD NĐ13 cross-border) [suy luận — chưa legal review]. Demo nên dùng data ẩn danh dù deploy đâu.
- Vendor lock-in: Sandbox SDK + DO model không portable; 1.0 preview đang migrate API.
- Founder quote "máy ảo từ gói $5" có nguy cơ được đọc nhầm thành commit kỹ thuật — report này đề xuất ghi decision rõ là "đổi hướng deploy-model", không phải "đã chọn Cloudflare".
