# Capability & Security Review — EWCP kernel (nhánh `devin/1790931539-m1-intake`)

**Phạm vi:** grant model (`src/ewcp/kernel/gateway.py`), minting path (`api/app.py`, `runtime/deterministic.py`, `cli.py`), egress (`policy/export.py`, `runtime/llm_gateway.py`), persistence (`kernel/persistence.py`), spec + council docs. Mọi defect cite file/symbol; suy đoán được gắn nhãn.

**Verdict một câu:** grant model hiện tại là **ocap-lite đúng hướng** (lease gắn scope+TTL, fail-closed check) nhưng chưa production-grade: mint chưa được ép (self-mint được, duck-typed grant được tin), binding gắn sai identity (task chứ không phải workrun), không có revocation/registry/audit, và "mọi action qua gateway" vẫn là *convention* — step code trong-process có thể bypass hoàn toàn vì Python không ngăn ambient authority. Toàn bộ phần "enforce" hôm nay là kỷ luật API, không phải cơ chế.

---

## 1. (a) Grant model — còn thiếu gì cho production-grade

### 1.1 Defect có ngay trong code hiện tại (sửa được mà không cần design mới)

| # | Defect | Evidence | Đánh giá |
|---|---|---|---|
| G1 | **Binding gắn vào task, không phải workrun.** `GrantIssuer().issue(workrun_id=task.task_id)` (`app.py:158`) và check `workrun_id=task.task_id` (`deterministic.py:43`). WorkRun có `workrun_id` riêng (`wr-…`, `models.py:83`) — field tên `workrun_id` nhưng chứa `task_id`. Hệ quả: lease sống sót qua mọi WorkRun cùng task (recover, re-run), audit không trace grant→attempt nào, và Q9 ("bind workrun_id") chỉ đúng về mặt chữ. | `app.py:157-166`, `deterministic.py:41-44`, `models.py:83` | Sai semantics — sửa: engine mint lease per-attempt trong `start_attempt`, truyền xuống executor; grant bind `workrun_id` + `attempt_id` thật |
| G2 | **Mint chỉ là convention, không phải enforcement.** `CapabilityGrant` là public frozen dataclass — bất kỳ code nào `CapabilityGrant(scopes=…, expires_at=…)` đều tự mint được (chính test suite làm vậy, `tests/test_gateway.py:12-14`). Gateway tin bất kỳ object nào có `.allows()` + `.workrun_id` (duck-typing — PoC B13 của invariant-tester: object fake `allows()->True` qua được check). | `gateway.py:44-62,114-133`, `docs/reviews/council-2026-10/invariant-tester.md` B13 | "Issuer duy nhất" (Q9) chưa có cơ chế — cần grant không-forgeable: token do issuer ký, hoặc registry kernel-side tra grant_id |
| G3 | **`ttl_s=inf` qua được issuer.** `issue()` chỉ reject `ttl_s <= 0` (`gateway.py:82-83`) → `float("inf")` > 0 → grant vĩnh viễn — đúng thứ Q9 cấm (`expires_at = inf` cấm). PoC E8 đã demo. | `gateway.py:82` | Bug một dòng: thêm `math.isfinite(ttl_s)` + `max_ttl` (vd 24h — một WorkRun không nên cầm quyền qua ngày) |
| G4 | **`fnmatch` `*` match cả `/`.** Pattern `invoice/*` authorize `invoice/a/b/c` ở độ sâu tùy ý — `*` là prefix-match, không phải segment-glob. Canonicalization chỉ chặn `..`/`*` ở phía request, không siết pattern phía grant. | verified: `fnmatch.fnmatchcase('invoice/a/b/c','invoice/*')` → True; `gateway.py:60` | Undocumented scope semantics — chọn: segment-glob (`*` = một segment, `**` = nhiều) hoặc ghi rõ `*` = prefix. Hiện wildcard `*` trong scope *còn rộng hơn* người viết grant tưởng |
| G5 | **`write_guard` (keyed serialization) không nằm trên write-path thật.** Pipeline gọi `gateway.check()` (`deterministic.py:41`), không `write_guard()` (`gateway.py:135-148`) → writes qua pipeline được check nhưng không serialize theo conflict-key — invariant 5 vẫn advisory ở đường chạy thật. | `deterministic.py:35-45`, `pipeline.py:147-168` | Executor write path nên đi `write_guard` — hoặc thừa nhận: serialization chưa wired cho file writes |
| G6 | **Deny reason mờ.** `CapabilityDenied` gộp "hết hạn"/"không scope"/"sai workrun"/"no grant" — audit không phân biệt được probing vs config bug (D15 — council minor đã ghi). | `gateway.py:103-133` | Thêm `deny_reason` code trên exception + audit row |
| G7 | **`expires_at` theo wall-clock `time.time()`.** NTP/chỉnh giờ lùi làm grant sống dài hơn TTL thiết kế. | `gateway.py:49,92` | Minor on-prem: lưu `issued_at` + `ttl`, check bằng `time.monotonic()` cho grant in-process, wall-clock cho persisted lease |
| G8 | **Shared `ExecutorRegistry` bị mutate per-request.** `registry.register(DETERMINISTIC, executor)` trong handler (`app.py:219`) — executor của request A có thể bị request B ghi đè. Hôm nay "đúng" nhờ `engine.run()` sync chặn event loop (mọi request bị serialize — throughput kill khác), nhưng đó là correctness-by-accident: một `await` thêm vào path là vỡ. | `app.py:214-221` | Registry nên giữ *factory/executor-spec*, không instance per-request; executor instance tạo per-run |
| G9 | **CANCELLED unreachable — không có kill path.** Enum tồn tại (`models.py:37`) nhưng không nơi nào set: không cancel API, không timeout, không wall-clock/step cap → runaway run không dừng được (D9 council). | `models.py:30-37`, `run.py` (không có cancel) | Cần `POST /workruns/{id}/cancel` + revoke grants đi kèm |

