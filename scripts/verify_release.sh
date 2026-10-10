#!/usr/bin/env bash
# verify_release.sh — Alpha-stack reproducibility check (WP-A7a independent
# item; see docs/ops/RELEASE_REPRO.md for what this does and cannot prove).
#
# Usage:
#   scripts/verify_release.sh [--workdir DIR] [--pytest] [--only PHASES]
#
# Phases: preflight, repos, images, g1, kernel, backup   (default: all)
#   preflight — record tool versions; assert docker-compose v2 + git + curl
#   repos     — clone/fetch the 4 repos under $WORKDIR, checkout pinned SHAs
#   images    — `imagetools inspect` remote digests vs the pinned table (no pull)
#   g1        — docker compose up on erp-platform-deploy + G1′ smoke checks
#   kernel    — venv + uvicorn boot + auth/verify smoke curls (+ --pytest)
#   backup    — seal a run, tar the store+work dirs, wipe a scratch copy,
#               restore, boot the kernel on it, assert /verify still seals
#
# Output: PASS/FAIL/SKIP checklist on stdout + a markdown report.
# Exit: 0 when nothing FAILED (SKIP is not a failure), 1 otherwise.

set -uo pipefail

WORKDIR="${WORKDIR:-$HOME/alpha-repro}"
ONLY="preflight,repos,images,g1,kernel,backup"
WITH_PYTEST=0
KERNEL_PORT=8091
BACKUP_PORT=8092
G1_WAIT_S=600

while [ $# -gt 0 ]; do
  case "$1" in
    --workdir) WORKDIR="$2"; shift 2 ;;
    --pytest)  WITH_PYTEST=1; shift ;;
    --only)    ONLY="$2"; shift 2 ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done
REPORT="${REPORT:-$WORKDIR/verify-report-$(date +%Y%m%d-%H%M%S).md}"

want() { case ",$ONLY," in *",$1,"*) return 0 ;; *) return 1 ;; esac; }

# --- pinned set (docs/ops/RELEASE_REPRO.md §1 — update together) ----------
KERNEL_REPO=https://github.com/hoangtien07/enterprise-work-control-plane.git
KERNEL_SHA=1705536437cdc77bd33fb76b7da6ac6c338ec99f          # main (post #137-#143)
KERNEL_REF=main
PRODUCT_REPO=https://github.com/hoangtien07/ewcp-product.git
PRODUCT_SHA=75a2b31fb3c382f429ac219d660ae997cad7b802        # product/vnext (post #65/#66)
PRODUCT_REF=product/vnext
DEPLOY_REPO=https://github.com/hoangtien07/erp-platform-deploy.git
DEPLOY_SHA=10361ce4b0ea94b52befe36132232c34a1a90c78         # main
DEPLOY_REF=main
ERPAPP_REPO=https://github.com/hoangtien07/erp-enterprise-app.git
ERPAPP_SHA=ebc414052ca9811862d08548cb8fdc1d6c0b12d5          # main (PRs #3+#4)

# image -> expected multi-arch index digest (measured 2026-10-10)
IMAGES='
mirror.gcr.io/frappe/erpnext:v16.50.0 sha256:ac5b4591e80b52d2e22f6f5cad5d5e7e300f9764dbfeb3f92d325e86baede08d
mirror.gcr.io/library/mariadb:11.8 sha256:6422478cb8e159f080fb1d8ccf65101e26fe51385787fde7d16c3b165a331f15
mirror.gcr.io/library/redis:7-alpine sha256:858f009f9709ce576febc734aa78b8f6d624b82571f9ddb6bda4377c833b3499
cloudflare/cloudflared:2025.9.0 sha256:f9af3635e01536d28ca54186d3b945ed6ae494246e9b7045dedfa5a3747d4ccc
nginx:alpine sha256:df221db836e1754089190208cee7eeda94f233197056426eda74a43ab1abeac2
enterprise-public-cn-beijing.cr.volces.com/vefaas-public/all-in-one-sandbox:1.11.0 sha256:6328d7fd2f0ff0b4c147c3d05b3df1ce331f4a482eb6e550ecd64ed1fcf906e7
'
# -------------------------------------------------------------------------

