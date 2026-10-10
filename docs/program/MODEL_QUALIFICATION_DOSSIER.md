# MODEL_QUALIFICATION_DOSSIER — which model can serve Private Alpha v0.1?

**Date:** 2026-10-10 · **Backlog item:** N09 · **Type:** consolidation only —
no new experiments, no paid APIs, no Gemini, no Ollama re-runs. Every claim
cites `repo@branch:path(:line)` (convention: `docs/EVIDENCE_MAP.md`) or is
explicitly labeled [suy luận] / [giả định] / [vendor claim].
**Question:** which model can serve **Private Alpha v0.1 (1 operator + ≤4
users** — `DECISION_QUEUE.md:25`, A7a-Q Q9) and on what evidence?
**Feeds:** `plans/A7A_ALPHA_HARDENING_PLAN.md` §A7a-6 (line 135–141) + §8 Q3
(line 256); supersedes nothing — `MODEL_QUALIFICATION.md` remains the live
provider×lane index this doc summarizes.

**Verdict (up front): NO-GO on the model axis today.** No candidate is
Alpha-qualified on measured evidence. Governed lanes are model-free and
unaffected; the general (pane) and invoke lanes have zero serving-capable
candidates. The cheapest credible unblock is one 5-minute founder action
(§3, §5).

## 1. Evidence per candidate measured so far

Lane key: **pane** = `POST /api/ewcp/runs` `task_mode=general` (full agent
loop, 7–35 LLM calls/run measured); **invoke** = `ewcp_capabilities` →
`ewcp_invoke` → deterministic kernel workruns; **governed** =
`/outcomes/{type}/run` — model-free by construction
(`MODEL_QUALIFICATION.md:20–22`).

