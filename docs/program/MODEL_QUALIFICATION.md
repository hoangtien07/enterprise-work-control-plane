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
| **Ollama `qwen2.5:7b-instruct` (CPU)** | **UNQUALIFIED** — post-shim task-level re-measurement 2026-10-10 (A7a-MQ, `product/vnext@fb9838c9` incl. shim `2a1e8ad4`, LocalSandbox + `allow_host_bash`, kernel auth-on): **4/4 task-B runs surrendered, zero deliverables**. r1 base intent: 2 calls / 4 100 in / 102 out / 37 steps / ~84 s — `present_files` on the uploads path → error → surrender, byte-identical to the pre-shim failure. r2 +tool guidance: 4 calls / 8 200 in / 153 out / ~124 s — three distinct fumbles (`present_files` anyway; `ls(filepaths=…)` arg-shape error; `read_file` on the binary xlsx — the designed friendly error **does** reach the model on LocalSandbox, unlike the AIO contract crash in `GP01_TASKB_COST`), then surrender; `bash`+openpyxl never attempted. 2-parallel probe: 2/2 identical surrenders, wall ~187–201 s vs ~84 s solo (**~2.3× CPU-contention inflation**, no run-layer errors). Prior: `C03` 0/2, `GP01_TASKB_COST` 3/3 | **UNQUALIFIED** — invoke probe 2026-10-10 (A7a-MQ) measured **FAIL**: step-1 `ewcp_capabilities` call correct, then derailed — 5× off-protocol `list_uploaded_files` calls (incl. a `cursor` arg-shape schema error), **`ewcp_invoke` never emitted**; run ended "success" with zero governed outcome; 7 calls / 14 564 tok / 102 steps / ~14 min. See §"A7a-MQ measured evidence" | **QUALIFIED (model-free)** for packs; as a *provider* for kernel LLM surfaces: **BLOCKED** — only `GeminiClient` is wired (code change required); C03 judges non-agentic single-shot calls (summaries/classify) "already viable" at these numbers |
| **Ollama ≥14B / GPU-class** (`qwen3:14b`, `qwen2.5-coder:32b`, xLAM) | **UNQUALIFIED** — zero evidence; C03 lists as `[suy luận]`-level plausibility only | **UNQUALIFIED** | (model-free) |
| **codex CLI / codex-pool** (ChatGPT `gpt-5.x-luna` via `chatgpt.com/backend-api/codex/*`) | **BLOCKED** — exists only as box-local dev CLIs for LLM-judgment (councils/evals; `RISKS_BLOCKERS` B2: "for LLM-judgment work, **not** as product model"); `CodexChatModel` exists on the product `main` line only, not on `product/vnext`; usage-policy question open (A7a §8 Q3b); zero lane measurements | **BLOCKED** | (model-free) |
| **ChatGPT Plan OAuth** (`chatgpt_plan_oauth`, PR #60-class work) | **BLOCKED** — implementation + 6-gate live runbook exist only on product `main` line branch `devin/1791573509-chatgpt-plan-oauth`, **not** on `product/vnext`; SIWC preview surface: function/custom tools only, no temperature/`max_output_tokens`/hosted tools; eligibility documented for local + self-hosted import only — hosted multi-user = OpenAI limited-trial; live runbook not yet executed end-to-end (suite is mocked) | **BLOCKED** | (model-free) |
| **CF Workers AI free tier** — primary `@cf/openai/gpt-oss-120b`, fallback `@cf/meta/llama-3.3-70b-instruct-fp8-fast` | **BLOCKED** — cannot be exercised: **no Cloudflare API credential in org secrets** (R2 S3 keys cannot auth `/ai/*`; other scopes → 401 code 10000). Founder unblock spec (5 min): `A7A_CF_WORKERS_AI_BLOCKER.md`. Offer re-verified 2026-10-10: gpt-oss-120b FC Yes / 128k ctx / neuron-priced, **no paid-only badge** → free 10k-neurons/day applies — supersedes `INFRA_EVAL` §4's llama pick (released Aug-2025); glm-5.x / kimi-k2.x / deepseek-v4 carry "Paid access required" and are out. Quota fits ~3 task-B runs/day — enough to QUALIFY, not to serve 1–5 [suy luận from neuron pricing]. **Non-sensitive lanes only** by egress policy + CF-edge residency caveat | **BLOCKED** — same credential gate | (model-free) |

## What would qualify each (the measured bar, not opinions)

| Provider | Qualifying evidence needed |
|---|---|
| Gemini free (concurrent Alpha) | ≥2 parallel pane runs on the real host with zero unbounded 429 stalls **and** daily-call budget ≥ users × calls/run (7–35 measured) — currently contradicted; needs the paid-key variant or a routing decision |
| Gemini paid | same integration already proven; add: capacity run at target concurrency + cost caps producing truthful 402s (A7a-6 DoD) |
| Ollama 7B | **post-shim re-run done 2026-10-10 → still UNQUALIFIED** (4/4 task-B surrenders, 0 deliverables; invoke probe §below). The bar stands met-and-failed: would need a *different* 7B-class result to re-open; honest floor: ≥14B/GPU |
| Ollama larger | GPU box + model pull + the same matrix; C03 names candidate tags |
| codex/codex-pool | founder ruling on usage-policy (Q3b); port `CodexChatModel` to `product/vnext`; one measured pane run incl. tools |
| ChatGPT Plan OAuth | merge the provider onto `product/vnext`; execute the committed 6-gate runbook live (consent→models→responses→tool-call→attribution→revocation); resolve hosted-vs-local eligibility for the alpha deployment mode |
| Workers AI | **founder provides `CF_WORKERS_AI_API_TOKEN` + `CF_ACCOUNT_ID`** (spec in `A7A_CF_WORKERS_AI_BLOCKER.md`), then: `config.yaml` `ChatOpenAI` entry (`/ai/v1` OpenAI-compat) + the same task-B matrix + 2-parallel probe + sensitivity-class routing demo (sensitive tenant denied at `MODEL_PHYSICAL`; spec verified against `egress_policy.py`) |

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
- 2026-10-10 addendum (A7a item-1 run): Ollama re-measured post-shim →
  **still UNQUALIFIED, now at task level** (4/4 task-B surrenders).
  Workers AI free tier is **unblockable in ~5 min** (one API token) but —
  even if it qualifies — its free quota (~3 task-B runs/day [suy luận])
  and non-sensitive-only routing mean it **cannot be the general Alpha
  provider either**; it is at best a qualification/devel supplement and a
  non-sensitive-lane candidate. The serving-capable options remain:
  paid Gemini, codex-pool (policy ruling Q3b), or ChatGPT Plan OAuth.

## A7a-MQ measured evidence (2026-10-10, this session)

Stack: `product/vnext@fb9838c9` (arg-alias shim `2a1e8ad4` ancestor) +
kernel `main@bfc7610` auth-on (`EWCP_REQUIRE_AUTH=1`, tenant `demo`) +
Ollama `qwen2.5:7b-instruct` CPU (8 vCPU, ~4–5.5 t/s gen, 4096-tok ctx
slot), `config.yaml` per `C03_OLLAMA_SPIKE` recipe, LocalSandbox +
`allow_host_bash`. Task = GP-01 task B verbatim intent, regenerated
`inventory.xlsx` (same 3-sheet / 4-defect-class spec).

| run | intent | llm_calls | in/out tok | steps | wall | verdict |
|---|---|---|---|---|---|---|
| r1 | base | 2 | 4100 / 102 | 37 | ~84 s | FAIL — `present_files`(uploads)→err→surrender; identical to pre-shim r1 |
| r2 | +tool guidance | 4 | 8200 / 153 | 63 | ~124 s | FAIL — `present_files`→err, `ls(filepaths)`→arg err, `read_file`→binary err, surrender; `bash` never tried |
| p-a | base (parallel) | 2 | 4100 / 97 | 37 | ~201 s | FAIL — identical surrender |
| p-b | base (parallel) | 2 | 4100 / 97 | 37 | ~187 s | FAIL — identical surrender |

Concurrency: 2 parallel runs → ~2.2–2.4× wall vs solo (CPU contention),
both completed cleanly at run layer.

**A7a-MQ invoke probe** (cold prompt ordering `ewcp_capabilities` →
`ewcp_invoke` with full arg shape given): 7 calls / 14 564 tok / 102
steps / ~14 min. Step 1 (`ewcp_capabilities`) executed correctly and
returned the real capabilities payload; step 2 never happened — the
model burned 5 calls on `list_uploaded_files` (one with a `cursor`
arg-shape schema error), the run closed `success` with **zero
`ewcp_invoke` and zero governed outcome**. Caveat observed in the
server journal: Ollama served the model at a **4096-token context slot**
(`n_ctx_slot = 4096`; `config.yaml`'s `context_window: 32768` does not
reach the Ollama server [suy luận — needs `num_ctx`/`OLLAMA_CONTEXT_LENGTH`])
with mid-generation context shifts ×2 discarding half the prompt;
plausible contributor to the derailment, not an excuse — the same
hardware serves a correct model call at this size.

Reproduction artifacts on this session's box: `~/a7a_arm/{gen_fixture,
run_task,poll_run,analyze}.py` + `intent*.txt`; metrics from
`backend/.deer-flow/data/deerflow.db` (`runs.llm_call_count`,
`checkpoints.metadata.step`, `writes` msgpack tool_calls) +
`token_usage_middleware` log lines + `journalctl -u ollama`.
