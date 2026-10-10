# PR #6 trust-boundary review — verdict REVISE

Audit: EWCP Overnight V2 W2/N06 · session devin-d1467c8685844e06b691709463e34baa · 2026-10-10
Target: `hoangtien07/erp-platform-deploy` PR #6 (branch
`devin/1791657447-alpha-review-fixes`, commit 38c1923, HELD — no push/merge by this audit).
Scope: `allow_registration:false`, first-admin `/initialize`, model
configured≠qualified, isolated sandbox network, ports/env validator hardening.
Method: diff read file:line + product code traced on `origin/product/vnext` +
validator run + deliberate-wrong-value negative tests (synthetic env only).

## Verdict: REVISE

All five scope items verified real and correctly wired. The verdict is REVISE
(not ACCEPT) because the validator that "proves" them (a) is not reproducible on
a clean environment, and (b) never asserts the two new security knobs it ships.

## PASS — verified claims

| Claim | Evidence |
|---|---|
| `allow_registration:false` enforced | `alpha/product.config.yaml:3351-52` → `deerflow/config/auth_config.py:73` (Field) → `app/gateway/routers/auth.py:452` (`_local_registration_enabled` reads `auth.local.allow_registration` per-request) → `/register` → 403 `REGISTRATION_DISABLED` (auth.py:458-466). Tests: `backend/tests/test_local_registration_gate.py`. |
| first-admin `/initialize` | `auth.py:788-823` `POST /api/v1/auth/initialize` — unauthenticated first-boot only, atomic check-and-insert, 409 `SYSTEM_ALREADY_INITIALIZED`, password strength validator. `alpha/README.md:51-58` documents provision-before-expose. `allow_registration:false` does NOT gate it (auth.py:461 comment) — correct per README claim. |
| `sandbox.network.mode: isolated` real | `product.config.yaml:3356-58` → `config/sandbox_config.py:11,23-26,296` (`open|isolated|allowlist`, default `open`). Enforcement `community/aio_sandbox/local_backend.py:1057-1074`: `--internal` bridge + `gateway_mode_ipv4/6=isolated`, egress sidecar net ICC-off; restricted modes raise on non-local-Docker backend (`aio_sandbox_provider.py:338-339` — fail-closed); requires Docker Engine ≥28 (`local_backend.py:795-811`; this box 29.7.2). `sandbox.use` pinned to `AioSandboxProvider` (config:1630-35). |
| model configured | `product.config.yaml:163-70` `gemini-3.5-flash-lite` via `langchain_google_genai:ChatGoogleGenerativeAI`. Real dep `langchain-google-genai >=4.2.1` (product/vnext `backend/pyproject.toml` + uv.lock). Model name exists in live `GET generativelanguage.googleapis.com/v1beta/models` (measured). `ModelConfig` extra=allow → `api_key`/`max_retries` pass to provider ctor (`model_config.py:134-146`). |
| validator hardening (BUG-4..7) | All verified by run: `HTTP_PORT=notaport` → `FAIL ports — docker compose config failed` (`validate_alpha_profile.sh:27-47`); ambient `EWCP_SEAL_KEY`+`EWCP_SEAL_KEY_ID` → `kernel:deny` still PASS via `env -u` (:66); operator-env wins (:19-25); `git -C "$DEPLOY_DIR" check-ignore` (:167-172). Full run with `GEMINI_API_KEY` set: **13/13 PASS** (reproduces PR claim). |
| compose loopback audit, seed-off profile, devmode pin, gitignore guard, host-bash pin | PASS in run; `docker-compose.alpha.yml:61` pins `developer_mode 0`. |

## REVISE items (measured)

1. **`product:boot` not reproducible on env lacking `GEMINI_API_KEY`.**
   New `api_key: $GEMINI_API_KEY` makes the WHOLE config fail to load when the
   var is unset: `app_config.py:651-656` `resolve_env_variables` raises
   `ValueError` → `create_app()` crashes → gateway never binds. Measured:
   validator = 10 pass / 1 fail (`product:boot`; `product:auth`+`product:policy`
   skipped) vs 13/13 on env with the key. The validator does NOT export
   `GEMINI_API_KEY` for its product spawn (`validate_alpha_profile.sh:121-124`) —
   outcome depends on the operator's ambient env. Fix direction (not applied):
   export a synthetic `GEMINI_API_KEY` in the validator's product spawn
   (consistent with its synthetic posture) and/or document the new hard dep.
   Note: `product.env` placeholder `__FROM_SECRET_STORE__` DOES satisfy the
   loader — gateway boots with a wrong key silently; only unset-var fails.
2. **Validator never asserts the two knobs it ships.** No check POSTs
   `/register`→403 after boot (allow_registration=false untested end-to-end —
   the flag could be dropped/misnamed and the validator still reports PASS).
   No check asserts `sandbox.network.mode == isolated` — `sandbox:exec` runs the
   image on the DEFAULT bridge (egress available) and only proves `docker exec`
   works, not isolation. Mutation test per kernel `AGENTS.md` DoD: delete the
   two new YAML lines → validator still 13/13 → mutation escapes.
3. **README known-gaps stale** (`alpha/README.md:89-91`): says devmode override
   "Not enforced by this profile" — the overlay DOES enforce it
   (`docker-compose.alpha.yml:61`) and `erp:devmode` asserts it. Contradiction
   inside the same file.

## Unknowns (separated from PASS)

- Docker ≥28 on the actual alpha host — `isolated` raises `RuntimeError` below 28
  (`local_backend.py:811`) at sandbox-creation time.
- Model QUALIFICATION: `gemini-3.5-flash-lite` exists ≠ performs for agent runs
  (tool-calling/replay parity unmeasured; `EWCP_FOUNDATION_MODEL=
  gemini-3.1-flash-lite` is the proven one per `docs/program/MODEL_QUALIFICATION.md`).
- End-to-end `isolated` egress denial (needs a live sandbox turn; not run).
- `product:auth`/`product:policy` unmeasured on env-without-key (skipped on boot fail).
- `_local_registration_enabled` fails OPEN if config.yaml missing
  (`auth.py:452-55`, FileNotFoundError→True) — recipe mitigates; malformed config
  still propagates (fail-closed).
- `kernel:deny` can't distinguish "refused boot" from "still importing" (sleep 4
  then curl→000) — minor false-pass window on slow hosts.

## Notes

- Box quirk discovered: persistent `shell_id` exec shells do NOT receive
  injected session secrets — one-shot exec calls do. The earlier validator FAIL
  was reproduced deterministically (env var genuinely unset), not a flake.
- Synthetic test artifacts only; no secrets in this doc, the diff, or validator
  output beyond pre-existing `__FROM_SECRET_STORE__` placeholders.