| Candidate | Status | What was measured (evidence) | Missing single proof |
|---|---|---|---|
| **Ollama `qwen2.5:7b-instruct` (CPU, 8 vCPU)** | **UNQUALIFIED** — bar met and failed | See §1.1: **7/7 task-B surrenders, 0 deliverables** across two campaigns; invoke probe emitted `ewcp_invoke` **zero** times in ~14 min | A *different* 7B-class result (or ≥14B/GPU hardware) — the existing bar was met and failed |
| **Cloudflare Workers AI free tier** (`@cf/openai/gpt-oss-120b`, fallback `llama-3.3-70b-fp8-fast`) | **BLOCKED** — cannot be exercised | Zero runs: no CF API credential in org secrets; R2 S3 keys cannot auth `/ai/*` (401 code 10000) | `CF_WORKERS_AI_API_TOKEN` + `CF_ACCOUNT_ID` (5-min dashboard action, spec ready) |
| **codex CLI / codex-pool** (ChatGPT `gpt-5.x-luna`) | **BLOCKED / configured-not-qualified** | Zero lane measurements; exists as box-local dev CLIs for LLM-judgment only; `CodexChatModel` on product `main` line only, not `product/vnext` | Founder usage-policy ruling (Q3b) → port to `product/vnext` → one measured pane run |
| **ChatGPT Plan OAuth** (SIWC, PR #60-class) | **BLOCKED / configured-not-qualified** | Implementation + 6-gate live runbook exist only on branch `devin/1791573509-chatgpt-plan-oauth` → product PR #60 open, **held for founder review**, targets `ewcp/main` not `product/vnext`; suite mocked, runbook never executed live | Merge + live 6-gate runbook + hosted-multi-user eligibility ruling |
| **Gemini paid** (same integration, funded) | **Retired per founder; needs separate approval + capacity proof** | Free tier measured CONDITIONAL (§1.5): completes single-user, 429s at 2 concurrent; org key retired 2026-10-09 mid-task per founder directive | Separate spend approval (Q3a) + ≥2-user capacity re-run + truthful-402 cost caps |
| **Gemini free tier** (`3.5-flash-lite`, `3.1-flash-lite`, `3.8-flash`, `3.1-pro`) | **CONDITIONAL — measured-insufficient** | Only hosted model ever measured: 5/5 GP-01 single-user runs completed but ~68% of task-B wall was 429 backoff; ~20 req/day `3.8-flash`, limit=0 `3.1-pro` | (Same as paid — quota, not mechanism, is the gap; free key currently retired) |
| **Ollama ≥14B / GPU-class** (`qwen3:14b`, `qwen2.5-coder:32b`, xLAM) | **UNQUALIFIED** — zero evidence | None; C03 lists as [suy luận]-level plausibility only | GPU box + model pull + the full §2 matrix |

### 1.1 Ollama 7B — the measured record (all runs, exact SHAs)

**A7a-MQ campaign, 2026-10-10** — `product/vnext@fb9838c9` (arg-alias shim
`2a1e8ad4` ancestor) × kernel `main@bfc7610` auth-on, Ollama
`qwen2.5:7b-instruct` CPU, LocalSandbox + `allow_host_bash`
(`MODEL_QUALIFICATION.md:80–85`):

| run | intent | llm_calls | in/out tok | steps | wall | verdict |
|---|---|---|---|---|---|---|
| r1 | base | 2 | 4 100 / 102 | 37 | ~84 s | FAIL — `present_files`(uploads)→err→surrender, byte-identical to pre-shim failure |
| r2 | +tool guidance | 4 | 8 200 / 153 | 63 | ~124 s | FAIL — `present_files`→err, `ls(filepaths)`→arg err, `read_file`→binary err, surrender; `bash` never tried |
| p-a | base (2-parallel) | 2 | 4 100 / 97 | 37 | ~201 s | FAIL — identical surrender |
| p-b | base (2-parallel) | 2 | 4 100 / 97 | 37 | ~187 s | FAIL — identical surrender |

(cited verbatim from `MODEL_QUALIFICATION.md:87–95`; 2-parallel wall
inflation ~2.2–2.4× = CPU contention, no run-layer errors.)

**A7a-MQ invoke probe** (cold prompt ordering `ewcp_capabilities` →
`ewcp_invoke`, full arg shape given): 7 calls / 14 564 tok / 102 steps /
~14 min. Step 1 executed correctly and returned the real capabilities
payload; step 2 never happened — the model burned **5 calls on off-protocol
`list_uploaded_files`** (one with a `cursor` arg-shape schema error), the
run closed `success` with **zero `ewcp_invoke` and zero governed outcome**
(`MODEL_QUALIFICATION.md:97–109`). Observed caveat, honestly recorded:
Ollama served a 4 096-token context slot (`n_ctx_slot=4096`; `config.yaml`'s
`context_window: 32768` does not reach the server) with mid-generation
context shifts ×2 — plausible contributor, not an excuse
(`MODEL_QUALIFICATION.md:103–109` [suy luận flagged in source]).

**Prior campaigns:** `GP01_TASKB_COST.md` measured 3/3 surrenders on the
same task shape (`product/vnext@37e1cebe`,
`ewcp-product@product/vnext:docs/vnext/GP01_TASKB_COST.md:71–73`); C03
spike measured GP-01-lite task correctness **FAIL 0/2** and tool-calling
**PARTIAL** (`product/vnext@fa4a670c` × kernel `99909ef`,
`ewcp-product@product/vnext:docs/vnext/C03_OLLAMA_SPIKE.md:71,96,161–167`
— "Not production-ready… zero recovery after tool errors").
**Total: 7/7 task-B surrenders + 0/2 GP-01-lite + 0 invoke-protocol
adherence. The qualification bar (§2) was run and failed** — re-opening
needs a different model/hardware result, not a re-run
(`MODEL_QUALIFICATION.md:51`).

### 1.2 Cloudflare Workers AI — BLOCKED on one credential

- **Missing exactly:** `CF_WORKERS_AI_API_TOKEN` (dashboard template
  "Create a Workers AI API Token" grants `Account > Workers AI`; custom
  equivalent = Workers AI Read + Edit) + `CF_ACCOUNT_ID`. The
  `/accounts/{id}/ai/*` endpoints reject every other scope (401, code
  10000); stored R2 S3 keys cannot authenticate them
  (`A7A_CF_WORKERS_AI_BLOCKER.md:18–33`).
- **Candidate:** `@cf/openai/gpt-oss-120b` — function-calling Yes, 128k
  ctx, neuron-priced ($0.35/M-in, $0.75/M-out), **no paid-only badge** →
  the free 10k-neurons/day allocation applies (offer re-verified
  2026-10-10); supersedes `INFRA_EVAL` §4's llama-3.3-70b pick
  (Aug-2025); glm-5.x / kimi-k2.x / deepseek-v4 carry "Paid access
  required" and are out (`A7A_CF_WORKERS_AI_BLOCKER.md:48–58`,
  `MODEL_QUALIFICATION.md:43`; [vendor claim] re capability, eligibility
  verified).
