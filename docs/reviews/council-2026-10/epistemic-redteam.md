<!--
Council EWCP 2026-10 — section: epistemic-redteam
Tác giả: child session devin-9a0d05ac46ad4bb980387cc9a33a23d0 (workflow ewcp-council-v1, chạy độc lập)
Structured output verbatim; defects/open_questions/recommendations đã phản ánh trong thân bài + council synthesis.
-->

# Epistemic Red-Team — chất lượng tri thức của docs/brain/*

Phạm vi: `docs/brain/*` (epistemic rules, industry map, mental models, decision atlas, traps, glossary), cross-check với `AGENTS.md`, `README.md`, `conformance/README.md`, và corpus nguồn trong `agent-runtime-lab`. Tests chạy: `.venv/bin/python -m pytest -q` → **20/20 pass** (không liên quan trực tiếp tới phần docs nhưng xác nhận scaffold M-0 sống được).

## Verdict tổng

Brain tốt hơn phần lớn "docs folder" điển hình: có falsifier, có nhãn, có atlas. Nhưng **chính nó vi phạm các quy tắc nó đặt ra** ở nhiều chỗ: citation dẫn tới file không tồn tại trên branch mặc định, 3/16 model không có falsifier thật (rule 00-3 nói đáng lẽ phải là opinion confidence thấp), một model tự ghi "đã phần nào falsified" nhưng không được sửa, và bảng FROZEN trộn "đóng băng vì evidence" với "đóng băng vì founder nói" dưới một nhãn. Đây là rủi ro đặc thù cho một hệ thống tự hào về epistemic rigor: **nghi thức rigor có thể tồn tại mà không có rigor thật** — và brain hiện chưa có cơ chế tự phát hiện điều đó.

## Phát hiện P0 — citation pointer đều dead

Mọi citation `[design-rationale.md]`, `[agent-loop-internals.md]`, `[single-vs-multiagent.md]`, `[benchmarks-completion-cost.md]`, `[approval-eval-mechanics.md]`, `[protocols-standards.md]`, `[durable-execution.md]`, `[ms-google-suites.md]`, `[failure-analysis.md]`, `[context-memory-engineering.md]` trong `01_INDUSTRY_MAP.md`/`02_MENTAL_MODELS.md` trỏ tới `docs/research/findings*/` của `agent-runtime-lab`. **Nhưng trên `origin/dev` của lab repo không có `docs/research/` nào cả** — toàn bộ 20 file digest, `REBUILD_THESIS_V1.md`, `beliefs.md`, `GATE_CONTRACT_G0_G1.md`, `CONSTRAINT_SHEET.md` chỉ nằm trong các PR **OPEN** #40–51 (`devin/1790705900-corpus`, `devin/1790782020-rebuild-thesis-v1`, `devin/1790828097-brain-knowledge-map`, `devin/1790838240-g0-waived-constraints`). `AGENTS.md` gọi lab là "evidence archive" (`AGENTS.md:5`, `README.md:9`) nhưng archive đó, tại nơi được chỉ, rỗng. Một session theo citation trail từ merge-state sẽ không resolve được nguồn nào — tức toàn bộ evidence base của brain hiện không audit được từ repo công khai mặc định. Nội dung digest tồn tại và chất lượng khá (tôi đọc lại 7 file trên branch corpus để verify), vấn đề là **trỏ tới chỗ không-merge**.

## Bảng claim → evidence → verdict

