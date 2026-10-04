# Evidence & Verification — phân tích kernel EWCP (nhánh `devin/1790931539-m1-intake`)

Phạm vi đã đọc: `src/ewcp/kernel/{evidence,models,run,gateway,outcome,persistence,strategy,errors}.py`, `src/ewcp/runtime/{deterministic,llm_gateway}.py`, `src/ewcp/api/app.py`, `src/ewcp/policy/export.py`, `src/ewcp/outcomes/invoice_recon/*`, `AGENTS.md`, `docs/brain/{00,03,04}`, `docs/strategy/{DEVELOPMENT_STRATEGY,DECISIONS_2026-10,REBUILD_THESIS_V1,beliefs}.md`, `docs/NEXT.md`, `docs/specs/001`, `docs/reviews/council-2026-10/*`.

## 0. Trạng thái thật của "sealed evidence" hôm nay

Manifest hiện bind đúng: `workrun_id` + list checks `(name, result, detail, validator_ref, evidence_hash)` → `sha256` của canonical JSON (`evidence.py:74-83`); `seal()` reject checks rỗng và check FAIL (`evidence.py:69-73`); `close()` enforce governed mode + `required_checks` từ `OutcomeSpec` (`run.py:104-123`); approver đã được bind vào manifest qua `_approval_check` hash của HumanDecision (`app.py:90-114`).

Những gì manifest **chưa** bind hoặc chưa có — phát biểu này quan trọng vì "sealed" hiện chỉ có nghĩa "hash nhất quán nội bộ":

| Thiếu | Chỗ | Hệ quả |
|---|---|---|
| Thời điểm seal | `VerificationManifest` không có field thời gian nào (`evidence.py:56-63`) | Không trả lời được "khi nào" — câu hỏi đầu tiên của kiểm toán |
| `tenant_id`, `task_id`, attempt lineage | chỉ bind `workrun_id` | Manifest tách khỏi ngữ cảnh tenant/attempt — replay về ngữ cảnh là tự khai |
| Per-input artifact hashes | chỉ aggregate hash trong `traceability.evidence_hash` (`spec.py:136-147`) | Bên thứ ba không có danh sách hash per-file để đối chiếu — phải lụi từ CAS |
| Deliverable digests trong `manifest_hash` | `deliverable_integrity` check không truyền `evidence_hash` (`spec.py:156-197`) | Manifest không bind mật mã vào file output cụ thể — xlsx đã verify ≠ file auditor đang cầm chứng minh được |
| Sealer identity / key | không có | Không trả lời được "ai seal" |
| Code/spec version | `validator_ref="recon:v1"` có, nhưng kernel version + spec version không | Không reproduce được: check nào chạy bằng code phiên bản nào |
| Intake seal | `pipeline.input_hashes` chỉ tồn tại in-memory (`pipeline.py:67,104`); `_rebuild_pipeline` đo lại input **tại thời điểm quyết định** (`app.py:136-155`) | **Tamper window**: file input đổi giữa upload và approval → manifest seal dữ liệu đã đổi. Đây là gap lớn nhất của pipeline hiện tại |
| Hash-chain events | `receipt.events` là `list[dict]` append thường (`run.py:61-99`) | Chèn/xóa event sau không phát hiện được |
| Append-only storage | `INSERT OR REPLACE` trên `workruns`, `manifests`, `decisions` (`persistence.py:216,282,302,354`) | Manifest/decision overwrite được — tamper-evidence = 0 ở DB layer |
| Authenticated approver | `DecisionIn.decided_by` là free-text, API không authn (`app.py:50-53`) | "Người duyệt" trên manifest là chuỗi tự khai — auditor chấm điểm ngay đây |
| Nguồn checks | `close(run, checks)` nhận kết quả do **caller build** (`app.py:304-312`) | Kernel verify output do API layer tự tính — cốt lõi "verify end-state" đúng hình nhưng nguồn số liệu vẫn là self-report của lớp gọi. Council đã flag đúng điểm này (D2, `kernel-architect.md:30-38`) |