declare -a ROWS
note() { ROWS+=("| $1 | $2 | $3 |"); }
pass() { echo "PASS  $1 — $2"; note "$1" "PASS" "$2"; }
fail() { echo "FAIL  $1 — $2"; note "$1" "FAIL" "$2"; }
skip() { echo "SKIP  $1 — $2"; note "$1" "SKIP" "$2"; }

checkout_pin() { # name repo ref sha  -> clones/fetches, asserts HEAD==sha
  local name="$1" repo="$2" ref="$3" sha="$4"
  local dir="$WORKDIR/$name"
  if [ ! -d "$dir/.git" ]; then
    git clone --quiet "$repo" "$dir" 2>>"$WORKDIR/clone.log" || { fail "repo:$name" "clone failed"; return; }
  fi
  git -C "$dir" fetch --quiet origin "$ref" 2>>"$WORKDIR/clone.log"
  git -C "$dir" checkout --quiet "$sha" 2>>"$WORKDIR/clone.log" || { fail "repo:$name" "checkout $sha failed"; return; }
  local head; head=$(git -C "$dir" rev-parse HEAD)
  [ "$head" = "$sha" ] && pass "repo:$name" "HEAD=$sha" || fail "repo:$name" "HEAD=$head expected $sha"
}

mkdir -p "$WORKDIR"

if want preflight; then
  echo "== preflight =="
  for t in git curl python3 docker; do
    command -v "$t" >/dev/null && pass "tool:$t" "$($t --version 2>/dev/null | head -1)" \
      || fail "tool:$t" "missing"
  done
  docker compose version >/dev/null 2>&1 \
    && pass "tool:compose" "$(docker compose version --short 2>/dev/null)" \
    || fail "tool:compose" "docker compose v2 missing"
fi

if want repos; then
  echo "== repos =="
  checkout_pin enterprise-work-control-plane "$KERNEL_REPO" "$KERNEL_REF" "$KERNEL_SHA"
  checkout_pin ewcp-product "$PRODUCT_REPO" "$PRODUCT_REF" "$PRODUCT_SHA"
  checkout_pin erp-platform-deploy "$DEPLOY_REPO" "$DEPLOY_REF" "$DEPLOY_SHA"
  checkout_pin erp-enterprise-app "$ERPAPP_REPO" main "$ERPAPP_SHA"
  # submodule-pinned bridge SHA vs verified SHA — the honest gap:
  SUBSHA=$(git -C "$WORKDIR/erp-platform-deploy" ls-tree "$DEPLOY_SHA" vendor/erp-enterprise-app 2>/dev/null | awk '{print $3}')
  if [ "$SUBSHA" = "$ERPAPP_SHA" ]; then
    pass "repo:erp-app-pin" "deploy submodule == verified bridge"
  else
    fail "repo:erp-app-pin" "deploy pins $SUBSHA; verified write evidence ran on $ERPAPP_SHA (see RELEASE_REPRO gaps)"
  fi
fi

if want images; then
  echo "== images =="
  # `while` over a pipeline runs in a subshell — pass/fail/skip rows would be
  # lost from ROWS (and from the verdict). Herestring keeps it in-process.
  while read -r img digest; do
    [ -z "$img" ] && continue
    got=$(docker buildx imagetools inspect "$img" 2>/dev/null | awk '/^Digest:/{print $2; exit}')
    if [ -z "$got" ]; then skip "img:$img" "inspect failed (rate-limit/auth?) — not measured"; continue; fi
    [ "$got" = "$digest" ] && pass "img:$img" "$got" \
      || fail "img:$img" "got $got expected $digest — tag moved, re-pin required"
  done <<< "$IMAGES"
fi

