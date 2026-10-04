# RED-TEAM — Phản biện 4 report kernel EWCP

> Nhánh review: `devin/1790931539-m1-intake` @ `cebe22d`. Verify độc lập: mọi
> claim load-bearing của 4 report đã đối chiếu code; `.venv/bin/python -m pytest -q`
> = **118 passed** (snapshot thiếu fastapi/openpyxl/pypdf/python-multipart —
> pyproject đã khai báo đủ, chỉ snapshot cũ; không phải blueprint bug).
> Claim của chính report này cũng gắn nhãn [suy luận]/[giả định] khi cần.

## 0. Verdict một câu

Bốn report **hội tụ đúng trọng tâm** — kernel hiện "đúng hình, thiếu răng": mọi
claim moat (verify end-state, issuer duy nhất, recoverable, approver binding)
đều là convention/API-discipline chứ chưa có cơ chế ép — nhưng cộng lại ~40 đề
xuất mới, làm hết là over-engineering đúng nghĩa trap T8. **Kernel tối thiểu đủ
moat = 3 cụm repair** (seal-integrity → grant-enforcement+journal →
lifecycle-durability); phần lớn đề xuất còn lại *đúng thiết kế* nhưng phải defer
có kỷ luật — và chính việc defer đúng mới là moat-discipline, không phải build
nhiều.

## 1. Kiểm chứng chéo — report nào đúng về code, chỗ nào cần sửa

Tôi không tin report — đọc lại code và grep từng claim. Kết quả: phần lớn defect
load-bearing đều **verified đúng**:

