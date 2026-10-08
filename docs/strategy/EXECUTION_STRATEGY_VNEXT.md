# Execution Strategy — vNext (post-Audit 2026-10-08)

Trạng thái: **đang áp dụng**. Doc này là roadmap + methodology chuẩn cho
track vNext (A2′→A7 + Track B), thay `docs/NEXT.md` cho mọi việc từ A3 trở
đi. Nguồn: external council audit 2026-10-08 (GO có điều kiện, 8
corrections) + ERPNext council (`docs/reviews/erpnext-council-2026-10/`)
+ DECISIONS Batch 7 + methodology `obra/superpowers` (đã port có chọn lọc).

## 1. Audit verdict — claim nào verify được

Verdict audit: **GO** — kiến trúc đúng hướng, cần nâng điều kiện nghiệm
thu. Không đổi DeerFlow, không bỏ kernel, không rewrite.

Verify độc lập trên code (Devin, 2026-10-08):

| Claim của audit | Trạng thái | Evidence |
|---|---|---|
| `on_disconnect="cancel"` là default SSE run → mất kết nối = hủy job | ĐÚNG | `ewcp-product/backend/app/gateway/run_models.py:53` (`Field(default="cancel")`); `extension_agent_runs.py:142` + `services.py:2267,2359` override `"continue"` cho extension runs — general lane vẫn hứng default cancel |
| Metric CpAO đếm VERIFIED/sealed ≠ "accepted" | ĐÚNG (semantic gap) | `kernel/run.py:348` `save_run_accepted` emit `resolution="accepted"` tại seal, không có user-acceptance event riêng |
| VERIFIED+metric và manifest không cùng transaction | ĐÚNG theo code-read | `run.py:338–361`: `save_run_accepted()` rồi `save_manifest()` là 2 store calls — crash giữa hai call → run VERIFIED + metric ghi mà manifest thiếu. Cần reconciliation test |
| MCP shim = 3 tool, chưa phải capability ecosystem | ĐÚNG | `src/ewcp/mcp/server.py`: chỉ `ewcp_submit_task`/`ewcp_get_run`/`ewcp_verify` |
| AgentRuns handle process-local | ĐÚNG theo audit + upstream contract | [xác nhận qua audit; kiểm lại khi viết A3 spec] |
| A1 baseline + CI xanh | ĐÚNG | PHASE1_BASELINE + 5 workflow runs success @ c6500b6e |

## 2. Corrections adopted (8 → roadmap amendments)

Đây là **roadmap amendments**, ghi đè mức nghiệm thu cũ trong
`erpnext-council-2026-10/README.md` §3 nơi conflict:

1. **Generality restored.** Một acceptance test bắt buộc của Alpha: agent
   tự giải quyết ≥1 task KHÔNG có trong pack đã định nghĩa (xử lý nhiều
   file, phân tích, báo cáo, sửa theo feedback) — không contract approval,
   không seal bắt buộc. TaskMode policy tách khỏi per-action
   authorization: exploratory agent vẫn không ghi ERP nếu thiếu
   grant/approval. Batch 7 mode→gate mapping giữ nguyên.
2. **Durability gate trong A3.** Phải chứng minh: client
   disconnect/reconnect, process restart, run reconciliation,
   interrupt/resume, duplicate-start protection, authorization
   revocation, ExecutionRun recovery. `AgentRun.status=success` với
   thread còn pending-interrupt KHÔNG tính hoàn thành. `on_disconnect`
   policy phải override `cancel` → `continue` cho long-running lanes.
3. **Data boundary kéo từ A5 lên A3.** Policy foundation trước khi agent
   chạm dữ liệu ERP thật: egress modes `local-only`/`approved-cloud`/
   `restricted` enforce trên model calls + tool calls + sandbox network —
   không chỉ ModelBroker. "No ERP data vào general lane" là biện pháp tạm;
   kiến trúc cuối = ERP data vào được authorized context nhưng không rời
   approved processing boundary.
4. **Metric semantic fix (không rewrite).** Giữ endpoint
   `/metrics/cost-per-accepted-outcome` chạy; mở issue semantic
   correction: tách `verified_at`/`accepted_at`, thêm acceptance event
   (user/automated-policy), `cost_coverage` field (LLM-only vs
   sandbox/tools/local-inference), native DeerFlow run cost attribution.
   Thêm tx-consistency test cho VERIFIED+manifest.