if want g1; then
  echo "== g1 (erp-platform-deploy) =="
  D="$WORKDIR/erp-platform-deploy"
  if [ ! -f "$D/docker-compose.yml" ]; then
    skip "g1" "deploy repo not checked out (run --only repos first)"
  elif [ ! -f "$D/.env" ]; then
    skip "g1" "$D/.env missing — cp .env.example .env (secrets stay local)"
  else
    # vendor submodule is a bind-mounted source for the custom app — a
    # fresh clone carries no working tree for it; init before compose up.
    git -C "$D" submodule update --init vendor/erp-enterprise-app >>"$WORKDIR/g1-up.log" 2>&1 \
      || fail "g1:submodule" "submodule init failed — see $WORKDIR/g1-up.log"
    mkdir -p "$D/secrets"   # docker would create it root-owned; seed writes ewcp-agent.env there
    ( cd "$D" && docker compose up -d ) >"$WORKDIR/g1-up.log" 2>&1 \
      || fail "g1:up" "compose up failed — see $WORKDIR/g1-up.log"
    # wait for ping (site boot ≈5-6 min warm) then seeded credentials
    t0=$(date +%s); ok=""
    while [ $(( $(date +%s) - t0 )) -lt "$G1_WAIT_S" ]; do
      curl -sf http://localhost:8080/api/method/ping >/dev/null 2>&1 && { ok=1; break; }
      sleep 10
    done
    [ -n "$ok" ] && pass "g1:ping" "/api/method/ping → pong" || fail "g1:ping" "no pong within ${G1_WAIT_S}s"
    t0=$(date +%s)
    while [ ! -f "$D/secrets/ewcp-agent.env" ] && [ $(( $(date +%s) - t0 )) -lt 180 ]; do sleep 5; done
    if [ ! -f "$D/secrets/ewcp-agent.env" ]; then
      fail "g1:seed" "secrets/ewcp-agent.env never appeared"
    else
      # Credential stability gate. api_secret sits in `__Auth` Fernet-
      # encrypted under the site encryption_key; any process whose
      # frappe.init reads site_config.json mid-write auto-heals a NEW key
      # (frappe.utils.password.get_encryption_key) and kills the seeded
      # secret — observed live 2026-10-10 as deterministic authed 401s
      # ("Failed to decrypt ... api_secret") after earlier checks passed.
      # seed_dev.py is idempotent and regenerates creds under the live
      # key, so `docker compose up -d` (which re-runs one-shot seed) is
      # the remediation; verify before trusting the creds below.
      B=http://localhost:8080; creds_ok=0; reruns=0
      for attempt in 1 2 3 4; do
        # shellcheck disable=SC1091
        . "$D/secrets/ewcp-agent.env"
        A="Authorization: token $ERPNEXT_API_KEY:$ERPNEXT_API_SECRET"
        code=$(curl -s -o /dev/null -w '%{http_code}' -H "$A" \
          "$B/api/resource/Customer?limit_page_length=1")
        [ "$code" = "200" ] && { creds_ok=1; break; }
        [ "$attempt" -ge 4 ] && break
        m0=$(stat -c %Y "$D/secrets/ewcp-agent.env" 2>/dev/null || echo 0)
        ( cd "$D" && docker compose up -d ) >>"$WORKDIR/g1-up.log" 2>&1
        reruns=$((reruns+1))
        t0=$(date +%s)
        while [ $(( $(date +%s) - t0 )) -lt 120 ]; do
          [ -f "$D/secrets/ewcp-agent.env" ] && \
            [ "$(stat -c %Y "$D/secrets/ewcp-agent.env" 2>/dev/null || echo 0)" -gt "$m0" ] && break
          sleep 5
        done
      done
      if [ "$creds_ok" = 1 ]; then
        pass "g1:creds" "token auth stable (reseed reruns: $reruns)"
      else
        fail "g1:creds" "token auth still failing after $reruns reseed(s) — site encryption_key instability"
      fi
      n=$(curl -s -H "$A" "$B/api/resource/Customer?limit_page_length=5" | python3 -c 'import sys,json;print(len(json.load(sys.stdin).get("data",[])))' 2>/dev/null)
      [ "$n" = "1" ] && pass "g1:up-scope" "scoped user sees exactly 1 customer" || fail "g1:up-scope" "customer rows=$n expected 1"
      code=$(curl -s -o /dev/null -w '%{http_code}' -H "$A" "$B/api/resource/Customer/EWCP%20Dev%20Customer%20B1")
      [ "$code" = "403" ] && pass "g1:deny" "B1 → 403" || fail "g1:deny" "B1 → $code expected 403"
      code=$(curl -s -o /dev/null -w '%{http_code}' "$B/api/resource/Customer")
      [ "$code" = "403" ] && pass "g1:guest" "guest → 403" || fail "g1:guest" "guest → $code expected 403"
      inv=$(curl -s -H "$A" "$B/api/v2/document/Sales%20Invoice?limit=1" | python3 -c 'import sys,json;d=json.load(sys.stdin).get("data",[]);print(d[0]["name"] if d else "")' 2>/dev/null)
      [ -n "$inv" ] && pass "g1:invoice" "posted SI visible: $inv" || fail "g1:invoice" "no Sales Invoice row"
    fi
  fi
