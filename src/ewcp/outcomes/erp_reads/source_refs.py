"""Canonical personal-ERP source identities (R2-10, CONTRACT_V4 adaptation).

R2-07 source events key on ``{tenant, namespace, native_id}``. A stored
personal ERP result can only be re-served when every document whose
content entered it resolves to a ref in this schema — so a tombstone
(``deny_reuse`` / ``purge_content_retain_audit``) against any single source
invalidates the whole stored result at use time.

Schema ``erp-source-refs/1``:

- namespace ``erp.doc``; native_id ``v1:{site}:{doctype}:{name}`` — exactly
  one returned document. Every segment is percent-encoded with
  ``quote(value, safe="")`` so the canonical origin's ``:``/``/`` cannot
  break the split and no alternate escape can alias a canonical ref.
- namespace ``erp.scope``; native_id
  ``v1:{site}:{target}:{sha256(query)[:32]}`` — binds a result to its
  producing query scope (capability, target, name, filters, fields, limit,
  report, company) so an empty list is still owned by one site+scope and
  cannot be replayed under another query.

``site`` is the **canonical configured base origin** from the accepted
delegated request context (``DelegatedErpSiteConfig.base`` snapshot), never
an alias, slug, env re-read, display label, or request value. Missing or
non-canonical context fails closed. Aliases are comparison-only on the wire
and never mint a second source identity.

Canonical parsing is strict: after percent-decoding every segment (site
included) the ref must re-encode to the exact same ``native_id`` bytes.
Wrong arity, empty segments, malformed percent escapes, invalid UTF-8,
lowercase/alternate escapes, or a scope digest that is not exactly 32
lowercase hex are rejected.

AP (``erp_payables_observe``) evidence additionally records
``identityless_rows`` (retained non-document observations, currently only the
source-grounded subtotal marker) and ``source_refs_complete`` — so partial
lineage is stated, never implied to be complete, and the use-time guard can
require the fresh report to re-derive the same identities and the same count.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from typing import Any, NamedTuple, Protocol
from urllib.parse import quote, unquote_to_bytes

from ewcp.delegated_site import OriginInvalid, canonical_origin
from ewcp.erp_delegation import current_delegated_erp_context
from ewcp.kernel.source_events import DENY_USE_DISPOSITIONS

SOURCE_REF_SCHEMA = "erp-source-refs/1"

# erp_payables_observe owns exactly one fixed native report. The
# capability name and report name live here so the producer's grant/
# evidence labels and the scope binding cannot drift apart.
AP_CAPABILITY = "erp_payables_observe"
AP_REPORT = "Accounts Payable"

#: Native voucher types an Accounts Payable report row may identify. Derived
#: from the fixed report's own row model; any other value is an unsupported
#: identity and fails closed (never a caller-controlled doctype escape). The
#: set is deliberately conservative — widening it needs source evidence that
#: the report can actually return that document kind.
AP_VOUCHER_TYPES = frozenset({"Purchase Invoice"})

NS_DOC = "erp.doc"
NS_SCOPE = "erp.scope"

_REF_VERSION = "v1"
_SAFE_SEGMENT = re.compile(r"^(?:[A-Za-z0-9_.~-]|%[0-9A-F]{2})+$")
_DIGEST = re.compile(r"^[0-9a-f]{32}$")


class SourceRefConfigError(Exception):
    """The deployment has no usable delegated source identity — fail-closed."""


class SourceRefDenied(Exception):
    """A stored result's source provenance is not currently usable."""


class TombstoneReader(Protocol):
    def source_tombstone_hit(
        self, tenant_id: str, namespace: str, native_id: str
    ) -> Mapping[str, Any] | None: ...


