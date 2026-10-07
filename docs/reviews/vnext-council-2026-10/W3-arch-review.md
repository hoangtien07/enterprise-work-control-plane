# W3 — Architecture Review: vNext Migration Brief

**Reviewer:** W3 (architecture) — Devin session `f6b11ba6690443e9b06114eabf684fc7`
**Date:** 2026-10-07
**Object:** `EWCP_PRODUCT_VNEXT_MIGRATION_BRIEF.md` + doc lý giải bổ sung của reviewer ("pasted-1791381104089")
**Method:** đọc code thật hai repo; mọi claim kèm `path:line` hoặc nhãn `[suy luận]` / `[giả định]` / `[vendor claim]`; đo LOC bằng `wc -l` / `git diff --numstat`.

**Revisions đã đọc:**

| Repo | Branch | SHA |
|---|---|---|
| enterprise-work-control-plane (kernel) | `main` | `0ec7c8f8` |
| ewcp-product (fork) | `ewcp/main` | `aade2ada` |
| ewcp-product | `main` (= upstream mirror) | `53df22bd` |

> Quy ước đường dẫn: `kernel:` = `enterprise-work-control-plane/src/ewcp/`; `fork:` = `ewcp-product` nhánh `ewcp/main`; `upstream:` = `ewcp-product` nhánh `main` (mirror upstream mới).

---

## Verdict tổng (chọn trước, phân tích dưới)

**(a) Migrate theo brief — với 4 điều kiện hiệu chỉnh** (liệt kê ở §6). Bản thân brief đã là phương án hybrid: giữ kernel làm verification + product-state service, thay lớp cầu nối (FoundationPort + filesystem protocol + lane profile) bằng adapter mỏng trên seam upstream mới. Evidence cho thấy upstream `main` đã cung cấp gần như toàn bộ thứ ewcp phải fork để tự dựng (AgentRuns capability, auth suite, interaction policy, run events, workspace_changes, scheduler non-interactive) — điểm kỹ thuật mấu chốt mà v2.1.0 pin cũ không có. Phần đắt giá nhất của delta ~7.9k LOC (packs, verification, pane components, governed-model concept) port được; phần yếu nhất (filesystem protocol, lane profile bó hẹp, sync-resume) nằm đúng chỗ brief muốn bỏ.

Reject (b) vì giữ status quo = giữ filesystem protocol bespoke mà upstream đã thay bằng public API, giữ dual-identity, giữ fork lệch 519 commit và mỗi cải tiến agent của upstream (subagents, planner, context compaction) tiếp tục không tới được. "Fix capability" trên nền cũ vẫn nằm trong điều kiện hiệu chỉnh của (a) — đó là việc nới lane profile + pin model mạnh hơn, không cần đổi kiến trúc để làm.

---

## 1. KEEP list — verdict từng mục