fi

if want kernel; then
  echo "== kernel =="
  K="$WORKDIR/enterprise-work-control-plane"
  if [ ! -d "$K/src/ewcp" ]; then
    skip "kernel" "kernel repo not checked out (run --only repos first)"
  else
    V="$K/.venv-verify"
    [ -x "$V/bin/python" ] || python3 -m venv "$V"
    "$V/bin/pip" -q install -e "$K" pytest >>"$WORKDIR/kernel-install.log" 2>&1 \
      && pass "kernel:install" "pip install -e . + pytest" \
      || fail "kernel:install" "see $WORKDIR/kernel-install.log (unpinned deps resolve at install time)"
    # refuse-boot check: REQUIRE_AUTH without SEAL_KEY must not boot
    ( cd "$K" && EWCP_REQUIRE_AUTH=1 EWCP_TENANT_KEYS='k1:tenant-a' \
        EWCP_STORE_DIR="$WORKDIR/kvar-deny" EWCP_WORK_DIR="$WORKDIR/kwork-deny" \
        exec "$V/bin/uvicorn" app.main:app --port "$KERNEL_PORT" ) \
        >>"$WORKDIR/kernel-boot-deny.log" 2>&1 &
    BPID=$!
    sleep 6; denied=1
    if kill -0 $BPID 2>/dev/null; then
      sleep 4  # allow slow imports
      if kill -0 $BPID 2>/dev/null && curl -sf -o /dev/null "http://127.0.0.1:$KERNEL_PORT/outcomes"; then
        denied=0
      fi
      kill $BPID 2>/dev/null
    fi
    [ "$denied" = 1 ] && pass "kernel:seal-gate" "refused boot without EWCP_SEAL_KEY" \
      || fail "kernel:seal-gate" "served /outcomes without SEAL_KEY"
    # real boot: keyed + sealed
    ( cd "$K" && EWCP_REQUIRE_AUTH=1 EWCP_TENANT_KEYS='k1:tenant-a' \
      EWCP_SEAL_KEY=verify-seal-key EWCP_SEAL_KEY_ID=kverify \
      EWCP_STORE_DIR="$WORKDIR/kvar" EWCP_WORK_DIR="$WORKDIR/kwork" \
      exec "$V/bin/uvicorn" app.main:app --port "$KERNEL_PORT" ) \
      >>"$WORKDIR/kernel-boot.log" 2>&1 &
    KPID=$!; t0=$(date +%s); up=""
    while [ $(( $(date +%s) - t0 )) -lt 30 ]; do
      curl -sf "http://127.0.0.1:$KERNEL_PORT/outcomes" -H 'X-Ewcp-Api-Key: k1' >/dev/null 2>&1 && { up=1; break; }
      sleep 1
    done
    if [ -z "$up" ]; then
      fail "kernel:boot" "no response on :$KERNEL_PORT — see $WORKDIR/kernel-boot.log"
    else
      pass "kernel:boot" "keyed+sealed boot OK"
      code=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$KERNEL_PORT/outcomes")
      [ "$code" = "401" ] && pass "kernel:auth-anon" "no key → 401" || fail "kernel:auth-anon" "no key → $code"
      code=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$KERNEL_PORT/outcomes" -H 'X-Ewcp-Api-Key: bad')
      [ "$code" = "401" ] && pass "kernel:auth-bad" "bad key → 401" || fail "kernel:auth-bad" "bad key → $code"
      packs=$(curl -s "http://127.0.0.1:$KERNEL_PORT/outcomes" -H 'X-Ewcp-Api-Key: k1' | python3 -c 'import sys,json;print(len(json.load(sys.stdin)))' 2>/dev/null)
      [ "${packs:-0}" -ge 1 ] && pass "kernel:outcomes" "$packs outcome packs listed" || fail "kernel:outcomes" "pack list=$packs"
      code=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$KERNEL_PORT/verify/deadbeef0000" -H 'X-Ewcp-Api-Key: k1')
      [ "$code" = "404" ] && pass "kernel:verify-404" "unknown hash → 404" || fail "kernel:verify-404" "unknown hash → $code"
      code=$(curl -s -o /dev/null -w '%{http_code}' -X POST "http://127.0.0.1:$KERNEL_PORT/outcomes/erp_write_po/run" -H 'X-Ewcp-Api-Key: k1')
      [ "$code" = "404" ] && pass "kernel:write-gate" "erp_write_po gated by founder allowlist — unset in this boot → 404" \
        || fail "kernel:write-gate" "erp_write_po → $code expected 404 without allowlist"
    fi
    kill $KPID 2>/dev/null
    if [ "$WITH_PYTEST" = 1 ]; then
      ( cd "$K" && "$V/bin/python" -m pytest -q ) >"$WORKDIR/kernel-pytest.log" 2>&1 \
        && pass "kernel:pytest" "$(tail -1 "$WORKDIR/kernel-pytest.log")" \
        || fail "kernel:pytest" "see $WORKDIR/kernel-pytest.log"
    else
      skip "kernel:pytest" "not requested (add --pytest; ~minutes)"
    fi
  fi
