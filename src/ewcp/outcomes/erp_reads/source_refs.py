"""Canonical personal-ERP source identities (R2-10).

R2-07 source events key on ``{tenant, namespace, native_id}``. A stored
personal ERP result can only be re-served when every document whose
content entered it resolves to a ref in this schema — so a tombstone
(deny_reuse / purge_content_retain_audit) against any single source
invalidates the whole stored result at use time.

Schema ``erp-source-refs/1``:

- namespace ``erp.doc``; native_id ``v1:{site}:{doctype}:{name}`` —
  exactly one returned document. ``doctype``/``name`` are
  percent-encoded (``urllib.parse.quote`` with ``safe=""``) so any
  separator is unambiguous.
- namespace ``erp.scope``; native_id
  ``v1:{site}:{doctype}:{sha256(query)[:32]}`` — binds a result to its
  producing query scope (capability, doctype, name, filters, fields,
  limit, report, company) so an empty list or a meta/report result is
  still owned by one site+scope and cannot be replayed under another.

``site`` is the operator-configured stable ERP site identity
(``EWCP_ERP_SITE_ID``) — a slug the deployment pins once per site;
never inferred from a display label, base URL, fixture, or request
payload. Missing or malformed values fail closed.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from typing import Any, Mapping
from urllib.parse import quote, unquote

SOURCE_REF_SCHEMA = "erp-source-refs/1"

NS_DOC = "erp.doc"
NS_SCOPE = "erp.scope"

ENV_SITE_ID = "EWCP_ERP_SITE_ID"

_SITE_RE = re.compile(r"[a-z0-9][a-z0-9_.-]{0,127}")
_REF_VERSION = "v1"


class SourceRefConfigError(Exception):
    """The deployment has no usable stable ERP site identity — fail-closed."""


def resolve_site_id(environ: Mapping[str, str] | None = None) -> str:
    """The configured stable ERP site identity — required, no default.

    A URL is not an identity: two spellings can reach one site and one
    hostname can front many. The operator pins this value once per
    deployment/site; absent or malformed config rejects.
    """
    env = os.environ if environ is None else environ
    value = env.get(ENV_SITE_ID) or ""
    value = value.strip()
    if not _SITE_RE.fullmatch(value):
        raise SourceRefConfigError(
            f"{ENV_SITE_ID} must be a non-empty site slug"
            " ([a-z0-9][a-z0-9_.-]{0,127}) — no default exists"
        )
    return value


def _q(value: str) -> str:
    return quote(value, safe="")


def _uq(value: str) -> str:
    return unquote(value)


def doc_ref(site: str, doctype: str, name: str) -> dict[str, str]:
    """Canonical ref for one ERP document whose content entered a result."""
    return {
        "namespace": NS_DOC,
        "native_id": f"{_REF_VERSION}:{site}:{_q(doctype)}:{_q(name)}",
    }


def scope_ref(
    site: str, capability: str, doctype_or_report: str, params: Mapping[str, Any]
) -> dict[str, str]:
    """Canonical ref for the query scope a result was produced under.

    Always present — including for empty lists and meta/report
    capabilities — so a result stays bound to (site, scope) even with
    no document refs.
    """
    canonical = json.dumps(
        {
            "capability": capability,
            "target": doctype_or_report,
            "params": params,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:32]
    return {
        "namespace": NS_SCOPE,
        "native_id": f"{_REF_VERSION}:{site}:{_q(doctype_or_report)}:{digest}",
    }


def parse_doc_ref(native_id: str) -> tuple[str, str, str] | None:
    """Decode a ``v1:{site}:{doctype}:{name}`` doc ref — None if malformed."""
    parts = native_id.split(":", 3)
    if len(parts) != 4 or parts[0] != _REF_VERSION or not parts[1]:
        return None
    return parts[1], _uq(parts[2]), _uq(parts[3])


def build_result_refs(
    site: str,
    capability: str,
    doctype_or_report: str,
    doc_names: list[str],
    scope_params: Mapping[str, Any],
) -> dict[str, Any]:
    """The evidence block for a completed personal ERP read.

    ``doc_names`` is every document whose content entered the result —
    ordered, one ref per document (list rows included). May be empty;
    the scope ref still binds the result.
    """
    return {
        "source_ref_schema": SOURCE_REF_SCHEMA,
        "erp_site_id": site,
        "source_refs": [doc_ref(site, doctype_or_report, name) for name in doc_names],
        "source_scope_ref": scope_ref(
            site, capability, doctype_or_report, scope_params
        ),
    }