| Claim (report) | Verify trong code |
|---|---|
| Grant bind `task.task_id` thay `workrun_id` (capability G1, core-arch §0.5) | ĐÚNG — `app.py:158`, `deterministic.py:43` |
| `ttl_s=inf` qua issuer (G3) | ĐÚNG — `gateway.py:82` chỉ reject `<=0` |
| Self-mint/duck-typed grant (G2) | ĐÚNG — `CapabilityGrant` public dataclass, `check()` không tra registry |
| `fnmatch` `*` match `/` (G4) | ĐÚNG semantics — **nhưng latent**: grant hiện mint bằng `_res()` = exact path, không wildcard nào trong flow thật |
| `write_guard` không trên write-path (G5) | ĐÚNG — `deterministic.py:41` gọi `check()` |
| Persist chỉ ở terminal paths → "kill giữa run recoverable" acceptance FAIL (core-arch #1) | ĐÚNG — `run.py:89,101,132`; crash mid-execute mất hết |
| `AWAITING_APPROVAL`/`EXPIRED`/`CANCELLED` dead states (core-arch, capability G9) | ĐÚNG — grep chỉ thấy khai báo enum, không producer |
| Reject → zombie run vĩnh viễn (core-arch #3) | ĐÚNG — `app.py:277-296`: 1-decision cap + không exit path |
| `close()` nhận checks caller-build (core-arch, evidence, D2 residue) | ĐÚNG — `app.py:304-312` → `run.py:104` |
| Intake tamper window `_rebuild_pipeline` (evidence) | ĐÚNG — re-ingest tại decision time `app.py:136-155` |
| `INSERT OR REPLACE` manifests/decisions (evidence) | ĐÚNG — `persistence.py:302,356` (ledger đã plain INSERT) |
| `deliverable_integrity` không có `evidence_hash` → manifest không bind file digest (evidence) | ĐÚNG — `spec.py:194-197` |
| `charge()` raise trước append + missing-usage không journal (llm-bridge §0.3) | ĐÚNG — `llm_gateway.py:42-45, 83-88` |
| `LLMGateway`/`BudgetGuard` unwired ngoài tests (llm-bridge §0.2) | ĐÚNG — chỉ docstring mention ở `models.py:142` |
| Cross-tenant read (cả 3) | ĐÚNG — `load_run`/`load_manifest`/`get_deliverable` không tenant param |
| Không authn, `decided_by` free-text (capability, evidence) | ĐÚNG — `app.py:50-53,285-289` |
| Shared `ExecutorRegistry` mutate per-request + `engine.run` sync chặn event loop (G8, core-arch) | ĐÚNG — `app.py:219` trong async handler |
| Không upload caps; stdlib `ET` billion-laughs; pypdf unbounded (capability) | ĐÚNG — `app.py:187-209`, `xml_parser.py:32` |

**Chỗ reports cần sửa/nuance:**

- `capability_audit` bảng riêng (capability) **trùng chức năng** `run_events`
  (core-arch) — hai audit log song song = drift risk + double-write. Merge thành
  một journal (xem §3.1).
- Evidence đặt Ed25519 vào tier "ngay" — **tự mâu thuẫn** với caveat của chính
  nó ("chữ ký không key-management = theatre"). Thứ tự đúng: anchor out-of-band
  (email) trước, ký khi có bên thứ ba cần verify offline.
- Capability xếp "authn intake" là **blocker trước deploy** — đúng cho deploy
  có bên thứ ba nhìn manifest, nhưng phải nuance: concierge nội bộ không cần
  IAM; cần *transport token per tenant* + `decided_by` = principal đã xác thực.
  Phân biệt này quan trọng vì don't-build list có "multi-user auth" (§4).
- G4 (fnmatch): đúng semantics nhưng **không phải live defect** — chừa
  documented semantics (`*` = prefix-match) là đủ, đừng viết segment-glob mới.
- Legal cites của evidence (TT 09/2020 Đ.26, NĐ 23/2025, TT 51/2025): có
  congbao pointer, **tôi không re-verify nội dung điều luật** →
  [unverified-pointer] cho load-bearing legal claim; may mắn kết luận kỹ thuật
  (append-only + anchor) đứng độc lập không cần luật.

## 2. (a) Kernel TỐI THIỂU đủ moat — giữ gì, cắt gì

Định nghĩa "đủ moat" tôi dùng để vẽ vạch: sau cụm này, **ba claim trụ cột đứng
được trước skeptical auditor** — (i) governed outcomes: end-state verify là cơ
chế, human loop không zombie; (ii) sealed evidence: manifest chứng minh
input→output→quyết-định với bên thứ ba; (iii) capability control: grant không
forge được + mọi allow/deny có audit. Mọi thứ ngoài vạch = over-engineering ở
stage này, kể cả khi "rẻ".

### Trong vạch — 3 cụm (≈1 PR-sized session mỗi cụm) [suy luận — estimate theo throughput Devin]

**CỤM A — Seal integrity** (moat core, vì claim lớn nhất đang fabricatable):
1. `OutcomeSpec` v2: `validators{name→callable(ctx)→StateCheck}` +
   `required_scopes(ctx)` + `spec_version`; `engine.close()` **không nhận
   checks** — kernel tự invoke. Đóng lỗ fabricate-PASS (cả core-arch lẫn
   evidence độc lập chỉ ra — convergence mạnh nhất).
2. `IntakeManifest` seal tại upload (per-file sha256 + zip hash + `input_trust`
   flag authority_signed/representation/unauthenticated) — đóng tamper window.
3. Manifest v1.1 additive: `format_version`, `sealed_at`, `tenant_id`,
   `spec_version`, subject digests per-input + per-deliverable. **Bắt buộc
   `format_version` ngay** — nếu không, mọi seal sau này mang retro-compat debt
   (điểm đúng của evidence).
4. Append-only `manifests`/`decisions` (bỏ `OR REPLACE` — vài dòng).
5. Email manifest+hash cho approver khi seal = **out-of-band anchor** — rẻ
   nhất, chống-T2 mạnh nhất trên đồng (channel Q6 đã duyệt).

**CỤM B — Grant enforcement + audit journal** (prevention>proof thành cơ chế):
6. `GrantRegistry` persisted trong SqliteStore: mint = có row (forge được
   object, không forge được row — insight hay nhất của capability report);
   revoke-on-terminal/reject/cancel; `POST /workruns/{id}/cancel` kill-switch.
7. Bind `workrun_id` + `attempt_seq` thật, kernel mint trong `start_attempt`
   từ `spec.required_scopes(ctx)` (fix G1 đúng semantics Q9); `isfinite` +
   `max_ttl` (G3); `deny_reason` codes (G6).
8. `run_events` journal append-only `PK(workrun_id, seq)` + `prev_hash` per
   row, ghi cùng transaction với transition — **dung nạp capability_audit**
   thành event kinds (`grant_issued/revoked`, `check_evaluated`, allow/deny +
   deny_reason). Receipt = projection của journal, không phải nguồn.
9. `write_guard` trên executor write-path; `load_run(wr, tenant_id)`
   cross-tenant check mọi path; upload caps (zip size/count/extracted) +
   `defusedxml`.
10. Transport-token per tenant; `decided_by` = authenticated principal
    (manifest bind identity **thật**, telemetry export scrub sang opaque-id —
    hai tầng khác nhau, xem §3.6).

**CỤM C — Lifecycle durability + human loop** (recoverable + governed-wait
thành thật):
11. Persist run+attempt+`attempt_started` **trước** dispatch +
    `reconcile_on_boot` (attempt RUNNING mất owner → CRASHED) — sửa acceptance
    đang FAIL.
12. `AttemptStatus` riêng + tối đa 1 live attempt + receipt per-attempt +
    `engine.retry()` (Q3 cho phép retry pre-seal — điều kiện để
    `request_changes`/`on_reject=retry` không là zombie-path).
13. Decision lifecycle: `request_decision` → PENDING + run→AWAITING_APPROVAL
    (wire dead state) + `expires_at` + sweeper → `EXPIRED` → run FAILED
    (default-deny có răng — M8 hoàn chỉnh).
14. Concurrency: executor factory-per-run (bỏ register-in-handler), bỏ `_runs`
    dual-truth, composite reads trong lock, WAL + busy_timeout.

**Bug repair đi kèm, không phải feature M-2:**
15. `charge()` record-then-raise + journal `unaccounted` cho missing-usage —
    đang vi phạm Q8 "luôn record spend" ngay trong code hiện có.

### Ngoài vạch — CUT/DEFER có lý do

| Đề xuất | Quyết định | Lý do |
|---|---|---|
| Ed25519 signing per-tenant | **Defer** tới khi có bên thứ ba verify offline | Key nằm cạnh DB trên cùng box → root forge được; chính evidence thừa nhận theatre nếu thiếu key-mgmt. Anchor email (cụm A.5) cho 80% giá trị anti-T2 ở 5% cost |
| DSSE/in-toto-lite envelope | **Defer** tới manifest v2 | Evidence nói "~0 cost" là overclaim: đổi canonical = schema break + ADR + không so manifest cũ. `format_version` trong cụm A giữ đường mở miễn phí |
| TSA RFC 3161 / dấu thời gian VN | **Defer** — pull khi auditor đầu tiên đòi | Là egress (dù chỉ hash) → policy-gated; NĐ23/2025 cho phép nhưng chưa có consumer |
| Sigstore/Rekor/Fulcio | **Defer gần như vĩnh viễn** | SaaS ngoài vi phạm residency; self-host = infra nặng cho 1-tenant box (evidence cũng defer) |
| HSM/KMS, CA-signing HumanDecision | **Defer** tới khi NH enterprise/kế toán trưởng thật đòi | Differentiator bản địa đúng nhưng là pull — USB-token CA chưa có trong pilot nào |
| Macaroon chained-HMAC token | **Defer tới G4** | Chỉ cần khi executor ra khỏi process; hôm nay grant object Python không đi dây |
| Attenuation grammar đầy đủ | **Defer S5/G2** (giữ `grant_id`+`parent_grant_id`+`constraints{}` shape rẻ) | Chưa biết domain cần gì — đúng pull-based; atlas DEFERRED |
| Cedar-PARC check signature đầy đủ | **Defer** — borrow shape khi có consumer | `principal/tenant/on_behalf_of` chưa có producer; đổi gateway contract = ADR (invariant 10) |
| OPA/Cedar/SpiceDB/ReBAC nhúng | **Cắt** | Over-infra trên box khách non-IT; 3-5 policies fit code+test |
| Subprocess sandbox + capability-bearing handles | **Defer G4**; giờ chỉ **doc trust boundary** | Python không chặn ambient authority in-process — ghi thật "boundary = step interface + reviewed pack code" thay vì mua isolation chưa cần |
| CaMeL-lite taint tags | **Defer S4** | Kênh injection thật nhưng blast radius hôm nay thấp (text chỉ vào report); S4 spike quyết |
| `EgressGateway` dest-classes đầy đủ | **Defer M-2** — giờ chỉ `consent` thành record `{granted_by/at/revoked_at}` append-only | Hôm nay chỉ 1 consumer (telemetry); dest-class machinery khi LLM call có thật |
| `LLMStepRuntime`/`CandidateSet`/`LLMCallRecord` | **Defer M-2** — design giữ nguyên (không redesign) | 5-điều-kiện gate chưa đạt; build sớm = T8 |
| `LLMDataPolicy` local_only default | **Defer M-2** — nhưng đây là **founder decision surface**, trình options không tự chốt | Giải xung đột Q5-vs-multi-provider; seam đúng hướng |
| ModelPrice registry/routing, pre-flight estimate, reserve atomic | **Defer M-2** (gate condition 3-4) | Flat-price đủ hôm nay; atomicity latent (pipeline single-thread) |
| LiteLLM proxy virtual keys (layer-2) | **Defer M-2** | Self-hosted service thứ hai trên box khách — ops burden [suy luận]; kernel BudgetGuard độc lập trước |
| Spotlighting/pre-filter/correction-map/eval-5-lớp/shadow-mode | **Defer S4 + M-2** | Đúng hướng nhưng gated; shadow-mode cần DataExportPolicy consent path cho logging |
| `ewcp verify` reproduction bundle | **Defer M-2** | Giá trị thật nhưng cần validators pinned-version trước — sau cụm A |
| `RunStore` Protocol seam | **Giữ nhưng siết**: chỉ methods đang tồn tại | Mép T3 (pushed-abstraction) — chấp nhận vì DATABASE_URL seam đã bless; cấm speculative methods |
| Idempotency-key enforcement | **Defer** — chừa field trong journal | Miễn phí với CAS+out_dir hôm nay; enforce khi external writes có thật (S5) |
| Per-tenant DB file split | **OPEN — không chọn** | Single DB + tenant column đủ; quyết khi managed-deploy N tenants thật [giả định: N nhỏ MVP] |
| Multi-process lease heartbeat | **Defer** tới khi >1 worker | Reconcile trivially đúng trong single-process |
| `CorrectionRecord` first-class | **Defer** — event kind `correction_recorded` trong journal | M-1 correction capture chưa land; journal giữ chỗ miễn phí |
| WORKFLOW executor | **Cắt** (don't-build list) | — |
| DE engine (Temporal/DBOS/Restate), full event-sourcing | **Cắt** cho stage này | Vi phạm on-prem zero-service; journal+reconciler = 80% nhu cầu ở 20% cost; falsifier tại S3/G3 |

## 3. (b) Mâu thuẫn giữa reports — bên nào đúng

1. **`capability_audit` bảng riêng (capability) vs `run_events` journal
   (core-arch).** Cùng một nhu cầu audit-ordered. **Core-arch đúng về cấu trúc**
   (một ordered log duy nhất — hai log song song là drift + double-write);
   **capability đúng về payload** (hash-chain per row, deny_reason, grant
   lifecycle events). Merge: `run_events` + `prev_hash` + event kinds của
   capability. Evidence "receipt hash-chain" cũng gấp vào đây — receipt thành
   projection.
2. **Ký manifest ngay (evidence, Ed25519 M-1.x) vs defer ký (capability +
   kernel-architect open-question).** **Defer đúng.** Evidence tự phát biểu:
   signature không chống root-on-box, giá trị là non-repudiation giữa các bên —
   chưa có bên thứ ba nào cần verify offline. Anchor email rẻ hơn và mạnh hơn
   chống-T2. Ký là seam mở, không phải blocker.
3. **`revoke-on-reject` (capability, ngầm terminal) vs `on_reject` = fail|retry
   (core-arch).** Không mâu thuẫn thật: grant per-attempt → revoke grant của
   attempt bị reject **luôn**, status theo `spec.on_reject`, retry = attempt
   mới mint grant mới. Nhưng phải ghi rõ: `request_changes` hiện là option
   zombie — retry machinery là điều kiện để nó có nghĩa (Q3 cho phép pre-seal).
4. **LLM call qua cùng `CapabilityGateway` với resource `llm:` (capability) vs
   step chỉ thấy `LLMStepRuntime.choose()` (llm-bridge).** **Cả hai đúng ở
   layer khác nhau** — không mâu thuẫn khi ghép: step chỉ thấy `choose()`;
   runtime bên trong gọi `gateway.check(grant, "call", "llm:<provider>/<model>")`.
   Unified gateway + restricted surface.
5. **CANDIDATE_COMPLETE-as-wait (hiện trạng) vs `AWAITING_APPROVAL` wired
   (core-arch).** **Core-arch đúng**: durable wait phải enumerable để sweeper
   quét expire; CANDIDATE↔AWAITING là transition quay lui hợp lệ duy nhất.
   Trạng thái hiện tại chỉ "đúng nhờ chưa có expiry".
6. **`decided_by` opaque-id (capability, PII/telemetry) vs approver identity
   trong manifest (evidence, seal binding).** **Cả hai đúng, khác tầng** —
   đọc vội sẽ tưởng mâu thuẫn: manifest giữ identity thật đã xác thực (đó là
   điểm của approver binding); telemetry export scrub sang opaque-id (PDPD
   13/2023). Quy tắc: seal = identity thật, egress = opaque.
7. **Per-tenant DB file (core-arch đề xuất [suy luận]) vs single DB + tenant
   column (hiện trạng).** **Chưa đủ dữ kiện** — OPEN, defer quyết định tới khi
   managed-deploy N tenants thật; trade-off backup/handover vs connection
   count chỉ có nghĩa khi biết N.
8. **Xung đột ngầm founder constraints (cả capability & llm-bridge cùng
   flag):** "data lưu tại doanh nghiệp" vs "multi-provider LLM API" —
   convergent finding, không phải disagreement. Cả hai đề xuất cùng seam:
   policy per tenant, default fail-closed, quyết định nới = founder/tenant.
   Đây là tension **trong** constraints — phải trình founder chọn, không được
   kỹ thuật tự giải (rules 00-4).

**Convergence đáng ghi nhận** (không phải conflict nhưng là evidence):
`close()`-không-nhận-checks do core-arch + evidence + council D2 độc lập chỉ
ra; grant-registry-sớm do capability + core-arch converge; journal/append-only/
hash-chain là 3 tên của cùng một mechanism. Khi 3-4 reviewers độc lập chỉ cùng
một chỗ — đó là chỗ phải sửa trước.

## 4. (c) Vi phạm invariants/traps trong các đề xuất

- **`capability_audit` bảng riêng (capability)** — sát trap T8: infra song
  song trước nhu cầu. Phải merge vào `run_events` (§3.1).
- **PARC-shaped `check()` signature (capability)** — đổi Capability Gateway
  contract ⇒ **invariant 10 đòi ADR**; report không flag. Borrow shape khi có
  consumer, không phải refactor trước.
- **`spec_version`/`validator_kind`/`trust_tier` vào manifest (evidence,
  core-arch)** — manifest schema change ⇒ ADR bắt buộc (invariant 10).
  Evidence flag đúng ("bắt buộc ADR"); core-arch **không nhắc** khi đề `spec_version`
  vào manifest — flag nhẹ.
- **Ed25519 trong tier "ngay" (evidence)** — tự mâu thuẫn với caveat theatre
  của chính nó; đúng trap T12-adjacent (verdict mềm với caveat rồi vẫn xếp
  vào "ngay"). Đổi thứ tự: anchor trước.
- **`RunStore` Protocol (core-arch)** — mép trap T3: Protocol cho 1
  implementation. Chấp nhận chỉ vì DATABASE_URL seam đã có trong strategy;
  điều kiện: không speculative methods.
- **Pre-filter scanner (llm-bridge)** — đúng chừng nào advisory; nâng thành
  enforcement chính = security theater. Report đã cảnh báo đúng.
- **LiteLLM proxy layer-2 (llm-bridge)** — tương thích residency (chạy trong
  infra khách) nhưng service thứ hai trên box non-IT → ops burden [suy luận];
  giữ optional, kernel-side guard là enforcement chính (report nói đúng).
- **Không vi phạm, ghi nhận đúng:** attenuation grammar đều defer S5/G2
  (capability + core-arch); substrate defer G3; judge advisory-only codify
  BELIEF-006 (evidence — invariant 4 đúng chiều); `Choice` = candidate_id
  only (llm-bridge — invariant 6 sạch); grant registry sớm **không** vi phạm
  atlas DEFERRED vì atlas defer "schema scope + attenuation" (grammar), còn
  mint-enforcement/revocation là *sửa claim Q9 đã viết* — phân biệt này
  capability report nêu đúng và quan trọng.
- **`AWAITING_APPROVAL`/`EXPIRED`/`CANCELLED` dead enums** — tái phát đúng
  bệnh "claimed, unwired" council đã bắt: rule phát sinh từ đây — **không thêm
  enum/state không có producer** (áp vào review từ nay).
- Legal citations của evidence chưa re-verify → [unverified-pointer] per T17;
  không load-bearing cho quyết định kernel.

## 5. (d) Verdict — nếu chỉ được build 3 thứ tiếp theo

Theo thứ tự — tiêu chí: mức overreach giữa claim và cơ chế, nhân dependency:

1. **Seal integrity (Cụm A).** Claim "verify end-state / sealed evidence" là
   *toàn bộ* moat — và hiện là self-report được niêm phong: `close()` nhận
   checks caller-build, inputs re-hash lúc decision, manifest không bind
   file/thời điểm/version, approver là chuỗi tự khai. Đây là overreach lớn
   nhất → sửa trước. Validator-callable + IntakeManifest + manifest v1.1 +
   append-only + email anchor = "sealed" lần đầu có nghĩa với bên thứ ba.
2. **Grant enforcement + unified audit journal (Cụm B).** "Issuer duy nhất /
   prevention > proof" hiện là convention: grant forge được, bind sai tầng,
   không revoke, không audit nào tồn tại. GrantRegistry persisted + bind đúng
   + revoke/kill-switch + `run_events` journal (dung nạp capability audit) làm
   capability control thành cơ chế — và đồng thời tạo decision-evidence mà cụm
   A seal. (Journal ở đây là shared substrate mà cụm C tiêu thụ.)
3. **Lifecycle durability + human loop (Cụm C).** "Kill giữa run recoverable"
   là acceptance **đang fail** — claim sai trong strategy; và human loop
   (pending→decide/expire→approve/reject/retry) hiện zombie-prone. Persist-
   trước-dispatch + reconcile + AttemptStatus/retry + decision-expiry làm
   governed-wait thành thật. Deploy-hardening (authn token, cross-tenant,
   upload caps) gắn vào cụm này hoặc rải vào B.

**Kernel tối thiểu đủ moat = đúng 3 cụm đó.** Mọi thứ còn lại trong 4 report —
phần lớn *đúng* — nằm sau vạch: LLM stack (M-2), egress tổng quát (M-2), chữ
ký/envelope/TSA (pull-based), sandbox/macaroon/attenuation (G2/G4),
ReBAC/policy-engine (không bao giờ trên box này). Falsifier cho chính verdict
này: nếu concierge run đầu tiên cho thấy auditor/khách chấp nhận hash-only +
identity tự khai, cụm A có thể hạ scope; nếu S3 spike cho thấy journal +
reconciler không đủ durable-wait → DE engine được kéo ra tại G3 với evidence.
