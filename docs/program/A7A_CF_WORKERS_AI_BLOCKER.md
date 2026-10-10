# A7a — CF Workers AI qualification BLOCKER (founder action required)

**Date:** 2026-10-10 · Task: A7a critical-path item 1 (founder decision §8 Q3 —
benchmark Cloudflare Workers AI free tier before any Gemini-paid decision; no
Gemini anywhere in this arm).

**Verdict:** the Workers AI arm cannot execute today — **no Cloudflare API
credential exists in this org's secret store.** This is a provisioning
blocker, independent of model quality. The Ollama baseline arm ran; see
`MODEL_QUALIFICATION.md` for measured numbers.

## What is missing (exactly one API token + the account ID)

1. **Cloudflare account — already exists.** `R2_ACCOUNT_ID` is stored as a
   repo secret for `find-me-cafe`, so a CF account is in use (R2 active).
   Workers AI free tier needs no plan upgrade — the same account works.
   [giả định: the R2 account is the intended one; any free account works.]
2. **API token (5 minutes in the dashboard).** Workers AI page → "Use REST
   API" → **"Create a Workers AI API Token"** (prefilled template — grants
   the required `Account > Workers AI` permissions). Custom-token
   equivalent per the get-started guide: `Workers AI Read` (+ `Workers AI
   Edit`). Sources:
   <https://developers.cloudflare.com/workers-ai/get-started/rest-api/>,
   <https://developers.cloudflare.com/ai-gateway/usage/rest-api/>.
   The `/accounts/{id}/ai/*` endpoints — including the `/ai/v1`
   OpenAI-compat path — reject every other token scope (401, code 10000).
   **The stored R2 S3 keys cannot authenticate them** [mechanism: R2 creds
   are S3-signature keys scoped to `*.r2.cloudflarestorage.com`].
3. **Save as org secrets (names assumed by the wiring spec below):**
   - `CF_ACCOUNT_ID` — 32-hex account id (same value as `R2_ACCOUNT_ID` if
     it is the same account; an identifier, not a credential).
   - `CF_WORKERS_AI_API_TOKEN` — the token from step 2.

## What unblocks on receipt (spec ready, ~1 session)

- **`config.yaml` model entry** (product, OpenAI-compat):

  ```yaml
  - name: cf-gpt-oss-120b
    display_name: CF Workers AI gpt-oss-120b
    use: langchain_openai:ChatOpenAI
    model: '@cf/openai/gpt-oss-120b'
    base_url: https://api.cloudflare.com/client/v4/accounts/$CF_ACCOUNT_ID/ai/v1
    api_key: $CF_WORKERS_AI_API_TOKEN
    context_window: 131072
  ```

- **Primary candidate: `@cf/openai/gpt-oss-120b`** — Function calling: Yes,
  128k ctx, reasoning tiers; neuron-priced $0.35/M-in $0.75/M-out, and its
  model page carries **no "Paid access required" badge** → the free
  10k-neurons/day allocation applies (model pages re-verified 2026-10-10;
  paid-only badges confirmed present on glm-5.x / kimi-k2.x / deepseek-v4 —
  gpt-oss has none).
  **This supersedes `INFRA_EVAL` §4's "no better free tool-calling model
  than llama-3.3-70b"** — gpt-oss-120b (Aug-2025) is the stronger free
  candidate on paper [vendor claim re capability; eligibility verified].
- **Fallback: `@cf/meta/llama-3.3-70b-instruct-fp8-fast`** — INFRA_EVAL §4
  verified: FC Yes, 24k ctx, free-eligible.
- **Sensitivity-class routing rule (already enforceable, not assumed):**
  `check_model_call` allows non-sensitive tenants unconditionally, and for
  *sensitive* tenants admits only hosts in the mode's list
  (`egress_policy.py`, measured code). So the honest wiring is
  `egress.default_mode: restricted` +
  `EWCP_EGRESS_ALLOWED_MODEL_ENDPOINTS=localhost,127.0.0.1`
  (**not** `api.cloudflare.com` — adding the CF host there would admit
  sensitive tenants too and void the rule): sensitive tenants stay
  local-model-only at `Placement.MODEL_PHYSICAL`; tenant `demo`
  (builtin non-sensitive) reaches CF unmodified.
  Net: **Workers AI = non-sensitive lanes only** (prompt+response traverse
  the CF edge — same residency caveat as the tunnel, INFRA_EVAL §1).
- **The measurement (same harness as the Ollama arm):** GP-01 task-B
  identical task (`inventory.xlsx`, verbatim intent in
  `~/a7a_arm/intent.txt`; shape per `docs/vnext/GP01_TASKB_COST.md` on
  product `product/vnext`) — deliverable correctness, tool-call success,
  `llm_call_count`, wall, tokens, failure causes, plus a **2-parallel
  concurrency probe** (no published free-tier RPS — must measure) and an
  invoke-lane cold-prompt probe (`ewcp_capabilities` → `ewcp_invoke` arg
  shape).
- **Pre-registered quota math:** gpt-oss-120b at 31,818 neurons/M-in +
  68,182 neurons/M-out ⇒ a ~35-call pane run at ~2k-in/300-out per call ≈
  ~3k neurons ⇒ **~3 task-B runs/day fit inside free quota — enough to
  QUALIFY, not to serve 1–5 users.** [suy luận — arithmetic from published
  neuron pricing, unmeasured.]

## Blockers this does NOT remove

- Product issue-class "approved_cloud" precondition (MODEL_QUALIFICATION
  note re #55) is about *sensitive* tenants hitting cloud endpoints;
  the CF arm targets the `demo`/non-sensitive class where the model
  channel already passes — but Alpha's real users are sensitive-class by
  default, so **Workers AI cannot be the general Alpha provider** even if
  qualified: it is a non-sensitive-lane provider only. [inference from
  egress policy + INFRA_EVAL; flagged for founder.]