fi

if want backup; then
  echo "== backup (kernel store restore drill) =="
  # A7a item 4: prove the audit spine (runs.db: manifests+seals+decisions
  # + work_dir artifact bytes) survives backup -> wipe -> restore -> boot.
  # Secrets are NEVER in the archive — the restored boot re-supplies
  # EWCP_SEAL_KEY via env, which is exactly what seal_ok re-verifies.
  K="$WORKDIR/enterprise-work-control-plane"
  if [ ! -d "$K/src/ewcp" ]; then
    skip "backup" "kernel repo not checked out (run --only repos first)"
  else
    V="$K/.venv-verify"
    [ -x "$V/bin/python" ] || python3 -m venv "$V"
    if [ ! -x "$V/bin/uvicorn" ]; then
      "$V/bin/pip" -q install -e "$K" >>"$WORKDIR/kernel-install.log" 2>&1
    fi
    if [ ! -x "$V/bin/uvicorn" ]; then
      fail "backup:install" "see $WORKDIR/kernel-install.log"
    else
      BSTORE="$WORKDIR/backup-src/store"; BWORK="$WORKDIR/backup-src/work"
      RSTORE="$WORKDIR/backup-restore/store"; RWORK="$WORKDIR/backup-restore/work"
      rm -rf "$WORKDIR/backup-src" "$WORKDIR/backup-restore"
      mkdir -p "$BSTORE" "$BWORK" "$WORKDIR/backup-fixtures"
      python3 - "$K/fixtures/recon/invoices" "$WORKDIR/backup-fixtures/invoices.zip" <<'PY'
import sys, zipfile
from pathlib import Path
src, out = Path(sys.argv[1]), sys.argv[2]
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for p in sorted(src.iterdir()):
        z.write(p, p.name)