### 1.2 Attenuation / delegation (step gọi step con)

**Hiện trạng:** không có cơ chế. Grant là flat `(verb, pattern)` set; executor cầm nguyên grant cho toàn run. Khi pipeline có step con, hoặc WORKFLOW executor fan-out, hoặc FOUNDATION_AGENT delegate sang runtime khác (G4) — chỉ có 2 lựa chọn xấu: truyền nguyên grant (quyền tối đa lan xuống) hoặc re-mint (vi pháp "issuer duy nhất").

**Đề xuất (shape, tôn trọng atlas — chi tiết schema là DEFERRED tới S5/G2, `03_DECISION_ATLAS.md` hàng "Capability Gateway chi tiết"):**

- `grant.attenuate(scopes⊆parent, ttl≤parent.ttl, constraints⊆tighter)` — chỉ gọi được qua `GrantIssuer` (hoặc method trên grant delegate về issuer). Derived grant mang `parent_grant_id` → lineage audit được.
- Field `parent_grant_id` + `grant_id` thêm vào grant ngay bây giờ là rẻ (schema version), còn logic attenuate đầy đủ chờ S5 đo tập capability thật — **đừng thiết kế grammar trước khi biết domain cần gì** (đúng pull-based doctrine; tôi đồng ý với defer của atlas ở đây).
- Khi executor ra khỏi process (G4 hoặc subprocess pack): grant object Python không truyền được → cần token form. Dạng phù hợp on-prem là **macaroon-shaped lease**: payload JSON `(grant_id, workrun_id, tenant_id, scopes, expires_at, parent_id) + caveat list`, ký HMAC chuỗi bằng key kernel giữ; verifier chỉ verify, không mint được; attenuation = thêm caveat. Symmetric-key → không cần PKI trên box khách. [nguồn: Birgisson et al., "Macaroons", NDSS 2014 — chained-HMAC caveat credentials]

### 1.3 Revocation giữa chừng

**Hiện trạng:** không tồn tại. Grant chỉ chết theo TTL; `check()` không tra registry nào; cancel/reject không thu hồi quyền.