5. **FAC = PARTIAL tới khi runtime-test.** Không REUSE production cho
   tới khi integration tests trên site ERPNext thật: ≥2 Company, ≥2 user
   scope khác nhau, negative tests truy xuất ngoài quyền. Scope hẹp
   (công nợ/bán hàng) → direct whitelisted read methods ưu tiên hơn.
6. **Hybrid execution ≥ tool-call.** A5 implement typed
   `invoke_capability`: input/output schema, capability-level grants,
   execution correlation, structured results. MCP shim 3-tool giữ làm
   external surface, không đếm là ecosystem.
7. **Unified workspace, không ERP chatbot.** A6 rehome governed results/
   approval/verification/business views vào DeerFlow workspace hiện có;
   không surface riêng song song.
8. **Release gates giữ Batch 7.** GP-03 trong Alpha; Solver Lab vẫn bỏ
   nhưng mọi thay đổi đụng tool-use/execution/verification/cost bắt buộc
   regression tests — bỏ Solver Lab không phải cớ bỏ kiểm thử agent.

## 3. Methodology chuẩn (superpowers-port)

Áp dụng workflow `obra/superpowers` cho multi-repo + multi-session setup
của ta. Nguyên tắc giữ nguyên, cơ chế adapt cho Devin.

### 3.1 Pipeline bắt buộc cho mọi stage có code

```
spec (có sẵn hoặc brainstorm)
  → IMPLEMENTATION PLAN (docs/plans/YYYY-MM-DD-<feature>.md)
  → task-by-task execution (worker session riêng / inline nếu nhỏ)
  → per-task review + final whole-branch review
  → verification-before-completion
  → PR + merge
```

- **Spec**: kiến trúc/roadmap docs hiện có đóng vai spec. Stage nào thiếu
  spec rõ → viết spec ngắn trong plan doc luôn (mục "Understanding"), không
  code trước.
- **Plan** (format theo `writing-plans`): task bite-sized, mỗi task một
  deliverable test được độc lập; step granularity = 1 hành động/1 kết quả
  check được; ghi rõ file path, interface, test nào chứng minh, command
  chạy test; TDD red→green trong từng task; `- [ ]` checkboxes. Plan
  header ghi execution method.
- **Execution** (theo `subagent-driven-development`): fresh worker
  session per task hoặc per cohesive task-group; worker không inherit
  context của coordinator — prompt chứa đúng spec+DoD; review sau mỗi
  task (spec compliance + code quality) bởi coordinator; final
  whole-branch review trước merge. Task nhỏ/đơn → executing-plans inline.
- **Rulings, not stalls** (áp cho worker): conflict/ambiguity/plan-defect
  trong tầm spec → worker tự quyết, ghi ledger `Ruling: <quyết định> —
  <lý do> — <cost nếu sai>` trong PR body. Chỉ dừng hỏi khi: thao tác
  irreversible/destructive, security-sensitive, side-effect ngoài
  worktree (merge/push shared), hoặc plan vỡ tới mức mọi đường đều là đoán.
- **Verification-before-completion**: không completion claim nào khi chưa
  chạy verify command trong chính message đó. Evidence per stage:
  PR link + commit SHA + test log + E2E repro steps + remaining
  limitations. Doc-only completion KHÔNG tính cho implementation stage.

### 3.2 Khác biệt với upstream superpowers (ghi để không nhầm)

- "Subagent" = Devin child session (SWE-2 cap 5 concurrent) — không phải
  in-process subagent; per-task fresh context được giữ.
- Worktree skill bỏ — ta dùng feature branch `devin/<ts>-<slug>` + PR.
- Review loop: coordinator review + Devin Review trên PR + council cho
  quyết định kiến trúc — cùng vai trò "task review + final review".
- Plans đặt ở `docs/plans/` (không `docs/superpowers/plans/` — giữ cấu
  trúc docs hiện có); file name `YYYY-MM-DD-<stage>-<feature>.md`.

### 3.3 Discipline luôn-giữ

- Một PR = một concern (AGENTS.md). Nhánh `devin/<ts>-<slug>` tách từ
  **base branch của repo đó** — xem `docs/architecture/REPOSITORY_MAP.md`
  §4 (kernel → `main`; ewcp-product → `product/vnext`, TUYỆT ĐỐI không
  feature-merge vào `main` upstream mirror hay `ewcp/main` frozen).
- TDD: test fail trước khi implement (đã là AGENTS rule — giờ có plan
  doc bắt buộc ghi test nào cho từng task).