PY
      # boot_kernel runs in the MAIN shell (never inside $( ) — that
      # would orphan the uvicorn child so `wait` can't reap it). The pid
      # comes back in $BK_PID; rc 0 = /outcomes answered within 30s.
      boot_kernel() { # store_dir work_dir log
        local s="$1" w="$2" log="$3" t0
        BK_PID=""
        ( cd "$K" && EWCP_REQUIRE_AUTH=1 EWCP_TENANT_KEYS='k1:tenant-a' \
          EWCP_SEAL_KEY=verify-seal-key EWCP_SEAL_KEY_ID=kverify \
          EWCP_STORE_DIR="$s" EWCP_WORK_DIR="$w" \
          exec "$V/bin/uvicorn" app.main:app --port "$BACKUP_PORT" ) \
          >>"$log" 2>&1 &
        BK_PID=$!; t0=$(date +%s)
        while [ $(( $(date +%s) - t0 )) -lt 30 ]; do
          curl -sf "http://127.0.0.1:$BACKUP_PORT/outcomes" \
            -H 'X-Ewcp-Api-Key: k1' >/dev/null 2>&1 && return 0
          sleep 1
        done
        return 1
      }
      stop_kernel() { # pid -> TERM + wait (BK_PID is a direct child —
        # boot_kernel must never run inside $( ), or wait can't reap)
        [ -z "$1" ] && return 0
        kill "$1" 2>/dev/null
        wait "$1" 2>/dev/null
        return 0
      }
      wid=""; mhash=""
      # -- 1. seal a real run on the live store -------------------------
      boot_kernel "$BSTORE" "$BWORK" "$WORKDIR/kernel-backup-src.log" \
        || fail "backup:boot-src" "see $WORKDIR/kernel-backup-src.log"
      if [ -n "$BK_PID" ] && kill -0 "$BK_PID" 2>/dev/null; then
        resp=$(curl -s -X POST \
          "http://127.0.0.1:$BACKUP_PORT/outcomes/invoice_recon/run" \
          -H 'X-Ewcp-Api-Key: k1' \
          -F "mst_doanh_nghiep=0300000001" -F "ky=2025-09" \
          -F "invoices_zip=@$WORKDIR/backup-fixtures/invoices.zip;type=application/zip" \
          -F "books=@$K/fixtures/recon/books/misa_export.csv;type=text/csv")
        wid=$(printf '%s' "$resp" | python3 -c 'import sys,json;print(json.load(sys.stdin).get("workrun_id",""))' 2>/dev/null)
        # answer every pending ask-back with its first (record-only)
        # option id — fixture chain is option_choice + anomaly_confirm
        printf '%s' "$resp" > "$WORKDIR/backup-run.json"
        python3 - "$WORKDIR/backup-run.json" <<'PY' > "$WORKDIR/backup-answers.tsv"
import json, sys
body = json.load(open(sys.argv[1]))
for q in body.get("pending_questions", []):
    opts = q.get("options_v2") or []
    if q.get("decision_id") and opts:
        print(f'{q["decision_id"]}\t{opts[0]["id"]}')
