# ERPNext Strategy Council 2026-10 — synthesis + decision doc

Council 4 phiên (swe-2-max), đánh giá spec "Enterprise AI Work Platform"
(`1.txt`, 665 dòng — viết cho Odoo, founder đổi foundation sang **ERPNext**:
"Không dùng odoo. Tôi dùng erpnext"). Mọi claim Odoo-specific được
re-verify trên Frappe/ERPNext v16 code thật + founder fork
`hoangtien07/erpnext` (mirror sạch, zero delta @ `7474d9e`).

Reports: [W1 spec×reality gap map](W1-spec-gap-map.md) ·
[W2 ERPNext/Frappe capability audit](W2-erpnext-capability-audit.md) ·
[W3 architecture-fit](W3-arch-fit.md) ·
[W4 red-team + unified roadmap](W4-redteam-roadmap.md)

Trạng thái liên quan: ERPNext deploy đang chạy trong session riêng của
founder (blueprint `ERPNext_EWCP_Implementation_Blueprint_2026.md` — Track B
ở §3). `product/vnext` baseline bring-up đang chạy (session 7f08bf6c).

---

## 1. Verdict

**Spec đứng vững; chiến lược tiếp tục được duyệt có điều kiện — GO với
4 amendment + 3 build-item + sequencing sửa.** Không có kiến trúc nào bị
bác; Option A+ (kernel-as-capability-server) fit spec §10 khi pin đúng
cách đọc.

### 1.1 Spec ít bị ảnh hưởng bởi Odoo→ERPNext hơn tưởng (W1)

80% requirement là ERP-agnostic. 3/5 claim Odoo-specific đổi hoặc mất:

| Spec claim (Odoo) | Trên ERPNext |
|---|---|
| §2 "ERP vendor đã có AI agents" (Odoo 19) | **Mất** — v16 core zero LLM code (grep-verified). Frame viết lại: governed execution vs chat-over-data; đối thủ gần nhất = **Frappe Assistant Core** (community MCP app, 24 tools, in-user-perms, BYO-LLM) + Frappe Flow (AGPL, unreleased — threat dài hạn) |
| §3 "Odoo Online API gating" | **Mất hoàn toàn** — GPL/MIT, không tier gating |
| "1 request = 1 txn" constraint | **Giữ** — Frappe whitelisted method cùng hình (`app.py:458-469`) |

### 1.2 ERPNext đáp ứng spec §6 ≥ Odoo — 3 build-item duy nhất (W2)

Frappe không cho sẵn và phải build trong `erp-ewcp-bridge` app:

1. **Idempotency-key layer** cho writes — Frappe REST không có khái
   niệm này (unique-field + dup-catch + read-back).
2. **Company-scope hardening** — `permission_query_conditions` hook +
   User Permission trên `Company` (ERPNext core không đăng ký hook này).
3. **Atomic whitelisted methods** cho multi-step writes — doc-API thô
   chỉ cho reads/draft-level.

Có sẵn rộng hơn spec tưởng: REST v1+v2+RPC+Server-Script API, OAuth2,
webhooks HMAC, socketio, native audit doctypes, `X-Frappe-Request-Id`,
3-layer permission model, `frappe/mcp` official (fit kernel MCP shim).

### 1.3 Spec §10 fit Option A+ — 2 conflict thật cần fix (W3)

- "Product API & Product State" = **3-layer composite**: upstream Gateway
  (runtime+UX) + extension ExecutionRun-projection (refs-not-copies) +
  kernel HTTP M2M (governed authority). Không service thứ ba.
- **Conflict 1:** §4.3 risk-tiered autonomy vs kernel all-or-nothing
  gating — TaskMode dial unreachable (5/5 intake hard-code
  `GOVERNED_OUTCOME`; `spec.py:37` 2 required checks; `app.py:2244` seal
  chỉ qua approve). Fix rẻ: mode-driven gating trước, risk-classifier sau.
- **Conflict 2:** §4.1 native capability × §9 egress — mở capability mà
  chưa có model-policy+tool-egress trên vNext lane = vi phạm §9. Phase 5
  model-policy layer là spec-mandatory, không optional.

### 1.4 Moat = thin-but-real; stage ordering spec sai dependency (W4)

