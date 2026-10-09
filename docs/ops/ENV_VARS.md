# EWCP environment variables — operator list

Every `EWCP_*` variable a deploy sets, grouped by surface. Internal
sandbox plumbing vars (`EWCP_JAIL_*`, `EWCP_EGRESS_SOCK`, `EWCP_FWD_PORT`,
`EWCP_WORKSPACE`, `EWCP_CPU_S`/`AS_KB`/`FSIZE_BLK`/`NOFILE`/`NPROC`,
`EWCP_WRAPPED`) are set by the kernel inside the sandbox wrapper — never
by the operator.

Money vars are Decimal USD strings; an invalid value refuses boot
(fail-closed — a malformed cap must never read as "unlimited").

## Cost controls (P1)

| Var | Default | Meaning |
|---|---|---|
| `EWCP_TENANT_DAILY_CAP_USD` | unset (no cap) | Tenant ceiling over a **rolling 24h** window. At `POST /budget/admissions` the kernel denies with 402 `tenant_budget_exceeded` `{tenant_id, window, spend_usd, cap_usd}` when tenant spend + reserve would breach the cap. |
| `EWCP_TENANT_MONTHLY_CAP_USD` | unset (no cap) | Same, rolling 30-day window. Both caps may be set; every configured ceiling is evaluated and the tightest headroom names the denial. |
| `EWCP_RUN_CAP_USD` | unset | Server-side floor on every execution-run cap: effective run ceiling = `min(pinned cap_usd, EWCP_RUN_CAP_USD)` at admission, and the pane ModelBroker's `EWCP_FOUNDATION_BUDGET_USD` is clamped the same way. Env only tightens, never loosens. |

**What counts toward tenant spend** (`SqliteStore.tenant_spend`):
settled `ledger` rows under the denormalized `tenant_id` — every lane
(kernel workruns, `intent:` routing spends, product `execution_run_id`
admission settlements — the WP-01/#115 attribution) — **plus** pending
unexpired `budget_admissions` reserves in-window (in-flight holds that
may still settle; otherwise concurrent runs could multiply past the cap).

**Where enforced**: `POST /budget/admissions` fails closed inside the
admission transaction (a store error denies the reservation). Pane
lanes (in-process `ModelBroker.complete`, `/tasks` + `/intake/email`
LLM intent routing) apply the same ceilings best-effort: a confirmed
breach denies/degrades to keyword routing, a failed spend read logs and
proceeds — matching the existing pane budget-call convention.

These are **attribution caps over the kernel ledger** — list-priced
$ telemetry, not billing and not provider-truth totals. See
`docs/strategy/COST_ATTRIBUTION_PLAN.md`.

## Auth & tenancy

| Var | Default | Meaning |
|---|---|---|
| `EWCP_REQUIRE_AUTH` | off | When on, every tenant endpoint needs `X-Ewcp-Api-Key`; requires `EWCP_SEAL_KEY` or boot refuses. |
| `EWCP_TENANT_KEYS` | empty | `{"api_key": "tenant_id"}` JSON map. Empty = dev mode (caller claims `tenant_id`). |
| `EWCP_SEAL_KEY` | unset | HMAC-SHA256 key sealing `VerificationManifest`s; mandatory with `EWCP_REQUIRE_AUTH` (see `docs/ops/SEAL_KEY_ROTATION.md`). |
| `EWCP_SEAL_KEY_ID` | unset | Key id stamped on new manifests (rotation bookkeeping). |
| `EWCP_SEAL_KEY_PREVIOUS` | unset | Comma-separated `key_id=secret` retired keys still accepted for verify. |
| `EWCP_AUTO_ACCEPT_VERIFIED` | on only in dev mode | Auto-accept verified runs; keyed deploys must opt in with `1`/`true`/`yes`. |
| `EWCP_TENANT_DATA_CLASS` | unset | Per-tenant data-egress classification map for the Q38 gate (unlisted = sensitive, fail-closed). |

## Storage, retention, scheduler

| Var | Default | Meaning |
|---|---|---|
| `EWCP_STORE_DIR` / `EWCP_WORK_DIR` | `var/ewcp` / `var/work` | SQLite store + artifacts roots (`app/main.py`). |
| `EWCP_RETENTION_DAYS` | `30` | Run content/artifacts TTL (metric + ledger rows never expire). |
| `EWCP_RETENTION_SWEEP_S` | `3600` | Sweep cadence seconds. |
| `EWCP_SCHEDULER_POLL_S` | `30` | Schedule tick cadence; `0` disables the loop (sweep still runs). |
| `EWCP_CLARIFY_TTL_S` / `EWCP_ABANDONED_TTL_S` | `86400` | Metrics windows for clarify-dead / abandoned-run classification (read-computed). |

## LLM (intent router + pricing)

| Var | Default | Meaning |
|---|---|---|
| `EWCP_LLM_API_KEY` | unset | Provider key for the intent router and the general lane's broker; unset = keyword routing, no governed model calls. |
| `EWCP_LLM_MODEL` | `gemini-3.5-flash` | Router model. |
| `EWCP_LLM_PRICE_PER_1K` | `0.0004` | List price per 1k tokens feeding the ledger's `usd` accounting. |
| `EWCP_LLM_BUDGET_USD` | `0.50` | Per-intake-call router BudgetGuard cap. |

## General lane (`FoundationConfig.from_env`, `EWCP_FOUNDATION_*`)

`EWCP_FOUNDATION_MODEL`, `MAX_ATTEMPTS` (8), `TURN_TIMEOUT_S` (600),
`RUN_BUDGET_S` (3600), `NET_MODE` (`deny_all`/`allowlist`),
`NET_ALLOWLIST`, `FS_JAIL` (1), `CMD_TIMEOUT_S` (120), `CPU_S` (120),
`AS_BYTES` (2 GiB), `FSIZE_BYTES` (256 MiB), `NOFILE` (256), `NPROC`
(128), `TOKEN_USD_PER_MTOK` (0 = record tokens unpriced),
`BUDGET_USD` (2.0 — per-run cap, floored by `EWCP_RUN_CAP_USD`),
`MAX_OUTPUT_TOKENS` (8192), `WORKSPACE_BASE`.

## Email intake

`EWCP_EMAIL_TOKENS` (token→tenant; empty = endpoint 404),
`EWCP_EMAIL_SENDERS` (tenant→sender allowlist; missing = deny-all),
`EWCP_EMAIL_MAX_BYTES` (25 MiB), `EWCP_EMAIL_MAX_ATTACHMENTS` (20),
`EWCP_EMAIL_MAX_TEXT` (4000).

## Governed writes (A5b)

`EWCP_EXTERNAL_WRITE_ALLOWLIST` (comma-separated outcome_types allowed
to execute external writes; empty = none), `EWCP_WRITE_APPROVERS`
(`user:<u>@tenant:<t>` allowlist; empty = any authenticated principal),
`EWCP_WRITE_ALLOW_SELF_APPROVAL` (off = approver ≠ requester enforced).

## Other surfaces

`EWCP_ERP_BASE_URL` / `EWCP_ERP_API_KEY` / `EWCP_ERP_API_SECRET` (erp_reads
pack client), `EWCP_FIXTURES_DIR` (demo fixture override), MCP shim
(`ewcp.mcp`): `EWCP_BASE_URL`, `EWCP_API_KEY`, `EWCP_TENANT_ID`,
`EWCP_MCP_TIMEOUT_S` (fail-closed when unset per docs/MCP.md).
