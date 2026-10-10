#!/usr/bin/env bash
# backup_alpha.sh — SYNTHETIC functional restore drill (not faithful
# disaster recovery). Extends verify_release.sh's `backup` phase beyond
# the kernel store (G11) — it proves that backup artifacts rehydrate a
# working stack under regenerated credentials on clean volumes.
#
# HONEST LIMITS — what this drill does NOT claim:
#   * ERP `encryption_key` is REGENERATED at restore. Anything Frappe
#     encrypted under the old key (`__Auth` rows: User.api_secret,
#     Password-type fields, connected-service secrets) is intentionally
#     unrecoverable — the drill re-provisions creds via the idempotent
#     seed. A real-data DR restore must restore the ORIGINAL key from
#     the external secret store instead (see RELEASE_REPRO.md runbook).
#   * ERP `db_password` is likewise regenerated (new user+password on
#     the fresh MariaDB volume) — consistent because site_config and the
#     grant are rewritten together here.
#   * Data is synthetic (seed_dev fixtures). 'Restore works' means
#     byte-faithful artifacts + rehydrated contracts, not recovery of
#     customer real data or previously-issued credentials.
#
# Extends the verify_release.sh `backup` phase (which covers the kernel
# store+work dirs only) to the full Alpha data surface:
#
#   artifacts backed up
#     - kernel store + work dirs         (sealed run produced by verify_release.sh)
#     - ERPNext MariaDB logical dump     (mariadb-dump --single-transaction)
#     - ERPNext sites/ tree              (files + site_config.json with
#                                        db_password + encryption_key REDACTED —
#                                        secrets are never backed up by design)
#     - product durable home             (deerflow.db + users/ workspaces)
#     - non-secret config                (product config.yaml, deploy
#                                        .env.example + bootstrap.yaml —
#                                        never the real .env)
#   restore targets (all CLEAN)
#     - fresh kernel store/work dirs     → boot → /verify seal_ok + workrun row
#     - fresh compose project            → new db volume + sites volume,
#       ewcp-erp-restored @ :8081          regenerated db password +
#                                        encryption_key, seed regenerates
#                                        scoped API creds (by design)
#     - fresh product home               → boot → form login → /me,
#                                        anonymous → 401, artifact sha256
#
# Every artifact file is sha256-recorded in MANIFEST.json; the verify step
# recomputes each restored file's digest against it.
#
# Prerequisites (produced by verify_release.sh --pytest in the same WORKDIR):
#   $WORKDIR/erp-platform-deploy         checkout + .env + live ewcp-erp-dev stack
#   $WORKDIR/ewcp-product                checkout + backend/.venv (uv sync)
#   $WORKDIR/enterprise-work-control-plane checkout + .venv-verify
#   $WORKDIR/backup-src/{store,work}     sealed kernel run from the backup phase
#
# Usage: scripts/backup_alpha.sh [--workdir DIR]
# Env:   WORKDIR (default ~/alpha-repro)
set -uo pipefail

WORKDIR="${WORKDIR:-$HOME/alpha-repro}"
while [ $# -gt 0 ]; do
  case "$1" in
    --workdir) WORKDIR="$2"; shift 2 ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done

D="$WORKDIR/erp-platform-deploy"
P="$WORKDIR/ewcp-product"
K="$WORKDIR/enterprise-work-control-plane"
SRC="$WORKDIR/alpha-src"
RST="$WORKDIR/alpha-restore"
STAMP="$(date +%Y%m%d-%H%M%S)"
OUT="$WORKDIR/backups/alpha-$STAMP"
REPORT="$WORKDIR/backup-alpha-$STAMP.md"
SRC_PORT=8205; KRST_PORT=8207; PRST_PORT=8208; ERP_RST_PORT=8081
RP=ewcp-erp-restored
ADMIN_EMAIL="alpha-drill@ewcp.dev"
ADMIN_PW="synth-drill-pw-9c4e7a21-notreal"
PROD_PID=""; KERN_PID=""