- Không sửa test/validator/fixture để pass (AGENTS invariant 9).
- Không completion claim khi thiếu fresh verification evidence.
- Merge flow đã pin trong memory: fetch `pull/<N>` → merge `--no-ff` trên
  **base branch của repo** → push → mới xóa nhánh.

## 4. Stage map cập nhật

### Track A — product (repo `ewcp-product`, branch `product/vnext` + kernel)

| Stage | Nội dung | Exit criteria (amended) | ~sess |
|---|---|---|---|
| A2′-fix | Semantic correction cho CpAO | Issue + impl: `accepted_at` event riêng (user hoặc auto-policy), `cost_coverage` field, tx-consistency test VERIFIED+manifest, DeerFlow-lane cost attribution plan | 0.5 |
| A3 | Product Core port | Thin adapter trên AgentRuns/stream_events/upload_files/budget; **durability proof** (disconnect/reconnect/restart/resume/dup-start/auth-revoke — reproduction scripts, không chỉ unit test); `on_disconnect` override cho long-run lanes; **egress policy foundation** (modes × model+tool+sandbox); ExecutionRun projection; governed runs đi qua kernel HTTP | 3–4 |
| A4 | ERP read GP-02 | FAC verdict chốt sau runtime permission tests [ENV: G1 site]; nếu scope hẹp → whitelisted read methods trong `erp-ewcp-bridge`; company/user-scoped query + source evidence + egress-mode hợp lệ | 1.5–2 + ENV |
| A5 | Hybrid + governed write GP-03 | Typed `invoke_capability` + grants + correlation; bridge atomic whitelisted writes + idempotency + payload-hash approval + read-back + UNKNOWN reconcile; **minimal bridge contract (draft PO) chạy được ngay sau G1** — không chờ full G5; local-model spike (ollama/vllm feasibility); mode→gate | 3–4 + ENV |
| A6 | Product experience | Chat→execute→deliver→review thống nhất trong DeerFlow workspace; manifest/decision/seal cards rehome; business views PluginPage; retire `/ewcp` pane | 2 |
| A7 | Alpha hardening | GP-01 (task mới không-pack), GP-02 (scoped+source+residency), GP-03 (hybrid 1 WorkRun: reason+read+capability+deliverable+propose+approve+write+read-back) — cả 3 E2E measured; security tests; backup/restore; cost metrics; deterministic packs = regression suite | 1–2 |

### Track B — ERP foundation (blueprint 24 tuần)

- G1 site+CoA+RBAC gates A4 và minimal-bridge-contract.
- G5 contracts giữ hardening/coverage mở rộng — KHÔNG gate full cho A5.
- Blocker hiện tại: founder tạo 2 repo `erp-enterprise-app` +
  `erp-platform-deploy`.

### Kernel (repo này)

- Kernel = governed capability & verification server qua HTTP/M2M (Batch
  7). Chỉ mở thêm: egress policy hooks (A3 input), typed capability
  surface (A5 input), `on_disconnect` semantics khi cần.
- Không thêm service product-core thứ 3; không LLM cho việc deterministic
  tính được.

## 5. Budget design rules (adopted nguyên văn từ audit)

- Không multi-agent mặc định (lead-agent+subagent upstream đủ).
- Không viết model router phức tạp trước khi có data cần.
- Không buộc mọi chat turn đi qua kernel (general lane chạy native).
- Không chạy LLM cho nghiệp vụ đã có deterministic engine.
- CpAO là North-Star — sau A2′-fix metric nói đúng nghĩa.

## 6. Gate questions còn lại cho founder

1. 8 corrections trên chính thức là roadmap amendments? (Mặc định: CÓ —
   audit do founder đưa vào; tôi áp luôn, anh chỉ cần phản đối phần nào.)
2. FAC runtime tests cần site ERPNext ≥2 Company/2 user — chờ G1 hay anh
   đã có test site sẵn từ deploy session?
3. `erp-enterprise-app` + `erp-platform-deploy` repos — anh tạo rồi hay
   tôi gợi ý cấu trúc khởi tạo?

## 7. Việc ngay (queue)

1. ~~A1 baseline~~ / ~~A2′ metric~~ / ~~FAC static audit~~ — merged.
2. **Plan doc A3** (`docs/plans/YYYY-MM-DD-a3-product-core-port.md`):
   spec durability+policy amendments, task decomposition theo
   writing-plans, DoD = exit criteria §4.
3. Spawn A3 execution khi plan approved (founder duyệt hoặc default-go
   sau batch-8 record).
4. A2′-fix issue (nhỏ, có thể song song).