- Moat chỉ dày trên 1 trục: **governed execution + verifiable artifacts**.
  Seal/verify HMAC hiện chỉ intra-enterprise verifiable (DSSE deferred).
  FAC + BYO-LLM đã cho ~80% "chat với ERP" miễn phí → không cạnh tranh ở
  tầng đó. 5 hypothesis + falsifier H1–H5 trong report.
- Stage ordering sửa: governed ERP write bị gate bởi product-core port
  → tách **ERP read (A4) → write (A5)**; North-Star metric
  (cost-per-accepted-outcome) kéo vào **A2** thay vì cuối.
- Watch-item: blueprint topology ~7 repo có nguy cơ
  microservice-đồ-sộ-trước-khách.
- Unit economics §8 đo được in-principle, chưa instrument: cần unified
  run-cost record + acceptance event + per-tenant aggregation (~1–1.5 sess).

---

## 2. Spec amendments được đề xuất (A0)

| # | Amendment | Từ |
|---|---|---|
| 1 | §10: "kernel = governed capability & verification server" (không chỉ deterministic) | W1 §3.2 |
| 2 | §10: "Product API & Product State" pin 3-layer composite | W3 Q-W3.1 |
| 3 | §4.3: mode-driven gate mapping thay fixed-approval | W3 Q-W3.2 |
| 4 | §12 Alpha scope: GP-01 + GP-02 read-only; GP-03 write = beta gate | W4 Q-W4.2 |
| 5 | §5/§6: Odoo→ERPNext rescope (bridge app thay Odoo connector) | W1 §2 |

## 3. Roadmap thống nhất (W4 §2 — đọc đầy đủ entry/exit/kill criteria ở report)

**Track A — EWCP product:** A0 spec amendments → A1 vNext baseline+pin
(in-flight) → A2 Solver Lab + North-Star metric → A3 Product Core port
(AgentRuns adapter + kernel→HTTP) → A4 ERP read GP-02 [ENV] → A5 hybrid +
governed write GP-03 [ENV] → A6 product experience → A7 alpha hardening.

**Track B — ERP foundation (song song, blueprint 24 tuần):** G0 DONE
(fork mirror + image build + app skeleton parked; **blocker: founder tạo
2 repo `erp-enterprise-app` + `erp-platform-deploy`**) → G1 site+CoA+RBAC
(gates A4) → G2–G3 VN compliance (gates pilot) → G5 bridge contracts
(gates A5) → G7–G9 hardening.

**Track C — Founder-decided:** tất cả gate questions §4.

```
A0 ─┐
A1 ─┼→ A2 ──→ (metric) ────────────────┐
    └→ A3 ──→ A4[ENV] ──→ A5[ENV] ──→ A6 ──→ A7 ──→ Pilot
B-G1 ────────────↗              ↖ B-G5
```

**3 sprint đầu:** S1 spec-amendment PR + Solver Lab harness + FAC audit
spike (~1 sess) · S2 Solver Lab n≥20 + `/metrics/cost-per-accepted-outcome`
(~1.5) · S3 AgentRuns adapter + kernel→HTTP (~1.5–2). S3′ docs-only
bridge spec xen kẽ chờ ENV.

## 4. Gate questions tổng hợp (Track C — chờ founder)

> **ĐÃ TRẢ LỜI 2026-10-08** — ghi nhận trong
> `docs/strategy/DECISIONS_2026-10.md` Batch 7. Deviations so với đề
> xuất dưới đây: GP-03 giữ trong Alpha (không beta gate); Solver Lab bỏ
> (packs giữ nguyên); residency CÓ đòi local-model → spike vào A5.
> Mechanical defaults được áp dụng như đề xuất.

### Quyết định kiến trúc/spec (chặn hoặc mở work lớn)

- **Q-W1.1** — Duyệt đọc A + amend §10 "kernel = governed capability &
  verification server"? *Đề xuất: CÓ.*
- **Q-W3.1** — Pin 3-layer composite vào spec §10? *Đề xuất: CÓ.*
- **Q-W3.2** — Mode→gate mapping: GOVERNED_OUTCOME=2 gate; WORKFLOW=
  contract-checks không human-approval; EXPLORATORY=không seal? *Đề xuất:
  CÓ; risk-classifier phase sau.*
- **Q-W3.3** — Governed-write machinery: kernel sở hữu approval-binding +
  UNKNOWN state machine; bridge sở hữu ERP idempotency/commit/read-back?
  *Đề xuất: split như vậy.*
