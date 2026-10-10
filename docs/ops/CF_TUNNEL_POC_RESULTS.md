# CF Tunnel PoC — measured results (WP-A7a-7, execution record)

**Date:** 2026-10-10 (UTC) · **Executor:** Devin session
`devin-775e30388c0b43c5bc1712dcb1debee0` · **Runbook:** `CF_TUNNEL_POC.md` @ `030e004`

**Status:** `BLOCKED-ON-FOUNDER` — everything verifiable without the
Cloudflare dashboard is measured below; the public side (hostname bind,
Access policy, tunnel-lane SSE cells) waits on founder dashboard steps in
§4. The zone blocker in §2.3 must be cleared **before** any public-hostname
step can work.

## 0. Measured SHAs / versions

| Component | Version / SHA |
|---|---|
| kernel repo (`enterprise-work-control-plane`) | `030e00429d52fd348c68b1c021e81b9cf3b53983` (main, post-#140) |
| product repo (`ewcp-product`) | `fb9838c9b8c88f6695a6957b17d7307e60d4660a` (`product/vnext`, post-#65) |
| cloudflared | `2026.10.0` (official amd64 .deb) |
| nginx | `1.18.0` (Ubuntu package, `docker/nginx/nginx.local.conf`) |
| Kernel API | `EWCP_REQUIRE_AUTH=1`, `EWCP_TENANT_KEYS='ewcp-demo-7f3a:demo'`, `EWCP_SEAL_KEY` set, `EWCP_AUTO_ACCEPT_VERIFIED` unset (=OFF, Q8) |
| Tunnel | name `ewcp`, id `071e6a91-b773-4d62-b441-ff3503c58628`, remotely-managed (dashboard config) |

## 1. Stack boot — measured

| Check | Result | Verdict |
|---|---|---|
| Kernel `GET :8080/workruns` no key | `401` | PASS (keyed, sealed, loopback) |
| Kernel `GET :8080/workruns` `X-Ewcp-Api-Key` | `200` | PASS |
| Gateway `GET :8001/api/ewcp/_status` no cookie | `401 "not_authenticated"` | PASS (auth-on; `DEER_FLOW_AUTH_DISABLED` unset) |
| Same on `/api/threads`, `/api/v1/auth/users` | `401` each | PASS |
| Gateway `GET /api/ewcp/_status` w/ session | `kernel_configured:true, api_key_configured:true, client_started:true, egress.default_mode:local_only` | PASS (kernel wired over HTTP, Option A+) |
| nginx `GET localhost:2026/` | `200` | PASS |
| nginx `GET :2026/api/ewcp/_status` no cookie | `401` | PASS (auth propagates through proxy) |
| nginx `GET :2026/login` | `200` | PASS |
| Admin provisioned | `POST /api/v1/auth/initialize` → `system_role:admin` for operator email | PASS |

Boot recipe (all services host-native, kernel/gateway/frontend on
`127.0.0.1`, nginx `:2026` the only entry):

```bash
# kernel :8080 — keyed + sealed, loopback only
cd enterprise-work-control-plane
EWCP_REQUIRE_AUTH=1 EWCP_TENANT_KEYS='ewcp-demo-7f3a:demo' \
EWCP_SEAL_KEY=<hex> .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8080

# gateway :8001 — auth-on (NO DEER_FLOW_AUTH_DISABLED), kernel via HTTP env
cd ewcp-product/backend
EWCP_KERNEL_URL=http://127.0.0.1:8080 EWCP_KERNEL_API_KEY=ewcp-demo-7f3a \
PYTHONPATH=.:/home/ubuntu/ewcp-alpha \
.venv/bin/uvicorn app.gateway.app:app --host 127.0.0.1 --port 8001

# frontend :3000 + nginx :2026 (docker/nginx/nginx.local.conf)
cd ewcp-product/frontend && pnpm dev
nginx -g 'daemon off;' -c $PWD/../docker/nginx/nginx.local.conf -p $PWD/..
```

Setup notes (evidence-grade, for the runbook):

- On `product/vnext` the extension is `ewcp-core` (`package ewcp-core`,
  entry `ewcp_core:install`) — renamed from `ewcp-packs`. A stale
  `config.yaml` `plugins:` block still reading `ewcp_packs` boots without
  the extension routers; fix the block to `ewcp_core` and
  `uv pip install -e backend/extensions/ewcp-core`.
- Gateway login route `POST /api/v1/auth/login/local` takes
  **form-encoded** `username`/`password` (OAuth2PasswordRequestForm), not
  JSON.
- Cookie jars are host-spelled: a cookie set against `127.0.0.1:8001` is
  not sent to `localhost:2026`; log in through the same host the probes
  use. nginx also 301-canonicalizes `127.0.0.1` → `localhost`.

## 2. Tunnel connector — measured

| Check | Result | Verdict |
|---|---|---|
| `cloudflared tunnel run` via `TUNNEL_TOKEN` env (org secret, never written to files/commits) | `Starting tunnel tunnelID=071e6a91-…` | PASS |
| Registrations | `Registered tunnel connection` ×4 — connIndex 0–3, `protocol=quic`, locations `pdx03, sea10, pdx02, sea01` | PASS |
| Self-diagnostics | DNS resolution + UDP(QUIC) + TCP connectivity to `region{1,2}.v2.argotunnel.com` all `PASS` | PASS |
| UDP buffer warning | `receive buffer 208→416 kiB (wanted 7168)` — quic-go perf note, non-fatal | noted |

**Footgun found (fix in runbook):** `cloudflared` dumps its environment at
startup and masks only `TUNNEL_TOKEN` (`*****`). A `CLOUDFLARE_TUNNEL_TOKEN`
env var is logged **in plaintext**. Any launch recipe must scrub that var
from the child env: `env -u CLOUDFLARE_TUNNEL_TOKEN TUNNEL_TOKEN=…
cloudflared tunnel run` — never rely on the injected name. (This session's
log was scrubbed after the fact.)

## 3. Zone / DNS — measured

| Check | Result | Verdict |
|---|---|---|
| `dig hoangtien07.me NS` | `dns1.registrar-servers.com`, `dns2.registrar-servers.com` (Namecheap) | **zone is NOT on Cloudflare** |
| `dig hoangtien07.me A` | `185.199.109.153` (GitHub Pages range) | apex serves GitHub Pages, grey-cloud style |
| `dig ewcp.hoangtien07.me` | NXDOMAIN | no public hostname bound yet |
| `curl https://ewcp.hoangtien07.me` | unreachable | expected until §4 steps land |

**Consequence:** a Cloudflare Tunnel public hostname can only bind a domain
whose zone is active on Cloudflare. `hoangtien07.me` is currently on
Namecheap DNS. Until the zone is delegated to Cloudflare NS, the
"Public Hostname" tab cannot produce a resolvable `ewcp.hoangtien07.me`.
This is a hard prerequisite, not an optional step. Delegating the zone
does not force the apex through the CF proxy: the existing GitHub Pages A
records can be recreated as **DNS-only (grey cloud)** entries so the root
domain keeps working exactly as today (founder requirement: root stays for
other uses).

## 4. Founder dashboard steps (exact)

No `CF_API_TOKEN`/`CF_ACCOUNT_ID` in the secret store → API path
unavailable; these are click-by-click. ~15 min + DNS propagation.

**Step A — put the zone on Cloudflare (prerequisite, blocks everything):**

1. dash.cloudflare.com → **Add site** → `hoangtien07.me` → Free → CF
   shows two assigned nameservers (e.g. `x.ns.cloudflare.com`).
2. **Before switching NS**, record the zone's current records (Namecheap →
   Domain List → `hoangtien07.me` → Advanced DNS): the GitHub Pages A
   records (185.199.108/109/110/111.153), any CNAME/MX/TXT. Recreate them
   in CF DNS → **DNS only (grey cloud)** for all entries.
3. Namecheap → Domain List → `hoangtien07.me` → **Nameservers: Custom DNS**
   → paste the two CF NS → save.
4. Wait for the CF zone to show **Active** (dashboard badge + email;
   typically minutes–hours). Apex keeps serving GitHub Pages throughout
   (grey-cloud records are transparent).

**Step B — public hostname on tunnel `ewcp`:**

5. Zero Trust → **Networks → Tunnels → ewcp → Public Hostname** tab →
   *Add a public hostname*: Subdomain `ewcp`, Domain `hoangtien07.me`,
   Service `HTTP`, URL `localhost:2026`. Save. CF creates the
   `ewcp.hoangtien07.me` CNAME → `071e6a91-….cfargotunnel.com`
   automatically.
   - Only `:2026` is published. Do **not** add hostnames for `:8001` or
     `:8080` — kernel stays internal (founder decision + runbook §0).
   - After zone activation, `curl -sI https://ewcp.hoangtien07.me` should
     already return `302` to the Access login or the app response —
     proves edge+route+connector before Access exists.

**Step C — Access application (Q9: 1 operator, OTP):**

6. Zero Trust → **Access → Applications → Add an application → Self-hosted**:
   - Name `ewcp-pane`; session duration default.
   - Application domain: `ewcp.hoangtien07.me` (no path — covers whole host).
   - Policy `Allow` → Include rule **Emails** = `hoangtienpham07@gmail.com`.
   - Login methods: **One-time PIN** (default).
7. Second application for the public-by-design verify surface (Q6):
   - Name `ewcp-verify-public`.
   - Application domains (add each): `ewcp.hoangtien07.me/verify`,
     `ewcp.hoangtien07.me/api/ewcp/verify`, `ewcp.hoangtien07.me/_next`.
   - Policy `Bypass` → Include **Everyone**.
   - Cloudflare evaluates the most specific application first
     [vendor claim — CF Access path matching]; the `/_next` entry exists
     because the verify page's static assets must also load anonymously
     or the public page renders broken. [suy luận: covering `_next`
     statics is safe — they contain no user data]

**Step D — service token for scripted probes (optional but needed for
tunnel-lane curl measurement):**

8. Access → **Service auth → Add service token** → name `poc-probe` ���
   copy Client ID + Secret into the two open secret requests
   (`CF_ACCESS_CLIENT_ID`, `CF_ACCESS_CLIENT_SECRET`). Browsers still use
   OTP; the token is only for measurement `curl`s.

## 5. SSE buffering probe — status of the measurement

The transport question (runbook §3): does the CF edge batch a GET SSE
stream until close (#1449-class) or pass frames incrementally?

**Measured — direct loopback baseline** (`GET :2026/api/threads/{t}/runs/{r}/join`):

- Run: `assistant_id=lead_agent`, context `model_name=transport-probe-fake`
  (local pacing model — see §6; no external LLM used per task constraint).
- Frame log `direct4.txt` (raw, kept on the measurement box): metadata +
  4 `values` events at `10:03:15.15`; `: heartbeat` comment frames at
  `10:03:30.16` and `10:03:45.16` (15s cadence); 3 `values` + `end` at
  `10:03:59.88`.
- Read: gateway emits heartbeat comments every 15s during quiet runs and
  boundary `values`/`end` bursts — a ≥30s run with frames at ~0s, +15s,
  +30s, +45s. On the direct lane delivery is **live/incremental** (no
  origin/nginx batching): `data:` bursts >40s apart + two mid-run
  heartbeats.
- This is the reference signature: if the tunnel lane shows heartbeats
  arriving at the same offsets it is PASS; if all 39 lines land in one
  burst at stream close it is FAIL (#1449 signature) → mitigation ladder.

**Pending — tunnel lanes (need §4 steps B+D):**

| Cell | Status |
|---|---|
| `GET https://ewcp.hoangtien07.me/.../join` timestamped capture | blocked on hostname bind + service token |
| `POST .../stream` timestamped capture | same |
| Response-header dump (`cf-ray`, `content-type`, `content-encoding`) | same |
| OTP login in browser (operator) | founder — needs mailbox |
| GO / CONDITIONAL GO / NO-GO verdict | withheld until tunnel cells are measured — the doc's own gate |

Scripted probe recipe (once §4 lands; session cookies are host-spelled so
log in through the public URL first or reuse the service-token headers for
every request):

```bash
CF_HEADERS=(-H "CF-Access-Client-Id: $CF_ACCESS_CLIENT_ID" -H "CF-Access-Client-Secret: $CF_ACCESS_CLIENT_SECRET")
# + app session: POST /api/v1/auth/login/local (form username/password)
#   through https://ewcp.hoangtien07.me with those headers -> cookie jar
# then the runbook §3.2 ts_capture on the three lanes, run concurrently.
```

## 6. Notes on the probe model (evidence honesty)

- `transport-probe-fake` = `SlowFakeChatModel` (`langchain_core`
  `GenericFakeChatModel` subclass) living at `/home/ubuntu/ewcp-alpha/
  ewcp_probe_models.py`, injected via gateway `PYTHONPATH` +
  `config.yaml` `models:` entry (gitignored). It emits ~370 token
  callbacks over ~44s through the real model-callback channel — the same
  wire path a real provider model uses — so the SSE transport measurement
  is faithful while using no paid/external LLM (task constraint).
- The EWCP egress policy **denied the first attempt** (endpoint
  unprovable → fail-closed) — the gate works as designed. The model
  declares `base_url=http://127.0.0.1:11434`, which `_is_local_host`
  proves local under `local_only` — the policy was satisfied, not
  weakened.
- `bind_tools` needed a passthrough override: `BaseChatModel.bind_tools`
  raises `NotImplementedError`; the fake never emits tool calls.

## 7. Residency-honesty sentence (verbatim, required by runbook §6)

*Cloudflare edge decrypts L7 plaintext — "data-at-rest on-prem" holds;
"data never leaves our infra" does not.*

## 8. Open items → owner

| Item | Owner |
|---|---|
| Zone delegation to Cloudflare NS (§4 Step A) — blocks everything public | founder |
| Public hostname `ewcp` → `localhost:2026` (Step B) | founder |
| Access app + OTP email policy + public-verify bypass app (Step C) | founder |
| `poc-probe` service token → secrets (Step D) | founder |
| OTP browser login on `ewcp.hoangtien07.me` | founder |
| Tunnel-lane SSE cells + header dump + verdict row | Devin (this session or follow-up, once B+D land) |
| Keep connector + stack running on this box until then | Devin |
