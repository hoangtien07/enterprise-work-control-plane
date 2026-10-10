# MODEL_QUALIFICATION — provider × lane status for Alpha (WP-A7a-6 input)

**Status:** evidence index — **no new claims**. Every cell cites a measured
doc; anything not measured is marked UNQUALIFIED/BLOCKED, not guessed.
Feeds `A7A_ALPHA_HARDENING_PLAN.md` §A7a-6 + decision §8 Q3.

**Status vocabulary**

- `QUALIFIED` — measured PASS on that lane's real path on this stack.
- `CONDITIONAL` — works under a stated bound (quota, single-user, data
  class, or an upstream fix); the bound is named in the cell.
- `UNQUALIFIED` — measured FAIL on the lane, or zero lane evidence.
- `BLOCKED` — cannot be exercised today (unmerged, not wired, eligibility,
  or policy gate) independent of model quality.

**Lane definitions (as wired today)**

| Lane | What it is | Where the model sits |
|---|---|---|
| **general pane** | `POST /api/ewcp/runs` `task_mode=general` — full DeerFlow agent loop, **7–35 LLM calls/run** measured (`GP01_REEVAL`) | product `config.yaml` models (any LangChain provider) |
| **invoke** | chat-lane run where the model calls `ewcp_capabilities`/`ewcp_invoke` → deterministic kernel workruns (`A4B_HYBRID_EVIDENCE`) | same `config.yaml`; few calls, but hard tool-call discipline required |
| **governed** | `/outcomes/{type}/run` deterministic packs — *model-free by construction* (`congno_doi_chieu/match.py`, `three_way_match/match.py`: "deterministic joins only — no fuzzy/LLM") | none in the sealed path |