**Đề xuất:**
- `GrantRegistry` kernel-side (persisted trong SqliteStore — revocation state phải sống qua restart, không chỉ in-memory): `issued_grant_id → {workrun_id, scopes_hash, issued_at, expires_at, revoked_at, revoked_by, reason}`.
- `Gateway.check()` tra registry: grant không có trong registry → deny (đây cũng là cách giải G2 rẻ trong-process: "mint" = có row trong registry, forge được object nhưng không forge được row).
- Revocation triggers, tất cả nằm trong kernel: `_transition` → terminal (FAILED/CANCELLED/VERIFIED) revoke toàn bộ grants của workrun; HumanDecision reject → revoke; cancel endpoint → revoke; anomaly hook (deny-flood) → revoke.
- Đây là phần nên làm **sớm** — nó vừa là cơ chế chống-forge (G2), vừa là kill-switch (G9), vừa là audit anchor (mục 3). Không cần chờ S5.

### 1.4 Grant cho LLM tool calls

Invariant 6+7 định sẵn hướng đúng: **model không bao giờ nhìn thấy grant** — model output là lựa chọn trong tập index (tool call = request), executor/harness dịch tool-call → `(verb, resource)` rồi `gateway.check` tại điểm dispatch (đúng bài học CaMeL trong corpus: control flow + capability nằm ngoài LLM — `docs/research/findings/protocols-standards.md:101,147`, cite qua `agent-runtime-lab@dev`).

Thiếu cụ thể:
- **Resource namespace cho non-FS.** Grammar hiện là slash-path tự do (`_res()` biến FS path → resource). LLM call, network egress, ERP object cần namespace tường minh: `llm:model:<provider>/<model>`, `net:egress:<dest-class>`, `erp:<system>:<object>`. Flat grammar không phân biệt được "write vào fs:out/…" vs "post lên net:egress:…" — và egress phải là verb đi qua gateway (mục 4).
- **Constraints/quantity bounds trên lease.** Grant hiện binary per-call. Money path cần bounded-use: `max_calls`, `max_tokens`, `max_amount`. Pattern industry đã chuẩn hóa: Stripe delegated-payment SPT scoped theo `(reason, max_amount, currency, expires_at)` — corpus của chính dự án ghi nhận đây là shape của CapabilityLease (`approval-eval-mechanics.md:212` trong lab repo). Grant nên mang `constraints: dict` từ sớm.
- **Virtual-key per WorkRun vẫn chưa có** (invariant-tester §1.7) — `BudgetGuard.workrun_id` là chuỗi tự khai, caller tự truyền guard, không gì ép route qua gateway. Khi LLM_STEP mở (5 điều kiện, strategy §M-2), LLM call phải là một resource `llm:` đi qua cùng CapabilityGateway — không phải gateway riêng: hợp nhất "gọi model trả phí" vào chính lease model.
- **Taint tracking nhẹ (CaMeL-lite):** input từ file upload/internet (nội dung invoice PDF/XML) được tag `untrusted`; policy: dữ liệu tainted không được chảy vào verb `write`/`egress`/`llm` (với `llm:` chỉ được vào prompt sau redaction seam). Đây là phần duy nhất đáng borrow từ CaMeL — không cần custom interpreter của họ. [suy luận: triển khai thực tế = tag provenance trên value + check tại egress/write boundary]

---

## 2. (b) Mô hình tham chiếu — borrow / build / avoid

### Object-capability (Cap'n Proto, E/Waterken lineage)

- **Borrow — đây là mô hình gốc đúng nhất cho grant hiện tại:** (i) capability = token *unforgeable* chỉ issuer mint được (G2); (ii) attenuation = derive facet yếu hơn (mục 1.2); (iii) revocation = membrane/forwarder (mục 1.3); (iv) delegation = truyền capability là first-class. EWCP đã đi hướng này — lease≈ocap. 
- **Không borrow:** RPC/wire protocol của Cap'n Proto, và granularity "mọi object là capability". Lý do cứng: Python in-process **không ngăn được ambient authority** — bất kỳ code nào cũng `import os; open(...)`. Gateway `check()` trước `step.run()` chỉ rào ở *step boundary*, không rào IO bên trong step. "Prevention > proof" hôm nay enforce được ở *quy ước*, không phải cơ chế — phải ghi thành trust boundary, đừng claim hơn sự thật.
- **Build khi nào:** capability-bearing handles — step nhận handle object (`TenantFS(root=granted_paths)`, `EgressClient(policy=…)`), không nhận raw path + không import trực tiếp. Giảm ambient authority theo mức thực dụng được trong Python. Khi có untrusted pack/adapter thật (G4) → subprocess isolation + macaroon token — DEFER đúng theo atlas.