Một lỗ hổng phụ đáng ghi: `CapabilityGrant` là frozen dataclass nhưng **constructible trực tiếp** — bất kỳ code nào cũng `CapabilityGrant(scopes=..., expires_at=..., workrun_id=...)` được mà không qua `GrantIssuer` (`gateway.py:44-62`). "Issuer duy nhất" (Q9) hiện là convention, chưa enforce. Và grant đang bind `task.task_id` chứ không phải `run.workrun_id` (`app.py:157-166` vs `models.py:50`) — identity binding lệch tầng.

## (a) Cần gì thêm để "sealed evidence" đứng trước kiểm toán/đối chứng bên thứ ba

**Phải nêu threat model trước, vì "đứng vững" phụ thuộc adversary:**

- **T1 — lỗi/corruption vô ý** (bit rot, merge sai, bug): hiện tại *đủ*. Hash + conservation checks bắt được.
- **T2 — operator sửa sau khi seal** (admin chỉnh DB/file của tenant): *không đủ*. Ai kiểm soát DB có thể re-seal manifest mới trên dữ liệu sửa — hash chỉ chứng minh nhất quán, không chứng minh provenance.
- **T3 — tranh chấp hai bên** (doanh nghiệp vs công ty DVKT vs founder): cần chữ ký + anchor ngoài tầm kiểm soát một bên.
- **T4 — kiểm toán độc lập / đối chứng cơ quan**: cần reproduce được (validators re-run từ input CAS → cùng manifest_hash) + thời gian tin cậy.

**Stack đề xuất, xếp từ rẻ → đắt, từ nội sinh → cần bên ngoài:**

