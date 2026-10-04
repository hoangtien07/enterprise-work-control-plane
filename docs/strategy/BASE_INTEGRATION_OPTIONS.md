# BASE_INTEGRATION_OPTIONS — phương án tích hợp sâu vào repo base + migrate theo version

**Ngày:** 2026-10-03 · **Context:** sau competitive-council (`docs/reviews/competitive-council-2026-10/`) — spike S PASS (graft extension khả thi), red-team NO_GO (sidecar topology sai chiến lược). Founder đề xuất: *"tích hợp sâu vào deer-flow hoặc repo khác phù hợp hơn, tập trung triển khai product, bản cập nhật mới từ repo base migrate theo version"*.

**Trả lời trước:** mô hình này là **vendor-fork tracking upstream** — chuẩn ngành (vd: các distro Linux, Supabase fork, n8n white-labels). Làm được, với điều kiện kỷ luật boxing code tùy biến. deer-flow có release cadence thật (`v2.0.0`, `v2.1.0`, nhánh `2.0.x-dev`/`2.1.x-dev` — verify qua `git ls-remote --tags`) → migrate theo tag khả thi. Điểm then chốt: **red-team NO_GO là NO_GO cho topology "sidecar", không phải NO_GO cho "dùng deer-flow"** — tích hợp sâu đúng cách sửa được phần lớn phản biện.

---

## 0. Red-team NO_GO xét lại dưới góc độ deep-integration

| Phản biện của red-team | Deep-fork có giải quyết không |
|---|---|
| Runtime của người khác sở hữu front-door → moat thành plugin | **Giải quyết được** bằng governed fast-path: middleware trước lead-agent phân luồng — intent thuộc outcome pack đã đăng ký → đường governed deterministic thẳng vào kernel; intent exploratory → lead_agent của họ. Kernel vẫn là system-of-record cho outcomes; agent tổng quát chỉ là *một lane*. Đúng `ExecutionStrategy.FOUNDATION_AGENT` — runtime ở dưới kernel, không trên nó. |
| Interrupt chỉ model-mediated (không deterministic) | **Giải quyết được** — trong fork ta sở hữu middleware: fast-path phát `human_input` artifact qua `Command` (spike đã verify card render) rồi dừng turn — không cần model tự quyết định gọi `ask_clarification`. |
| Sidecar tạo dual system-of-record (thread ↔ WorkRun) | **Giải quyết được một phần** — tích hợp sâu cho phép mount EWCP in-process trong gateway (cả hai FastAPI) + linkage table `thread_id ↔ workrun_id` chung sqlite → 3 proc, 1 hop ít hơn, đồng nhất qua restart. |
| Super-agent powers = phần governed phải cấm | **Không giải quyết, nhưng đổi tính chất** — trong deep-fork ta *không muzzle* mà *phân luồng*: governed lane giữ prevention>proof; exploratory lane cho phép agent tự do nhưng **không bao giờ phát sealed manifest** (UNVERIFIED lane — đúng thesis: exploratory ≠ governed). Demo lead bằng governed lane; lane exploratory là bonus "còn làm được cả việc mở" — nhưng cần gắn nhãn rõ trong UI để không loãng claim (fake-breadth trap). |
| Moat-visible surfaces phải tự viết dù chọn base nào | **Vẫn đúng** — xlsx preview, decision inbox, manifest card, verify page, VN i18n = custom components trong mọi phương án. Deep-fork chỉ đổi chỗ viết: thêm vào `frontend/src/ewcp/` (file mới) thay vì app riêng. |
| 4 proc deploy vs managed-deploy vào infra khách | **Cải thiện, không triệt tiêu** — in-process mount còn ~3 proc (nginx+gateway(+kernel)+frontend); vẫn nặng hơn 1 proc nhưng chấp nhận được cho demo cloud; on-prem sau đóng gói docker-compose. |

**Kết luận điều chỉnh:** với deep-fork + governed fast-path, verdict sửa thành **GO_WITH_CONDITIONS** — điều kiện là kỷ luật boxing (§2) + fast-path deterministic (§3) + lane labeling (§0 dòng 4).