**Kernel-side LLM surfaces** (separate from the lanes — listed so the
table isn't read as product-only): intent router + foundation executor go
through `ewcp.runtime.llm_gateway` → **`GeminiClient` is the only wired
client** (`src/ewcp/runtime/gemini_client.py`, hardcoded
`generativelanguage.googleapis.com/v1beta`). `EWCP_LLM_API_KEY` unset →
keyword routing fallback (`docs/ops/ENV_VARS.md`) — `QUALIFIED` as the
degraded router mode only. No non-Gemini kernel client exists today;
"provider X for the kernel" is a code change, not a config change.

## The table

| Provider | general pane | invoke | governed |
|---|---|---|---|
| **Gemini free tier** (`gemini-3.5-flash-lite`, `3.1-flash-lite`, `3.8-flash`, `3.1-pro`) | **CONDITIONAL** — completed all 5 measured runs single-user (`GP01_REEVAL`; F1 recursion FIXED, F3 bounded-429 retry FIXED) **but quota measured-insufficient for ≥2 concurrent users**: 429s under just 2 parallel runs (~157 s of 231.5 s wall on task B was provider backoff); `3.8-flash` ≈20 req/day, `3.1-pro` limit=0 (`RISKS_BLOCKERS` B2); `3.5-flash-lite` 250k input-tok/min transient ceiling (session memory) | **CONDITIONAL** — measured PASS: `3.1-flash-lite` autonomously called `ewcp_capabilities` then 2× `ewcp_invoke` → live ERP rows (`A4B_HYBRID_EVIDENCE` §a/b); same quota ceiling applies per chat turn | **QUALIFIED (model-free)** — deterministic packs need no model (`A4B`, `A5B_E2E`); adjacent router CONDITIONAL on the same Gemini quota (fallback: keyword routing, QUALIFIED-degraded) |
| **Gemini paid key** (same integration, funded) | **CONDITIONAL→QUALIFIABLE** — integration is the measured one; only quota changes. Needs the spend decision (A7a §8 Q3a) + a ≥2-user capacity re-run | same | same |
| **Ollama `qwen2.5:7b-instruct` (CPU)** | **UNQUALIFIED** — `C03_OLLAMA_SPIKE`: 0/2 task runs produced output (tool-arg schema failures + empty-response kill, ~5.5 t/s); `GP01_TASKB_COST`: 3/3 surrender incl. one harness-crash turn. The `2a1e8ad4` arg-alias shim fixed the *named* defect on re-probe (single write→read OK) but task-level correctness is unmeasured post-shim | **UNQUALIFIED** — the invoke lane needs exactly the discipline measured broken (schema adherence, no clarification-dodge); no invoke-specific run measured, strictly weaker requirement set | **QUALIFIED (model-free)** for packs; as a *provider* for kernel LLM surfaces: **BLOCKED** — only `GeminiClient` is wired (code change required); C03 judges non-agentic single-shot calls (summaries/classify) "already viable" at these numbers |
| **Ollama ≥14B / GPU-class** (`qwen3:14b`, `qwen2.5-coder:32b`, xLAM) | **UNQUALIFIED** — zero evidence; C03 lists as `[suy luận]`-level plausibility only | **UNQUALIFIED** | (model-free) |
| **codex CLI / codex-pool** (ChatGPT `gpt-5.x-luna` via `chatgpt.com/backend-api/codex/*`) | **BLOCKED** — exists only as box-local dev CLIs for LLM-judgment (councils/evals; `RISKS_BLOCKERS` B2: "for LLM-judgment work, **not** as product model"); `CodexChatModel` exists on the product `main` line only, not on `product/vnext`; usage-policy question open (A7a §8 Q3b); zero lane measurements | **BLOCKED** | (model-free) |
| **ChatGPT Plan OAuth** (`chatgpt_plan_oauth`, PR #60-class work) | **BLOCKED** — implementation + 6-gate live runbook exist only on product `main` line branch `devin/1791573509-chatgpt-plan-oauth`, **not** on `product/vnext`; SIWC preview surface: function/custom tools only, no temperature/`max_output_tokens`/hosted tools; eligibility documented for local + self-hosted import only — hosted multi-user = OpenAI limited-trial; live runbook not yet executed end-to-end (suite is mocked) | **BLOCKED** | (model-free) |
| **CF Workers AI `llama-3.3-70b-instruct-fp8-fast`** | **UNQUALIFIED** — zero lane evidence. Offer verified only (`INFRA_EVAL` §4): function-calling Yes via OpenAI-compat REST, 10k neurons/day shared free quota; **non-sensitive data only** (prompt+response traverse CF edge — same residency caveat as the tunnel) | **UNQUALIFIED** | (model-free) |

## What would qualify each (the measured bar, not opinions)

| Provider | Qualifying evidence needed |
|---|---|
| Gemini free (concurrent Alpha) | ≥2 parallel pane runs on the real host with zero unbounded 429 stalls **and** daily-call budget ≥ users × calls/run (7–35 measured) — currently contradicted; needs the paid-key variant or a routing decision |
| Gemini paid | same integration already proven; add: capacity run at target concurrency + cost caps producing truthful 402s (A7a-6 DoD) |
| Ollama 7B | post-shim re-run of the GP-01 task matrix producing ≥1 correct deliverable + an invoke-lane probe (correct `ewcp_invoke` args from a cold prompt); honest floor: likely needs ≥14B/GPU anyway |
| Ollama larger | GPU box + model pull + the same matrix; C03 names candidate tags |
| codex/codex-pool | founder ruling on usage-policy (Q3b); port `CodexChatModel` to `product/vnext`; one measured pane run incl. tools |
| ChatGPT Plan OAuth | merge the provider onto `product/vnext`; execute the committed 6-gate runbook live (consent→models→responses→tool-call→attribution→revocation); resolve hosted-vs-local eligibility for the alpha deployment mode |
| Workers AI | one `config.yaml` `ChatOpenAI` model entry + a measured pane run exercising `tool_calls` via the OpenAI-compat endpoint + sensitivity-class routing rule (non-sensitive only) |

## Read against the Alpha decision (A7a §8 Q3)

- Nothing measured today serves **1–5 concurrent Alpha users** on the
  general pane: the only lane-proven provider (Gemini free) is also the
  only measured-insufficient one (A7a R1 — "the biggest Alpha blocker").
- The honest Alpha default is therefore **the decision itself**: paid
  Gemini (cheapest qualified-mechanism path) **or** codex-pool/Workers-AI
  after their qualification runs above. Ollama is out for agent lanes at
  7B-CPU; governed lanes stay model-free regardless.
- Product #55 is a hard precondition for any cloud provider on the pane
  (`approved_cloud` fail-closes every genai call without it — measured
  F1 in `A6_BROWSER_E2E`).