| # | Claim (vị trí) | Evidence strength | Verdict |
|---|---|---|---|
| 1 | "Mọi production agent cùng một loop; khác biệt chỉ 4 trục" (01:21–23, M1) | Trung bình. Digest `agent-loop-internals.md` cover ~5 hệ thống tool-calling chi tiết (source-level), nhưng phát biểu "mọi production system" overbroad: không cover plan-execute (Planner-Executor), evolutionary (AlphaEvolve), tournament (Co-Scientist), orchestrator-loop (Magentic-One). Falsifier "một frontier lab ship loop khác hẳn" gần như không đếm được — "khác hẳn" không định nghĩa | **Sửa**: thu hẹp phát biểu thành "tool-calling agent loop đã hội tụ"; sharpen falsifier thành observable (vd: "1 trong {OpenAI, Anthropic, Google, Cognition} ship production agent không dùng observe→LLM→action→append ở kernel trước 2027") |
| 2 | "Context engineering là bottleneck #1" (01:24–26, M2) | Mạnh về hướng: 4 nghiên cứu độc lập (Chroma 194k calls, NoLiMa, Lost-in-the-Middle, MS multi-turn). Nhưng **số NoLiMa bị quote sai**: digest ghi "11/13 model rớt xuống dưới 50% *baseline*" (relative drop; GPT-4o còn 69.7% tuyệt đối), brain viết "11/13 models <50% *accuracy* @32K" — claim mạnh hơn hẳn nguồn | **Giữ claim, sửa số liệu** + sharpen falsifier M2 ("≥90% @1M đa dạng task" — "đa dạng" không định nghĩa được) |
| 3 | "Multi-agent ~4×/15× token; +80–90% parallel, −39→−70% sequential (Google 180-config)" (01:27–30, M4) | Trung bình. **Trộn hai nguồn**: +80.9%/−39→−70% là Google Research (180-config, controlled); +90.2% là Anthropic internal eval — digest chính nó gắn `[vendor claim]`. 4×/15× cũng là Anthropic. Brain gộp thành "+80–90%" attribute cho Google | **Sửa**: tách hai dòng — "+80.9% parallel / −39→−70% sequential (Google 180-config, controlled)" riêng, "+90.2% (Anthropic internal, [vendor claim])" riêng |
| 4 | "Workflow trước, agent sau — compounding p^n" (01:31–33, M3) | Mạnh: toán đúng (0.95^20≈36%), quotes Anthropic/Cognition/Temporal có trong digest | **Giữ** |
| 5 | "Permission enforce ở data/capability layer — hội tụ" (01:34–36, M6) | Trung bình-yếu cho chữ "hội tụ": CaMeL là *research prototype* (67% AgentDojo provable, chưa production rộng); Stripe ACP là commerce hook. Enterprise-vendors digest lại cho thấy vendor chủ yếu dùng LLM-judge/scorer + guardrail, không phải capability data-flow | **Hạ confidence**: xuống "directional bet + early evidence", nêu counter-evidence (incumbents enforce bằng guardrail/policy layer, vd. Google Semantic Governance dùng LLM verdict — msg.md:74) |
| 6 | "Verify end-state, không tin self-report" (01:37–39, M7/M15) | Mạnh: τ-bench DB-hash (source-level), WebArena programmatic checks, SWE-bench F2P, OpenHands stop-hook từ chối FINISHED (loop.md:89,224) — nhiều nguồn độc lập | **Giữ** |
| 7 | "Human-in-loop = durable wait, fail-closed (Stripe 4s)" (01:40–42, M8) | Mạnh về ví dụ: Stripe 4s decline-on-timeout verify được (appr.md:23), Temporal/Restate/DBOS/Hatchet durable waits (de.md:27–35). Nhưng falsifier M8 là "[giả định — chưa thấy phản ví dụ]" = **không phải falsifier** | **Giữ claim** với evidence; **demote phần falsifier** hoặc viết falsifier thật (vd: "production system chạy in-memory approval, crash mất pending → sự cố có audit") |
| 8 | "Agent identity = table stakes" (01:43–45) | Mạnh: Entra Agent ID auto-provision no-opt-out, Agent 365 registry/quarantine, Workday ASU/ASOR — msg.md:42–47, enterprise-vendors:149 | **Giữ** |
| 9 | "Open-weights ≈ frontier @1/10 giá" (01:46–48) | Yếu-trung bình: dựa trên 1 row SWE-bench Verified Bash-Only (MiniMax M2.5 $0.073 vs Claude $0.754) — *trên benchmark đã bị OpenAI tuyên bố contaminated/không đo được frontier* (bench.md:4). Fast-moving claim, benchmark-specific | **Chuyển xuống "contested"** hoặc gắn điều kiện "trên SWE-bench Verified Bash-Only, 2026-02" |
| 10 | "Outcome verification = whitespace, chưa ai sở hữu" (01:17, meta-observation 73–77) | Overstated + **mâu thuẫn nội bộ file**: cùng file ghi Anthropic cược `define_outcome`+grader (01:67); enterprise-vendors digest: "verified outcome của vendors = pre-deployment eval, không runtime acceptance" | **Sửa**: whitespace thật hẹp hơn — "runtime acceptance + sealed evidence manifest chạy cùng execution", không phải "lớp verify-outcome" nói chung |
| 11 | "Vendor claim 84–90% vs independent 55–65% cùng task" (01:85–86) | Yếu: 84% trace được (Salesforce, self-reported); "90%" và "55–65%" **không tìm thấy trong digest** nào | **Gắn nhãn [unverifiable]** hoặc tìm nguồn, nếu không xóa |
| 12 | "~75–80% SWE-bench Verified (đã contaminated)" (01:81–82) | Mạnh + hygiene tốt: acknowledge contamination đúng như digest (59.4% test lỗi, OpenAI bỏ 2026-02) | **Giữ** |
| 13 | "Terminal-Bench $7–29/task frontier" (01:85) | Đúng: $2.3k–9.6k cho 330 trials → ≈$7–29/task (bench.md:34) | **Giữ** |
| 14 | "MS đổi agent stack 3 lần/2 năm" (M14, line 149) | Trung bình: digest có chuỗi AutoGen → AutoGen v0.4 rewrite (1/2025) → Agent Framework gộp SK+AutoGen (10/2025) — đếm "3 lần" là inference của digest-writer, không phải sự kiện đếm được | **Gắn nhãn [suy luận]** |
| 15 | "Research corpus 835+ nguồn" (README:10; 01:3–5 "~470 + ~365") | Không audit được từ merge-state; trong digests đếm được ~913 URL unique → con số *plausible* nhưng unverifiable, và "đọc 835 nguồn" ≠ "835 nguồn trong corpus" (digest ≠ raw notes) | **Gắn nhãn** hoặc merge archive để claim kiểm được |
| 16 | M10 "Moat = data + validators + UX" (02:106–115) | **Yếu nhất trong 16 model**: evidence = "council synthesis + founder rebuttal §16" — tức *output của chính project* dùng làm evidence cho chính luận điểm chiến lược cốt lõi (self-referential). Falsifier "competitor đạt parity không cần data flywheel" không quan sát được (không nhìn vào trong competitor) | **Gắn nhãn [founder hypothesis]**: đây là bet, không phải model đã-được-kiểm; cần proxy đo được (vd: retention lift khi có correction data) |
| 17 | M11 "Research tạo inventory, build+falsification tạo judgment" (02:119–125) | Meta-claim n=1 (chính v1); falsifier "n/a — đã được v1 chứng minh" — **vi phạm rule 00-3** | **Demote** thành founder post-mortem observation trong beliefs.md, không xếp làm "mental model" |
| 18 | M13 "Constraint founder là input đầu tiên" (02:135–140) | Đây là *norm* (cách làm việc), không phải causal model; falsifier "n/a" — cùng vi phạm rule 00-3 | **Demote** sang section "operating norms" |
| 19 | M9 "Abstraction kéo từ ≥2 implementations" (02:95–104) | **Tự mâu thuẫn + đã-partially-falsified-nhưng-chưa-sửa**: M9 nói "≥2 implementations"; AGENTS.md #8 và atlas DEFERRED nói "≥1 implementation"; chính falsifier field ghi "[đã phần nào falsified bởi chính ta]" nhưng model vẫn phát biểu unconditional — vi phạm cả README brain ("falsifier kích hoạt → sửa model") lẫn ngưỡng | **Sửa**: thống nhất ngưỡng (≥1 hay ≥2) + revise model hoặc ghi giới hạn |
| 20 | FROZEN table (03:10–21) | **Trộn hai loại đóng băng**: (a) frozen-bởi-evidence (verify end-state, performance≠authority — có M5/M7 backing) và (b) frozen-bởi-authority (layer stack 7 lớp, keyed-serialization, repo strategy, sequencing — chưa có evidence implementation nào trong repo M-0 ~340 LOC). Falsifier của layer-stack ("layer chứng minh không cần") khó trigger → hiệu quả = unfalsifiable | **Sửa**: tách nhãn FROZEN-E (evidence) vs FROZEN-A (authority/founder bet); layer stack + keyed-serialization nên là PROVISIONAL cho tới khi outcome đầu tiên chạy qua |