---

## 1. Ba phương án

### PA-A — Deep-fork deer-flow (vendor-fork, tích hợp sâu đúng nghĩa) — *khuyến nghị nếu chọn deer-flow*

**Repo:** fork `bytedance/deer-flow` → repo private `hoangtien07/ewcp-product` (tên tùy ý). Đây là **product repo** — không phải fork-readonly.

**Cấu trúc code tùy biến (boxing — toàn bộ ở thư mục mới, không rải rác):**

```
deer-flow-fork/
├── backend/extensions/sources/ewcp-packs/     # extension đã build trong spike (~300 LOC)
│     └── ewcp_packs/plugin.py                  #   tools + routers + governed fast-path middleware
├── backend/packages/ewcp-kernel/               # vendored kernel EWCP (packages cùng cấp extension-api)
│     #  → hoặc giữ kernel trong repo EWCP riêng, fork chỉ `uv` source-dep — chọn theo Q21
├── frontend/src/ewcp/                          # governed surfaces: decision inbox, manifest card,
│     #    xlsx preview, verify page, VN labels — TẤT CẢ file mới
└── docs/ewcp/ + UPSTREAM_TOUCH.md             # registry các file upstream bị chạm (xem dưới)
```

**Touch-list (file upstream bị sửa — mục tiêu ≤8, mỗi dòng ghi vào `UPSTREAM_TOUCH.md`):**
- `backend/pyproject.toml` + `uv.lock` — extension install (installer của họ tự ghi, không tính touch thủ công)
- `config.yaml` — block `plugins:` + model entries (operator config, không phải code)
- frontend nav/menu — thêm entries "Hộp duyệt" / "Xác minh" (1–2 file)
- `backend/app/gateway/…` — mount EWCP app in-process (1–2 file, chỉ nếu chọn in-process mount)
- `deerflow/models/patched_openai.py` — **không sửa**; dùng native `ChatGoogleGenerativeAI` qua config (đã verify workaround); fix upstream làm PR riêng

**Topology sau tích hợp sâu:**
```
browser → Next.js :3000 (upstream UI + src/ewcp/* surfaces)
        → Gateway FastAPI :8001
            ├─ fast-path middleware (ewcp-packs): intent ∈ registered outcomes
            │     → ewcp-kernel in-process → WorkRun → manifest → sealed artifacts
            │     → human_input cards (deterministic, spike-verified render)
            └─ exploratory lane → lead_agent (LangGraph) như upstream
        → sqlite: linkage thread_id ↔ workrun_id (1 bảng thêm vào)
```
3 proc (nginx optional ở demo). Kernel là system-of-record cho governed; thread state của họ phục vụ chat/artifacts lane.

**Migrate theo version:**
- Track `vX.Y.Z` tags, KHÔNG track main. Sync theo nhịp minor (v2.1.0 mới ra → sync hàng tháng/quý, không mỗi commit).
- Sau mỗi merge: chạy **contract test suite** = spike kill-criteria codified (extension load 1/1, tool đăng ký, artifact human_input render, sidecar→kernel flow) + diff `UPSTREAM_TOUCH.md` files.
- Budget ~0.5 session/minor bump trong giai đoạn extension-api `0.2` (<1.0 — v1 đã bị bỏ hẳn ở 2.0, churn còn khả năng lặp 1–2 lần).
- Pin tag trong `UPSTREAM_BASE` file; merge = `git merge vX.Y.Z` trên branch sync riêng → review touch-list conflicts → test → merge main.

**Effort → frontier-feel demo:** spike graft đã xong (1 session). Còn: governed surfaces `src/ewcp/` (~2–2.5), fast-path deterministic + linkage (~0.5–1), deploy+auth bridge (~0.5–1), hardening (~0.5). **Tổng ≈ 4.5–6 sessions** — giống estimate red-team nhưng giờ có thêm governed-lane UX + exploratory lane "đã mua".