1. **Manifest v1.1 — fields additive** (đổi canonical hash ⇒ bắt buộc `manifest_format_version`; đây là schema change → ADR theo AGENTS.md #10):
   `format_version`, `sealed_at`, `tenant_id`, `task_id`, `attempt_ids`, `subject` (per-input `{name, sha256}` + per-deliverable `{id, sha256}` — danh sách đầy đủ, không chỉ aggregate), `spec_version`, `kernel_version`/`code_digest`, `sealer` (key_id).
2. **IntakeManifest — seal tại upload** (`POST /outcomes/invoice_recon/run`): hash từng file unzip + hash của zip gốc + số lượng → persist append-only. `traceability` sau đó bind `intake_manifest_hash`, không bind dữ liệu đo lại lúc close. Đóng tamper window ở §0.
3. **Receipt hash-chain**: mỗi event `{seq, type, payload, prev_event_hash}`; `receipt_hash` vào bundle → manifest. Phát hiện insert/delete/reorder trong chuỗi nội bộ.
4. **Append-only store**: `manifests`/`decisions`/`ledger` → `INSERT` + conflict error (bỏ `OR REPLACE`); events per-attempt là rows mới, không rewrite. Khớp yêu cầu log không sửa/xóa của TT 09/2020/TT-NHNN Điều 26.4 [cite: congbao.chinhphu.vn/van-ban/thong-tu-so-09-2020-tt-nhnn-32321].
5. **Chữ ký Ed25519 trên canonical manifest** — per-tenant signing key. Giá trị thực: non-repudiation giữa các bên + bên thứ ba verify offline mà không cần truy cập DB. **Nói thẳng**: key nằm cạnh data trên cùng box thì root compromise vẫn re-sign được — signature không phải chống-T2 mạnh, nó là lớp non-repudiation + mở đường TSA/HSM. Không over-claim.
6. **Out-of-band anchoring** — rẻ nhất, mạnh nhất per đồng chống T2/T3: khi seal, **email manifest+hash cho approver** (channel email founder đã duyệt, Q6). Từ giây đó bên thứ hai giữ bản copy — rewrite history phải sửa cả hộp thư người khác. Mở rộng: daily Merkle root của mọi manifest theo tenant → anchor ra ngoài (email dọn kỳ cho DVKT).
7. **Trusted timestamp (tầng sau)**: `sealed_at` từ system clock là self-asserted — vẫn nên có, nhưng đứng một mình trong tranh chấp là yếu. Upgrade path: RFC 3161 TSA token trên `manifest_hash` — **chỉ hash đi ra ngoài**, không phải business data, nên không xung đột constraint residency nếu làm policy-gated seam (`DataExportPolicy` là tiền lệ: egress = quyết định có consent). Pháp lý VN đã có khung: dịch vụ cấp dấu thời gian là trust service được phép kinh doanh — Luật GDĐT 2023 Đ.29, NĐ 23/2025/NĐ-CP (hiệu lực 2025-04-10), và QCVN kỹ thuật cho TSA (TT 51/2025/TT-BKHCN, hiệu lực 2026-07-01) [cite: vanban.chinhphu.vn NĐ23/2025; congbao.chinhphu.vn TT51/2025]. Tức TSA trong nước được phép — giữ là pull-based, kích hoạt khi auditor đầu tiên đòi.
8. **Anchor domain riêng của wedge này** — điểm mạnh người khác không có sẵn: file **XML hóa đơn điện tử đã mang chữ ký số cơ quan thuế** (NĐ 123/2020/NĐ-CP, sửa bởi NĐ 70/2025/NĐ-CP hiệu lực 2025-06-01 [cite: vanban.chinhphu.vn]). Bind `sha256(input.xml)` trong intake manifest = bind vào artifact bên thứ ba đã ký — auditor verify được chữ ký TCT trên chính file đó. Nhưng batch thật hiện là **PDF bản thể hiện** (DECISIONS_2026-10 Q12) — không có chữ ký trong file ⇒ intake manifest cần `input_trust` flag: `authority_signed` (XML) vs `representation` (PDF, cần đối chiếu cổng TCT — nợ Q7) vs `unauthenticated` (books.csv). Đây là nơi `UNVERIFIED_SOURCE` tier sống.

Verdict (a): hash-only hiện tại đứng vững trước T1, **không** trước T2+. Tối thiểu để claim "sealed" có nghĩa với bên thứ ba: (1)+(2)+(3)+(4) + chữ ký (5) + anchor out-of-band (6). TSA (7) là upgrade khi cần trusted time, không phải điều kiện đầu. Hash-chain giữa events: có, nhưng là lớp phát-hiện-nội-bộ — đừng kỳ vọng nó chống T2 một mình (người sửa được DB sửa được cả chain và re-hash; chain chỉ có giá trị khi điểm cuối được anchor ra ngoài).

## (b) Borrow chuẩn gì: in-toto/SLSA, sigstore, hay format riêng

**Verdict: borrow *hình dạng* của in-toto Attestation (Statement → subject/predicateType/predicate) + envelope kiểu DSSE; không adopt SLSA predicate; không adopt sigstore infra (Rekor/Fulcio).**

Lý do từng phương án:

- **in-toto Statement/DSSE-lite** — map 1-1 không mất gì: `subject[]` = inputs + deliverables digest; `predicateType` = `ewcp.dev/verification/v1` (URI có major version — đúng cách in-toto quản lý breaking change, [cite: github.com/in-toto/attestation spec/v1]); `predicate` = checks + context + sealer; envelope `{payload_b64, signatures:[{keyid, sig}]}` — đáp ứng yêu cầu "verify không cần parse payload" của DSSE/ITE-5. Chi phí ~0: chỉ là convention JSON bọc manifest hiện có. Lợi ích chiến lược: ngày cần tooling chuẩn (in-toto-verify, cosign verify-blob) mở ra ngay không phải đổi format.
- **SLSA provenance predicate** — đúng checklist field (builder identity, invocation timestamps, materials=inputs, `slsa.dev/provenance/v1` [cite: slsa.dev/spec/v1.1/provenance]) nhưng *sai ngữ nghĩa*: nó attest "build platform đã produce artifact", còn EWCP attest "outcome đã được verify trên input". Adopt nguyên predicate = ép domain vào schema build → map nhầm. Borrow field-level, không borrow predicate.
- **sigstore (cosign/Rekor/Fulcio)** — Rekor public transparency log là SaaS ngoài → xung đột constraint on-prem và "no external calls" (`app.py:11-12`); self-hosted Rekor+Fulcio khả thi [vendor claim: sigstore docs hỗ trợ self-host] nhưng nặng cho 1-tenant box — vi phạm "abstraction pulled, not pushed" (invariant 8). DEFER; vì envelope đã DSSE nên đường mở: sau này thêm Rekor bundle (inclusion proof + SET) như một `signature` entry thứ hai, không phải format mới.
- **Format riêng 100%** — rẻ nhất hôm nay nhưng auditor phải tin vào spec riêng của một vendor nhỏ, và mất đường mở tooling chuẩn. Không đáng tiết kiệm.

⇒ Đề xuất cụ thể: **"in-toto-lite profile"** — manifest JSON canonical giữ làm payload; bọc `{payloadType, payload(b64), signatures[]}`; payload JSON có `_type: "https://in-toto.io/Statement/v1"` + `predicateType: "ewcp.dev/verification/v1"` + `subject`. Đây vẫn là schema change → ADR.

## (c) Validator taxonomy — deterministic vs LLM-judge vs human + trust level trong manifest

Hiện `StateCheck` chỉ có `validator_ref` free-string (`evidence.py:40-53`) — không phân biệt cái gì tạo ra verdict ⇒ manifest không nói được "check này tin ở mức nào". Đề xuất thêm `validator_kind` + `trust_tier` (seal cả hai vào hash):

| `validator_kind` | Ví dụ thực trong codebase | Trust basis | Tier |
|---|---|---|---|
| `deterministic_replay` | `input_partition`, `totals_match`, `deliverable_integrity` (`spec.py`) | Bên thứ 3 re-run từ CAS inputs → bit-identical verdict | **T0** mechanical — trust cao nhất |
| `deterministic_rule` | rule thuế suất, format MST, tần suất NCC | Replay được nhưng đúng theo *rule version* — phải bind `rule_version` (thuế VN đổi: NĐ123→NĐ70/2025, và đã có dấu hiệu thay thế tiếp [cite: luatvietnam.vn ghi NĐ70 "được thay thế bởi 254/2026/NĐ-CP" — chưa verify đầy đủ, nhưng churn là thật]) | **T1** |
| `external_authority` | chữ ký số TCT trên XML HĐĐT, feed GDT, sao kê NH | Trust ủy quyền cho nguồn — seal `source`, `fetched_at`, `response_hash`, `input_trust` flag | **T2** (kèm `UNVERIFIED_SOURCE` khi chưa verify được — Q7) |
| `llm_judge` | classify mềm, review ngoại lệ | Advisory **only** — BELIEF-006: MT-Bench ~85% agreement ceiling, self-preference, judge injection [cite: beliefs.md:59-64] | **T3** — không bao giờ là sole `required_check` trên money path |
| `human` | `HumanDecision` approve (`app.py:90-114`) | Trust = accountability, không phải correctness | **T4** authority-of-record |

Rule codify vào kernel: `OutcomeSpec.required_checks` chỉ chấp nhận checks T0/T1/T2 (+T4 khi spec đòi approval); T3 chỉ được tồn tại trong manifest với nhãn `advisory`, không tính vào closure. Đây là chỗ BELIEF-006 thành mechanism thay vì doc.

Lưu ý tách biệt: `CheckResult` PASS/FAIL là kết quả đo; `trust_tier` là *bản chất* của thứ đo — hai chiều khác nhau, đừng gộp.

## (d) Evidence cho LLM_STEP — output là reasoning thì seal gì

Câu trả lời nằm sẵn trong invariant 6 + M-2 gate (strategy §M-2: capsule fields `model_id`, `prompt_version`, `candidate_set_hash`, response schema [cite: DEVELOPMENT_STRATEGY.md:139-143]): **đơn vị verify được không phải reasoning mà là `(candidate_set, selected_id, downstream deterministic check)`**. Reasoning text là provenance, không phải evidence of correctness — không seal nó *như bằng chứng đúng*.

Capsule seal vào bundle/manifest khi có LLM_STEP:

1. `model_id` + provider/endpoint identity — multi-provider constraint đòi ghi đúng model đã chạy;
2. `prompt_version` = hash template; rendered prompt → CAS, manifest giữ `prompt_hash` (prompt nằm trong tenant — ok residency; nếu chứa PII thì retention policy của tenant quyết);
3. `candidate_set_hash` — chứng minh `selected ∈ tập đã index` (invariant 6); nếu strict-JSON thì `schema_version` + validation pass;
4. `response_hash` = sha256 raw response bytes;
5. `spend_ref` — link vào ledger `SpendEntry` đã persist (`persistence.py:328-349`): tokens + usd là phần của outcome economics ($/verified-outcome);
6. `temperature`/`seed` nếu dùng.

Nếu output là free-form reasoning không selection ⇒ theo ontology đó là EXPLORATORY → **không có manifest, và không được có** (BELIEF-009, falsifier: customer đòi sealed evidence cả exploratory). Nếu khách NH/CK thật sự đòi audit cả exploratory output, falsifier đó kích hoạt — khi đó câu trả lời là receipt + bundle tier (signed), vẫn không phải manifest tier.

## (e) Pipeline verification tối thiểu để claim "governed" có nghĩa với khách NH/CK

Khách NH/CK có khung quy định concrete mà "governed" phải map vào: **TT 09/2020/TT-NHNN Điều 26** (hiệu lực 2021-01-01) đòi nhật ký hệ thống "chống giả mạo, thay đổi, truy cập trái phép; người quản trị và người sử dụng không thể xóa hay sửa đổi nhật ký"; đồng bộ thời gian giữa các hệ thống; retention (log cấp 3+: trực tuyến ≥3 tháng, lưu ≥1 năm) [cite: congbao.chinhphu.vn/…/thong-tu-so-09-2020-tt-nhnn]. Chứng khoán có khung tương đương về audit trail lưu trữ (giới hạn report không verify từng thông tư — [giả định]: cùng class yêu cầu log-chống-sửa + phân quyền + retention).

Checklist tối thiểu — với trạng thái thật hiện tại:

1. Contract checks từ `OutcomeSpec.required_checks` — **có** (`run.py:116-122`)
2. Checks do **registry-owned validators** invoke dưới quyền kernel, không nhận kết quả caller truyền — **thiếu** (`app.py:304` build rồi truyền vào `close`). Sửa: `close()` nhận validator callables từ registry, kernel tự chạy — đây là thay đổi quan trọng nhất trong danh sách
3. Input sealed at intake + per-input hash list — **thiếu** (mục (a).2)
4. Deliverable digests bind vào manifest — **thiếu** (mục (a).1 + fix `deliverable_integrity` evidence_hash)
5. Approver authenticated + bound — **một nửa**: hash decision bound được, nhưng `decided_by` free-text không authn. Cho NH/CK: approver identity phải qua auth thật; upgrade bản địa mạnh: **ký quyết định bằng chữ ký số công cộng** — kế toán trưởng VN đã có USB-token CA để ký TCT, `decided_at`+signature biến HumanDecision thành non-repudiation có giá trị pháp lý [suy luận: chữ ký số trên thông điệp dữ liệu có giá trị chứng cứ theo Luật GDĐT 2023 — cần luật sư xác nhận trước khi claim với khách]
6. Append-only + tamper-evident log + receipt chain — **thiếu** (mục (a).3-4)
7. Signed manifest (+TSA khi được đòi) — **thiếu** (mục (a).5-7)
8. **Reproduction bundle**: `ewcp verify <workrun_id>` — re-load inputs từ CAS, re-run validators pinned-version, re-derive `manifest_hash` và so sánh — **thiếu** (không có verify CLI; `cli.py` chỉ có run/status). Đây là thứ biến "sealed" thành "đối chứng được"
9. Ops: NTP/time sync + retention doc — **thiếu** (docs, không code)

Sequencing tôn trọng pull-based discipline (không build trước nhu cầu đo):

- **Ngay (M-1.x, additive, rẻ)**: items 2,3,4,6 + manifest v1.1 fields + chữ ký Ed25519 per-tenant + email anchor (5,7 non-TSA). Toàn bộ chạy offline trong boundary khách.
- **M-2**: reproduction bundle `ewcp verify` (8) + approver authn khi có user thật thứ 2 (5).
- **Pull-based (không build sớm)**: TSA RFC 3161 (kích hoạt bởi auditor đầu tiên hỏi trusted time), self-hosted Rekor (đa số là never), HSM/KMS (khi NH enterprise ký hợp đồng yêu cầu), CA-signing cho HumanDecision (khi pilot với kế toán trưởng thật — đây là differentiator bản địa, không phải checklist item).

## Phản biện thẳng (không tâng bốc)

- Claim "sealed evidence" hôm nay là **integrity trên claims tự khai**: kernel seal đúng *hình* nhưng checks do caller build — cho tới khi `close()` invoke validators từ registry, đây là self-report được đóng gói đẹp. Fix item-2 ở (e) trước mọi outcome mới.
- Hash-chain + hash-only seal **không chứng minh provenance** — chỉ anchor-ra-ngoài (email/TSA/chữ ký input TCT) làm được. Đừng bán "tamper-proof"; bán "tamper-evident + anchorable".
- Chữ ký mà không có key-management story là theatre: ghi rõ trong design rằng signature ở deployment đầu bảo vệ non-repudiation giữa các bên, không bảo vệ trước root trên cùng box — và anchor out-of-band là thứ bù đắp.
- OutcomeRegistry là dict in-memory (`outcome.py:26-40`) — spec version/số hóa chưa có trên `OutcomeSpec` (không field `version`); khi manifest bind `spec_version` thì registry phải lấy từ persisted source hoặc content-hash của spec — đừng để version là chuỗi tay.

## Rủi ro

- **Key management trên box khách**: private key ký nằm cạnh DB → root compromise = forge được mọi manifest; giảm bằng anchor out-of-band + key rotation; HSM/KMS khi khách NH đòi.
- **TSA là egress**: dù chỉ gửi hash, một số khách sẽ từ chối mọi outbound call → phải là policy-gated optional seam, không bắt buộc.
- **Append-only ≠ tamper-proof**: admin vật lý xóa file SQLite vẫn được; tamper-evidence chỉ có ý nghĩa khi có anchor ngoài tầm tay operator — một mình nó là half-measure, phải đi kèm (a).6/(a).7.
- **Breaking change manifest**: thêm fields đổi `manifest_hash` → manifests đã seal trở nên không so được; bắt buộc `format_version` ngay từ v1.1 để không mang retro-compat debt.
- **Rebuild-at-close pattern**: nếu giữ `_rebuild_pipeline` đo lại input lúc decision, tamper window tồn tại mãi — phải đổi sang đọc IntakeManifest đã persist.
- **Regulatory churn hóa đơn VN**: NĐ123→NĐ70/2025 (và tín hiệu thay thế tiếp [chưa verify đầy đủ]) ⇒ `rule_version`/`spec_version` phải là field bắt buộc trong mọi T1 check, không optional.
- **Approver identity**: nếu ship `decided_by` free-text vào khách thật, auditor flag ngay — authn cho decision endpoint là pre-requisite trước khi demo cho NH/CK.
