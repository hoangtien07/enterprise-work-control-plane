"""W2 delegated-ERP site assertion — CONTRACT_V4 §3/§4/§5/§7.2 exact source.

canonical_origin is comparison-only: it never rewrites a destination.
from_env is a pure classifier; the factory wraps it through
load_delegated_site_config into an explicit unavailable sentinel, so a
malformed delegated-site config never fails startup.
"""

from __future__ import annotations

import ipaddress
import re
import urllib.parse
from dataclasses import dataclass
from os import environ as _environ
from typing import Any, Iterable, Mapping

import idna

KIND_MAX = 32
ACTOR_MAX = 160
SUBJECT_MAX = 320
MATERIAL_MAX = 2048
SITE_MAX = 512
HOST_MAX = 253
LABEL_MAX = 63
RAW_URL_MAX = 512
CANONICAL_MAX = 512

ENV_BASE_URL = "EWCP_ERP_BASE_URL"
ENV_SITE_ALIASES = "EWCP_DELEGATED_ERP_SITE_ALIASES"

ACTOR_RE = re.compile(r"[a-z][a-z0-9_]*:[A-Za-z0-9][A-Za-z0-9_.@-]{0,127}")
B64_RE = re.compile(r"^[A-Za-z0-9\-._~+/]+=*$")
DELEGATED_NAMES = frozenset({
    "x-ewcp-actor",
    "x-ewcp-delegated-erp-token",
    "x-ewcp-delegated-erp-subject",
    "x-ewcp-delegated-erp-auth-kind",
    "x-ewcp-delegated-erp-site",
})
VALID_KINDS = ("oauth_bearer", "frappe_api_key")


class OriginInvalid(ValueError):
    """Typed defect; reason is internal/test-only, never a caller string."""


def _bytes(value: str) -> int:
    return len(value.encode("utf-8"))


def _vchar(value: str) -> bool:
    return all(0x21 <= ord(ch) <= 0x7E for ch in value)


def canonical_origin(value: str) -> str:
    """CONTRACT_V4 §3.1 — exact, non-lossy. Raises OriginInvalid."""
    if not isinstance(value, str):
        raise OriginInvalid("not_string")
    if _bytes(value) > RAW_URL_MAX:
        raise OriginInvalid("too_long")
    for ch in value:
        code = ord(ch)
        if code < 0x20 or code == 0x7F:
            raise OriginInvalid("control")
        if ch == " ":
            raise OriginInvalid("space")
        if ch == "\\":
            raise OriginInvalid("backslash")
    prefix = value.split(":", 1)[0] if ":" in value else ""
    if prefix not in ("http", "https"):
        if prefix.lower() in ("http", "https") and prefix != prefix.lower():
            raise OriginInvalid("scheme_not_lowercase")
        raise OriginInvalid("unsupported_scheme")
    try:
        parts = urllib.parse.urlsplit(value)
    except ValueError:
        raise OriginInvalid("ipv6_malformed")
    if parts.username or parts.password:
        raise OriginInvalid("userinfo")
    if parts.query:
        raise OriginInvalid("query")
    if parts.fragment:
        raise OriginInvalid("fragment")
    if not parts.netloc:
        raise OriginInvalid("empty_host")
    if parts.path not in ("", "/"):
        raise OriginInvalid("non_root_path")

    netloc = parts.netloc
    port_str: str | None = None
    host_out: str | None = None
    if netloc.startswith("["):
        end = netloc.find("]")
        if end < 0:
            raise OriginInvalid("ipv6_malformed")
        inner = netloc[1:end]
        rest = netloc[end + 1:]
        if "%" in inner:
            raise OriginInvalid("zone_id")
        try:
            addr = ipaddress.IPv6Address(inner)
        except Exception:
            raise OriginInvalid("bracket_not_ipv6")
        host_out = "[" + addr.compressed + "]"
        if rest:
            if not rest.startswith(":"):
                raise OriginInvalid("ipv6_malformed")
            port_str = rest[1:]
    else:
        if netloc.count(":") > 1:
            raise OriginInvalid("unbracketed_ipv6")
        if ":" in netloc:
            host_part, port_str = netloc.rsplit(":", 1)
        else:
            host_part = netloc
        if not host_part:
            raise OriginInvalid("empty_host")
        host = host_part
        if re.fullmatch(r"[0-9.]+", host):
            parts4 = host.split(".")
            if len(parts4) != 4 or any(not p.isdigit() for p in parts4):
                raise OriginInvalid("ipv4_invalid")
            for p in parts4:
                if len(p) > 1 and p.startswith("0"):
                    raise OriginInvalid("ipv4_leading_zero")
                if int(p) > 255:
                    raise OriginInvalid("ipv4_invalid")
            host_out = ".".join(str(int(p)) for p in parts4)
        else:
            if host.endswith("."):
                host = host[:-1]
            if host.endswith("."):
                raise OriginInvalid("trailing_dot")
            if not host:
                raise OriginInvalid("empty_host")
            out_labels = []
            for label in host.split("."):
                if not label:
                    raise OriginInvalid("empty_label")
                try:
                    encoded = idna.encode(label, uts46=True, transitional=False).decode("ascii").lower()
                except Exception:
                    raise OriginInvalid("idna_invalid")
                if _bytes(encoded) > LABEL_MAX:
                    raise OriginInvalid("label_too_long")
                out_labels.append(encoded)
            host_out = ".".join(out_labels)
            if _bytes(host_out) > HOST_MAX:
                raise OriginInvalid("host_too_long")

    port: int | None = None
    if port_str is not None:
        if port_str == "":
            raise OriginInvalid("port_empty")
        if not port_str.isdigit():
            raise OriginInvalid("port_not_digits")
        if len(port_str) > 1 and port_str.startswith("0"):
            raise OriginInvalid("port_leading_zero")
        port = int(port_str)
        if not (1 <= port <= 65535):
            raise OriginInvalid("port_out_of_range")
        if (prefix == "https" and port == 443) or (prefix == "http" and port == 80):
            port = None

    out = f"{prefix}://{host_out}"
    if port is not None:
        out += f":{port}"
    if _bytes(out) > CANONICAL_MAX:
        raise OriginInvalid("canonical_too_long")
    return out