### ReBAC (Zanzibar / SpiceDB)

- **Khác trục vấn đề.** ReBAC trả lời "*subject nào quan hệ gì với object nào*" (kế toán A ∈ công ty DVKT-B → được xem run của tenant X). CapabilityGrant trả lời "*execution này được làm gì*" (workload lease). Cả hai cần — nhưng ReBAC chỉ cần khi có **multi-user sharing per-tenant**: hiện API không có authn lẫn user model, nên chưa có consumer.
- **Avoid SpiceDB:** cần datastore riêng + consistency semantics + ops burden — vi phạm constraint on-prem "mọi thành phần chạy được trong môi trường khách" tối thiểu (AGENTS.md recorded constraints). [suy luận: một SpiceDB instance trên box khách cho <10 users là over-infra rõ ràng]
- **Borrow khi đến lúc:** tuple thinking `(subject, relation, object)` cho authn layer tương lai; ý tưởng zookie (consistency token) ≈ "đọc audit/grant state tại point-in-time của quyết định" — hữu ích cho audit replay.

### Policy engines (OPA / Cedar)

- **Borrow schema, không borrow engine.** Cedar (AWS) dùng PARC — *principal, action, resource, context* — và đó là đúng shape check của ta nên tiến tới: `check(principal={workrun, attempt, tenant, on_behalf_of}, action=verb, resource=namespaced, context={mode, task_mode, taint flags, attempt_seq})`. Việc grant hiện không có principal/tenant/context là gap thật (D14). Cedar còn có formal analysis (chứng minh policy này ⊆ policy kia) — hay, nhưng chưa cần.
- **Avoid embedding engine:** OPA = thêm runtime Go/Rego trên box khách, khách non-IT không đọc/debug được policy declarative [suy luận]; 3–5 policies thật của EWCP (grant scope, budget, egress consent, approval gating) fit code+test tốt hơn. Pull trigger hợp lệ: khi per-tenant ERP write policy thật sự phân kỳ (atlas OPEN row "Quyền ghi ERP của agent — per-tenant policy") và policy do *người vận hành* sửa thường xuyên — lúc đó Cedar nhúng (có Python bindings) đáng cân nhắc hơn OPA vì PARC khớp model sẵn có và không cần daemon.
- **Tránh cạm bẫy ngược:** đừng biến gateway thành mini-policy-language tự chế (regex conditions, JSON rules mọc dần trong grant.constraints). Nếu cần policy phức tạp → nhúng Cedar; tới lúc đó vẫn chỉ check table + code.

### Tổng kết borrow/build/avoid

| Mô hình | Borrow | Build | Avoid |
|---|---|---|---|
| Object-cap | unforgeable mint, attenuation, revocation membrane, no-ambient-authority direction | grant registry + `attenuate()` + macaroon token khi ra process | cap-per-object granularity, wire protocol |
| ReBAC | tuple thinking + point-in-time consistency cho authn sau | — | SpiceDB/nguồn ReBAC ngoài trước khi có multi-user tenant |
| Policy engine | Cedar PARC shape cho check() | check signature mở rộng + deny_reason | OPA/Cedar nhúng — chưa có consumer |
| Macaroons | caveat-chain token = attenuation + bearer grant | token serialization khi cần cross-process | Biscuit/public-key — overkill cho on-prem symmetric [suy luận] |

---

## 3. (c) Audit trail cho mọi check/deny

**Hiện trạng:** bằng không. `check()` allow → return; deny → raise — không có record nào tồn tại. `ExecutionReceipt` chỉ ghi engine-observed events (dispatch/signal/terminal/throw, `run.py:63-99`). Grant issuance không được ghi ở đâu. Đây là lỗ hổng nghiêm trọng với một sản phẩm mà moat là "sealed evidence" — hiện *quyết định cho phép* chính là thứ không có bằng chứng.

**Thiết kế đề xuất (tối thiểu, chạy được trong SQLite hiện có):**