**Mua được thật:** workbench mature (threads/streaming/upload/artifact list/auth OIDC-PAT/console), extension contract designed-for-graft, exploratory super-agent lane như bonus, upstream momentum 83k★ + tag cadence → cập nhật UI/agent improvements theo version.

**Trả:** monorepo 99MB + Node/pnpm/Next.js vào shop Python; extension-api 0.2 churn; 3 proc; lane exploratory cần nhãn rõ; 2 hệ build (uv + pnpm).

### PA-B — Transplant: EWCP là product, mượn workbench shell của deer-flow — *khuyến nghị nếu ưu tiên demo nhanh/deterministic*

**Repo:** giữ `enterprise-work-control-plane` làm product repo duy nhất. Copy `frontend/` của deer-flow (MIT) vào `web/` — **một lần, không tracking upstream** — strip còn workbench shell, rewire API sang EWCP FastAPI + thêm governed components.

**Khác PA-A căn bản:** 1 proc backend của ta, 1 system-of-record, governed path không bao giờ qua agent loop của họ (không có lead_agent trong deploy — chỉ lấy UI). Migrate upstream = re-port thủ công khi thật sự cần component mới (hiếm — UI governed của ta sẽ diverge nhanh theo domain).

**Mua:** UI mature ngay, deploy shape 1-proc như hiện tại, deterministic tuyệt đối, mọi surface cạnh API mình.
**Trả:** mất phần hay nhất của deer-flow (agent loop + channels + console); "migrate theo version" gần như không còn nghĩa vì chỉ transplant frontend; nếu sau này muốn exploratory lane → lại phải port runtime.
**Effort ≈ 3–3.5 sessions** (thấp nhất, variance thấp nhất).

### PA-C — Repo khác phù hợp hơn deer-flow cho deep-fork? (re-check nhanh theo tiêu chí mới)

Tiêu chí deep-fork+version-tracking: license sạch × seam extension ổn định × momentum upstream × fit ontology.

| Candidate | Deep-fork viable? | Lý do |
|---|---|---|
| **ii-agent** (Apache-2.0) | Có — full product (auth+billing+UI) | Nhưng ~3.4k★, commit chậm → "migrate theo version" ít giá trị; seam mỏng hơn deer-flow (toolkit decorator + middleware patch, không extension contract) → merge friction cao hơn dù nhỏ hơn |
| **OpenHands agent-server + SDK** (MIT) | Có — seam `ToolDefinition`/`ToolExecutor` sạch | Nhưng UI = dev console (không phải business workbench); tenancy ở OpenHands-Cloud license riêng → phải tự build UI + tenancy → mất lý do adopt |
| **Dify** | Không — license cấm multi-tenant service (đúng mô hình của ta); 13 services | Loại ngay cả khi waive demo (prod sẽ vướng) |
| **Suna/Kortix** | Không — ELv2 cấm hosted service | Loại |
| **n8n/Activepieces/Windmill/Kestra** | Không — sai ontology (flow ≠ TaskRequest) + SUL/AGPL/ee-gated đúng phần approval | Đã verify trong repo-base council |

**Kết:** deer-flow vẫn là deep-fork candidate tốt nhất trong tập đã verify — không cần mở lại search trừ khi founder muốn evaluate thêm (lúc đó dùng council khác).

---

## 2. Điều kiện bắt buộc nếu chọn PA-A (kỷ luật vendor-fork)