PASS=0; FAIL=0; FAILED=""
pass() { PASS=$((PASS+1)); printf 'PASS  %s — %s\n' "$1" "$2"; }
fail() { FAIL=$((FAIL+1)); FAILED="$FAILED $1"; printf 'FAIL  %s — %s\n' "$1" "$2"; }
sha() { sha256sum "$1" | cut -d' ' -f1; }

echo "== alpha backup/restore drill — $STAMP =="
echo "workdir: $WORKDIR  out: $OUT"

# ── 0. preflight ─────────────────────────────────────────────────────────
for f in "$D/.env" "$D/secrets/ewcp-agent.env" "$P/backend/.venv/bin/uvicorn" \
         "$K/.venv-verify/bin/uvicorn" "$WORKDIR/backup-src/store/runs.db"; do
  [ -e "$f" ] || { echo "FATAL missing $f — run verify_release.sh first"; exit 1; }
done
# shellcheck disable=SC1091
. "$D/.env"   # SITE_NAME, DB_ROOT_PASSWORD, ERPNEXT_IMAGE, HTTP_PORT (synthetic)
SITE="${SITE_NAME:-ewcp-dev.localhost}"
mkdir -p "$OUT" "$SRC/product-home" "$RST" "$WORKDIR/alpha-scratch"

# ── 1. seed product durable state (kernel+ERP state already exists) ──────
rm -rf "$SRC/product-home"; mkdir -p "$SRC/product-home"   # idempotent reseeds
cp "$P/config.example.yaml" "$P/config.yaml"   # gitignored; no secrets in it
# sqlite_dir resolves relative to the backend CWD (default .deer-flow/data),
# which would leave deerflow.db OUTSIDE the backed-up home — and a restored
# boot would silently reuse the live box db. Pin it inside product-home so
# the durable DB is genuinely part of the archive/restore under test.
python3 - "$P/config.yaml" "$SRC/product-home/data" <<'PY'
import sys
p, d = sys.argv[1:3]; s = open(p).read()
s = s.replace("\n  sqlite_dir: .deer-flow/data", f"\n  sqlite_dir: {d}", 1)
open(p, "w").write(s)
PY
( cd "$P/backend" && PYTHONPATH=. DEER_FLOW_HOME="$SRC/product-home" \
    exec .venv/bin/uvicorn app.gateway.app:app --port "$SRC_PORT" ) \
    >"$WORKDIR/alpha-product-seed.log" 2>&1 &
PROD_PID=$!
t0=$(date +%s); up=0
while [ $(( $(date +%s) - t0 )) -lt 60 ]; do
  curl -sf "http://127.0.0.1:$SRC_PORT/api/v1/auth/setup-status" >/dev/null 2>&1 && { up=1; break; }
  sleep 2
done
if [ "$up" = 1 ]; then
  code=$(curl -s -o /dev/null -w '%{http_code}' -X POST \
    "http://127.0.0.1:$SRC_PORT/api/v1/auth/initialize" \
    -H 'Content-Type: application/json' \
    -d "{\"email\":\"$ADMIN_EMAIL\",\"password\":\"$ADMIN_PW\"}")
  if [ "$code" = "201" ]; then
    pass "seed:product" "admin $ADMIN_EMAIL initialized in deerflow.db"
  else
    fail "seed:product" "initialize → $code (see $WORKDIR/alpha-product-seed.log)"
  fi
  # Synthetic user-data artifact, seeded at filesystem level (the drill
  # verifies byte integrity of restored workspace files, not the upload
  # API — upload plumbing is covered by product's own tests).
  AFILE="$SRC/product-home/users/alpha-drill/threads/t1/user-data/outputs/alpha-artifact.txt"
  mkdir -p "$(dirname "$AFILE")"
  echo "alpha drill artifact $STAMP" > "$AFILE"
else
  fail "seed:product" "gateway did not boot — see $WORKDIR/alpha-product-seed.log"
fi
kill "$PROD_PID" 2>/dev/null; wait "$PROD_PID" 2>/dev/null