## Mâu thuẫn nội bộ giữa các file

1. **M9 (≥2 impl) vs AGENTS.md#8 + atlas DEFERRED (≥1 impl)** — hai ngưỡng khác nhau cho cùng một quy tắc "pulled abstraction".
2. **04_TRAPS checklist Q3 "chỉ 3 thứ trong AGENTS.md" cần ADR vs AGENTS.md#10 liệt kê 4 thứ** (ontology root, VerificationManifest schema, Gateway contract, ExecutionStrategy seam) — off-by-one trong chính checklist chống nhầm.
3. **Atlas FROZEN "Sequencing: G0→G1→M0→G2→spikes→G3→G4" vs bảng OPEN "G0 — WAIVED 2026-10-01"** — gate graph bắt đầu từ một gate đã waived; sequencing row chưa cập nhật.
4. **Atlas FROZEN "conformance harness là thứ đầu tiên port" vs `conformance/README.md:9` "port ... when the first FOUNDATION_AGENT adapter is pulled in (gate G4)"** — "thứ đầu tiên port" mà defer tới G4 nghĩa là không port gì trước G4; hai câu đọc ngược nhau về sequencing.
5. **00_EPISTEMIC_RULES rule 3 ("belief không falsifier = opinion, xếp beliefs.md confidence thấp") vs M8/M11/M13** (falsifier = "[giả định]"/"n/a"/"n/a") vẫn đứng trong mental models — rule tự vi phạm.
6. **01:17 "chưa ai sở hữu lớp verify-outcome" vs 01:67 Anthropic `define_outcome`+grader** — cùng file, mâu thuẫn trực tiếp.
7. **brain/README "tra 02/05 khi cần" vs lý-do-tồn-tại của brain** — README mở đầu nói v1 thất bại vì *không có mental model nhân-quả*, nhưng reading order lại để file mental-models (02) thành optional lookup. Thiết kế đọc tái tạo đúng lỗi nó tuyên bố sửa: session có thể "đọc đủ" mà bỏ qua phần causal core.