1. **Bảng `capability_audit` append-only** trong SqliteStore: `(seq, ts, tenant_id, workrun_id, attempt_id, grant_id, verb, resource, decision ∈ {allow, deny}, deny_reason ∈ {no_grant, expired, unbound, out_of_scope, bad_resource, revoked, check_error}, caller_step, elapsed_ms)`.
2. **Hash-chain mỗi row:** `row_hash = sha256(prev_row_hash ‖ canonical(row))` — tamper-evident không cần PKI (xóa/sửa row giữa chain → đứt chain). Giới hạn trung thực: chain-hash phát hiện tampering *sau* anchor — attacker có quyền ghi DB từ đầu vẫn forge được cả chain mới. Muốn bảo đảm mạnh hơn: anchor `head_hash` định kỳ ra ngoài (file append-only OS-level, hoặc manifest seal cuối run chứa segment hash). [suy luận: với mô hình deploy on-prem single-box, chain-hash + anchor vào manifest đã đủ tầm "sealed evidence" — FS root attacker là ngoài threat model hợp lý của khách SME]
3. **Ghi cả hai chiều:** allow *và* deny — deny-flood (nhiều deny liên tiếp từ một workrun) là signal probing/injection, nên trigger `revoke + CANCELLED` (mục 1.3).
4. **Ghi lifecycle grant:** `grant_issued(workrun, scopes, ttl, parent_id)`, `grant_revoked(by, reason)` — bảng `grant_registry` vừa là enforcement (G2) vừa là audit.
5. **PII minimization** (AGENTS.md "log không in PII"): resource paths có thể chứa tên file = dữ liệu nhạy cảm → audit lưu canonical resource + sha256, không lưu raw path khi path chứa tenant data. `detail`/`prompt` của HumanDecision không đưa vào audit row (đã có bảng decisions riêng).
6. **Bind vào evidence tiers:** `close()` thêm `audit_segment_hash` (hash của head chain tại thời điểm close) vào VerificationManifest — manifest chứng minh được *cả dãy quyết định* của run, không chỉ end-state.

---

## 4. (d) Egress — DataExportPolicy → egress gateway chung?

**Có — và nên sớm hơn founder nghĩ**, vì lý do nằm ngoài telemetry:

**Điểm mù hiện tại:** mọi LLM call đã là egress. `LLMGateway.complete()` gửi `messages` (có thể chứa nội dung invoice/books — business data) tới provider bên thứ ba — dữ liệu **đã rời tenant** mà không qua bất kỳ policy nào. Founder constraint "data lưu tại doanh nghiệp" (AGENTS.md) chỉ literal-đúng nếu (i) provider là local model, hoặc (ii) prompt đi qua redaction seam. Constraint này và "multi-provider LLM" **đang mâu thuẫn ngầm** — đây là tension phải nêu ra chứ không giấu (rules 00-6): giải pháp là egress policy per-tenant — tenant nào cấm data ra ngoài thì chỉ được local provider hoặc fields đã scrub; tenant chấp nhận thì provider allowlist.

**Thiết kế `EgressGateway` (thay/mở rộng DataExportPolicy):**

- **Destination classes:** `llm_provider` (per-endpoint), `founder_telemetry`, `customer_net` (inbound/internal — default allow), `user_download`. Mọi byte rời process/box qua một choke point — cùng khẳng định "prevention > proof" như capability gateway.
- **Policy keyed `(tenant_id, dest_class)`** → `allow | deny | consent_required` + `scrub_fn`. DataExportPolicy trở thành *một rule* của nó (`founder_telemetry` + allowlist fields) — không phải cơ chế riêng.
- **LLMGateway route qua EgressGateway:** check `(tenant, llm_provider:<provider>)` trước call + redaction seam trên messages (field-level: MST/tên người/số tiền tùy tenant policy). Đây cũng là nơi "grant cho LLM tool call" thực sự enforce.
- **Consent có provenance:** `consent` hiện là `dict[str, bool]` mutable (`export.py:30`) — không biết ai consent, khi nào, phạm vi nào; sửa trong DB là egress mở cửa mà không vết. Cần record `{tenant, scope/dest, granted_by, granted_at, revoked_at}` append-only (audit mục 3).
- **`decided_by` trong `_TELEMETRY_FIELDS` là tên người thật** → personal data theo NĐ 13/2023/NĐ-CP (PDPD Việt Nam) [suy luận: tên cá nhân của người duyệt gần chắc là personal data] — đổi thành `approver_id` opaque hoặc hash trước khi vào allowlist.
- **Không build DLP engine:** allowlist-by-construction (chỉ field đã khai báo sống sót) đang đúng hướng — giữ nguyên, chỉ mở rộng scope áp dụng.

