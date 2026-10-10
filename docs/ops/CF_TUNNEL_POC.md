# CF Tunnel PoC runbook — WP-A7a-7 (INFRA gate)

**Status:** READY-TO-RUN (docs only — nothing executed yet).
**Source spec:** `erp-platform-deploy/docs/INFRA_EVAL.md` §7 ("READY, chưa
thực thi") — this runbook turns that spec into executable steps plus the
measurement protocol the gate requires.
**Gate:** founder supplies **one domain** added to a Cloudflare Free zone
and **Zero Trust dashboard access**. Everything else is scripted here.
**Exit:** recorded evidence → GO / CONDITIONAL GO / NO-GO per §8.

Target layout (single docker host, per `INFRA_EVAL.md` §2):

| Hostname | Service | Reaches | Published? |
|---|---|---|---|
| `app.<domain>` | product nginx | `127.0.0.1:2026` | **yes** — the only browser entry (frontend + `/api/*` → gateway :8001) |
| `erp.<domain>` | ERPNext frontend (G1′ compose) | `127.0.0.1:8081` | **yes** — Desk UI + token API for ops |
| — | gateway :8001 | loopback only | **no** — already behind product nginx |
| — | kernel :8080 | loopback only | **no** — gateway calls it in-network; never publish |

`network_mode: host` is used so cloudflared reaches the loopback-published
services without cross-compose-network wiring. Linux docker host only —
fine for the alpha host (Ubuntu).

---

## 0. Founder inputs (placeholders — the only unscripted part)

```bash
# docs/ops/CF_TUNNEL_POC.md — fill at run time, keep values OUT of git
DOMAIN=<domain-on-a-cloudflare-free-zone>   # e.g. example.com
ALPHA_EMAILS='["u1@x.vn","u2@x.vn","u3@x.vn"]'   # 1–5 emails (A7a §8 Q9)
CLOUDFLARE_TUNNEL_TOKEN=<from dashboard>    # Networking → Tunnels → ewcp-alpha → Install
```

Manual dashboard steps (no CLI needed; ~10 min):

1. **Zone:** `domain` active on a Cloudflare **Free** plan, DNS proxied
   (orange cloud). Single-level subdomains only — `*.app.<domain>` would
   need Advanced Certificate (paid) per `INFRA_EVAL` §1.
2. **Tunnel:** Zero Trust → Networks → Tunnels → *Add a tunnel* →
   `cloudflared` → name `ewcp-alpha` → copy the **token** (remotely-managed
   tunnel: config lives in the dashboard, no `cert.json` in the repo).
3. **Published application routes** (on the tunnel's *Public Hostname* tab):

   | Public hostname | Service URL | Notes |
   |---|---|---|
   | `app.<domain>` | `http://localhost:2026` | product nginx |
   | `erp.<domain>` | `http://localhost:8081` | ERPNext — requires `HTTP_PORT=8081` in `.env` (avoids kernel :8080) |

   Do **not** publish :8001 or :8080.
4. **Access applications** (Zero Trust → Access → Applications → *Add*):

   | App | Type | Policy |
   |---|---|---|
   | `app.<domain>` | Self-hosted | `Allow` — `Emails` = the 1–5 roster; Login methods = **One-time PIN** (+ Google IdP optional) |
   | `erp.<domain>` | Self-hosted | same policy; **do NOT** bypass `/api/*` (kernel→ERP stays internal; external callers get a Service Token later) |

   Session duration: default. No WAF/Argo/Workers routes (eval §7f).
5. **Service token for scripted probes** (Access → Service auth → *Add*):
   name `poc-probe`; yields `CF-Access-Client-Id` + `CF-Access-Client-Secret`
   — used only for `curl` measurement (browsers still go through OTP).

## 1. cloudflared compose service

Add to `erp-platform-deploy/docker-compose.yml` (or a sibling
`docker-compose.tunnel.yml` — keep it separate so `docker compose up`
alone never starts it):

```yaml
services:
  cloudflared:
    image: cloudflare/cloudflared:2025.9.0@sha256:f9af3635e01536d28ca54186d3b945ed6ae494246e9b7045dedfa5a3747d4ccc
    network_mode: host            # reaches 127.0.0.1-published services
    restart: unless-stopped
    command: tunnel --no-autoupdate run
    environment:
      TUNNEL_TOKEN: ${CLOUDFLARE_TUNNEL_TOKEN:?set in .env — dashboard Networking > Tunnels > ewcp-alpha > Install}
```

(Digest measured 2026-10-10 via `docker buildx imagetools inspect`; see
`docs/ops/RELEASE_REPRO.md` for the full pinned set.)

`.env` additions (gitignored):

```bash
CLOUDFLARE_TUNNEL_TOKEN=<token>
HTTP_PORT=8081                    # moves ERPNext off kernel's :8080
SITE_NAME=erp.<domain>            # site dir name == public hostname (eval §2 caveat)
```

`SITE_NAME` rename: G1′ is throwaway — recreate the site rather than
`bench rename-site` (`docker compose down -v && docker compose up -d`
re-runs `create-site` + `seed` under the new name).

## 2. Boot order + liveness

```bash
# on the docker host
cd erp-platform-deploy && docker compose up -d            # G1′ ≈5–6 min warm
cd ../ewcp-product && make up                             # prod stack on :2026
<kernel uvicorn on :8080 — existing recipe, unchanged>
cd ../erp-platform-deploy && docker compose -f docker-compose.yml -f docker-compose.tunnel.yml up -d cloudflared

docker logs ewcp-erp-dev-cloudflared-1 2>&1 | grep -i "registered\|connected"
# expect: "Registered tunnel connection" ×4 (HA conns)
```

Liveness before measuring:

```bash
curl -sI https://app.$DOMAIN -o /dev/null -w '%{http_code}\n'   # 302/303 → Access login (proves edge+route)
curl -s https://app.$DOMAIN/api/method/ping 2>/dev/null | head -c 100  # via service-token headers below
```

For scripted calls through Access, attach the service token:

```bash
CF_HEADERS=(-H "CF-Access-Client-Id: $CF_ACCESS_ID" -H "CF-Access-Client-Secret: $CF_ACCESS_SECRET")
curl -s "${CF_HEADERS[@]}" -o /dev/null -w '%{http_code}\n' https://app.$DOMAIN/
# expect 200 — 302 means the app is still under an OTP-only policy (check Access app binding)
```

## 3. SSE buffering probe protocol — the one must-measure item

Risk (eval §1 + A7a R7): community reports show **GET SSE buffered** on
Quick Tunnels/proxied CF paths (`cloudflared` issues #1449/#1496/#199 —
`[community report]`, unverified on a *named* tunnel). The EWCP run-observer
`joinRunStream` (`frontend/src/ewcp/api.ts:466`) is exactly a GET SSE:

| Lane | Method + path | Role |
|---|---|---|
| join (what the UI uses) | `GET /api/threads/{tid}/runs/{rid}/join` | read-only observe (`apply_on_disconnect=False`) |
| stream-existing | `POST /api/threads/{tid}/runs/{rid}/stream` | join + optional action — the mitigation-b endpoint |
| create+stream | `POST /api/threads/{tid}/runs/stream` | launch + observe in one POST (POST SSE streams fine per #1449) |

### 3.1 Launch a ≥30 s streaming run

Any configured model works — the probe measures the transport, not the
model. Create a thread and a run (native lane, same call the chat UI makes):

```bash
T=$(curl -s "${CF_HEADERS[@]}" -X POST https://app.$DOMAIN/api/threads \
      -H 'content-type: application/json' -d '{}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["thread_id"])')

R=$(curl -s "${CF_HEADERS[@]}" -X POST https://app.$DOMAIN/api/threads/$T/runs \
      -H 'content-type: application/json' -d '{
        "assistant_id":"lead_agent",
        "input":{"messages":[{"role":"user","content":"Write a 500-word essay about delta rivers. Do not rush."}]},
        "config":{"recursion_limit":1000}}' \
      | python3 -c 'import sys,json;print(json.load(sys.stdin)["run_id"])')
```

### 3.2 Line-timestamped capture (the actual probe)

Run **concurrently**, three captures of the same run's stream — direct
loopback, tunnel GET-join, tunnel POST-stream:

```bash
# helper — stamps every SSE line as it ARRIVES; buffered delivery shows as a burst
ts_capture() { # $1=url $2=outfile ; +CF headers when $3=tunnel
  local hdr=(); [ "$3" = tunnel ] && hdr=("${CF_HEADERS[@]}")
  curl -NsS --no-buffer -H 'Accept: text/event-stream' "${hdr[@]}" "$1" \
  | while IFS= read -r line; do printf '%s\t%s\n' "$(date +%H:%M:%S.%N)" "$line"; done > "$2"
}

ts_capture http://127.0.0.1:2026/api/threads/$T/runs/$R/join   direct.txt  local
ts_capture https://app.$DOMAIN/api/threads/$T/runs/$R/join     get.txt     tunnel
ts_capture -XPOST https://app.$DOMAIN/api/threads/$T/runs/$R/stream post.txt tunnel
```

(`ts_capture` takes extra curl args — for POST: `curl -NsS -X POST ...`.)
Then summarize arrival structure:

```bash
awk -F'\t' 'NR>1{split($1,t,"."); cmd="date +%s%3N -d "$1; cmd|getline ms; close(cmd);
  if(prev) print $1, "dt="(ms-prev)"ms", substr($0,index($0,$2),60); prev=ms}' direct.txt | head -40
```

Simpler alternative if `moreutils` is installed: `curl -NsS … | ts '%H:%M:%S.%.N'`.

Also capture response headers once (path diagnosis):

```bash
curl -sD- -o /dev/null "${CF_HEADERS[@]}" -H 'Accept: text/event-stream' \
  https://app.$DOMAIN/api/threads/$T/runs/$R/join
# record: cf-ray, cf-cache-status, content-type (must be text/event-stream),
# content-encoding (gzip/br on an SSE body is a buffering smell)
```

### 3.3 Pass / fail criteria (per `INFRA_EVAL` §7e + A7a R7)

| Check | PASS | FAIL (= buffered) |
|---|---|---|
| First-event latency | tunnel first `data:` within **500 ms** of direct | delta >500 ms, or first event only when stream closes |
| Incremental delivery | ≥2 `data:` bursts ≥5 s apart during a ≥30 s run (token/checkpoint-level streaming visible) | all frames in one burst at run end |
| POST-vs-GET differential | both lanes stream | GET batched but POST streams → the #1449 signature → mitigation (b) |
| Headers | `content-type: text/event-stream`, no `content-encoding` on the SSE body | edge compresses/batches the stream |

### 3.4 Mitigation ladder (apply only if 3.3 FAILs, in order)

1. **Origin buffering hints** — product nginx already leaves SSE
   uncompressed; add `X-Accel-Buffering: no` + `proxy_buffering off` on the
   `runs/…/join|stream` routes, re-run §3.2. (Cheap, keeps GET join.)
2. **POST join** — re-point `join_url` consumption to
   `POST …/runs/{rid}/stream` (observation-only; the route already exists,
   `run_launcher.py:75`). If POST streams while GET buffers → confirmed
   #1449-class; ship the POST lane.
3. **WebSocket fallback** — not implemented today; only ladder step that is
   a code change. Record as engineering estimate, do not build inside PoC.
4. **Plan-B access path** — Tailscale free tailnet for the 1–5 alpha users
   (eval §6). Domain stays; tunnel goes to "public/demo-only" role.

## 4. ERPNext hostname check

```bash
# Desk login via OTP (manual — proves Access+site resolution in a browser)
https://erp.$DOMAIN/           → Access OTP → ERPNext Desk login

# socketio (Frappe realtime) — expect an EIO sid, not 502/timeout
curl -s "${CF_HEADERS[@]}" "https://erp.$DOMAIN/socket.io/?EIO=4&transport=polling" | head -c 120

# token API as the service principal (same call kernel makes, but external)
source secrets/ewcp-agent.env
curl -s -H "Authorization: token $ERPNEXT_API_KEY:$ERPNEXT_API_SECRET" \
     "${CF_HEADERS[@]}" "https://erp.$DOMAIN/api/resource/Company?limit_page_length=10"
# expect: only "EWCP Dev Company A" (User Permission scoping intact through tunnel)

# one real Desk POST through the browser (CSRF/Origin check — eval §2 caveat)
# e.g. create a ToDo; FAIL here → host-mismatch residue, document it
```

## 5. Baselines to record while up

```bash
docker stats --no-stream > docker-stats-baseline.txt
docker ps --format '{{.Names}}\t{{.Status}}\t{{.Image}}' >> docker-stats-baseline.txt
```

- Access login attempts (manual count): OTP successes / attempts for each
  of the 1–5 emails — record rate.
- Note sandbox container pairs (`deer-flow-sandbox-*` + netproxy) — one per
  (user, thread) per A7a R11; baseline RAM now informs the 5-user ceiling.

## 6. Evidence bundle for the go/no-go record

Append to `INFRA_EVAL.md` §7 (or link a `CF_TUNNEL_POC_EVIDENCE.md`):

1. `direct.txt` / `get.txt` / `post.txt` timestamped streams (§3.2) + the
   delta math table.
2. Response-header dump (`cf-ray`, `content-type`, `content-encoding`).
3. `docker-stats-baseline.txt`.
4. OTP login count (n/n per email) + one Desk-POST result.
5. Service-token API call result on `erp.<domain>`.
6. Verdict line + residency-honesty sentence copied **verbatim**
   (eval §1 → A7a-9 checklist): *"Cloudflare edge decrypts L7 plaintext —
   'data-at-rest on-prem' holds; 'data never leaves our infra' does not."*

## 7. Rollback

```bash
docker compose -f docker-compose.yml -f docker-compose.tunnel.yml stop cloudflared
# dashboard: Networking → Tunnels → ewcp-alpha → Delete (DNS routes go with it)
# dashboard: Access → Applications → delete the two apps + Service token
# .env: remove CLOUDFLARE_TUNNEL_TOKEN; HTTP_PORT=8080; SITE_NAME=ewcp-dev.localhost
docker compose down -v && docker compose up -d   # G1′ back to loopback name
```

Verify `127.0.0.1:2026` / `:8080` answer locally again; nothing else changes
(kernel/gateway never moved).

## 8. Decision table

| Outcome | Meaning | Next |
|---|---|---|
| **GO** | §3.3 all-pass + Access OTP OK + ERP site resolves | record in `INFRA_EVAL` → A7a-7 evidence row |
| **CONDITIONAL GO** | GET buffered but mitigation (1) or (2) streams | record which lane ships; the workaround becomes the Alpha contract |
| **NO-GO** | POST also buffers / Access unusable / site can't resolve | Tailscale plan-B (§3.4-4) or stay loopback-only; INFRA gate stays red |