- **Capacity caveat (the "synthetic-only realistically" bound):**
  pre-registered arithmetic — gpt-oss-120b at 31 818 neurons/M-in +
  68 182 neurons/M-out ⇒ a ~35-call pane run ≈ ~3k neurons ⇒ **~3 task-B
  runs/day fit inside free quota — enough to QUALIFY, not to serve
  1–5 users** (`A7A_CF_WORKERS_AI_BLOCKER.md:79–83` — [suy luận],
  arithmetic from published neuron pricing, unmeasured).
- **Structural bound even if qualified:** non-sensitive lanes only —
  `check_model_call` admits sensitive tenants only to
  `EWCP_EGRESS_ALLOWED_MODEL_ENDPOINTS` hosts; adding
  `api.cloudflare.com` there would void the rule, so honest wiring keeps
  sensitive tenants local-model-only (`Placement.MODEL_PHYSICAL`)
  (`A7A_CF_WORKERS_AI_BLOCKER.md:59–70`). Alpha's real users are
  sensitive-class by default → **Workers AI cannot be the general Alpha
  provider even if it qualifies**; it is a qualification/devel
  supplement and non-sensitive-lane candidate
  (`A7A_CF_WORKERS_AI_BLOCKER.md:85–93` [inference from egress policy +
  INFRA_EVAL, flagged for founder]).

### 1.3 codex-pool / ChatGPT Plan OAuth — configured, never measured

- **codex CLI / codex-pool** (ChatGPT `gpt-5.x-luna` via
  `chatgpt.com/backend-api/codex/*`): box-local dev CLIs for
  LLM-judgment work (councils/evals) — `RISKS_BLOCKERS.md:9` (B2) states
  it is "**not** [a] product model"; `CodexChatModel` exists on the
  product `main` line only, not `product/vnext`; zero lane measurements
  (`MODEL_QUALIFICATION.md:41`). Usage-policy ruling is a founder
  decision (Q3b, `MODEL_QUALIFICATION.md:53`;
  `A7A_ALPHA_HARDENING_PLAN.md:273` — a policy question, not technical).