- **Q-W3.4** — Governed intake UX: chat-interrupt trước, extension
  surface khi có ≥2 ERP capabilities? *Đề xuất: CÓ.*
- **Q-W4.3** — Chốt thứ tự A4-read → A5-write? *Đề xuất: CÓ.*

### Quyết định product/moat

- **Q-W4.1** — Chấp nhận thin-moat (governed+verifiable only)? DSSE
  asymmetric seal defer tới khi khách/auditor thật yêu cầu? *Đề xuất: CÓ.*
- **Q-W4.2** — Alpha = GP-01 + GP-02 read-only; GP-03 = beta gate?
  *Đề xuất: CÓ.*
- **Q-W1.5** — (gộp vào Q-W4.2 — cùng quyết định Alpha scope.)
- **Q-W4.4** — Khách đầu (VBSE?) đòi no-egress/local-inference thật
  không? Có → spike local-model vào A5 + dedicated-stack tier.
- **Q-W4.5 / Q-W1.4** — Role Pack = DeerFlow extension package?
  *Đề xuất: CÓ; viết spec khi có 2 ERP capabilities (không thiết kế n=0).*

### Quyết định ERP integration

- **Q-W2-1** — Identity model: scoped service users + `X-EWCP-Requester`
  binding, hay delegated creds từ đầu? *Đề xuất: hybrid — service users
  phase-1, delegated cho read paths cần per-user ERP audit.*
- **Q-W2-2** — Bridge = in-process Frappe app (không external-service)?
  GPL/IP posture cần counsel trước khi proprietary.
- **Q-W2-3** — Idempotency = unique-field + dup-catch + read-back làm
  chuẩn cho mọi business write? (Alt: bảng EWCP Idempotency Record.)
- **Q-W2-4** — Write-surface discipline: agent-facing writes chỉ qua
  bridge whitelisted methods; doc-API chỉ reads + draft? *Đề xuất: CÓ —
  nếu không, atomicity+idempotency không enforce được.*
- **Q-W1.2 / Q-W4.6** — Authorize FAC audit spike (0.5 sess) trước khi
  build bridge-read? *Đề xuất: CÓ — nếu FAC đủ tốt làm transport, A4 rẻ đi.*
- **Q-W1.3** — Egress gap trên general lane: gate "no ERP data vào
  general lane tới khi có egress hook" + tài liệu hóa giới hạn?
  *Đề xuất: CÓ.*

### Carried-over (vẫn mở từ trước)

Q29–Q32 (VBSE khách đầu, sao kê NH thật, depth:breadth, mỏng=perception?),
Q37 (north-star — đợi ≥20 runs = chính A2 metric), MIGRATION_AUDIT §6
Solver Lab corpus (→ A2), §7 pin exit criteria (→ A1).

## 5. What NOT to build (top của 18-item, W4 §4)

- Không doc-API writes trực tiếp từ agent (chỉ qua bridge methods).
- Không ERP data vào general lane trước khi có egress hook.
- Không proprietary Frappe app trước counsel review (GPL posture).
- Không thiết kế Role Pack format trên n=0 capabilities.
- Không service "product-core" thứ ba ngoài 3-layer composite.
- Không DSSE/asymmetric seal trước khi có khách/auditor yêu cầu thật.
- Không ~7-repo microservice topology trước khi có khách đầu.

## 6. Phần không đo được (honest gaps)

- Effort governed-intake UX (chat-interrupt vs PluginPage) — [suy luận
  ~0.5–1 sess, cần spike trên upstream interrupt contract].
- Phase 4/5 ERPNext estimate ~3–5 sess — [suy luận từ blueprint scope;
  bridge app chưa tồn tại].
- FAC internals (permission enforcement, idempotency surface) — chưa
  audit code; đó chính là S1 spike.
- TCO / human-review-time — [không đo được] tới khi có pilot.
- Frappe Flow GA timing, ERPNext VN installed-base, local-model quality —
  [giả định]/[vendor claim] per W4 evidence index.

---

*Synthesis bởi session orchestrator `devin-80566fd29ad04a9c9fdb2d34e4462141`
trên 4 report đã merge (#93, #94, #95, #96). Mọi claim chi tiết cite
`path:line` trong từng report.*