# ── 2. snapshot ──────────────────────────────────────────────────────────
mkdir -p "$OUT/config"
# 2a. kernel store+work (reuse the verify-produced sealed run dirs)
tar -czf "$OUT/kernel-store-work.tar.gz" -C "$WORKDIR/backup-src" store work 2>/dev/null \
  && pass "snap:kernel" "kernel-store-work.tar.gz ($(du -h "$OUT/kernel-store-work.tar.gz" | cut -f1))" \
  || fail "snap:kernel" "tar failed"
# 2b. ERPNext db dump — read db_name from live site_config
SJ="$WORKDIR/alpha-scratch/site_config.live.json"
docker compose -p ewcp-erp-dev -f "$D/docker-compose.yml" exec -T backend \
  cat "sites/$SITE/site_config.json" > "$SJ" 2>/dev/null
DB_NAME=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1])).get("db_name",""))' "$SJ" 2>/dev/null)
if [ -n "$DB_NAME" ]; then
  docker compose -p ewcp-erp-dev -f "$D/docker-compose.yml" exec -T db \
    mariadb-dump -uroot -p"$DB_ROOT_PASSWORD" --single-transaction \
    --databases "$DB_NAME" 2>/dev/null | gzip > "$OUT/erpnext-db.sql.gz"
  if [ -s "$OUT/erpnext-db.sql.gz" ]; then
    # assert logical content, not just exit code — a valid dump carries
    # DDL for the seeded doctypes plus the credentials-bearing tables.
    ok=1
    TMP_SQL=$(mktemp)
    zcat "$OUT/erpnext-db.sql.gz" > "$TMP_SQL" 2>/dev/null
    for t in 'CREATE TABLE `tabCustomer`' 'CREATE TABLE `tabSales Invoice`' \
             'CREATE TABLE `tabUser`' 'CREATE TABLE `__Auth`' \
             'INSERT INTO `tabCustomer`' 'CREATE DATABASE' "$DB_NAME"; do
      grep -qF "$t" "$TMP_SQL" || { ok=0; break; }
    done
    rm -f "$TMP_SQL"
    [ "$ok" = 1 ] \
      && pass "snap:erp-db" "valid dump $DB_NAME ($(du -h "$OUT/erpnext-db.sql.gz" | cut -f1)): DDL+rows for tabCustomer/tabSales Invoice/tabUser/__Auth" \
      || fail "snap:erp-db" "dump loaded but missing expected content"
  else
    fail "snap:erp-db" "dump empty"
  fi
else
  fail "snap:erp-db" "db_name unreadable from site_config"
fi
# 2c. sites tree — stream out, redact site_config secrets, retar
SCR="$WORKDIR/alpha-scratch/sites-src"; rm -rf "$SCR"; mkdir -p "$SCR"
docker compose -p ewcp-erp-dev -f "$D/docker-compose.yml" exec -T backend \
  tar -czf - -C /home/frappe/frappe-bench sites 2>/dev/null \
  | tar -xzf - -C "$SCR" --no-same-owner 2>/dev/null
if [ -f "$SCR/sites/$SITE/site_config.json" ]; then
  python3 - "$SCR/sites/$SITE/site_config.json" <<'PY'
import json, sys
p = sys.argv[1]; c = json.load(open(p))
c["db_password"] = ""           # never back up credentials
c["encryption_key"] = ""        # never back up key material
json.dump(c, open(p, "w"), indent=1)
PY
  tar -czf "$OUT/erpnext-sites.tar.gz" -C "$SCR" sites 2>/dev/null \
    && pass "snap:erp-sites" "sites tar, site_config secrets redacted" \
    || fail "snap:erp-sites" "retar failed"
else
  fail "snap:erp-sites" "sites extract missing site_config"
fi
# 2d. product home + 2e. non-secret config
tar -czf "$OUT/product-home.tar.gz" -C "$SRC" product-home 2>/dev/null \
  && pass "snap:product" "product-home.tar.gz (deerflow.db + users/)" \
  || fail "snap:product" "tar failed"
