# RISKS_BLOCKERS — reproducible blockers, owners, expiry

Only real, currently-observed blockers. Each row: what reproduces the block,
who can clear it, what work proceeds meanwhile, review-by date.

| # | Blocker | Reproduction / evidence | Owner | Workaround in use | Review-by |
|---|---|---|---|---|---|
| B1 | **G1 ERPNext site absent** — blocks A4a runtime, A4b, A5b, FAC verdict | no site URL/credentials exist; `erp-platform-deploy@871c826` is seed-only (`bootstrap.yaml` TBD refs); `erp-enterprise-app@963ba13` bridge modules are stubs | FOUNDER (decision C01: VM/domain/TLS/access) | contract-first specs, Frappe tests on local Docker G1′ if approved, synthetic adapters | every checkpoint until C01 answered |
| B2 | **Model quota** — org `GEMINI_API_KEY` free tier ~20 req/day on `gemini-3.8-flash` (consumed by A3 T8 proof); `gemini-3.1-pro` limit=0; `OCP_SOLVER_API_KEY` is LiteLLM-proxy only, not a direct Gemini key | `agy -p` → 429/quota errors; direct key → `API_KEY_INVALID` | shared | delay A3 re-smoke to quota reset; codex CLI (ChatGPT `gpt-5.6-luna`) available for LLM-judgment work, not as product model | daily (quota resets ~00:00 UTC) |
| B3 | **Positive local inference unproven** — A3 proved `local_only` egress-deny (negative) only; no Ollama/vLLM positive E2E; this box has no GPU | `nvidia-smi`/Ollama absent on Devin box | FOUNDER (decision C03) if hardware needed | `LIVE_LOCAL_QUALITY=BLOCKED_ENV`; mode matrix + negative tests + API-interface stub tests proceed | WP-02 close-out |
| B4 | **Stale local config** — product `config.yaml` untracked entry `ewcp_packs` plugin references removed package; fix suggestion pending approval in Devin UI (from A3 T1) | fresh boot loads stale plugin entry | founder UI approval | blueprint suggestion pending; sessions apply documented workaround | open |
| B5 | **Stale product PR #22** — `devin/1791264100-pane-inputs-review-fixes` open since 2026-10-06, pre-dates A3 T6/T7 surface changes | PR open on `product/vnext` | Devin review | evaluate vs current HEAD; merge or close | WP-00 |
| B6 | **A3 smoke tested against older kernel** (`9d26e54`); current kernel `d7dd11b` differs (A2′ + budget + actor-binding landed after) | `A3_SMOKE.md` records old SHA | Devin | re-run pinned pair `product@50b0a7fc × kernel@d7dd11b` once quota allows → `RELEASE_EVIDENCE.md` | WP-00 |

## Standing risks (watch, not currently blocking)

- **Foreground-only recovery** (documented A3 limit): background service identity for AgentRuns intentionally deferred; a process SIGKILL mid-run reconciles to `failed`. Alpha checklist must state this honestly — plan §A7a "honest limit".
- **Governed ExecutionRun bookkeeping cost**: A3 creates a small DeerFlow bookkeeping run/model call per governed run — count it in cost reporting or it silently inflates CpAO.
- **`intercepting=True` middleware seam**: fail-open `IsolatedMiddleware` regression once denied-call pass-through — any new extension middleware must re-check placement (regression test exists).
- **SQLite development persistence**: keyed-serialized writes + unique indexes suffice now; Alpha ops plan must name the production persistence decision before multi-process serving.