def canonical_site_origin() -> str:
    """The immutable delegated request base as a canonical root origin.

    C2: on the delegated producer path the only source of identity is the
    accepted ``delegated_erp_call`` snapshot's ``request_base``. There is no
    ambient ``EWCP_ERP_BASE_URL`` fallback: a missing context or base fails
    closed before any ERP/client work.
    """
    context = current_delegated_erp_context()
    base = getattr(context, "request_base", None) if context is not None else None
    if not isinstance(base, str) or not base:
        raise SourceRefConfigError("delegated ERP request context is required")
    try:
        site = canonical_origin(base)
    except OriginInvalid as exc:
        raise SourceRefConfigError(
            "delegated ERP base is not a canonical root origin"
        ) from exc
    if site != base:
        raise SourceRefConfigError(
            "delegated ERP base is not a canonical root origin"
        )
    return site


def _q(value: str) -> str:
    return quote(value, safe="")


def _decode_segment(segment: str) -> str:
    """Strict canonical decode: canonical escape set, valid UTF-8 only."""
    if not isinstance(segment, str) or not segment:
        raise SourceRefConfigError("source ref segment is empty")
    if not _SAFE_SEGMENT.fullmatch(segment):
        raise SourceRefConfigError("source ref segment is not canonical")
    try:
        return unquote_to_bytes(segment).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SourceRefConfigError("source ref segment is not valid UTF-8") from exc


def doc_ref(site: str, doctype: str, name: str) -> dict[str, str]:
    """Canonical ref for one ERP document whose content entered a result."""
    return {
        "namespace": NS_DOC,
        "native_id": f"{_REF_VERSION}:{_q(site)}:{_q(doctype)}:{_q(name)}",
    }


def scope_ref(
    site: str, capability: str, target: str, params: Mapping[str, Any]
) -> dict[str, str]:
    """Canonical ref for the query scope a result was produced under.

    Always present — including for empty lists — so a result stays bound to
    (site, scope) even with no document refs.
    """
    canonical = json.dumps(
        {"capability": capability, "target": target, "params": params},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:32]
    return {
        "namespace": NS_SCOPE,
        "native_id": f"{_REF_VERSION}:{_q(site)}:{_q(target)}:{digest}",
    }


def parse_doc_ref(native_id: Any) -> tuple[str, str, str] | None:
    """Decode ``v1:{site}:{doctype}:{name}`` — None unless byte-canonical."""
    if not isinstance(native_id, str):
        return None
    parts = native_id.split(":")
    if len(parts) != 4 or parts[0] != _REF_VERSION:
        return None
    try:
        site = _decode_segment(parts[1])
        doctype = _decode_segment(parts[2])
        name = _decode_segment(parts[3])
    except SourceRefConfigError:
        return None
    if doc_ref(site, doctype, name)["native_id"] != native_id:
        return None
    return site, doctype, name


def parse_scope_ref(native_id: Any) -> tuple[str, str, str] | None:
    """Decode ``v1:{site}:{target}:{digest}`` — digest 32 lowercase hex."""
    if not isinstance(native_id, str):
        return None
    parts = native_id.split(":")
    if len(parts) != 4 or parts[0] != _REF_VERSION:
        return None
    digest = parts[3]
    if not _DIGEST.fullmatch(digest):
        return None
    try:
        site = _decode_segment(parts[1])
        target = _decode_segment(parts[2])
    except SourceRefConfigError:
        return None
    expected = f"{_REF_VERSION}:{_q(site)}:{_q(target)}:{digest}"
    if expected != native_id:
        return None
    return site, target, digest


def build_result_refs(
    site: str,
    capability: str,
    target: str,
    doc_names: list[str],
    scope_params: Mapping[str, Any],
) -> dict[str, Any]:
    """The evidence block for a completed personal ERP read."""
    return {
        "source_ref_schema": SOURCE_REF_SCHEMA,
        "erp_site_id": site,
        "source_refs": [doc_ref(site, target, name) for name in doc_names],
        "source_scope_ref": scope_ref(
            site, capability, target, scope_params
        ),
    }