PY
        while IFS=$'\t' read -r did opt; do
          [ -z "$did" ] && continue
          curl -s -o /dev/null -X POST \
            "http://127.0.0.1:$BACKUP_PORT/workruns/$wid/decisions" \
            -H 'X-Ewcp-Api-Key: k1' -H 'Content-Type: application/json' \
            -d "{\"decided_by\":\"backup-drill@local\",\"answer\":\"$opt\",\"decision_id\":\"$did\"}"
        done < "$WORKDIR/backup-answers.tsv"
        resp=$(curl -s -X POST \
          "http://127.0.0.1:$BACKUP_PORT/workruns/$wid/decisions" \
          -H 'X-Ewcp-Api-Key: k1' -H 'Content-Type: application/json' \
          -d '{"decided_by":"backup-drill@local","answer":"approve"}')
        mhash=$(printf '%s' "$resp" | python3 -c 'import sys,json;d=json.load(sys.stdin);print(d.get("manifest_hash","") if d.get("status")=="verified" else "")' 2>/dev/null)
        if [ -n "$mhash" ]; then
          pass "backup:sealed" "run $wid verified, manifest ${mhash:0:12}…"
        else
          fail "backup:sealed" "run did not verify — resp: ${resp:0:200}"
        fi
      fi
      stop_kernel "$BK_PID"
      # -- 2. snapshot -> wipe scratch -> restore ------------------------
      ARC="$WORKDIR/backups/ewcp-store-$(date +%Y%m%d-%H%M%S).tar.gz"
      mkdir -p "$WORKDIR/backups"
      tar -czf "$ARC" -C "$WORKDIR/backup-src" store work 2>/dev/null
      # `tar -tf archive member` errors when the member is absent — no
      # grep -q pipe (SIGPIPE under pipefail would false-FAIL the check)
      if tar -tzf "$ARC" store/runs.db >/dev/null 2>&1; then
        pass "backup:archive" "$(basename "$ARC") holds store/runs.db + work/"
      else
        fail "backup:archive" "runs.db missing from archive"
      fi
      rm -rf "$WORKDIR/backup-restore"   # the wiped scratch copy
      mkdir -p "$WORKDIR/backup-restore"
      tar -xzf "$ARC" -C "$WORKDIR/backup-restore" 2>/dev/null \
        && pass "backup:restore" "extracted into wiped scratch dir" \
        || fail "backup:restore" "extract failed"
      # -- 3. boot on the restored copy, assert the seal still verifies --
      if [ -n "$mhash" ]; then
        rm -f "$WORKDIR/backup-verify.json" "$WORKDIR/backup-run-restored.json"
        boot_kernel "$RSTORE" "$RWORK" "$WORKDIR/kernel-backup-restore.log" \
          || fail "backup:boot-restore" "see $WORKDIR/kernel-backup-restore.log"
        if [ -n "$BK_PID" ] && kill -0 "$BK_PID" 2>/dev/null; then
          code=$(curl -s -o "$WORKDIR/backup-verify.json" -w '%{http_code}' \
            "http://127.0.0.1:$BACKUP_PORT/verify/$mhash" -H 'X-Ewcp-Api-Key: k1')
          ok=""
          [ "$code" = "200" ] && ok=$(python3 -c 'import json;d=json.load(open("'"$WORKDIR"'/backup-verify.json"));print(d.get("seal_ok") is True)' 2>/dev/null)
          if [ "$code" = "200" ] && [ "$ok" = "True" ]; then
            pass "backup:verify" "/verify/${mhash:0:12}… → 200 + seal_ok true"
          else
            fail "backup:verify" "/verify → $code seal_ok=$ok"
          fi
          code=$(curl -s -o "$WORKDIR/backup-run-restored.json" -w '%{http_code}' \
            "http://127.0.0.1:$BACKUP_PORT/workruns/$wid" -H 'X-Ewcp-Api-Key: k1')
          st=""
          [ "$code" = "200" ] && st=$(python3 -c 'import json;print(json.load(open("'"$WORKDIR"'/backup-run-restored.json")).get("status",""))' 2>/dev/null)
          if [ "$code" = "200" ] && [ "$st" = "verified" ]; then
            pass "backup:run-view" "restored run row status=verified"
          else
            fail "backup:run-view" "workrun → $code status=$st"
          fi
        fi
        stop_kernel "$BK_PID"
      fi
    fi
  fi
fi

# --- verdict + report -----------------------------------------------------
names() { printf '%s\n' "${ROWS[@]:-}" | awk -F'|' -v v="$1" '$3 ~ v {gsub(/^ +| +$/,"",$2); printf " %s",$2}'; }
npass=$(printf '%s\n' "${ROWS[@]:-}" | grep -c '| PASS |')
nfail=$(printf '%s\n' "${ROWS[@]:-}" | grep -c '| FAIL |')
nskip=$(printf '%s\n' "${ROWS[@]:-}" | grep -c '| SKIP |')
if [ "$nfail" -gt 0 ]; then
  VERDICT="RELEASE VERIFICATION: FAIL ($nfail failed:$(names FAIL) | $npass passed, $nskip skipped:$(names SKIP))"
elif [ "$nskip" -gt 0 ]; then
  VERDICT="RELEASE VERIFICATION: PARTIAL ($npass passed, $nskip skipped — not proven:$(names SKIP))"
else
  VERDICT="RELEASE VERIFICATION: PASS ($npass/$npass)"
fi

{
  echo "# verify_release report — $(date -u +'%Y-%m-%d %H:%M UTC')"
  echo
  echo "$VERDICT"
  echo
  echo "| check | verdict | detail |"
  echo "|---|---|---|"
  printf '%s\n' "${ROWS[@]:-}"
} > "$REPORT"
echo
echo "$VERDICT"
echo "report: $REPORT"
[ "$nfail" -gt 0 ] && exit 1 || exit 0