def delegated_site_origin(url: str) -> str | None:
    """CONTRACT_V4 dispatch predicate — canonical origin or None."""
    try:
        return canonical_origin(url)
    except OriginInvalid:
        return None


def material_ok(kind: str, value: str) -> bool:
    """CONTRACT_V4 §4/§5.6 material grammar per resolved kind."""
    if not value or _bytes(value) > MATERIAL_MAX:
        return False
    if kind == "frappe_api_key":
        if value.count(":") != 1:
            return False
        for part in value.split(":"):
            if not (1 <= _bytes(part) <= 512) or not _vchar(part):
                return False
        return True
    return bool(B64_RE.fullmatch(value))


class ErpSiteConfigError(ValueError):
    """Internal classifier fault; never surfaces to callers."""


class UnavailableSiteConfig:
    """Sentinel stored on app state when the delegated-site config load
    failed — distinct from None (unconfigured) only for diagnosis; both
    deny delegated requests identically."""
    __slots__ = ()


@dataclass(frozen=True)
class DelegatedErpSiteConfig:
    base: str
    aliases: frozenset
    origins: frozenset

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "DelegatedErpSiteConfig | None":
        env = _environ if environ is None else environ
        base = (env.get(ENV_BASE_URL) or "").strip()
        raw_aliases = env.get(ENV_SITE_ALIASES) or ""
        entries = [e.strip(" ") for e in raw_aliases.split(",")] if raw_aliases.strip() else []
        if not base:
            if entries:
                raise ErpSiteConfigError("aliases without base")
            return None
        try:
            canon = canonical_origin(base)
        except OriginInvalid as exc:
            raise ErpSiteConfigError("base_not_canonical") from exc
        if canon != base:
            raise ErpSiteConfigError("base_not_canonical")
        aliases: set[str] = set()
        for entry in entries:
            if not entry:
                raise ErpSiteConfigError("alias_invalid")
            try:
                canon_a = canonical_origin(entry)
            except OriginInvalid as exc:
                raise ErpSiteConfigError("alias_invalid") from exc
            except OriginInvalid as exc:
                raise ErpSiteConfigError("alias_invalid") from exc
            aliases.add(canon_a)
        return cls(base=canon, aliases=frozenset(aliases), origins=frozenset({canon} | aliases))