- **ChatGPT Plan OAuth** (`chatgpt_plan_oauth`, product PR **#60**,
  open, held): inference against an eligible user's Plus/Pro
  subscription via the documented SIWC grant. Status per the PR body and
  index: implementation + 6-gate live runbook on
  `devin/1791573509-chatgpt-plan-oauth` → `ewcp/main` only; 74 tests all
  mocked — the OAuth PKCE flow was **never executed live** (needs the
  founder's own browser sign-in); SIWC preview surface = function/custom
  tools only (no `temperature`/`max_output_tokens`/hosted tools);
  eligibility documented for local + self-hosted credential import only —
  hosted multi-user (the Alpha deployment mode) is an OpenAI
  limited-trial path, deliberately disabled (`MODEL_QUALIFICATION.md:42`;
  ewcp-product PR #60 body, "Eligibility"/"Not live-tested" sections).
- Missing proofs (`MODEL_QUALIFICATION.md:53–54`): founder usage-policy
  ruling (codex-pool); port to `product/vnext` + one measured pane run
  incl. tools; merge #60 + execute the 6-gate runbook live
  (consent→models→responses→tool-call→attribution→revocation) + resolve
  hosted-vs-local eligibility.

### 1.4 Gemini paid — retired per founder

- `GEMINI_API_KEY` was **retired mid-task per founder directive
  2026-10-09** (`ewcp-product@product/vnext:docs/vnext/GP01_TASKB_COST.md:8–9`
  — the measured record); the founder's A7a-Q Q3 answer makes a paid
  Gemini key a **separate approval** ("benchmark Cloudflare Workers AI
  Free first — Gemini paid needs separate approval",
  `DECISION_QUEUE.md:25`).
- What paid Gemini would still need beyond the approval: a ≥2-user
  capacity re-run on the real host + truthful-402 cost caps under
  concurrency (A7a-6 DoD, `A7A_ALPHA_HARDENING_PLAN.md:135–141`;
  `MODEL_QUALIFICATION.md:50`).

### 1.5 Gemini free tier — the only hosted model ever measured (CONDITIONAL, insufficient)

- Completed **all 5** measured GP-01 pane runs single-user on
  `gemini-3.5-flash-lite` (`product/vnext@fa4a670c`) — F1 recursion and
  F3 bounded-429 retry FIXED
  (`ewcp-product@product/vnext:docs/vnext/GP01_REEVAL.md` task matrix:
  tasks A–E, 7–35 `llm_calls`, $0.36–$2.88/run).
- **Measured-insufficient at ≥2 users:** natural 429s under just 2
  parallel runs; ~157 s of task B's 231.5 s wall was provider backoff
  (`GP01_REEVAL.md` F3 section + `GP01_TASKB_COST.md` wall decomposition);
  free-tier ceilings `3.8-flash` ≈20 req/day, `3.1-pro` limit=0
  (`RISKS_BLOCKERS.md:9` B2). `MODEL_QUALIFICATION.md:37` records
  CONDITIONAL with the bound named.
- Invoke lane measured **PASS**: `3.1-flash-lite` autonomously called
  `ewcp_capabilities` then 2× `ewcp_invoke` → live ERP rows
  (`docs/A4B_HYBRID_EVIDENCE.md:48,57–59` via `MODEL_QUALIFICATION.md:37`).
- Kernel-side caveat for every non-Gemini candidate: `GeminiClient` is
  the **only wired kernel LLM client** (`src/ewcp/runtime/gemini_client.py:23`
  hardcodes `generativelanguage.googleapis.com/v1beta`); `EWCP_LLM_API_KEY`
  unset → keyword-routing fallback (`docs/ops/ENV_VARS.md:64`). A
  non-Gemini kernel provider is a code change, not a config change
  (`MODEL_QUALIFICATION.md:24–31`).

## 2. Qualification criteria — what a model must demonstrate on the bench

Derived from the A7a-6 DoD (`A7A_ALPHA_HARDENING_PLAN.md:135–141`), the
"what would qualify each" bar (`MODEL_QUALIFICATION.md:45–55`), and the
two product bench harnesses. A candidate is **Alpha-qualified on a lane**
when, measured on the pinned Alpha stack, it shows ALL of:

1. **Task completion under postcondition grading** — required
   deliverables produced (path + `size>0` + sha256 where declared); on
   contract-bound lanes the recorded kernel verdict is `pass` **and**
   sealed. The run's own `status=success` earns nothing: the Ollama
   task-B runs all closed `success` with zero work product
   (`GP01_TASKB_COST.md:71–73`), and Ollama's invoke probe closed
   `success` with zero governed outcome (`MODEL_QUALIFICATION.md:97–103`).
   Harness: `trace_eval` (postcondition/TRACE_REPLAY grader —
   `task_passed = task_finished AND artifact_observed AND
   acceptance_verified`; **ewcp-product PR #71, OPEN on `product/vnext`,
   not yet merged** — flag: the grading layer is in-flight).
2. **Protocol conformance (invoke lane)** — `ewcp_capabilities` →
   `ewcp_invoke` executed in order with correct arg shape and a real
   governed outcome produced; off-protocol tool calls are a measured
   failure class (Ollama: 5× `list_uploaded_files`, `ewcp_invoke` never
   emitted — `MODEL_QUALIFICATION.md:97–103`; Gemini `3.1-flash-lite`:
   PASS measured — `A4B_HYBRID_EVIDENCE.md:48,57–59`).
3. **Tool-call discipline (pane lane)** — correct tool selection and
   arg-schema adherence, plus recovery after tool errors;
   surrender/clarification-dodge and fabrication-under-impossibility are
   the measured failure classes (`GP01_TASKB_COST.md:171–189` verdict
   hypothesis 2; `GP01_REEVAL.md:8–10,78–121` F2 honesty clause).
4. **Capacity at Alpha concurrency** — ≥2 parallel pane runs on the real
   host with zero unbounded provider stalls, and daily call budget ≥
   users × calls/run (7–35 measured, `GP01_REEVAL.md`;
   `MODEL_QUALIFICATION.md:49`). Gemini free failed exactly here.
5. **Cost-per-verified-outcome** — `llm_calls`/tokens/wall per *verified*
   deliverable at list price, inside `EWCP_TENANT_DAILY_CAP_USD`/run-cap
   with **truthful 402s** under concurrency and no reservation leaks
   (A7a-6 DoD `A7A_ALPHA_HARDENING_PLAN.md:135–141`; measured range
   $0.36–$2.88/run `GP01_REEVAL.md`). A surrendered/fabricated run costs
   the same tokens and produces $∞/outcome — denominator must be
   verified outcomes, not attempts [suy luận — extends the recorded DoD
   to a denominator definition].
6. **Routing/residency conformance** — sensitive-class tenants never
   reach the provider's host (`check_model_call`,
   `A7A_CF_WORKERS_AI_BLOCKER.md:59–70`); cloud providers also require
   product #55 (`approved_cloud` fail-closes every genai call without
   it — `MODEL_QUALIFICATION.md:66–68`, A7a-6 hard dep
   `A7A_ALPHA_HARDENING_PLAN.md:137–138`).

