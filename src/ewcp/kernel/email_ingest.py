"""P2a email-intake spike — MIME -> governed intake helpers.

Channel-agnostic pure logic: parse an RFC822 message into
`ParsedEmail`, check a sender against a per-tenant allowlist, map
attachments onto a routed spec's declared input slots, and derive the
idempotency key from Message-ID. The API layer (`POST /intake/email`)
owns auth/caps/dispatch; a v2 IMAP poller would reuse this module
unchanged.

Deterministic attachment mapping — a guessed slot silently corrupts
the input set, so ambiguous files are reported `unmapped` instead:
  1. filename stem matches the input name exactly, or starts with
     `<name>_` / `<name>-` (tenant convention: `receipts-t9.xlsx`
     fills the `receipts` slot);
  2. exactly one declared input accepts the extension;
  3. otherwise unmapped.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr
from pathlib import Path

from ewcp.kernel.outcome import OutcomeSpec


@dataclass(frozen=True)
class ParsedEmail:
    """One inbound email, reduced to what intake needs. `attachments`
    are (basename, bytes) — decoded payload only."""

    sender: str  # lowercased address from From:
    subject: str
    text: str  # best-effort plain body
    message_id: str
    attachments: tuple[tuple[str, bytes], ...]


def _part_text(part) -> str:
    try:
        content = part.get_content()
        return content if isinstance(content, str) else ""
    except Exception:
        payload = part.get_payload(decode=True)
        if payload is None:
            return ""
        if isinstance(payload, str):
            return payload
        charset = part.get_content_charset() or "utf-8"
        try:
            return payload.decode(charset, "replace")
        except LookupError:
            return payload.decode("utf-8", "replace")


def _plain_text(msg) -> str:
    """First non-attachment text/plain part; fall back to a stripped
    text/html so HTML-only mail still carries an intent."""
    if msg.is_multipart():
        for p in msg.walk():
            if (
                p.get_content_type() == "text/plain"
                and p.get_content_disposition() != "attachment"
            ):
                return _part_text(p)
        for p in msg.walk():
            if (
                p.get_content_type() == "text/html"
                and p.get_content_disposition() != "attachment"
            ):
                return re.sub(r"<[^>]+>", " ", _part_text(p))
        return ""
    ctype = msg.get_content_type()
    if ctype == "text/plain":
        return _part_text(msg)
    if ctype == "text/html":
        return re.sub(r"<[^>]+>", " ", _part_text(msg))
    return ""


def parse_mime(raw: bytes) -> ParsedEmail:
    """Parse one RFC822 message. Never raises on malformed input —
    an unparseable message comes back with empty fields (the caller
    rejects a missing sender as a bad request)."""
    try:
        msg = BytesParser(policy=policy.default).parsebytes(raw)
    except Exception:
        return ParsedEmail("", "", "", "", ())
    sender = parseaddr(str(msg.get("From", "")))[1].strip().lower()
    subject = str(msg.get("Subject", "") or "").strip()
    message_id = str(msg.get("Message-ID", "") or "").strip()
    attachments = []
    for part in msg.walk():
        if part.is_multipart():
            continue
        name = part.get_filename()
        if not name:
            continue
        payload = part.get_payload(decode=True)
        if payload is None or isinstance(payload, str):
            continue
        attachments.append((Path(name).name, bytes(payload)))
    return ParsedEmail(
        sender, subject, _plain_text(msg), message_id, tuple(attachments)
    )


def parse_email_tokens(raw: str) -> dict[str, str]:
    """`EWCP_EMAIL_TOKENS` — mail-relay credential -> tenant.
    Same dual format as EWCP_TENANT_KEYS: JSON {"token": "tenant"} or
    comma-separated "token:tenant" pairs."""
    raw = raw.strip()
    if not raw:
        return {}
    if raw.startswith("{"):
        return {
            str(k).strip(): str(v).strip()
            for k, v in json.loads(raw).items()
        }
    out = {}
    for pair in raw.split(","):
        k, _, t = pair.partition(":")
        if k.strip() and t.strip():
            out[k.strip()] = t.strip()
    return out


def parse_allowlist(raw: str) -> dict[str, tuple[str, ...]]:
    """`EWCP_EMAIL_SENDERS` — tenant -> allowed sender patterns
    (lowercased). JSON {"tenant": ["a@b.c", "*@corp.vn"]} or
    "tenant:a@b.c|*@corp.vn,tenant2:x@y.z"."""
    raw = raw.strip()
    if not raw:
        return {}
    if raw.startswith("{"):
        data = json.loads(raw)
        return {
            str(k).strip(): tuple(
                str(s).strip().lower() for s in (v or [])
            )
            for k, v in data.items()
        }
    out: dict[str, tuple[str, ...]] = {}
    for pair in raw.split(","):
        tenant, _, pats = pair.partition(":")
        pats = tuple(
            p.strip().lower() for p in pats.split("|") if p.strip()
        )
        if tenant.strip() and pats:
            out[tenant.strip()] = pats
    return out


def sender_allowed(sender: str, patterns) -> bool:
    """Exact address or glob (`*@corp.vn`) — fail-closed: an empty
    pattern set denies everyone."""
    s = sender.strip().lower()
    return bool(s) and any(fnmatch.fnmatchcase(s, p) for p in patterns)


def sender_hash(sender: str) -> str:
    """Sender identity for context/metrics — digest only, never the
    address itself (PII)."""
    return hashlib.sha256(sender.strip().lower().encode()).hexdigest()[:16]


def message_id_key(message_id: str) -> str:
    """Idempotency key for relay redelivery — Message-ID is
    sender-controlled metadata, so only its digest reaches the
    idempotency_keys table."""
    return "email:" + hashlib.sha256(
        unicodedata.normalize("NFC", message_id.strip()).encode()
    ).hexdigest()[:40]


def _accepts(req, ext: str) -> bool:
    return ext in {
        a.strip().lower() for a in req.accept.split(",") if a.strip()
    }


def map_attachments(
    spec: OutcomeSpec, attachments
) -> tuple[dict[str, list[tuple[str, bytes]]], list[str]]:
    """Assign each (filename, bytes) to a declared input name.

    Returns (uploads, unmapped_names). Rule order — name match, then
    unique-extension; anything else stays unmapped and is surfaced to
    the caller rather than guessed into a slot."""
    uploads: dict[str, list[tuple[str, bytes]]] = {}
    unmapped: list[str] = []
    for name, data in attachments:
        ext = Path(name).suffix.lower()
        stem = Path(name).stem.lower().replace(" ", "_")
        slot = None
        for r in spec.requires_inputs:
            n = r.name.lower()
            if (
                stem == n
                or stem.startswith(n + "_")
                or stem.startswith(n + "-")
            ):
                slot = r.name
                break
        if slot is None:
            cands = [
                r.name
                for r in spec.requires_inputs
                if ext and _accepts(r, ext)
            ]
            if len(cands) == 1:
                slot = cands[0]
        if slot is None:
            unmapped.append(name)
            continue
        uploads.setdefault(slot, []).append((name, data))
    return uploads, unmapped