def is_ap_non_document_row(row: Mapping[str, Any]) -> bool:
    """The ONE row shape that may be retained without a document identity.

    Frappe's ``init_subtotal_row("Total")`` marker is ``{party: 'Total',
    bold: 1}`` with no voucher fields. The parser keeps it as an ambiguous
    observation when the envelope's ``add_total_row`` flag is absent (it
    cannot prove the row is a total), so provenance must keep it too — but
    with NO fabricated document ref. The exception is deliberately narrow:
    any other identity-less row fails closed, so a real business record can
    never be smuggled through as a "non-document" observation.
    """
    return (
        row.get("party") == "Total"
        and bool(row.get("bold"))
        and not row.get("voucher_no")
        and not row.get("voucher_type")
    )


class ApRowIdentities(NamedTuple):
    """Pre-projection AP identities, in native row order.

    ``refs``/``names`` hold one entry per document-naming row (a repeated
    approved voucher keeps its own ordered entry); ``identityless`` counts
    the retained non-document rows, so callers can record honest partial
    lineage instead of claiming complete coverage.
    """

    refs: list[dict[str, str]]
    names: list[str]
    identityless: int


def ap_row_identities(
    site: str, rows: Iterable[Mapping[str, Any]]
) -> ApRowIdentities:
    """Pre-projection AP row identities → (refs, voucher numbers, identityless).

    Each report row that names a document contributes exactly one canonical
    ref, in row order. A row with only ONE of the two identity fields is a
    partial identity and fails closed — a real row can never drop its voucher
    to become "identity-less". A row with neither field is admitted only when
    it is the source-grounded subtotal marker (:func:`is_ap_non_document_row`);
    it is counted, never given a ref. Callers pass rows captured BEFORE output
    projection, so ``requested_fields`` minimization cannot erase lineage.
    """
    refs: list[dict[str, str]] = []
    names: list[str] = []
    identityless = 0
    for row in rows:
        if not isinstance(row, Mapping):
            raise SourceRefDenied("AP row is not an object")
        voucher_type = row.get("voucher_type")
        voucher_no = row.get("voucher_no")
        has_type = isinstance(voucher_type, str) and voucher_type != ""
        has_no = isinstance(voucher_no, str) and voucher_no != ""
        if not has_type and not has_no:
            if not is_ap_non_document_row(row):
                raise SourceRefDenied("AP row has no document identity")
            identityless += 1
            continue
        if not (has_type and has_no):
            raise SourceRefDenied("AP row identity is partial")
        if voucher_type not in AP_VOUCHER_TYPES:
            raise SourceRefDenied("AP row voucher_type is not an approved native type")
        refs.append(doc_ref(site, voucher_type, voucher_no))
        names.append(voucher_no)
    return ApRowIdentities(refs, names, identityless)


# -- scope normalization shared by producer and guard helper ------------------
#
# These are exact copies of the pipeline's established context normalizers
# (pipeline.py:97-108). Keeping one shared function here means the producer's
# scope ref and the consumer's reconstruction cannot drift.


def _as_list(value: Any) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, (list, tuple)):
        return [str(x) for x in value]
    text = str(value).strip()
    if text.startswith("["):
        try:
            return [str(x) for x in json.loads(text)]
        except ValueError:
            pass
    return [x.strip() for x in text.split(",") if x.strip()]


def _as_dict(value: Any) -> dict:
    if value is None or value == "":
        return {}
    if isinstance(value, dict):
        return dict(value)
    try:
        parsed = json.loads(str(value))
        return parsed if isinstance(parsed, dict) else {}
    except ValueError:
        return {}


def scope_binding(
    context: Mapping[str, Any],
) -> tuple[str, str, dict[str, Any]]:
    """Reconstruct the producer's (capability, target, params) exactly."""
    ctx = dict(context or {})
    capability = str(ctx.get("capability") or "")
    if capability == AP_CAPABILITY:
        # AP binds the canonical producing query only: the fixed native
        # report plus the required typed scope. Caller legacy report/
        # doctype/filters/fields/limit/name never reach the wire, so
        # they must not reach the binding either.
        return capability, AP_REPORT, {
            "company": str(ctx.get("company") or ""),
            "supplier": str(ctx.get("supplier") or ""),
            "report_date": str(ctx.get("report_date") or ""),
            "purpose": str(ctx.get("purpose") or ""),
            "requested_fields": sorted(
                set(_as_list(ctx.get("requested_fields")))
            ),
        }
    doctype = str(ctx.get("doctype") or "")
    report = str(ctx.get("report") or "")
    target = doctype or report or capability
    params = {
        "name": str(ctx.get("name") or ""),
        "fields": _as_list(ctx.get("fields")),
        "filters": _as_dict(ctx.get("filters")),
        "limit": int(ctx.get("limit") or 20),
        "report": report,
        "company": str(ctx.get("company") or ""),
    }
    return capability, target, params