**Bench harness status (as of this dossier's base):**

- `provider_eval` — **merged** (product PR #69): provider-neutral arms
  (`ollama` control, `workers_ai`), identical task set
  (`tasks.json`: echo / single-tool / two-step-tool / reasoning /
  instruction), per-task metrics `completed, correct,
  first_pass_correct, tool_calls, tool_call_success, inference_calls,
  input/output_tokens, latency_ms, failure_cause`, plus a `--parallel N`
  concurrency probe (`wall_ms`)
  (`ewcp-product@product/vnext:backend/scripts/benchmark/provider_eval/README.md`).
  **No arm has produced committed results** — `workers_ai` lacks
  credentials (§1.2); all model numbers above came from the GP-01 pane
  harness + instrumented DB reads, not from `provider_eval`.
- `trace_eval` — **open, unmerged** (product PR #71 → `product/vnext`):
  deterministic postcondition grader at `TRACE_REPLAY` tier
  (`ewcp-product@devin/1791660014-n01-n02-truth-eval:backend/scripts/benchmark/trace_eval/README.md`).
  Qualification runs should record results in its result-row schema once
  merged [giả định — the schema is the intended target; PR open].

## 3. Decision matrix — admissibility per Alpha gate, and each blocker’s single missing proof

Alpha gates split into **synthetic tasks** (GP-01/02/03 acceptance on
G1′ synthetic data — the pre-user gate the program runs) and **real user
tasks** (1 operator + ≤4 sensitive-class users — `DECISION_QUEUE.md:25`
Q9). "Admissible" = evidence permits relying on the candidate for that
gate today.

| Candidate | Governed lanes (model-free) | Synthetic agent-lane tasks (pane/invoke on synthetic data) | Real user tasks (pane/invoke, sensitive-class) | Single missing proof |
|---|---|---|---|---|
| Ollama 7B | ✅ QUALIFIED (model-free — every candidate row) | ❌ INADMISSIBLE — measured FAIL (§1.1) | ❌ INADMISSIBLE — same + ~5.5 t/s CPU (`C03_OLLAMA_SPIKE.md:163–167`) | met-and-failed; needs a different model/hardware result |
| Workers AI free | ✅ | 🟡 BLOCKED — admissible to *qualify*; quota (~3 task-B runs/day) fits synthetic-only realistically | ❌ INADMISSIBLE by construction — non-sensitive lanes only + quota | `CF_WORKERS_AI_API_TOKEN` + `CF_ACCOUNT_ID` (founder, 5 min) |
| codex-pool | ✅ | 🟡 BLOCKED — never run on-lane | ❌ INADMISSIBLE — unmeasured + usage-policy open | founder usage-policy ruling (Q3b) → vnext port → measured run |
| ChatGPT Plan OAuth | ✅ | 🟡 BLOCKED — unmerged, runbook never executed live | ❌ INADMISSIBLE — hosted-multi-user eligibility unresolved (limited-trial path disabled) | #60 merge + live 6-gate runbook + hosted eligibility ruling |
| Gemini paid | ✅ | 🟡 CONDITIONAL→QUALIFIABLE — integration measured; key retired | 🟡 Closest serving candidate — mechanism measured, capacity not | separate spend approval (Q3a) + ≥2-user capacity re-run + truthful-402 caps |
| Gemini free | ✅ | 🟡 CONDITIONAL — measured PASS single-user synthetic | ❌ INADMISSIBLE — measured 429s at 2 concurrent; key retired | (quota ceiling is structural; paid variant is the re-open) |
| Ollama ≥14B/GPU | ✅ | ⚪ NO EVIDENCE | ⚪ NO EVIDENCE | GPU hardware + full §2 matrix (C03 names candidate tags) |
| (none — status quo) | ✅ governed lanes serve today | ❌ **no admissible agent-lane model on evidence** | ❌ **no admissible agent-lane model on evidence** | — |

**Hard precondition for any cloud provider on the pane:** product #55 —
without it `approved_cloud` fail-closes every genai call
(`MODEL_QUALIFICATION.md:66–68`; measured F1 in product
`docs/vnext/A6_BROWSER_E2E.md`).

## 4. Explicit gaps — where the evidence is genuinely insufficient

- **No measured data on any hosted API model other than Gemini free
  tier.** Workers AI: zero runs (credential absent — §1.2). ChatGPT Plan
  OAuth: zero live runs (OAuth flow never executed — §1.3). codex-pool
  as a product model: zero runs. Paid Gemini: zero runs at target
  concurrency. (The prompt-level claim "no measured data on any hosted
  API model at all" is *too strong* — Gemini free was measured and is
  precisely why its insufficiency is known; the correct statement is:
  no measured data on any hosted model **still available to deploy**.)
- **No candidate has ever run the `provider_eval` task set.** The
  harness is merged and idle; every model number in this dossier came
  from the GP-01 pane harness and instrumented checkpoint/ledger reads,
  which measure the *stack*, not the provider-neutral task set (§2).
- **`trace_eval` postcondition grading is unmerged** (PR #71). Until it
  lands, the acceptance-grading layer the criteria require exists only
  on a branch — and the N01 truth-projection fix it ships with is also
  still open.
- **Ollama ≥14B / GPU-class: zero evidence** — no hardware, no runs;
  C03's "plausible" list is explicitly [suy luận]
  (`C03_OLLAMA_SPIKE.md:169`).
- **Kernel-side multi-provider is unbuilt**: `GeminiClient` is the only
  wired kernel client; intent-router and foundation-executor lanes on
  any non-Gemini provider require code, not config
  (`MODEL_QUALIFICATION.md:24–31`).
- **Capacity at 4+ concurrent users is unmeasured for every candidate** —
  the only concurrency measurements are 2-parallel (Gemini: 429s;
  Ollama: ~2.3× wall inflation). Single-process serving (R8,
  `A7A_ALPHA_HARDENING_PLAN.md:222` risk table) compounds this.
- **Consequence:** Alpha GO on the model axis is **BLOCKED until at
  least one candidate passes the §2 bench** at ≥2-user capacity on the
  pane lane — matching A7a §8 Q3's designation of model provider as
  "the Alpha-blocking decision" (`A7A_ALPHA_HARDENING_PLAN.md:256`) and
  R1 "the biggest Alpha blocker" (`A7A_ALPHA_HARDENING_PLAN.md:222`).
  Note the MEP NO-GO clause "sensitive ERP data sent to unapproved
  cloud" (`MASTER_EXECUTION_PLAN.md:448`) bounds which candidates can
  ever serve sensitive lanes.

## 5. Verdict and the cheapest credible next proofs

**Model axis for Private Alpha v0.1: NO-GO today.** The only
lane-proven provider (Gemini free) is also the only measured-insufficient
one, and its key is retired; every alternative is credential-, policy-,
merge-, hardware-, or approval-blocked
(`MODEL_QUALIFICATION.md:59–76` says the same at index level).

Cheapest credible proofs, ordered by founder effort:

1. **Workers AI qualification arm** — one dashboard action
   (`CF_WORKERS_AI_API_TOKEN` + `CF_ACCOUNT_ID`, spec:
   `A7A_CF_WORKERS_AI_BLOCKER.md:12–33`) → `provider_eval`
   `workers_ai` arm + task-B matrix + 2-parallel probe + invoke probe.
   Realistic outcome if it qualifies: a non-sensitive synthetic/devel
   arm — **not** a serving provider (§1.2, §3).
2. **Paid Gemini re-open** — separate spend approval → ≥2-user capacity
   re-run on the measured integration + truthful-402 verification.
   This is the only candidate whose *serving* mechanism is already
   measured (§1.4–1.5).
3. **ChatGPT Plan OAuth** — merge #60 onto `product/vnext`, execute the
   6-gate runbook live, rule on hosted-multi-user eligibility (§1.3).

Until one of these lands a PASS under §2, the honest Alpha scope is:
**governed lanes GO (model-free), agent lanes (pane + invoke) NO-GO.**