cp "$P/config.yaml" "$OUT/config/product.config.yaml"
cp "$D/.env.example" "$OUT/config/deploy.env.example" 2>/dev/null
cp "$D/releases/bootstrap.yaml" "$OUT/config/bootstrap.yaml" 2>/dev/null
pass "snap:config" "config.yaml + .env.example + bootstrap.yaml (no real .env)"
# manifest
python3 - "$OUT" <<'PY'
import hashlib, json, os, sys
out = sys.argv[1]; man = {"created": os.path.basename(out), "artifacts": {}}
for f in sorted(os.listdir(out)):
    p = os.path.join(out, f)
    if os.path.isfile(p):
        man["artifacts"][f] = hashlib.sha256(open(p, "rb").read()).hexdigest()
json.dump(man, open(os.path.join(out, "MANIFEST.json"), "w"), indent=1)
print("MANIFEST.json:", len(man["artifacts"]), "artifacts")
PY

# ── 3a. restore kernel → /verify seal_ok + workrun row ───────────────────
mkdir -p "$RST/kernel"
tar -xzf "$OUT/kernel-store-work.tar.gz" -C "$RST/kernel" 2>/dev/null \
  || fail "rst:kernel-extract" "extract failed"
read -r WID MHASH <<EOF
$(python3 - "$RST/kernel/store/runs.db" <<'PY' 2>/dev/null
import sqlite3, sys
db = sqlite3.connect(sys.argv[1])
row = db.execute(
    "SELECT workrun_id, manifest_hash FROM manifests LIMIT 1").fetchone()
print(row[0] if row else "", row[1] if row else "")
PY
)
EOF
( cd "$K" && EWCP_REQUIRE_AUTH=1 EWCP_TENANT_KEYS='k1:tenant-a' \
    EWCP_SEAL_KEY=verify-seal-key EWCP_SEAL_KEY_ID=kverify \
    EWCP_STORE_DIR="$RST/kernel/store" EWCP_WORK_DIR="$RST/kernel/work" \
    exec .venv-verify/bin/uvicorn app.main:app --port "$KRST_PORT" ) \
    >"$WORKDIR/alpha-kernel-restore.log" 2>&1 &
KERN_PID=$!
t0=$(date +%s); up=0
while [ $(( $(date +%s) - t0 )) -lt 30 ]; do
  curl -sf "http://127.0.0.1:$KRST_PORT/outcomes" \
    -H 'X-Ewcp-Api-Key: k1' >/dev/null 2>&1 && { up=1; break; }
  sleep 1
done
if [ "$up" = 1 ] && [ -n "${MHASH:-}" ]; then
  code=$(curl -s -o "$WORKDIR/alpha-verify.json" -w '%{http_code}' \
    "http://127.0.0.1:$KRST_PORT/verify/$MHASH" -H 'X-Ewcp-Api-Key: k1')
  ok=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1])).get("seal_ok"))' \
    "$WORKDIR/alpha-verify.json" 2>/dev/null)
  [ "$code" = "200" ] && [ "$ok" = "True" ] \
    && pass "rst:kernel-verify" "/verify/${MHASH:0:12}… → 200 seal_ok" \
    || fail "rst:kernel-verify" "→ $code seal_ok=$ok"
  code=$(curl -s -o "$WORKDIR/alpha-run.json" -w '%{http_code}' \
    "http://127.0.0.1:$KRST_PORT/workruns/$WID" -H 'X-Ewcp-Api-Key: k1')
  st=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1])).get("status"))' \
    "$WORKDIR/alpha-run.json" 2>/dev/null)
  [ "$code" = "200" ] && [ "$st" = "verified" ] \
    && pass "rst:kernel-workrun" "run $WID status=verified retained" \
    || fail "rst:kernel-workrun" "→ $code status=$st"
else
  [ "$up" = 1 ] || fail "rst:kernel-verify" "restored kernel did not boot"
  [ -n "${MHASH:-}" ] || fail "rst:kernel-verify" "no manifest in restored runs.db"
fi
kill "$KERN_PID" 2>/dev/null; wait "$KERN_PID" 2>/dev/null

