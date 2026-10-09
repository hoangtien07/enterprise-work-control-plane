#!/usr/bin/env python3
"""Live smoke: exercise the erp_reads pack against the local G1′ site.

Run with the site up (erp-platform-deploy docker compose) and the
scoped-user env sourced or exported:

    export EWCP_ERP_BASE_URL=http://localhost:8080
    export EWCP_ERP_API_KEY=... EWCP_ERP_API_SECRET=...
    .venv/bin/python scripts/smoke_erp_reads.py

Runs all four capabilities as the scoped (non-Administrator) user and
prints a PASS/FAIL line per check — exit 1 on any failure. Honest
output only: no faked responses, no writes to the ERP.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from ewcp.kernel.models import TaskRequest
from ewcp.outcomes.erp_reads import (
    ErpApiError,
    ErpConfigError,
    ErpReadsPipeline,
)

_TRACE_RE = re.compile(r"[0-9a-fA-F-]{8,64}")

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")


def run_pack(cap: str, tmp: Path, **ctx) -> ErpReadsPipeline:
    p = ErpReadsPipeline(
        task=TaskRequest(intent="smoke", context={"capability": cap, **ctx}),
        run_input=tmp / "in",
        out_parent=tmp / "out",
        run_id=f"smoke-{cap}",
    )
    p.run()
    return p


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="erp-reads-smoke-"))
    print(f"out_dir={tmp}")

    # 0. env present?
    for var in ("EWCP_ERP_BASE_URL", "EWCP_ERP_API_KEY",
                "EWCP_ERP_API_SECRET"):
        check(f"env {var}", bool(os.environ.get(var)), "set" if os.environ.get(var) else "MISSING")
    if not all(results[i][1] for i in range(3)):
        return 1

    # 1. erp_read_doc
    try:
        p = run_pack("erp_read_doc", tmp,
                     doctype="Sales Invoice", name="ACC-SINV-2026-00001",
                     fields="name,company,outstanding_amount")
        doc = p.result["document"]
        check("read_doc returns SI",
              doc.get("name") == "ACC-SINV-2026-00001",
              f"company={doc.get('company')}")
        check("read_doc evidence principal",
              bool(p.principal), p.principal)
    except Exception as e:
        check("read_doc", False, f"{type(e).__name__}: {e}")

    # 2. erp_read_list — scoped: B company must NOT appear
    try:
        p = run_pack("erp_read_list", tmp,
                     doctype="Sales Invoice",
                     filters=json.dumps({"company": "EWCP Dev Company B"}),
                     limit=10)
        check("read_list UP-scopes (B rows==0)",
              len(p.result["rows"]) == 0,
              f"rows={len(p.result['rows'])}")
    except Exception as e:
        check("read_list", False, f"{type(e).__name__}: {e}")

    # 3. erp_receivables_lookup — A company only
    try:
        p = run_pack("erp_receivables_lookup", tmp,
                     company="EWCP Dev Company A")
        rows = p.result["report_result"]
        check("receivables A returns rows", len(rows) > 0,
              f"rows={len(rows)} src_docs={len(p.source_doc_ids)}")
    except Exception as e:
        check("receivables", False, f"{type(e).__name__}: {e}")

    # 4. erp_meta
    try:
        p = run_pack("erp_meta", tmp, doctype="Sales Invoice")
        check("meta returns fields", bool(p.result["meta"].get("fields")),
              f"module={p.result['meta'].get('module')}")
    except Exception as e:
        check("meta", False, f"{type(e).__name__}: {e}")

    # 5. deny case — an EXISTING B-owned doc must NOT leak. G1′ seeds
    # no Company-B invoice, so the deny target is Customer B1 (UP-scoped
    # out); a nonexistent name answers not_found and would prove nothing.
    try:
        p = run_pack("erp_read_doc", tmp,
                     doctype="Customer", name="EWCP Dev Customer B1")
        check("B-owned doc denied", False,
              f"LEAKED: {p.result['document'].get('name')}")
    except ErpApiError as e:
        check("B-owned doc denied", e.error_class == "permission_denied",
              f"{e.error_class} ({e.status})")

    # 6. evidence files sealed
    for cap in ("erp_read_doc", "erp_receivables_lookup"):
        ev = tmp / "out" / f"smoke-{cap}" / "evidence.json"
        if ev.exists():
            e = json.loads(ev.read_text())
            cids = [c["correlation_id"] for c in e["calls"]]
            check(f"evidence {cap}: correlation ids monitor-safe",
                  all(_TRACE_RE.fullmatch(c or "") for c in cids),
                  f"{len(cids)} calls, principal={e.get('principal')}")
        else:
            check(f"evidence {cap} exists", False)

    fails = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(fails)} passed, {len(fails)} failed")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
