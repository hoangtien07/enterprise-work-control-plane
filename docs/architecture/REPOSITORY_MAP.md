# Repository Map — EWCP ecosystem

Trạng thái: **đang áp dụng** (post repo-governance audit 2026-10-08).
Source of truth cho: repo nào làm gì, nhánh nào là base, code loại nào
chỉ được sở hữu ở đâu. Mọi task đều phải có `target repo` + `target base
branch` rõ ràng trước khi spawn worker.

## 1. Topology (4 active + 1 vendor mirror)

```
User ──▶ ewcp-product ──HTTP/M2M──▶ enterprise-work-control-plane
        (DeerFlow: chat/agent/       (EWCP kernel: packs/contracts/
         workspace/sandbox)           seal/verify/ledger/MCP shim)
                                              │ typed invoke_capability
                                              ▼
                                     erp-enterprise-app
                                     (Frappe app: erp-ewcp-bridge
                                      module — scoped reads, atomic
                                      whitelisted writes, idempotency)
                                              │ in-ERP
                                              ▼
                                     erpnext (VENDOR MIRROR — v16)

erp-platform-deploy: compose/envs/backup/version pins + release manifest
```

General-lane intent chạy native trên DeerFlow — KHÔNG buộc qua kernel.
Kernel chỉ trong path khi cần governed capability.

## 2. Per-repo contract

| Repo | Vai trò | Active dev base | Upstream/reference | Deploy boundary |
|---|---|---|---|---|
| `hoangtien07/ewcp-product` | AI Product surface | **`product/vnext`** | `main` = upstream mirror (KHÔNG dev trên đó); `ewcp/main` = legacy frozen reference | Web workspace (nginx:2026) |
| `hoangtien07/enterprise-work-control-plane` | AI Kernel + docs hub | **`main`** | — (not a fork) | HTTP service + MCP shim |
| `hoangtien07/erp-enterprise-app` | Custom Frappe app | `main` (hoặc dev branch team chốt khi tạo) | — | In-ERP Frappe app |
| `hoangtien07/erp-platform-deploy` | Deployment | `main` | — | Compose/manifests |
| `hoangtien07/erpnext` | Vendor mirror | — | `version-16` ≡ upstream | System of record |

**Không mở feature PR lên `erpnext` mirror** — mọi ERP customization đi
qua `erp-enterprise-app`. `erp-ewcp-bridge` là **module trong
`erp-enterprise-app`** (`integrations/ewcp_bridge/`), không phải repo thứ
6 — một Frappe bridge không cần repo riêng. `erp_app` (repo rỗng hiện
tại): đổi tên thành `erp-enterprise-app` nếu tái dùng, hoặc xóa rồi tạo
repo chính thức — không giữ 2 repo cùng vai trò.

## 3. Code ownership — chỉ được sở hữu ở

| Loại code | Repo |
|---|---|
| Chat UI, workspace, general agent, runtime integration | `ewcp-product` |
| Verification, approval, business policy, deterministic packs | `enterprise-work-control-plane` |
| Frappe DocTypes, permissions, atomic ERP ops | `erp-enterprise-app` |
| Compose, config templates, backup, deploy manifests | `erp-platform-deploy` |
| ERPNext core | upstream mirror, không sửa |

Không duy trì song song 2 general-agent executors (DeerFlow agent +
`foundation/*` legacy trong kernel). Legacy `foundation/*` phân loại
KEEP/DROP theo `ewcp-product/docs/vnext/MIGRATION_AUDIT.md` — chỉ xóa
khi test chứng minh không còn dependency.

## 4. Git rules theo repo (sửa P0)

**Sai lầm đã fix ở `EXECUTION_STRATEGY_VNEXT.md` §3.3:** "nhánh từ
`main`" chỉ đúng cho kernel. Rule đúng:

- Feature branch `devin/<ts>-<slug>` tách từ **base của repo đó**:
  - kernel → từ `main`, PR vào `main`
  - ewcp-product → từ **`product/vnext`**, PR vào **`product/vnext`** —
    TUYỆT ĐỐI không merge feature vào `main` (phá upstream mirror) hay
    `ewcp/main` (frozen)
  - `erp-enterprise-app`/`erp-platform-deploy` → `main`
- Merge flow giữ nguyên (`fetch pull/N` → `merge --no-ff` trên **base
  branch của repo** → push → xóa nhánh sau khi merge xong).
- Cross-repo change = PR riêng từng repo, tag chung integration ID
  (vd `A3-port`) để trace.

## 5. Versioning & release

- **API contracts** giữa Product↔Kernel↔Bridge versioned rõ ràng, không
  copy schema thủ công: kernel HTTP surface version `/v1` implicit hôm
  nay — formalize trong A3 khi kernel→HTTP extraction; bridge contract
  freeze theo Track B G5.
- **Release manifest** trong `erp-platform-deploy` pin SHA đã test, không
  `latest`/branch-tip trong production:

```yaml
release: alpha-0.1
components:
  ewcp_product:   { ref: "<tested-sha>" }
  ewcp_kernel:    { ref: "<tested-sha>" }
  erpnext:        { ref: "<pinned-v16-sha>" }
  erp_enterprise_app: { ref: "<tested-sha>" }
```

- Integration smoke test cross-repo (đi cùng A3/A5): boot 3 thành phần +
  1 governed call e2e.

## 6. Workspace layout (tham chiếu Devin env)

`enterprise-suite/` chỉ là thư mục gom checkouts (hiện tại
`/home/ubuntu/repos/{ewcp-product,enterprise-work-control-plane,erpnext}`
— không phải git repo mới).

## 7. User-facing invariant

Sau A3, end user chỉ thấy **một sản phẩm**: EWCP AI Workspace. Nhiều
repo/dịch vụ là chi tiết deploy — không được lộ ra thành nhiều giao diện
hay product rời rạc.

## 8. Governance checklist trạng thái

- [x] REPOSITORY_MAP.md (doc này)
- [x] Strategy doc sửa per-repo base/merge (EXECUTION_STRATEGY_VNEXT §3.3)
- [x] `erp-ewcp-bridge` = module trong `erp-enterprise-app` (ghi nhận §2)
- [x] `ewcp/main` legacy / `product/vnext` active (ghi nhận §2)
- [ ] API contract formalization — deliverable của A3
- [ ] Release manifest + integration smoke test — chờ `erp-platform-deploy`
  repo được tạo (founder action) + A3
