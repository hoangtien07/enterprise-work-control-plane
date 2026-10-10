# RELEASE_REPRO — reproducible Alpha-stack verification (WP-A7a, independent item)

**Status:** pins measured + script committed 2026-10-10. This doc defines the
Alpha **candidate** stack, the verification script, and — honestly — what
cannot be reproduced today.

Goal (A7a-9 feeds this): a fresh host can bring up the *documented* stack
and produce a PASS/FAIL checklist; every unreproducible surface is named,
not implied away.

## 1. The pinned set

### 1.1 Repositories

| Component | Repo | Ref | Pinned SHA | Provenance of the pin |
|---|---|---|---|---|
| Kernel | `hoangtien07/enterprise-work-control-plane` | `main` | `e71f841791c9a48ad14e7689207c647eb6f43ff7` | main tip post merge wave (#127 observed-anchor writes, #135 retention/redacted /verify, #136 this doc+script) |
| Product | `hoangtien07/ewcp-product` | `product/vnext` | `0b5df5935ee71376b026e2fb7821e4ef921ea20d` | vnext tip post merge wave (#55 egress+forge split, #63 server-side admit identity, #61+#64 forge regressions, #46 session-actor mint, #62 two-user auth) |
| Deploy | `hoangtien07/erp-platform-deploy` | `main` | `10361ce4b0ea94b52befe36132232c34a1a90c78` | main tip (includes #4 vendor pin → erp-app `ebc4140`) |
| ERP bridge | `hoangtien07/erp-enterprise-app` | `main` | `ebc414052ca9811862d08548cb8fdc1d6c0b12d5` | main tip (PRs #3 governed-write bridge + #4 oracle normalization — the SHAs the A5b evidence ran on: `60ceede`→`ebc4140`) |

### 1.2 Container images (multi-arch index digests, measured 2026-10-10 via
`docker buildx imagetools inspect`; identical digest via `mirror.gcr.io`
read-through and upstream)

| Image | Digest |
|---|---|
| `frappe/erpnext:v16.50.0` (G1′ site) | `sha256:ac5b4591e80b52d2e22f6f5cad5d5e7e300f9764dbfeb3f92d325e86baede08d` |
| `mariadb:11.8` | `sha256:6422478cb8e159f080fb1d8ccf65101e26fe51385787fde7d16c3b165a331f15` |
| `redis:7-alpine` | `sha256:858f009f9709ce576febc734aa78b8f6d624b82571f9ddb6bda4377c833b3499` |
| `cloudflare/cloudflared:2025.9.0` (PoC only) | `sha256:f9af3635e01536d28ca54186d3b945ed6ae494246e9b7045dedfa5a3747d4ccc` |
| `nginx:alpine` (product proxy) | `sha256:df221db836e1754089190208cee7eeda94f233197056426eda74a43ab1abeac2` |
| `…/all-in-one-sandbox:1.11.0` (general-lane sandbox, Volces registry) | `sha256:6328d7fd2f0ff0b4c147c3d05b3df1ce331f4a482eb6e550ecd64ed1fcf906e7` |

All six publish amd64+arm64 manifests (INFRA_EVAL §3 verified the same —
keeps the Oracle-A1 fallback open).

### 1.3 Host assumptions (verified on this program's box)

Docker Engine 29.7.2 + Compose v2 · Ubuntu · Python ≥3.11 for the kernel
venv · the four repos as siblings. ERPNext image ≈2.5 GB pull on a cold
host; G1′ boot ≈5–6 min on warm images (`G1_LOCAL_SMOKE.md`).

## 2. The script

`scripts/verify_release.sh [--workdir DIR] [--pytest] [--only PHASES]`

| Phase | What it checks | PASS means |
|---|---|---|
| `preflight` | git/curl/python3/docker + compose v2 versions | all present |
| `repos` | clones/fetches all 4 repos, `git checkout` the pin, asserts HEAD | 4× HEAD==SHA + **erp-app submodule pin == verified bridge SHA** |
| `images` | `imagetools inspect` each image, digest vs table | tag still points at the pinned digest; uninspectable → SKIP (not measured), mismatch → FAIL |
| `g1` | `docker compose up`, `/api/method/ping` ≤10 min, `secrets/ewcp-agent.env` from seed, **`g1:creds` stability gate** (token auth verified before the contract checks; a failing secret triggers a reseed via `compose up -d`, which regenerates `api_key`/`api_secret` under the live `encryption_key`), then the G1′ recipe: scoped customer list = exactly 1 (`EWCP Dev Customer A1`), B1 doc → 403, guest list → 403, posted Sales Invoice visible | all 7 checks |
| `kernel` | `pip install -e .` in a fresh venv, **deny-boot** (`REQUIRE_AUTH` w/o `SEAL_KEY` must refuse), keyed+sealed boot, anon → 401, bad key → 401, key → `/outcomes` ≥1 pack, `/verify/deadbeef` → 404, `POST /outcomes/erp_write_po/run` → 404 (pack registered only behind the founder-set `external_write_allowlist`, unset in this boot) | all 8 checks; `--pytest` adds the full suite |
| `backup` | **restore drill**: run `invoice_recon` on fixtures → approve → sealed manifest; `tar` the kernel `EWCP_STORE_DIR` (`runs.db` — manifests+seals+decisions) + `EWCP_WORK_DIR` (input/deliverable bytes) into `backups/ewcp-store-<ts>.tar.gz`; wipe a scratch copy, extract, boot the kernel **on the restored dirs only**; `GET /verify/{hash}` must return 200 + `seal_ok: true`, `GET /workruns/{id}` must read `verified` | audit spine survives backup→wipe→restore→boot; seal re-verifies because `EWCP_SEAL_KEY` is re-supplied via env — it is never inside the archive |

Output: a markdown checklist `verify-report-<ts>.md` ending with one
verdict line — `RELEASE VERIFICATION: PASS (N/N)` only when **every**
check ran and passed; `PARTIAL` when any check was skipped (the skipped
check names are listed, so a SKIP-heavy run can never print PASS);
`FAIL` naming the failed checks. Exit 1 iff any FAIL. SKIP means *not
measured* (missing `.env`, uninspectable image, `--pytest` not passed)
and is never counted as a pass.

Expected clean run today: **all PASS** — measured 2026-10-10:
`RELEASE VERIFICATION: PASS (36/36)` with `--pytest` on pins
kernel `1705536`, product `75a2b31f`, deploy `10361ce`, erp-app `ebc4140`.
Without `--pytest` the kernel suite check is a SKIP → PARTIAL.

### Sibling: `scripts/backup_alpha.sh` — synthetic functional restore drill

**Scope wording matters**: this is a *functional restore drill on
synthetic data*, not faithful disaster recovery. It proves backup
artifacts rehydrate a working stack under **regenerated** credentials on
clean volumes — it does not claim recovery of previously-encrypted
material.

Covers the rest of the Alpha data surface (G11). Snapshots
`backups/alpha-<ts>/` = kernel store+work tar + ERPNext `mariadb-dump`
(content-asserted: DDL+rows for `tabCustomer`/`tabSales Invoice`/
`tabUser`/`__Auth`) + `sites/` tar (**`site_config.json` `db_password`
and `encryption_key` redacted — secrets are never archived**) + product
home (deerflow.db + `users/` workspaces) + non-secret config, with a
sha256 `MANIFEST.json`. Restores into a **clean environment**: fresh
kernel dirs (`/verify` → `seal_ok`, workrun row retained), a fresh
compose project + volumes (`ewcp-erp-restored` — db password and
`encryption_key` regenerated, scoped creds re-seeded), a fresh product
home (form login → `/me`, anonymous → 401, artifact sha256). Measured
2026-10-10: **18/18 checks pass** (`backup-alpha-<ts>.md` reports).

**Honest limits of the drill path** — the ERP `encryption_key` is
*regenerated*, so anything Frappe encrypted under the old key (`__Auth`
rows incl. `User.api_secret`, Password-type fields, connected-service
secrets) is intentionally unrecoverable and re-provisioned by the
idempotent seed; `db_password` is likewise regenerated (grant +
site_config rewritten together). Synthetic fixtures only — 'restore
works' means byte-faithful artifacts + rehydrated contracts.

**Real-data DR runbook (external key restoration)** — on a host with
real data, do NOT follow the drill's regeneration path:
1. Keep `encryption_key` + `db_password` (and `EWCP_SEAL_KEY`, tenant
   keys, scoped API creds) in the external secret store — the archive
   never carries them.
2. Restore the db dump + `sites/` tar, then write `site_config.json`
   with the **original** `encryption_key`/`db_password` pulled from the
   secret store (grant the db user the original password — never expose
   it in logs; read from the store at provision time).
3. Boot; all `__Auth` ciphertext (incl. `User.api_secret`) decrypts
   under the original key — scoped creds keep working, no reseed needed.
4. Kernel: restore store+work, re-supply `EWCP_SEAL_KEY`/`EWCP_TENANT_KEYS`
   via env — `seal_ok` re-verifies (rotation fails closed by design).

## Scope note — dev-stack verification vs full Alpha deployment

The 36/36 `verify_release.sh --pytest` verdict and the 18/18 drill
verdict measure the **development-stack topology**: frappe_docker dev
compose (single site, `developer_mode 1` on dev), synthetic fixtures,
kernel/product booted from source checkouts on the same box. They are
release-gate evidence for the *code*, not deployment sign-off. Full
Alpha deployment verification additionally requires the alpha profile
(erp-platform-deploy `alpha/`: AioSandbox isolation, auth+CSRF on,
developer_mode 0, seed-off, tenant-key auth) measured on the alpha host
— see that PR's `validate_alpha_profile.sh` for the deploy-side checks.

## 3. What CANNOT be reproduced today (the honest gaps)

| # | Gap | Why it isn't reproducible | What closes it |
|---|---|---|---|
| G1 | **A5b governed-write E2E** | #127 merged — `erp_write_po` exists on main but registers only when the founder-set `external_write_allowlist` admits it; the script's unconfigured boot asserts 404 (gate verified, not a write) | the write matrix from `docs/A5B_E2E_EVIDENCE.md` becomes a new script phase once the founder sets an allowlist for synthetic G1′ |
| G2 | ~~deploy submodule pin is stale~~ **RESOLVED** | deploy `main@10361ce` pins `erp-enterprise-app@ebc4140` via PR #4 — `repo:erp-app-pin` passes | — |
| G3 | **kernel Python deps unpinned** | `pyproject.toml` declares ranges only (`fastapi>=0.115,<1`, …); no lockfile → `pip` resolves at install time, bytes differ run to run | add a lock (`uv.lock`/`requirements.txt` pin) — A7b release-manifest item |
| G4 | **product config is local state** | `config.yaml` + `extensions_config.json` are gitignored by design; the *measured* config is recorded in `GP01_REEVAL.md` but cannot be materialized by a script | A7a-9/A7b: capture the alpha host's config as an evidence artifact (A7a R13) |
| G5 | **product images are self-built** | no published digests; `make up` builds from source — `uv.lock`/`pnpm-lock` pin language deps, but base images + apt layers drift; arch/toolchain differences remain | publish tagged images to a registry, or pin base images by digest in the Dockerfiles — A7b |
| G6 | **hosted-side versions** | verified on Docker 29.7.2/Compose v2, Ubuntu, amd64; other daemon versions and arm64 hosts are untested (aio-sandbox arm64 boot unverified per INFRA_EVAL §3) | run the script on the actual alpha host; record its `preflight` row |
| G7 | **box-local model CLIs** | `ollama`/`codex`/`codex-pool`/`agy` installs and credentials are per-box, not snapshotted — model evidence in `MODEL_QUALIFICATION.md` can't be auto-replayed | A7a-6 measures providers on the real host; this script stays model-free |
| G8 | **secrets are per-site by design** | tenant keys, `EWCP_SEAL_KEY`, ERP `api_key`/`api_secret` are generated (`seed_dev.py` writes `secrets/ewcp-agent.env`); script uses throwaway values | none needed — reproduction means *new* secrets each run |
| G9 | **floating tags vs digests** | `nginx:alpine` et al. can move; the table pins the 2026-10-10 digest, but `.env`/compose still resolve by tag | set `*_IMAGE=name@sha256:…` in `.env` (compose accepts digest refs) when immutability is required |
| G10 | ~~held-PR surface~~ **RESOLVED** | merge wave landed: product #55/#63/#61/#46/#62 + kernel #127/#135/#136 — the Alpha stack is now on the pinned tips | — |
| G11 | ~~**real Alpha backup ≠ the drill's coverage**~~ **LARGELY RESOLVED** | `scripts/backup_alpha.sh` (sibling drill, measured 18/18 on 2026-10-10) covers the rest of the surface: ERPNext MariaDB dump + `sites/` files, product home (deerflow.db + `users/` workspaces), non-secret config, restore into clean dirs/volumes. Remaining holes: `extensions_config.json` capture, seal *rotation* on restore (different `SEAL_KEY` fails `seal_ok` by design — unchanged), per-site ops runbook for the real host. **Secrets are deliberately NOT in any backup** — ERP db password + `encryption_key` regenerate at restore, scoped creds re-seed, `EWCP_SEAL_KEY` re-supplied via env | real-host runbook + `extensions_config.json` capture — A7b |
| G12 | **Frappe `encryption_key` auto-heal race (found 2026-10-10)** | `frappe.utils.password.get_encryption_key` regenerates+writes a new key when `site_config.json` lacks one; `_sync_installed_apps_to_site_config` rewrites that file on every `frappe.init` (filelock on write, not read) → a concurrent worker first-init can read mid-write → next Password decrypt heals a *new* key → all `__Auth` ciphertext (incl. `User.api_secret`) undecryptable → deterministic 401s after earlier checks passed. Observed live during release verification | mitigation in-script: `g1:creds` reseed gate; ordering fix (create-site/seed → backend `depends_on`, or warm init before workers) belongs in the deploy repo; upstream read-path filelock is the root fix |

## 4. Evidence lineage (what this pin set claims)

- G1′ recipe + scoped-permission checks: `erp-platform-deploy/docs/G1_LOCAL_SMOKE.md` (measured 2026-10-09).
- A4a read contract on G1′: `docs/A4A_E2E_EVIDENCE.md` + erp-app `docs/A4A_RUNTIME_EVIDENCE.md` (RELEASE_EVIDENCE E4).
- A4b invoke lane: `docs/A4B_HYBRID_EVIDENCE.md` (E5).
- A5b write path: `docs/A5B_E2E_EVIDENCE.md` on main since #127 merged (G1).
- Bundle ledger: `docs/program/RELEASE_EVIDENCE.md` — every row is a tested SHA-pair; this doc pins the candidate set, it does **not** mint a tested bundle (that is A7a-1's re-baseline job).
