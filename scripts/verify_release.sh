#!/usr/bin/env bash
# verify_release.sh — Alpha-stack reproducibility check (WP-A7a independent
# item; see docs/ops/RELEASE_REPRO.md for what this does and cannot prove).
#
# Usage:
#   scripts/verify_release.sh [--workdir DIR] [--pytest] [--only PHASES]
#
# Phases: preflight, repos, images, g1, kernel   (default: all)
#   preflight — record tool versions; assert docker-compose v2 + git + curl
#   repos     — clone/fetch the 4 repos under $WORKDIR, checkout pinned SHAs
#   images    — `imagetools inspect` remote digests vs the pinned table (no pull)
#   g1        — docker compose up on erp-platform-deploy + G1′ smoke checks
#   kernel    — venv + uvicorn boot + auth/verify smoke curls (+ --pytest)
#
# Output: PASS/FAIL/SKIP checklist on stdout + a markdown report.
# Exit: 0 when nothing FAILED (SKIP is not a failure), 1 otherwise.

set -uo pipefail

WORKDIR="${WORKDIR:-$HOME/alpha-repro}"
ONLY="preflight,repos,images,g1,kernel"
WITH_PYTEST=0
KERNEL_PORT=8091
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
KERNEL_SHA=e71f841791c9a48ad14e7689207c647eb6f43ff7          # main
KERNEL_REF=main
PRODUCT_REPO=https://github.com/hoangtien07/ewcp-product.git
PRODUCT_SHA=0b5df5935ee71376b026e2fb7821e4ef921ea20d        # product/vnext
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
      # shellcheck disable=SC1091
      . "$D/secrets/ewcp-agent.env"
      B=http://localhost:8080; A="Authorization: token $ERPNEXT_API_KEY:$ERPNEXT_API_SECRET"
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