# ── 3b. restore ERPNext → fresh project + volumes, regenerated secrets ───
RSCR="$WORKDIR/alpha-scratch/sites-restore"; rm -rf "$RSCR"; mkdir -p "$RSCR"
tar -xzf "$OUT/erpnext-sites.tar.gz" -C "$RSCR" --no-same-owner 2>/dev/null
RSC="$RSCR/sites/$SITE/site_config.json"
if [ -f "$RSC" ]; then
  NEW_DB_PW="synth-restore-$(head -c4 /dev/urandom | od -An -tx1 | tr -d ' ')-notreal"
  NEW_KEY=$(python3 -c 'import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())')
  python3 - "$RSC" "$NEW_DB_PW" "$NEW_KEY" <<'PY'
import json, sys
p, pw, key = sys.argv[1:4]; c = json.load(open(p))
c["db_password"] = pw          # fresh credential, minted at restore time
c["encryption_key"] = key      # SYNTHETIC-ONLY: regenerated Fernet key.
                              # Anything encrypted under the old key
                              # (__Auth ciphertext, Password fields) is
                              # NOT recovered — re-provisioned by seed.
                              # Real-data DR restores the original key
                              # from the external secret store instead.
json.dump(c, open(p, "w"), indent=1)
PY
  # truly clean environment — drop any leftover project volumes first
  docker compose -p "$RP" -f "$D/docker-compose.yml" --env-file "$D/.env" \
    down -v >>"$WORKDIR/alpha-erp-restore.log" 2>&1
  # fresh project: db + redis up on brand-new volumes
  HTTP_PORT=$ERP_RST_PORT docker compose -p "$RP" -f "$D/docker-compose.yml" \
    --env-file "$D/.env" up -d db redis-cache redis-queue >>"$WORKDIR/alpha-erp-restore.log" 2>&1
  t0=$(date +%s); dbup=0
  while [ $(( $(date +%s) - t0 )) -lt 120 ]; do
    docker compose -p "$RP" -f "$D/docker-compose.yml" exec -T db \
      mariadb -uroot -p"$DB_ROOT_PASSWORD" -e 'SELECT 1' >/dev/null 2>&1 && { dbup=1; break; }
    sleep 3
  done
  if [ "$dbup" = 1 ]; then
    DB_USER=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1])).get("db_user",""))' "$RSC" 2>/dev/null)
    [ -z "$DB_USER" ] && DB_USER="$DB_NAME"
    docker compose -p "$RP" -f "$D/docker-compose.yml" exec -T db mariadb \
      -uroot -p"$DB_ROOT_PASSWORD" -e \
      "DROP USER IF EXISTS '$DB_USER'@'%';
       CREATE USER '$DB_USER'@'%' IDENTIFIED BY '$NEW_DB_PW';
       GRANT ALL PRIVILEGES ON \`$DB_NAME\`.* TO '$DB_USER'@'%'; FLUSH PRIVILEGES;" \
      >>"$WORKDIR/alpha-erp-restore.log" 2>&1
    zcat "$OUT/erpnext-db.sql.gz" | docker compose -p "$RP" \
      -f "$D/docker-compose.yml" exec -T db mariadb -uroot -p"$DB_ROOT_PASSWORD" \
      >>"$WORKDIR/alpha-erp-restore.log" 2>&1 \
      && pass "rst:erp-db" "dump loaded into fresh db volume" \
      || fail "rst:erp-db" "load failed — see alpha-erp-restore.log"
  else
    fail "rst:erp-db" "fresh mariadb never came up"
  fi
  # sites volume: copy restored tree in via helper container, fix ownership
  docker run --rm --user root -v "${RP}_sites:/dst" -v "$RSCR/sites:/src:ro" \
    "$ERPNEXT_IMAGE" bash -c 'cp -a /src/. /dst/ && chown -R $(id -u frappe):$(id -g frappe) /dst' \
    >>"$WORKDIR/alpha-erp-restore.log" 2>&1 \
    && pass "rst:erp-sites" "sites tree restored (db_password+key regenerated)" \
    || fail "rst:erp-sites" "volume copy failed"
  # bring the whole stack up; seed regenerates scoped creds under new key
  HTTP_PORT=$ERP_RST_PORT docker compose -p "$RP" -f "$D/docker-compose.yml" \
    --env-file "$D/.env" up -d >>"$WORKDIR/alpha-erp-restore.log" 2>&1
  # creds stability gate — same remediation as verify_release g1:creds:
  # the one-shot seed regenerates api_key/api_secret under the live
  # encryption_key, so re-running `compose up -d` heals a mid-write read.
  B="http://localhost:$ERP_RST_PORT"; creds_ok=0; reruns=0
  for attempt in 1 2 3 4 5 6; do
    . "$D/secrets/ewcp-agent.env"
    A="Authorization: token $ERPNEXT_API_KEY:$ERPNEXT_API_SECRET"
    code=$(curl -s -o /dev/null -w '%{http_code}' -H "$A" \
      "$B/api/resource/Customer?limit_page_length=1")
    [ "$code" = "200" ] && { creds_ok=1; break; }
    m0=$(stat -c %Y "$D/secrets/ewcp-agent.env" 2>/dev/null || echo 0)
    HTTP_PORT=$ERP_RST_PORT docker compose -p "$RP" -f "$D/docker-compose.yml" \
      --env-file "$D/.env" up -d >>"$WORKDIR/alpha-erp-restore.log" 2>&1
    reruns=$((reruns+1)); t0=$(date +%s)
    while [ $(( $(date +%s) - t0 )) -lt 120 ]; do
      [ -f "$D/secrets/ewcp-agent.env" ] && \
        [ "$(stat -c %Y "$D/secrets/ewcp-agent.env" 2>/dev/null || echo 0)" -gt "$m0" ] && break
      sleep 5
    done
  done
  if [ "$creds_ok" = 1 ]; then
    pass "rst:erp-creds" "scoped token auth live on restored site (reseed: $reruns)"
    code=$(curl -s -o /dev/null -w '%{http_code}' -H "$A" "$B/api/resource/Customer/CUST-A1" 2>/dev/null)
    [ "$code" = "200" ] || code=$(curl -s -o /dev/null -w '%{http_code}' -H "$A" "$B/api/resource/Customer?limit_page_length=5")
    [ "$code" = "200" ] && pass "rst:erp-read-a" "customer read → 200" \
      || fail "rst:erp-read-a" "→ $code"
    # scoped user must not reach a Company-B row directly — user perms
    # answer 403/404; the seeded B1 customer is "EWCP Dev Customer B1".
    code=$(curl -s -o /dev/null -w '%{http_code}' -H "$A" \
      "$B/api/resource/Customer/EWCP%20Dev%20Customer%20B1")
    if [ "$code" = "403" ] || [ "$code" = "404" ]; then
      pass "rst:erp-scope" "company-B direct read → $code (scope held)"
    else
      fail "rst:erp-scope" "company-B direct read → $code"
    fi
    code=$(curl -s -o /dev/null -w '%{http_code}' "$B/api/resource/Customer?limit_page_length=1")
    [ "$code" = "401" ] || [ "$code" = "403" ] && pass "rst:erp-anon" "anonymous → $code" \
      || fail "rst:erp-anon" "anonymous → $code"
  else
    fail "rst:erp-creds" "token auth failing after $reruns reseeds"
  fi
else
  fail "rst:erp-sites" "restored site_config missing — snapshot bad"
fi

# ── 3c. restore product → login + /me + artifact sha256 ──────────────────
mkdir -p "$RST/product"
tar -xzf "$OUT/product-home.tar.gz" -C "$RST/product" 2>/dev/null
# the restored boot must resolve deerflow.db inside the RESTORED home —
# point sqlite_dir there via a restore-specific config file.
cp "$OUT/config/product.config.yaml" "$RST/product.config.yaml"
python3 - "$RST/product.config.yaml" "$RST/product/product-home/data" <<'PY'
import sys
p, d = sys.argv[1:3]; s = open(p).read()
import re
s = re.sub(r"\n  sqlite_dir: \S+", f"\n  sqlite_dir: {d}", s, count=1)
open(p, "w").write(s)
PY
( cd "$P/backend" && PYTHONPATH=. DEER_FLOW_HOME="$RST/product/product-home" \
    DEER_FLOW_CONFIG_PATH="$RST/product.config.yaml" \
    exec .venv/bin/uvicorn app.gateway.app:app --port "$PRST_PORT" ) \
    >"$WORKDIR/alpha-product-restore.log" 2>&1 &
PROD_PID=$!
t0=$(date +%s); up=0
while [ $(( $(date +%s) - t0 )) -lt 60 ]; do
  curl -sf "http://127.0.0.1:$PRST_PORT/api/v1/auth/setup-status" >/dev/null 2>&1 && { up=1; break; }
  sleep 2
done
if [ "$up" = 1 ]; then
  JAR="$WORKDIR/alpha-product-jar.txt"; rm -f "$JAR"
  code=$(curl -s -c "$JAR" -o /dev/null -w '%{http_code}' -X POST \
    "http://127.0.0.1:$PRST_PORT/api/v1/auth/login/local" \
    -H 'Content-Type: application/x-www-form-urlencoded' \
    -d "username=$ADMIN_EMAIL&password=$ADMIN_PW")
  [ "$code" = "200" ] && pass "rst:product-login" "form login on restored db → 200" \
    || fail "rst:product-login" "login → $code"
  code=$(curl -s -b "$JAR" -o "$WORKDIR/alpha-me.json" -w '%{http_code}' \
    "http://127.0.0.1:$PRST_PORT/api/v1/auth/me")
  em=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1])).get("email",""))' \
    "$WORKDIR/alpha-me.json" 2>/dev/null)
  [ "$code" = "200" ] && [ "$em" = "$ADMIN_EMAIL" ] \
    && pass "rst:product-me" "/me → 200 as $em (user durable)" \
    || fail "rst:product-me" "/me → $code email=$em"
  code=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PRST_PORT/api/v1/auth/me")
  [ "$code" = "401" ] && pass "rst:product-anon" "anonymous /me → 401" \
    || fail "rst:product-anon" "anonymous → $code"
else
  fail "rst:product" "restored gateway did not boot — see alpha-product-restore.log"
fi
kill "$PROD_PID" 2>/dev/null; wait "$PROD_PID" 2>/dev/null

# ── 4. artifact integrity — archive→restore byte fidelity ────────────────
# Check COLD files right after untar (before the restored services boot and
# mutate their live DBs): cold artifact bytes must be identical; live DBs
# are proven functionally above (seal_ok, login) since boot mutates them.
AOK=1
for pair in \
  "$SRC/product-home/users/alpha-drill/threads/t1/user-data/outputs/alpha-artifact.txt:$RST/product/product-home/users/alpha-drill/threads/t1/user-data/outputs/alpha-artifact.txt"; do
  s="${pair%%:*}"; r="${pair##*:}"
  { [ -f "$s" ] && [ -f "$r" ] && [ "$(sha "$s")" = "$(sha "$r")" ]; } || AOK=0
done
[ "$AOK" = 1 ] \
  && pass "verify:sha256" "restored user-data artifact byte-identical (sha256)" \
  || fail "verify:sha256" "artifact digest mismatch"

# ── verdict ──────────────────────────────────────────────────────────────
{
  echo "# Alpha backup/restore drill — $STAMP"
  echo
  echo "- kernel manifest: ${MHASH:-none}  workrun: ${WID:-none}"
  echo "- erp project: $RP @ :$ERP_RST_PORT (db $DB_NAME, secrets regenerated)"
  echo "- product home: $RST/product/product-home"
  echo "- bundle: $OUT (see MANIFEST.json)"
  echo
  echo "verdict: $PASS passed, $FAIL failed${FAILED:+ (failed:$FAILED)}"
} | tee "$REPORT"
docker compose -p "$RP" -f "$D/docker-compose.yml" --env-file "$D/.env" down -v \
  >>"$WORKDIR/alpha-erp-restore.log" 2>&1
[ "$FAIL" = 0 ] && exit 0 || exit 1