## Traps còn thiếu (đề xuất thêm vào 04_TRAPS)

- **T17. Citation-theater / dead-pointer citation.** Claim nhìn như đã cite nhưng pointer không resolve được từ repo mặc định (tệ hơn không cite: tạo tín hiệu rigor giả). Check: mọi citation phải resolve được — repo:path@ref — hoặc gắn nhãn `[unverifiable-pointer]`.
- **T18. Falsifier-laundering.** Viết một chuỗi *có hình dạng falsifier* nhưng không đo được ("linh hoạt hơn", "n/a") để qua mặt rule 00-3. Checklist thiếu câu: "falsifier này đếm/quan sát được bởi ai, ở đâu, threshold bao nhiêu?"
- **T19. Frozen-by-authority confusion.** Quyết định founder vào chung bảng FROZEN với model evidence-backed → session sau đọc authority như evidence. Rule: split FROZEN-A/FROZEN-E.
- **T20. Distillation drift.** Số liệu mất qualifier khi chưng cất digest→brain (case NoLiMa "<50% baseline"→"<50% accuracy"; case "+80.9% Google + 90.2% Anthropic"→"+80–90% Google"). Rule: số trong brain phải link ngược tới dòng digest cụ thể.
- **T21. Self-referential evidence.** Dùng output của chính project (council synthesis, founder rebuttal) làm evidence cho claim chiến lược (M10). Rule: council/founder = *hypothesis source*, không phải evidence.
- **T22. Brain-as-inventory v2.** Chính brain có thể lặp lại bệnh v1: được đọc theo ritual, không có feedback đo được nó có ngăn được drift không. Rule: brain cần meta-metric (số falsifier đã kích hoạt, số mâu thuẫn bị bắt mỗi quý) — doctrine phải tự falsifiable.
- **T23. Checklist-compliance theater.** Hai checklist ở cuối 04 trả lời được mà không cần thật sự tra atlas/corpus. Thêm yêu cầu: "dán kết quả tra cụ thể (dòng atlas, dòng digest) vào output".

## Điểm đang coi FROZEN nhưng thực chất là giả định founder

- **Layer stack 7 lớp** — design choice, chưa có outcome nào chạy qua nó; falsifier "layer chứng minh không cần" khó trigger. Nên là PROVISIONAL tới M-0 end-to-end.
- **Keyed-serialization writes** — chưa có write path nào tồn tại; đóng băng trước khi biết domain partition được theo conflict-key không. Falsifier tốt nhưng FROZEN sớm.
- **"Prevention > proof"** — thesis bet có research backing (CaMeL/ACP) nhưng chưa verify trên domain của mình; công nhận nó là *design bet* thay vì *industry truth* không làm yếu nó.
- **M10 moat composition** — xem dòng 16 bảng trên.
- **"12 nguyên tắc"** (03:21) — con trỏ tới thesis §principles; một số là bets (moat, JIT learning) — nên phân loại từng principle, không freeze nguyên bó.
- **Phụ lục code (lane ngoài nhưng liên quan epistemic claim)**: `KeyedWriteLocks.conflict_key()` là identity function (resource→chính nó) — invariant 5 có test nhưng chưa có partition semantics thật; `ExecutionReceipt`/`EvidenceBundle` là dataclass trơ, chưa có producer — "evidence tiers" tồn tại trên giấy hơn trong code. Phù hợp M-0, nhưng brain nên ghi rõ "claimed, unwired" để session không đọc nhầm thành đã-verify.

## Câu hỏi chỉ founder quyết

1. Merge các PR #40–51 (corpus + thesis + brain + constraint sheet) vào `dev` của lab repo? Không merge thì "evidence archive" mà mọi citation trỏ tới không tồn tại tại chỗ được chỉ.
2. Có tách FROZEN thành FROZEN-evidence / FROZEN-authority? (Nếu không, nên ghi dòng disclaimer trong atlas.)
3. M10 moat: chấp nhận là bet tường minh `[founder hypothesis]` hay yêu cầu external proxy trước khi giữ vai trò load-bearing cho product direction?
4. Brain có cần falsifier-cho-chính-nó không — quan sát gì chứng minh "brain không ngăn được drift kiểu v1"?
5. Nguồn cho "independent 55–65% cùng task" (01:85–86)?