1. **Boxing rule:** mọi code tùy biến chỉ trong `extensions/sources/ewcp-packs/`, `frontend/src/ewcp/`, `docs/ewcp/` — file mới 100%. Chạm file upstream → bắt buộc dòng trong `UPSTREAM_TOUCH.md` (file, lý do, cách nhận biết conflict). Mục tiêu ≤8 file.
2. **Governed fast-path bắt buộc:** intent thuộc outcome packs không bao giờ vào lead_agent — middleware phân luồng trước. Đây là điểm làm governed path deterministic, đồng thời giữ kernel là owner của outcomes.
3. **Lane labeling:** exploratory lane trong UI gắn nhãn "không niêm phong / UNVERIFIED" — chống fake-breadth trap phá moat ngay trong demo.
4. **Contract tests sau mỗi upstream merge** (codify từ spike): extension loads, tools registered, human_input artifact → card, pending_questions → interrupt, `/api/ewcp/*` reachable.
5. **Pin tag + sync cadence**, không track main; budget migrate 0.5 session/minor trong khi extension-api <1.0.
6. **Không sửa `patched_openai.py`** — model adapter qua `use:` config; bug `thought_signature` làm PR upstream riêng (tốt cho quan hệ + giảm diverge).
7. **Deploy shape:** demo cloud = 3 proc docker-compose; on-prem sau = cùng compose vào infra khách (không tách riêng chuỗi service riêng rắc).

## 3. Bảng so sánh + khuyến nghị

| | PA-A deep-fork | PA-B transplant | PA-C repo khác |
|---|---|---|---|
| Sessions → frontier-feel demo | ≈4.5–6 | ≈3–3.5 | deer-flow vẫn tốt nhất (≈5+) |
| Upstream updates theo version | ✅ thật sự (tags, extension contract) | ❌ one-time graft | ii-agent: cadence yếu; OpenHands: UI sai |
| Governed path deterministic | ✅ với fast-path (điều kiện 2) | ✅ mặc định | — |
| Procs deploy | 3 (từ 4 nhờ in-process mount) | 1 | — |
| Exploratory lane "đã mua" | ✅ (đúng chỗ: lane, không phải owner) | ❌ | — |
| Variance/rủi ro | Trung (contract churn 0.2, 2 build systems) | Thấp | Cao |
| Fit thesis (runtime dưới kernel) | ✅ nếu kỷ luật điều kiện 1–2 | ✅✅ tự nhiên | — |

**Khuyến nghị của tôi (evidence-based, không áp đặt):** nếu ưu tiên của founder là *độ trưởng thành product cảm nhận được + mượn upstream momentum* (đúng như founder diễn đạt) → **PA-A** với 7 điều kiện §2 — moat được bảo vệ bằng fast-path + lane labeling chứ không bằng topology. Nếu ưu tiên là *demo sớm nhất, ít variance* → **PA-B**, chấp nhận mất exploratory lane và upstream tracking.

Cả hai đều không mâu thuẫn mãi mãi: PA-B trước cũng không đóng cửa PA-A sau (surfaces viết trên API của ta port được sang `src/ewcp/` khi adopt fork).

## 4. Câu hỏi chặn cho founder

- **Q19 (đổi tên từ council trước): chọn PA-A hay PA-B?** (PA-C = deer-flow vẫn tốt nhất trong nhóm base.)
- **Q20 — kernel ở đâu trong PA-A:** (i) vendored trong fork (`backend/packages/ewcp-kernel/` — 1 repo product, merge kernel = submodule/copy định kỳ) hay (ii) repo EWCP riêng, fork dep qua `uv` path/git source (2 repo, kernel giữ cadence riêng)? Khuyến nghị (ii): kernel = moat + cadence riêng, fork chỉ là distribution.
- **Q21 — exploratory lane trong demo:** cho lead_agent tổng quát xuất hiện với nhãn UNVERIFIED, hay ẩn hẳn để demo tập trung governed? (Ẩn = demo sắc hơn nhưng ít "wow breadth".)

## 5. Tham chiếu evidence

- Spike S (PASS + gaps): `docs/reviews/competitive-council-2026-10/04-spike-S-evidence.md`
- Red-team NO_GO→điều chỉnh: `docs/reviews/competitive-council-2026-10/03-red-team-deerflow.md`
- Frontier flat-stack benchmark: `docs/reviews/competitive-council-2026-10/01-frontier-stack-audit.md`
- Repo-base fit (deer-flow winner trong nhóm): `docs/reviews/repo-base-council-2026-10/`
- Release cadence verify: `git ls-remote --tags github.com/bytedance/deer-flow` — v2.0.0 (2026), v2.1.0, nhánh `2.x.x-dev` theo minor.