---

## 5. (e) Threat model tối thiểu trước khi deploy tại khách

**Assets:** business data tenant (invoice/books — tài chính/thuế), tính toàn vẹn manifest ("sealed evidence" = lý do tồn tại của sản phẩm), LLM provider keys, tính sẵn sàng của box, danh tiếng founder-egress channel.

**Actors:** file upload độc hại (XML/PDF/zip từ nguồn ngoài), user tenant (kế toán — insider misuse), attacker LAN/VPN (API không authn), founder-side insider (egress telemetry), LLM provider (đọc prompt content), supply-chain deps, và chính model/agent bị prompt-injection qua nội dung invoice (S4 spike tồn tại vì lý do này — `DEVELOPMENT_STRATEGY.md` bảng spikes).

**Control tối thiểu (chia blocker vs defer):**

| Control | Mức | Evidence gap hôm nay |
|---|---|---|
| **Authn trên intake + tenant binding** (credential → tenant; `decided_by` là identity verify được, không phải free string) | **Blocker** | `app.py`: `tenant_id` là Form field tự khai (`:170`), `list_runs(tenant_id=…)` lọc theo tham số caller chọn (`:230`), `decided_by` nhận string bất kỳ (`:285-289`) — manifest seal bind một approver *không ai xác thực* → sealed evidence claim identity mà không verify |
| **Cross-tenant read**: `load_run`/`load_manifest`/`get_deliverable` không check tenant của caller | **Blocker** | `persistence.py:243-266`, `app.py:233-261` — đoán được `wr-…` id là đọc được run/artifact tenant khác (chỉ `list_runs` partition theo tenant) |
| **Upload containment**: cap zip size/file-count/total-extracted-size; XML entity-expansion; pypdf time/memory bound | **Blocker** | `app.py:187-209` không cap gì (zip bomb + disk fill); `xml_parser.py:32` dùng stdlib `ET.parse` — safe vs XXE/external entity nhưng **vulnerable billion laughs/quadratic blowup** [docs.python.org XML vulnerability table; defusedxml]; `pypdf` unbounded trên hostile PDF |
| **Grant hardening** (G1–G3, G6): bind đúng workrun+attempt, mint enforcement qua registry, `isfinite`+max_ttl, deny_reason | **Blocker** | §1.1 |
| **Audit log + grant registry** (mục 3) | **Blocker** | không tồn tại |
| **Egress gateway + LLM provider policy + consent provenance** | **Blocker trước khi bật LLM_STEP/telemetry thật** | `llm_gateway.py` không egress check; `export.py` consent mutable |
| **Kill-switch**: cancel endpoint + revoke-on-terminal | **Blocker nhẹ** (vận hành) | G9 |
| **Store integrity**: hash-chain audit + manifest anchor; DB/CAS file permission | P1 | `persistence.py` — hash hợp lệ nhưng attacker FS-rewrite được cả hash lẫn nội dung; kernel-architect hỏi "ký manifest ở M-1?" — chain+anchor đủ cho single-box, ký PKI defer đến khi có multi-party verify (`kernel-architect.md` open question — tôi đồng ý defer ký, không đồng ý defer chain-hash vì nó rẻ) |
| **Injection containment** (S4): untrusted-content tag, ≥5 attack fixtures, `rebuild/` + ingest path là điểm test | P1 — gated theo S4 | `pdf_parser.py`/`xml_parser.py` ingest attacker text; hôm nay text chỉ vào report (low blast) nhưng LLM_STEP sẽ đưa nó vào prompt |
| **Trust boundary documented**: in-process outcome pack = trusted code | P1 — doc thôi | Step code chạy cùng process kernel — ambient authority không chặn được trong Python; ghi rõ vào AGENTS.md/threat doc, sandbox chờ G4 |
| **Concurrency**: executor registry factory-per-run + `engine.run` blocking event loop | P1 | `app.py:219` — hôm nay serialize-by-accident |
| **HumanDecision TTL**: `EXPIRED` enum không ai set → pending mãi (M8 durable wait thiếu nửa fail-closed) | P1 | `models.py:131-135` |