def load_delegated_site_config(
    environ: Mapping[str, str] | None = None,
) -> "DelegatedErpSiteConfig | None | UnavailableSiteConfig":
    """Factory wrapper — catches the classifier fault into the sentinel;
    no partial alias adoption, no config values in the outcome."""
    try:
        return DelegatedErpSiteConfig.from_env(environ)
    except ErpSiteConfigError:
        return UnavailableSiteConfig()


def validate_site_base(base: str) -> None:
    """Constructor revalidation — a bypassed loader cannot reach a
    path/non-canonical destination (CONTRACT_V4 §7.2)."""
    if delegated_site_origin(base) != base:
        raise ValueError("base_not_canonical")


@dataclass(frozen=True)
class GuardDenial:
    status: int
    code: str


@dataclass(frozen=True)
class GuardAccept:
    auth_kind: str
    material: str
    subject: str
    site: str | None
    actor: str


def evaluate_delegated_guard(
    raw_headers,
    config,
    *,
    route: str,
    tenant_mode: str,
):
    """CONTRACT_V4 §5 steps 1-7; raw ASGI pair list (duplicates kept)."""
    pairs = [
        ((n.decode("latin-1") if isinstance(n, bytes) else n).lower(),
         (v.decode("latin-1") if isinstance(v, bytes) else v))
        for n, v in raw_headers
    ]
    headers: dict[str, str] = {}
    duplicates: set[str] = set()
    for name, value in pairs:
        if name in headers:
            duplicates.add(name)
        headers[name] = value

    if tenant_mode == "dev":
        return GuardDenial(503, "delegated_erp_requires_tenant_auth")
    if "x-ewcp-api-key" not in headers and "x-api-key" not in headers:
        return GuardDenial(
            401,
            "unauthenticated" if route == "erp_reads" else "missing_or_invalid_api_key",
        )
    if config is None or isinstance(config, UnavailableSiteConfig):
        return GuardDenial(503, "delegated_erp_unavailable")
    if duplicates & DELEGATED_NAMES:
        return GuardDenial(401, "delegated_erp_identity_required")

    actor = headers.get("x-ewcp-actor")
    token = headers.get("x-ewcp-delegated-erp-token")
    subject = headers.get("x-ewcp-delegated-erp-subject")
    kind = headers.get("x-ewcp-delegated-erp-auth-kind")
    site = headers.get("x-ewcp-delegated-erp-site")
    origins = set(config.origins)

    if not actor or not token or not subject:
        return GuardDenial(401, "delegated_erp_identity_required")
    if _bytes(actor) > ACTOR_MAX or not ACTOR_RE.fullmatch(actor):
        return GuardDenial(401, "delegated_erp_identity_required")
    if _bytes(subject) > SUBJECT_MAX or not _vchar(subject) or subject.casefold() == "guest":
        return GuardDenial(401, "delegated_erp_identity_required")
    if kind is None:
        if site is not None:
            return GuardDenial(401, "delegated_erp_identity_required")
        if material_ok("oauth_bearer", token):
            return GuardAccept("oauth_bearer", token, subject, None, actor)
        return GuardDenial(401, "delegated_erp_identity_required")
    if kind == "" or kind not in VALID_KINDS or _bytes(kind) > KIND_MAX:
        return GuardDenial(401, "delegated_erp_auth_kind_unsupported")
    if not material_ok(kind, token):
        return GuardDenial(401, "delegated_erp_identity_required")
    if site is None:
        if kind == "frappe_api_key":
            return GuardDenial(403, "delegated_erp_site_mismatch")
        return GuardAccept("oauth_bearer", token, subject, None, actor)
    if _bytes(site) > SITE_MAX:
        return GuardDenial(401, "delegated_erp_identity_required")
    try:
        canonical = canonical_origin(site)
    except OriginInvalid:
        return GuardDenial(403, "delegated_erp_site_mismatch")
    if canonical != site or site not in origins:
        return GuardDenial(403, "delegated_erp_site_mismatch")
    return GuardAccept(kind, token, subject, site, actor)