# -- pure source authorization (no ERP/network) ------------------------------


def _check_tombstones(
    store: TombstoneReader,
    tenant_id: str,
    refs: Iterable[Mapping[str, Any]],
    expected_scope: Mapping[str, Any],
) -> None:
    """Any deny-use tombstone on a source ref or the scope ref denies reuse."""
    for ref in (*refs, expected_scope):
        try:
            hit = store.source_tombstone_hit(
                tenant_id, ref["namespace"], ref["native_id"]
            )
        except Exception as exc:  # noqa: BLE001 — tombstone outage denies
            raise SourceRefDenied("tombstone lookup failed") from exc
        if hit is not None and not isinstance(hit, Mapping):
            raise SourceRefDenied("tombstone row is malformed")
        if isinstance(hit, Mapping):
            disposition = hit.get("disposition")
            if not isinstance(disposition, str) or disposition not in {
                "deny_reuse",
                "purge_content_retain_audit",
                "allow_reuse",
            }:
                raise SourceRefDenied("tombstone row is malformed")
            if disposition in DENY_USE_DISPOSITIONS:
                raise SourceRefDenied("source is revoked for reuse")


def _require_ap_source_refs(
    *,
    tenant_id: str,
    bindings: list[tuple[Mapping[str, Any], Mapping[str, Any]]],
    expected_site: str,
    expected_scope: Mapping[str, Any],
    store: TombstoneReader,
) -> None:
    """AP personal result: canonical per-voucher refs + the fixed report scope.

    AP is report-based: every document-naming row carries its own native
    voucher type+number, so the canonical refs are the *rows*, not a caller
    doctype. The scope ref binds the fixed ``Accounts Payable`` query
    (company/supplier/as-of/fields), so a caller's legacy ``doctype`` label is
    irrelevant here — it neither reaches the producing query nor the binding
    (``scope_binding`` excludes it) and the EVIDENCE doctype must stay empty,
    which is the authoritative check. Report rows may repeat an approved
    voucher, so refs are validated in ORDER with multiplicity preserved (no
    doc/list-style global uniqueness). Legacy or mismatched evidence denies
    before any ERP client is constructed.
    """
    if not bindings:
        raise SourceRefDenied("no attempt evidence")
    for evidence, _result in bindings:
        if not isinstance(evidence, Mapping):
            raise SourceRefDenied("evidence is not an object")
        if (
            evidence.get("capability") != AP_CAPABILITY
            or evidence.get("report") != AP_REPORT
        ):
            raise SourceRefDenied("evidence capability/report mismatch")
        if str(evidence.get("doctype") or ""):
            raise SourceRefDenied("AP evidence must not carry a doctype")
        if evidence.get("source_ref_schema") != SOURCE_REF_SCHEMA:
            raise SourceRefDenied("legacy evidence without source refs")
        if evidence.get("erp_site_id") != expected_site:
            raise SourceRefDenied("evidence site mismatch")
        identityless = evidence.get("identityless_rows")
        if (
            isinstance(identityless, bool)
            or not isinstance(identityless, int)
            or identityless < 0
        ):
            raise SourceRefDenied("identityless observation count is malformed")
        if evidence.get("source_refs_complete") is not (identityless == 0):
            raise SourceRefDenied("source ref completeness is inconsistent")
        doc_ids = evidence.get("source_doc_ids")
        if not isinstance(doc_ids, list) or any(
            not isinstance(value, str) or not value for value in doc_ids
        ):
            raise SourceRefDenied("source document ids are malformed")
        refs = evidence.get("source_refs")
        if not isinstance(refs, list) or len(refs) != len(doc_ids):
            raise SourceRefDenied("source ref count mismatch")
        for ref, doc_id in zip(refs, doc_ids):
            if not isinstance(ref, Mapping) or ref.get("namespace") != NS_DOC:
                raise SourceRefDenied("document ref is malformed")
            parsed = parse_doc_ref(ref.get("native_id"))
            if parsed is None:
                raise SourceRefDenied("document ref is not canonical")
            site, voucher_type, name = parsed
            if (
                site != expected_site
                or voucher_type not in AP_VOUCHER_TYPES
                or name != doc_id
            ):
                raise SourceRefDenied("document ref does not match the AP evidence")
        if evidence.get("source_scope_ref") != expected_scope:
            raise SourceRefDenied("scope ref does not match the persisted query")
        _check_tombstones(store, tenant_id, refs, expected_scope)


