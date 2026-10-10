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
| Kernel | `hoangtien07/enterprise-work-control-plane` | `main` | `71aa18599dc352e40873e4b2f758cca339a61e22` | main tip 2026-10-10 (includes #129 actor contract, #133 reservation leak fix, #134 A7a plan) |
| Product | `hoangtien07/ewcp-product` | `product/vnext` | `5a79e31d9b1525472228bb267a73b4100a738361` | vnext tip (`2.2.0-dev`; includes #54 F2 flag, #57 uploads, #59 GP-01 cost fixes) |
| Deploy | `hoangtien07/erp-platform-deploy` | `main` | `df7cdf866e4931e92eb461c316bd1051af0d2201` | main tip (G1′ recipe + seed + INFRA_EVAL) |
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
| `g1` | `docker compose up`, `/api/method/ping` ≤10 min, `secrets/ewcp-agent.env` from seed, then the G1′ recipe: scoped customer list = exactly 1 (`EWCP Dev Customer A1`), B1 doc → 403, guest list → 403, posted Sales Invoice visible | all 6 checks |
| `kernel` | `pip install -e .` in a fresh venv, **deny-boot** (`REQUIRE_AUTH` w/o `SEAL_KEY` must refuse), keyed+sealed boot, anon → 401, bad key → 401, key → `/outcomes` ≥1 pack, `/verify/deadbeef` → 404, `POST /outcomes/erp_write_po/run` → 404 (pack absent on main) | all 8 checks; `--pytest` adds the full suite |

Output: a markdown checklist `verify-report-<ts>.md` ending with one
verdict line — `RELEASE VERIFICATION: PASS (N/N)` only when **every**
check ran and passed; `PARTIAL` when any check was skipped (the skipped
check names are listed, so a SKIP-heavy run can never print PASS);
`FAIL` naming the failed checks. Exit 1 iff any FAIL. SKIP means *not
measured* (missing `.env`, uninspectable image, `--pytest` not passed)
and is never counted as a pass.

Expected clean run today: **all PASS except one known FAIL —
`repo:erp-app-pin`** (gap G2 below). That FAIL is the point of the check:
the deploy pin is stale against the verified bridge.

## 3. What CANNOT be reproduced today (the honest gaps)

| # | Gap | Why it isn't reproducible | What closes it |
|---|---|---|---|
| G1 | **A5b governed-write E2E** | evidence lives on held kernel PR #127 (`devin/1791555494-a5b-w2`); `erp_write_po` doesn't exist on `main` → script asserts 404, not a write | founder dispositions #127; then the write matrix from `docs/A5B_E2E_EVIDENCE.md` becomes a new script phase |
| G2 | **deploy submodule pin is stale** | `erp-platform-deploy` pins `erp-enterprise-app@36e40f5`; verified bridge code is `ebc4140` (write path + oracle normalization) | bump the submodule in deploy main (one PR); until then the script FAILs `repo:erp-app-pin` and `vendor/` needs `git checkout ebc4140` by hand |
| G3 | **kernel Python deps unpinned** | `pyproject.toml` declares ranges only (`fastapi>=0.115,<1`, …); no lockfile → `pip` resolves at install time, bytes differ run to run | add a lock (`uv.lock`/`requirements.txt` pin) — A7b release-manifest item |
| G4 | **product config is local state** | `config.yaml` + `extensions_config.json` are gitignored by design; the *measured* config is recorded in `GP01_REEVAL.md` but cannot be materialized by a script | A7a-9/A7b: capture the alpha host's config as an evidence artifact (A7a R13) |
| G5 | **product images are self-built** | no published digests; `make up` builds from source — `uv.lock`/`pnpm-lock` pin language deps, but base images + apt layers drift; arch/toolchain differences remain | publish tagged images to a registry, or pin base images by digest in the Dockerfiles — A7b |
| G6 | **hosted-side versions** | verified on Docker 29.7.2/Compose v2, Ubuntu, amd64; other daemon versions and arm64 hosts are untested (aio-sandbox arm64 boot unverified per INFRA_EVAL §3) | run the script on the actual alpha host; record its `preflight` row |
| G7 | **box-local model CLIs** | `ollama`/`codex`/`codex-pool`/`agy` installs and credentials are per-box, not snapshotted — model evidence in `MODEL_QUALIFICATION.md` can't be auto-replayed | A7a-6 measures providers on the real host; this script stays model-free |
| G8 | **secrets are per-site by design** | tenant keys, `EWCP_SEAL_KEY`, ERP `api_key`/`api_secret` are generated (`seed_dev.py` writes `secrets/ewcp-agent.env`); script uses throwaway values | none needed — reproduction means *new* secrets each run |
| G9 | **floating tags vs digests** | `nginx:alpine` et al. can move; the table pins the 2026-10-10 digest, but `.env`/compose still resolve by tag | set `*_IMAGE=name@sha256:…` in `.env` (compose accepts digest refs) when immutability is required |
| G10 | **held-PR surface** | product #46 (actor mint) + #55 (egress fix) unmerged; the *Alpha* stack in the plan is defined post-merge — today's main-line can't run the auth-on multi-user flow | A7a-1 re-baseline after founder dispositions |

## 4. Evidence lineage (what this pin set claims)

- G1′ recipe + scoped-permission checks: `erp-platform-deploy/docs/G1_LOCAL_SMOKE.md` (measured 2026-10-09).
- A4a read contract on G1′: `docs/A4A_E2E_EVIDENCE.md` + erp-app `docs/A4A_RUNTIME_EVIDENCE.md` (RELEASE_EVIDENCE E4).
- A4b invoke lane: `docs/A4B_HYBRID_EVIDENCE.md` (E5).
- A5b write path: `docs/A5B_E2E_EVIDENCE.md` **on branch `devin/1791555494-a5b-w2`** (held PR #127 — not on main; G1).
- Bundle ledger: `docs/program/RELEASE_EVIDENCE.md` — every row is a tested SHA-pair; this doc pins the candidate set, it does **not** mint a tested bundle (that is A7a-1's re-baseline job).