| # | Mục brief | Verdict | Evidence | Lý do |
|---|---|---|---|---|
| K1 | Boxing discipline + `UPSTREAM_TOUCH.md` | **ACCEPT** | `fork:UPSTREAM_TOUCH.md` (4/8 slots: sidebar link, 2× nginx 660s, next.config proxyTimeout); `git diff --numstat` merge-base→ewcp/main: 40 file added trong namespace `ewcp`, +4752 src / +7775 kể test | Kỷ luật boxing đo được là thật: phần lớn delta nằm trong `extensions/ewcp-packs/`, `frontend/src/ewcp*/`, `frontend/src/app/ewcp/`. Lưu ý: số file upstream bị động vào thực tế ~45 (event-store mutation fence, threads.py owner-scope delete, CI workflows, content docs) — nhưng đó là upstream PRs kéo về qua merge-sync (#5535, #5462…), không phải ewcp-authored patch; count "4/8" của UPSTREAM_TOUCH chỉ các touch có chủ đích → không mâu thuẫn. |
| K2 | Verification concepts: evidence tiers, check engine, manifest seal | **ACCEPT** | `kernel:evidence.py` (3 tier, HMAC seal); `kernel:checks/engine.py` (472 LOC); `kernel:contract.py` (343 LOC, 7 criterion kinds: file_exists/file_opens/row_count/totals_reconcile/formula_check/human_approval/pack_checks_pass); `kernel:run.py:218-265` (VERIFIED chỉ qua CANDIDATE_COMPLETE + sealed manifest) | Đây là tài sản khác biệt thật của EWCP — verifier độc lập agent self-report. Port nguyên vẹn sang VerificationRun của vNext. |
| K3 | VerificationManifest ideas + `/verify` public | **ACCEPT** | `kernel:evidence.py` (manifest seal/canonical hash); `kernel:api/app.py:3166` `/verify/{manifest_hash}` public by design | Manifest + seal + permalink giữ nguyên; chỉ authz model của link cần nâng (xem D13). |
| K4 | `UnverifiedBadge` + manifest/review UI components | **ACCEPT** | `fork:frontend/src/ewcp/` (badges, verify-view); DOM tests `frontend/tests/unit/ewcp/*.dom.test.tsx` (~880 LOC test) | Component tự chứa, port được. Riêng pane container thì không (D12). |
| K5 | Idempotency patterns | **ACCEPT** | `kernel:persistence.py:105-111` (`idempotency_keys` tenant+key→workrun); `app.py` claim → `Idempotent-Replay`; upstream `agent_runs.py:127` `start(idempotency_key=)` | Đúng-nhưng-thừa một nửa: pattern có sẵn ở cả hai phía. Giữ bảng ledger phía product; upstream đã native hóa idempotent run-start. |
| K6 | Model budget / usage / provider-policy ideas | **ACCEPT** | `kernel:runtime/model_broker.py:96-179` (`vk-<wid>` idempotent, `complete()` là paid path duy nhất, `DataEgressPolicy` check trước provider); `llm_gateway.py` BudgetGuard reserve/charge; `persistence.py:83-91` ledger per workrun | Concept giữ; cơ chế đổi chỗ (xem §4.C4 — Model Policy Layer). |
| K7 | Existing tests reusable | **PARTIAL** | kernel `tests/` = 46 file, 785 test; fork ~118 test (extension + DOM) | Test contract (`test_api_contract.py` — pinned wire shapes: lowercase TaskStatus, `{verdict}` vs `{seal_ok}`, decision kinds) + test verification (seal/checks/decisions) tái dùng gần nguyên. Test lane machinery (executor/envelope/workspace/~pack spec dispatch) chết cùng code nó test — khoảng một nửa suite kernel gắn với phần bị DROP [suy luận từ file-per-subsystem layout]. |
| K8 | (doc lý giải) Solver lab + bake-off trước khi sửa DeerFlow | **ACCEPT** | Brief step 3 "solver lab"; hiện trạng: general lane flakiness có bằng chứng vận hành (envelope discipline trên model pin yếu — ghi nhận session trước, [session-observation]) | Đúng thứ tự rủi ro: chứng minh agent lane đạt parity bằng eval trước, mới retire pack lane. |

## 2. DROP list — verdict từng mục

| # | Mục brief | Verdict | Evidence | Lý do |
|---|---|---|---|---|
| D1 | "Kernel as execution authority" | **PARTIAL** | Kernel giữ: run/attempt authority (`models.py:102-196`, `persistence.py:52-75`), grant mint (`gateway.py:44-99`), budget (`model_broker.py:96-179`), seal/verify, intake routing, capability sub-run (`invoke.py` 619 LOC), sandbox (1263 LOC). Harness giữ: agent loop/tools/checkpoints/uploads/model dispatch. | Đồng ý đảo vị trí kiến trúc (product-state + agent-first). **Nhưng** kernel-as-authority KHÔNG phải nguyên nhân capability yếu — nguyên nhân nằm ở lane profile trong adapter (D9) + model pin + giao thức filesystem. Và một phần "authority" (seal/manifest/verify) phải TỒN TẠI ở đâu đó trong vNext — brief chỉ dời nó, không xóa. Câu chữ "kernel as execution authority" gộp hai thứ cần tách: run-lifecycle authority (vNext vẫn cần, ở product state) vs reasoning-loop control (kernel can thiệp qua turn prompt + envelope — phần này đúng là nên bỏ). |
| D2 | FoundationPort | **ACCEPT** | `kernel:foundation/port.py:29-59` = Protocol{turn, upload_files, abort} chỉ 3 hàm + TurnResult; `fork:foundation_port.py` 394 LOC bọc `EwcpDeerFlowClient` | Port này tồn tại vì v2.1.0 không có public API điều khiển run. Upstream `main` đã có AgentRuns capability (xem §4.C1) — port mất lý do tồn tại. |
| D3 | "WorkRun = DeerFlow thread" | **PARTIAL** | `kernel:models.py:102-196`: WorkRun là entity riêng, PK riêng, status machine riêng (9 trạng thái), bảng attempts riêng — thread chỉ là tên convention `ewcp-{wid}` trong `workspace/primitive.py:64-71` (workspace path derive từ thread_id) | Claim "WorkRun = thread" **sai về mặt kỹ thuật**: WorkRun đã là state ngoài harness, thread là runtime detail disposable. Điều đúng: coupling identity qua naming convention + workspace path + `attempt = turn` atomicity (D4). Phán lại đúng sẽ là "WorkRun identity bị buộc vào thread namespace", không phải "WorkRun là thread". |
| D4 | "Attempt = model turn" | **ACCEPT** | `kernel:foundation/executor.py`: mỗi attempt = đúng một `port.turn` (turn cap 600s, run cap 3600s, max_attempts 8); `run.py` mở attempt mới mỗi resume | Đúng và là chi phí thật: mỗi tương tác người (ask_human, clarification) tốn một attempt mới vì outbox chỉ drain sau khi `port.turn` return (`executor.py:281`). Ontology ExecutionRun (1 business run span nhiều model call/interrupt/crash) khớp runtime hơn. |
| D5 | "Outcome packs as pipelines" | **PARTIAL** | Đo 4 pack ≈8232 LOC: execution (ingest parsers/match engines/pipeline/model) ≈5208 (63%); spec files 2030 (25%) trong đó `build_checks`+`_deliverable_integrity` ≈1239 = ~61% của spec là verification-contract; validator riêng `dossier_check/checks.py` 541 (7%); export 453 (5%) | Đúng: pack chủ yếu là execution pipeline, "governance" của pack chỉ là contract+validators bọc ngoài — nên tách thành bundle (tools+validators+contract) là sound. **Nhưng** mất phần dispatch/intake machinery: `OutcomeRegistry` + `route_intent` (`runtime/router.py` 180 LOC), `InputReq` slot intake (canonical name/zip/NNNN- prefix), `HumanDecision` ask-back typed (missing_input/option_choice), exclusion-rerun. ~800 LOC machinery này không có chỗ trong "bundle" — function của nó được thay bằng agent+interrupt+verification run, nhưng phải chứng minh parity trước khi retire (pack lane đang là lane CHẠY TỐT; general lane mới là lane flake). Sequencing của brief (bundle ở step 11, sau solver lab) đã cover rủi ro này → PARTIAL ở claim, ACCEPT ở hướng đi. |
| D6 | Governed vs exploratory lane split | **ACCEPT** | `fork:foundation_port.py:60-63,143-155` tách 2 profile (EWCP_TOOL_GROUPS vs đầy đủ); `kernel:foundation/spec.py:29-75` tổng hợp spec "general" với required_checks | Lane split là artifact của thesis "packs + agent fallback" (`docs/strategy/EXEC_AGENT_ARCH.md` Q33). Verification-as-output-property (mọi run đều có thể có VerificationRun) mạnh hơn lane-as-type. |
| D7 | Filesystem protocol (inbox/outbox/contract/checkpoints) | **ACCEPT** | `kernel:workspace/primitive.py:1-24`; envelopes `executor.py:288-326` (propose_contract/ask_human/invoke_capability/declare_done); drain chỉ sau turn return (`executor.py:281`) | Chi phí thật, đo được: (i) mọi human-interaction tốn 1 turn boundary — clarify chờ tới 600s turn timeout; (ii) envelope discipline là failure mode đã quan sát trên model pin yếu [session-observation]; (iii) agent phải được dạy protocol qua SOUL.md thay vì API type-safe. Thay thế: AgentRuns + interrupt/resume + uploads API (C1). |
| D8 | "file/bash-only agent" (tool profile cứng) | **ACCEPT** | `fork:foundation_port.py:60-63`: `EWCP_TOOL_GROUPS=("file:read","file:write","bash")`; `:143-155`: `_DISABLED_BUILTIN_TOOLS` drop `ask_clarification`+`view_image`, `subagent_enabled=False`, `include_mcp=False`; `_EWCP_AGENT_CONFIG_YAML` `memory_enabled:false`; `port.py:72` net_mode mặc định `deny_all` | Đây chính là nguồn gốc "execution agent kém" — và nó nằm ở **adapter profile**, không phải kernel authority. Trên upstream mới đây chỉ là config + interaction policy, nới ra không cần đổi kiến trúc. |
| D9 | Forced disabling MCP/subagents/clarification | **ACCEPT** | cùng evidence D8 + `_EwcpRunFlagsMiddleware` stamp `disable_clarification`/`non_interactive` (`foundation_port.py:124-129`) | Upstream `main` đã native hóa đúng pattern này: `non_interactive`/`disable_clarification` là context keys chỉ-internal-caller (`upstream:backend/docs/RUN_INTERACTION_POLICY.md`; AGENTS.md scheduled-task note). Governed lane vẫn có thể non-interactive — nhưng theo policy upstream, không phải middleware tự chế. |
| D10 | `x-ewcp-api-key` dual identity | **ACCEPT** | `kernel:app.py:613-623` (`_api_key` đọc X-Ewcp-Api-Key/X-Api-Key → tenant map `EWCP_TENANT_KEYS`); pane giữ creds riêng trong React state (`fork:frontend/src/ewcp/api.ts`); upstream `main` có `app/gateway/auth/` đầy đủ: jwt, oidc, password, pat, session_cookie, local_provider | Dual identity là thật và upstream đã có auth suite để product dùng chung. Kernel service ngoài giữ API-key cho machine-to-machine là hợp lý — DROP đúng ở phạm vi "user identity". |
| D11 | "standalone /ewcp pane" | **ACCEPT** | `fork:frontend/src/app/ewcp/page.tsx` ~2900 LOC + `src/ewcp/` ~900 LOC; dep lên upstream chỉ có `@/core/threads` (createThread + composer-draft) trong `exploratory.ts` — grep toàn pane không thấy import workbench khác | Pane gần như self-contained → rehome rẻ về dependency, nhưng ~3.5k LOC duplicate workbench patterns (task list/thread view/composer + creds strip riêng). Đúng hướng: giữ các surface khác biệt (manifest review, verify badge, decision cards) như workspace views, xóa khung pane. |
| D12 | "660s synchronous POST /tasks" | **ACCEPT** | Intake general đã async từ commit `babafa4` (2026-10-06): `app.py:2536-2548` stub RUNNING + `_drive_general` daemon. **Nhưng** resume paths vẫn sync blocking: `run_in_threadpool(_sync_resume_general)` tại `app.py:2003,2089,2109,2697` (approve contract, answer, supply_inputs mỗi cái chạy tới N×600s in-request); pack lane `POST /tasks` sync tại `app.py:2639` | Claim "smell" đúng và **vẫn live** trên resume + pack paths (660s chỉ che intake). Fix đúng như brief: 202 + poll/SSE. |
| D13 | Hash-as-authorization verify links | **PARTIAL** | `app.py:3166` `/verify/{manifest_hash}` public: "the hash is the capability"; trả manifest + `seal_ok` + `workrun_id` | Bearer-capability link là pattern hợp lệ cho public verify — hash đồng thời là integrity anchor. Nhưng manifest lộ filenames/workrun_id/check details qua link không scope/expiry/revocation → với enterprise sharing, signed share token (scope+expiry+revocation) là nâng cấp đúng. Giữ hash cho integrity, thêm token cho authz — ACCEPT phần redesign, ghi chú "hash-as-auth" hiện tại là **by design**, không phải bug. |

## 3. Tám architecture rules của brief

| # | Rule | Verdict | Ghi chú evidence |
|---|---|---|---|
| R1 | Product state outside harness | **ACCEPT — đúng-nhưng-thừa** | `SqliteStore` (`persistence.py:51-120`) đã là state ngoài harness: workruns/attempts/manifests/ledger/decisions trong SQLite của kernel; thread deer-flow là disposable. Phần mới chỉ là formalize ExecutionRun + parentage workspace/conversation. |
| R2 | ExecutionRun ≠ thread/model turn | **ACCEPT** | Đúng ontology. WorkRun hiện cũng ≠ thread về mặt store (D3), nhưng attempt=turn là coupling thật (D4). |
| R3 | Runtime IDs = references | **ACCEPT — đúng-nhưng-thừa** | `thread_id` hôm nay đã chỉ là naming convention `ewcp-{wid}`; formalize thành `runtime_thread_id/runtime_run_id` fields là đúng. |
| R4 | Safe/reversible autonomous trong sandbox | **ACCEPT — đã làm** | `kernel:sandbox/` 1263 LOC: `unshare` netns deny-all + chroot-in-userns fs jail + rlimits + EgressProxy allowlist (PR #83/#85). Upstream có LocalSandboxProvider tương đương — rule này reaffirm invariant, không mới. |
| R5 | Governance ở privileged/irreversible boundary | **ACCEPT** | Khớp invariant "prevention > proof" (manifest seal trước delivery; grant bound workrun+attempt+tenant `gateway.py:44-69`; wildcard `*` bị chặn non-read `gateway.py:94-99`). Upstream đã có precedent: network-approval middleware interrupt→Human Input card. |
| R6 | Completion chỉ qua independent verification | **ACCEPT — đã làm** | `run.py:218-265`: VERIFIED duy nhất qua CANDIDATE_COMPLETE + sealed VerificationManifest; `invoke.py` cấm parent seal promote artifact của sub-run candidate. Core invariant của kernel — giữ nguyên trong VerificationRun. |
| R7 | Minimal upstream changes | **ACCEPT — đã làm** | UPSTREAM_TOUCH 4/8 declared; boxing honored (K1). |
| R8 | Không build agent framework thứ hai quanh DeerFlow | **ACCEPT — rule sắc nhất của brief** | `foundation/` (1677 LOC: port+executor+invoke+prompts+spec) + `workspace/primitive` (295) + `taskstate` (126) chính là "second agent framework" mà rule nói: envelope protocol + turn-prompt control + phase machine tự chế. Đây là phần nên DROP nhất và là phần flake nhất. |

## 4. Claims từ doc lý giải bổ sung (verify riêng)

| # | Claim | Verdict | Evidence |
|---|---|---|---|
| C1 | "Upstream mới đã có public AgentRuns extension API" | **ACCEPT — verified đúng** | `upstream:backend/docs/extension-agent-runs.md` + `backend/packages/extension-api/deerflow_extension_api/agent_runs.py`: Protocol `create_thread / start / get / wait / get_state / resume / cancel` + `for_plugin` namespacing; `app/gateway/extension_agent_runs.py`: host-bound per-user capability qua `context.agent_runs`/`require_agent_runs(request)`, permission recheck per-op (`_request`), PAT/auth-disabled bị loại khỏi grant (`bind()` chỉ nhận SESSION/AUTH_DISABLED source); handles không serializable qua restart — persist thread/run ids, reacquire từ request authenticated. Đây là seam khiến thin adapter khả thi trên upstream sạch — và v2.1.0 pin cũ **không có** nó. |
| C2 | "Adapter có thể nhỏ hơn ~10x" | **PARTIAL — đúng hướng, số ~10x chỉ đúng cho seam** | Đo hiện tại: fork-side `foundation_port.py` 394 + `governed_model.py` 357 + glue `plugin.py` ~150 ≈ **947 LOC**; kernel-side bridge tương ứng `foundation/` 1677 + `workspace/primitive` 295 + `taskstate` 126 + `contract` 343 ≈ **2441 LOC**. Tổng cầu nối ≈3.4k LOC → adapter trên AgentRuns + run-events + uploads ước ~250-400 LOC [suy luận] ⇒ seam nhỏ hơn ~8-13x. **Nhưng** verification/grants/budget/ledger không co lại — chúng dời chỗ. Con số "~10x" đúng cho *bridge seam*, sai nếu người đọc hiểu là toàn bộ governed apparatus. |
| C3 | ExecutionRun = "20 model calls + 35 tool calls + 4 replans + 2 compactions + 1 interrupt + 1 crash + 1 resume + 3 subagents" | **ACCEPT — ontology đúng** | Hiện tại 1 turn = 1 attempt (`executor.py`), crash → INTERRUPTED + attempt mới, mọi resume = attempt mới → 1 business run với 5 tương tác người = ≥6 attempts. WorkRun+attempts đã span được nhiều turn (D3) — ExecutionRun là phiên bản runtime-agnostic + tách Artifact/VerificationRun thay vì `deliverables_json` nhét trong attempt row (`persistence.py:66-75`). |
| C4 | GovernedChatModel → "Model Policy/Usage Layer" | **ACCEPT** | `fork:governed_model.py` 357 LOC route `ewcp_model_key`→ModelBroker (275-345). Upstream có `models/factory.py` + model profiles nhưng **không** có per-run $ budget — phần này là work mới thật, không phải "upstream đã có". Policy layer = model hook đọc run-scoped budget cap + egress allowlist; concept kernel giữ, chỗ đứng đổi. |
| C5 | Packs → "Enterprise Capability Bundle" (SKILL.md+tools+validators+templates+reference+examples) | **PARTIAL** | Như D5: ~63% pack LOC là execution machinery (parsers/matchers/exporters) port thành bundle tools được; ~37% contract+validators port thành validators/contract được. Mất: registry dispatch + governed intake + typed ask-back — function được thay bằng agent lane, chưa được chứng minh parity → gate bằng solver lab eval trước khi retire pack lane. |
| C6 | `/ewcp` → rehome vào workspace | **ACCEPT** | D11: pane self-contained (dep duy nhất `@/core/threads`), components port được; chi phí là routing + auth integration chứ không phải dependency surgery. |
| C7 | Hash-as-capability → signed share token (scope+expiry+revocation) | **ACCEPT** | D13. |
| C8 | "660s sync smell → POST /executions → 202 → SSE" | **ACCEPT** | D12 — và thêm: upstream có sẵn run event stream (`upstream:backend/docs/RUN_EVENT_STREAM.md`: categories message/trace/outputs/error/middleware/context/subagent) + `workspace_changes/` package — evidence surface brief muốn đã tồn tại upstream, không phải tự build. |
| C9 | Fork stats "42 ahead / 519 behind, 45 custom files, ~7.9k LOC, 4 upstream touches, discipline A−" | **ACCEPT — số đo khớp** | Đo lại: 42 ahead / 519 behind (exact); 40 file added namespace `ewcp` + UPSTREAM_TOUCH + migration; +4752 src / +7775 kể test ≈ 7.9k; "4 touches" = số patch chủ đích declared (file upstream bị động thực tế ~45 nhưng đa số là upstream sync commits, không phải ewcp patch). |
| C10 | "FoundationPort REJECT vì 1 WorkRun=1 thread, 1 Attempt=1 turn" | **PARTIAL** | Attempt=turn đúng (D4); WorkRun=thread sai như D3 — coupling là naming/path convention, không phải identity. Verdict vẫn nghiêng DROP port nhưng vì lý do đúng: turn-boundary human I/O + envelope discipline + không có public API hồi v2.1.0. |
| C11 | "vNext from current main wins 9/9/9 vs rebase ewcp/main vs greenfield" | **ACCEPT [suy luận hợp lý]** | Không đo được trực tiếp, nhưng: rebase 42 commits × 519 upstream commits qua 45 modified upstream files là merge risk thật; greenfield mất packs/verification đang chạy. Branch product/vnext từ `main` + port ewcp-namespaced code (vốn đã boxed) là đường ít conflict nhất — consistent với boxing discipline đo được ở K1. |

## 5. Sáu câu hỏi gai

### Q1. Kernel-as-authority có phải nguyên nhân capability yếu?

**Không.** Kernel giữ: lifecycle authority + grant mint + budget meter + seal/verify + intake + sandbox. Harness giữ: agent loop + tools + checkpoints. Các hạn chế gây "execution agent kém" đều nằm ở **adapter profile**, không phải authority:

- Tool profile 3 nhóm + drop `ask_clarification`/`view_image` + `subagent_enabled=False` + `include_mcp=False` — `foundation_port.py:60-63,143-155`
- `memory_enabled:false` trong `_EWCP_AGENT_CONFIG_YAML`
- `net_mode` mặc định `deny_all` — `port.py:72`
- Model pin qua `EWCP_GOVERNED_MODEL_NAME` profile → GovernedChatModel route qua broker — `governed_model.py:275-345` (model được pin yếu là flake source đã quan sát: envelope-discipline failures [session-observation])
- Non-interactive stamp bởi `_EwcpRunFlagsMiddleware` — `foundation_port.py:124-129`

Phần authority DUY NHẤT gây chi phí capability: outbox chỉ drain sau `port.turn` return (`executor.py:281`) → human interaction có độ phân giải = 1 turn (tối đa 600s). Đây là chi phí của **giao thức filesystem**, không phải của việc kernel là authority.

→ Nguyên nhân capability yếu: lane-profile bó hẹp + model pin yếu + turn-boundary protocol. Cả ba sửa được mà không cần drop authority; brief drop authority vì lý do khác (đúng): product-state/agent-first là shape tốt hơn + upstream đã có seam thay thế.

### Q2. Packs: % execution vs verification; mất gì khi thành bundle?

Đo trên 4 packs (tổng ≈8232 LOC):

| Pack | Tổng | Execution | Spec (trong đó checks) | Validators riêng | Export |
|---|---|---|---|---|---|
| invoice_recon | 2378 | 1851 | 416 (build_checks 178-332 + integrity ~238) | — | 111 |
| congno_doi_chieu | 1854 | 1111 | 622 (checks+integrity ~400) | — | 121 |
| dossier_check | 1509 | 516 | 346 (checks+integrity ~204) | 541 | 106 |
| three_way_match | 2491 | 1730 | 646 (checks+integrity ~397) | — | 115 |

**≈63% execution, ~37% verification-contract/validators.** Verification logic (build_checks, _deliverable_integrity, checks.py, shared checks/engine 472 LOC) sống sót trong bundle. Mất khi restructure:

1. `OutcomeRegistry` dispatch + `route_intent` (keyword/LLM router, `runtime/router.py` ~180 LOC) — không còn ai route intent→pack
2. `InputReq` intake machinery: canonical slot names, zip extraction, `NNNN-` prefixes, multipart mapping (app.py + email_ingest) — agent lane nhận files qua uploads, không có slot contract
3. `HumanDecision` typed ask-back (`missing_input`, `option_choice` với typed options) — thay bằng interrupt/clarify generic
4. `_sync_*` pipeline resume + exclusion_context/rerun + `correction_prompt` conventions + `summarize→run_summary` wire

Function của (1)-(4) được agent+interrupt+verification-run thay thế về mặt lý thuyết, nhưng pack lane là lane **đang chạy đúng hôm nay** — retire nó là bet vào agent lane chưa chứng minh. Sequencing brief (bundle ở step 11, sau solver lab) xử lý đúng rủi ro này.

### Q3. DROP filesystem protocol + x-ewcp-api-key + hash-as-auth — thay thế sạch hơn?

**Có, và đã tồn tại trên upstream `main`:**

- Control plane: AgentRuns capability (C1) — create_thread/start/resume/get/get_state/wait/cancel + per-op permission recheck. Interrupt/resume mid-turn thay cho outbox turn-boundary.
- Human I/O: `ask_clarification` tool + interrupts + Human Input cards (network-approval middleware là precedent sẵn có cho "governance ở privileged boundary").
- Events: run event stream (`RUN_EVENT_STREAM.md`) thay cho polling `state.json`/attempt artifacts.
- Files: uploads ingestion API + `workspace_changes/` package (diff/evidence surface).
- Auth: `app/gateway/auth/` (jwt/oidc/password/pat/session/local) thay `x-ewcp-api-key` cho user identity; giữ API-key cho machine-to-machine kernel↔product là hợp lý.
- Verify link: hash giữ vai trò integrity; authz chuyển sang signed token + scope + expiry + revocation.

### Q4. Chi phí merge /ewcp pane vào workspace UI?

Pane ~3.5k LOC (page.tsx ~2900 + api/exploratory/badges ~900) nhưng **dep lên upstream chỉ 1 chỗ**: `@/core/threads` (createThread + composer-draft) trong `exploratory.ts`. Grep toàn pane không thấy import workbench patterns khác → pane self-contained, rehome là routing+auth integration work, không phải surgery. Chi phí thật: pane đang duplicate một workbench thu nhỏ (task list, thread view, composer, creds strip) — giữ nó = trả maintenance cho một parallel workbench; rehome = port các surface khác biệt (manifest review, verify badge, decision cards) thành workspace views. ACCEPT.

### Q5. Thin adapter 6 hàm cover governed lane?

Mapping trên AgentRuns (upstream `main`):

| Use-case governed | Có trong 6 hàm? | Seam thật |
|---|---|---|
| start run | start | `create_thread`+`start` (idempotency_key native) |
| contract_approval interrupt | respond_to_interrupt | `resume(resume=...)` — **mid-turn**, tốt hơn outbox turn-boundary |
| missing_input quarantine | respond_to_interrupt | interrupt/`ask_clarification` + resume |
| checkpoint resume | get_status | `get_state` + `resume` (LangGraph checkpoints) |
| cancel | cancel | `cancel` |
| status | get_status | `get` + `wait(timeout)` |
| **stream_events** | **thiếu** | không có trong AgentRuns — phải qua run-events REST/SSE surface riêng (đã có upstream) |
| **upload_files** | **thiếu** | không có trong AgentRuns — uploads ingestion API riêng (đã có upstream) |
| **budget cap mid-run** | **không phải việc của adapter** | cần Model Policy Layer (C4) — seam riêng, không trong 6 hàm |
| **invoke_capability (pack sub-run)** | **không phải việc của adapter** | product layer: tool/subagent/bundle dispatch |

→ **PARTIAL**: 6 hàm đúng shape cho control plane, nhưng danh sách seam thật ≈ 4 surfaces (AgentRuns + run-events + uploads + model-policy hook), và 2 use-case (budget, invoke) không thuộc adapter mà thuộc product layer — brief cần nói rõ điều này để khỏi undersize phần governed-lane port. Caveat thêm: AgentRuns handle không serializable qua restart + chỉ bind từ request authenticated (SESSION/AUTH_DISABLED) → các flow không do request khởi tạo (scheduler, repair loop) cần reacquire pattern — `agent_runs.py` ghi rõ "persist thread/run ids, reacquire from an authenticated request"; vNext cần system-identity path cho non-request-initiated runs.

### Q6. WorkRun đã là "state outside harness" chưa? % overlap với ExecutionRun?

**Đã là.** `SqliteStore` (kernel) sở hữu workruns/attempts/manifests/ledger/decisions/idempotency/metric_events — thread deer-flow chỉ là runtime detail (`ewcp-{wid}`). Diff ontology:

| Khía cạnh | WorkRun (hiện) | ExecutionRun (brief) | Trùng? |
|---|---|---|---|
| Identity durable, PK riêng | `workrun_id` | `execution_id` | ✓ |
| Status machine | 9 trạng thái (models.py:186-196) | lifecycle riêng | ~ |
| Runtime refs | thread_id naming convention | `runtime`, `runtime_thread_id`, `runtime_run_id` fields | ◐ (convention→fields) |
| Multi-turn span | attempts table (seq, deliverables, receipt, findings) | "nhiều model calls/interrupts/crashes trong 1 run" | ✓ (Attempt=turn atomicity vẫn khác) |
| Parentage | `task.thread_id`-like grouping + tenant | Workspace + Conversation | ◐ |
| Artifacts | `deliverables_json` trong attempt row | Artifact + ArtifactVersion riêng | ◐ (upgrade) |
| Governance trên root | `task.outcome_type`+`mode` nằm trong TaskRequest | detached (verification là property) | ✗ (đúng để đổi) |
| Idempotency | bảng riêng | implied | ~ |

**Overlap ~60-70%.** Claim "product state outside harness" là đúng-nhưng-thừa; phần mới của ExecutionRun: runtime-agnostic refs, parentage workspace/conversation, tách Artifact/ArtifactVersion, gỡ outcome_type khỏi identity.

## 6. Phân loại claim + điều kiện hiệu chỉnh cho verdict (a)

**Đúng-nhưng-thừa** (đã đúng sẵn, brief nói lại như mới): R1 state-outside-harness; R3 runtime-ids-as-refs; R4 sandbox; R6 independent verification; R7 minimal touches; K5 idempotency (có cả hai phía); D10 một nửa (kernel giữ API-key cho M2M vẫn hợp lý).

**Đúng-mới** (giá trị thật của brief): C1 AgentRuns (không có ở v2.1.0 — chính lý do FoundationPort tồn tại); D2/D4/D7 bỏ bridge machinery; D8/D9 lane-profile lên upstream interaction-policy; D11 rehome pane; D12 fix sync-resume còn sót; D13 signed share token; C4 model policy layer; R2/R8 ontology + "no second agent framework"; C8 run-events/workspace_changes reuse.

**Sai hoặc thiếu chính xác**: "WorkRun = thread" (D3 — coupling là naming convention, không phải identity); "kernel as execution authority gây capability kém" (D1 — nguyên nhân ở adapter profile + model pin + protocol); C2 "~10x" chỉ đúng cho seam; D5 ngầm đánh đồng pack pipeline với lane flake (pack lane đang là phần chạy tốt nhất); claim 660s ám chỉ intake sync — đã async hóa 2026-10-06, còn live ở resume/pack paths.

**4 điều kiện hiệu chỉnh khi migrate theo (a):**

1. **Kernel service giữ nguyên làm verification + product-state service qua HTTP**, không mount ASGI in-process — in-process mount hiện đã buộc phải vá upstream event-store (cross-process mutation fence trong `db.py` là dấu vết coupling lọt ra ngoài UPSTREAM_TOUCH). Boundary HTTP cũng làm kernel testable độc lập.
2. **Pack lane không retire trước khi agent lane chứng minh parity bằng solver-lab eval** — packs là 63% execution machinery đang chạy; bundle port là step cuối, đúng như thứ tự brief.
3. **Adapter mỏng nhưng đếm đủ seam**: AgentRuns (control) + run-events/SSE (stream_events) + uploads API (staging) + model-policy hook (budget/egress) — "~250-400 LOC" chỉ là phần AgentRuns; không để con số 10x làm undersize phase 2.
4. **Lane-profile restrictions bó ra có chủ đích, không mặc định mở hết**: nới tools/subagents/MCP/clarification theo governed-lane policy mới (privileged boundaries giữ grant+egress+interrupt) — không quay về `deny_all + file/bash-only` nhưng cũng không bỏ governance khi mở capability.