def require_source_refs(
    *,
    tenant_id: str,
    context: Mapping[str, Any],
    attempt_bindings: Iterable[tuple[Mapping[str, Any], Mapping[str, Any]]],
    expected_site: str,
    store: TombstoneReader,
) -> None:
    """Deny unless every attempt carries canonical, current source refs.

    Pure: only reads the persisted context/evidence and the tombstone store.
    The caller (RB2) must run artifact/SHA/principal binding before this and
    must not construct an ERP client or perform whoami until it returns.
    """
    try:
        capability, target, params = scope_binding(context)
    except (TypeError, ValueError) as exc:
        raise SourceRefDenied("source scope context is malformed") from exc
    bindings = list(attempt_bindings)
    if not bindings:
        raise SourceRefDenied("no attempt evidence")
    expected_scope = scope_ref(expected_site, capability, target, params)
    if capability == AP_CAPABILITY:
        _require_ap_source_refs(
            tenant_id=tenant_id,
            bindings=bindings,
            expected_site=expected_site,
            expected_scope=expected_scope,
            store=store,
        )
        return
    if capability not in {"erp_read_doc", "erp_read_list"}:
        raise SourceRefDenied("capability has no personal source refs")
    expected_doctype = str(context.get("doctype") or "")
    expected_name = str(context.get("name") or "")

    for evidence, _result in bindings:
        if not isinstance(evidence, Mapping):
            raise SourceRefDenied("evidence is not an object")
        if (
            evidence.get("capability") != capability
            or evidence.get("doctype") != expected_doctype
        ):
            raise SourceRefDenied("evidence capability/doctype mismatch")
        if evidence.get("source_ref_schema") != SOURCE_REF_SCHEMA:
            raise SourceRefDenied("legacy evidence without source refs")
        if evidence.get("erp_site_id") != expected_site:
            raise SourceRefDenied("evidence site mismatch")

        doc_ids = evidence.get("source_doc_ids")
        if not isinstance(doc_ids, list) or any(
            not isinstance(value, str) or not value for value in doc_ids
        ):
            raise SourceRefDenied("source document ids are malformed")
        if capability == "erp_read_doc" and doc_ids != [expected_name]:
            raise SourceRefDenied("single-document ref does not match request")

        refs = evidence.get("source_refs")
        if not isinstance(refs, list) or len(refs) != len(doc_ids):
            raise SourceRefDenied("source ref count mismatch")
        for ref, doc_id in zip(refs, doc_ids):
            if not isinstance(ref, Mapping) or ref.get("namespace") != NS_DOC:
                raise SourceRefDenied("document ref is malformed")
            parsed = parse_doc_ref(ref.get("native_id"))
            if parsed is None:
                raise SourceRefDenied("document ref is not canonical")
            site, doctype, name = parsed
            if (
                site != expected_site
                or doctype != expected_doctype
                or name != doc_id
            ):
                raise SourceRefDenied("document ref does not match evidence")

        if evidence.get("source_scope_ref") != expected_scope:
            raise SourceRefDenied("scope ref does not match the persisted query")

        _check_tombstones(store, tenant_id, refs, expected_scope)