**Không cần trước deploy:** SpiceDB/ReBAC, OPA/Cedar runtime, PKI manifest signing, subprocess sandbox, SSO/multi-user IAM (single-tenant managed deploy chỉ cần token/mTLS layer), mã hóa DB at-rest (FS-level encryption của khách là đủ [giả định: khách SME on-prem]).

---

## 6. Phản biện thẳng — chỗ tôi không đồng ý với thiết kế/doc hiện có

1. **"Prevention > proof" đang được claim mạnh hơn sự thật.** Gateway chỉ rào step boundary; trong step, ambient authority của Python cho phép đọc/ghi/network tùy ý mà không qua `check()`. Với outcome pack nội bộ (tin cậy theo code-review) điều này chấp nhận được — nhưng invariant 2 nên ghi "enforcement boundary = step interface, trust boundary = pack code được review", thay vì để doc hứa rào mọi action. Council D3 nói đúng nhưng fix "Action model tường minh" vẫn chỉ là convention sâu hơn — cơ chế thật là capability-bearing handles hoặc subprocess.
2. **Không nên chờ S5 mới làm grant registry + revoke.** Atlas defer "schema scope + attenuation" là đúng (chưa biết grammar), nhưng mint-enforcement/revocation/audit là *sửa lỗi claim đã viết* (Q9 "issuer duy nhất"), không phải feature mới — khác biệt này đáng ghi rõ trong NEXT.md.
3. **`workrun_id` vs `task_id` binding (G1) là bug semantics thật**, không phải vụ đặt tên — nó phá lease-per-run của Q9 ngay khi có retry/recovery (run mới cùng task vẫn cầm grant cũ).
4. **Telemetry `decided_by` + business-name-in-paths**: "telemetry không chứa business data" chỉ đúng ở field-level — `tenant_id` (tên/mã doanh nghiệp) và `decided_by` (tên người) tự nó là PII/business-identifying. Allowlist cần opaque-id transform, không chỉ key-filter.
5. **API authn là blocker trước deploy, không phải "M-1 intake xong".** Một FastAPI không authn với `tenant_id` tự khai + approver tự khai làm moat "sealed evidence" vô nghĩa — ai cũng seal được manifest ghi tên ai cũng được.

**Chưa đủ dữ kiện để quyết:** (i) grant format wire (macaroon vs signed-JWT vs registry-lookup) — phụ thuộc executor có ra process không (G4); (ii) conflict-key granularity per-record vs per-aggregate (council open question); (iii) có cần `on_behalf_of` user principal trên grant ngay — phụ thuộc Workday-style Delegate/Ambient có áp dụng cho khách đầu không (atlas OPEN, per-tenant).

---

## 7. Đề xuất thứ tự (map NEXT.md)

1. **Ngay (repair, không phải feature):** G1 bind workrun+attempt; G3 isfinite+max_ttl; G6 deny_reason; grant registry + mint-enforcement + revoke-on-terminal + audit table hash-chained; `write_guard` trên executor write path; G8 registry-per-run.
2. **Trước deploy khách đầu (blockers):** API authn + tenant binding + verified `decided_by`; upload caps + defusedxml; EgressGateway (dest classes + consent provenance + decided_by→opaque id); cancel/kill-switch; cross-tenant load check.
3. **Gated đúng atlas:** attenuation grammar đầy đủ (S5/G2); macaroon token + subprocess isolation (G4); LLM-as-resource qua cùng gateway + taint tag + redaction seam (5 điều kiện M-2); Cedar embed chỉ khi per-tenant policy phân kỳ thật.
4. **Không làm:** SpiceDB/OPA, PKI signing M-1, policy-language tự chế, DLP engine.
