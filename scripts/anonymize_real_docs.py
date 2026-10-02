"""Extract real PDF texts -> anonymize -> fixture .txt files.

Anonymization: deterministic substitution of MST, company names, person
names, amounts, invoice/doc numbers, dates, addresses, phones, bank
accounts, flight/HAWB/customs numbers. Structure and field labels kept
verbatim — parsers test against real layout, never real data.

VAT-invoice arithmetic is kept consistent: line amounts are scaled by
one ratio, tax is recomputed as rate*subtotal, total = subtotal+tax —
a correct recon pipeline must not flag our own fixtures.

The substitution maps (REAL/MONEY/DATES) contain ORIGINAL customer data
and therefore MUST NOT be committed. They live in
`anonymize_real_docs_maps.py` next to this script — gitignored, shipped
only alongside the private source docs. Regeneration requires both.
"""
import glob
import hashlib
import json
import os
import re
import sys

from pypdf import PdfReader

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
try:
    from anonymize_real_docs_maps import REAL, MONEY, DATES  # noqa: E501
except ImportError:
    sys.exit(
        "anonymize_real_docs_maps.py missing — it holds ORIGINAL customer "
        "data and is gitignored; keep it next to the private source docs."
    )

SRC_DIR = os.environ.get("ANON_SRC", "<ZIP_EXTRACT_DIR>")
OUT = os.environ.get(
    "ANON_OUT",
    os.path.join(os.path.dirname(SCRIPT_DIR),
                 "fixtures", "recon", "real_anonymized"),
)

# --- deterministic fake generators -----------------------------------------
def fake_mst(real: str) -> str:
    d = int(hashlib.sha256(real.encode()).hexdigest(), 16)
    return f"09{d % 10**8:08d}"

# Money tokens only: must contain a '.' or ',' separator and stand alone
# (word-boundary) — bare digit runs are identifiers/dates, not money.
_MONEY_TOKEN = re.compile(
    r"(?<![\w.%/-])(?=\d[\d.,]*[.,])\d[\d.,]*\d(?![\w.,%])"
)
_LABELED_SUB = re.compile(r"Cộng tiền hàng[^:]*:\s*([\d.,]+)")
_LABELED_TAX = re.compile(r"(?:Tiền thuế GTGT|Cộng tiền thuế GTGT)[^:]*:\s*([\d.,]+)")
_LABELED_TOT = re.compile(
    r"(?:Tổng\s+(?:cộng\s+)?tiền thanh toán|Tổng cộng tiền thanh toán)[^:]*:\s*([\d.,]+)"
)
_VAT_MARK = re.compile(r"HÓA ĐƠN GIÁ TRỊ GIA TĂNG|VAT INVOICE", re.I)


def _num(token: str) -> int | None:
    """Parse a VN/EN money token to an int — trailing `,NN`/`.NN` decimals
    are dropped before digit extraction."""
    s = re.sub(r"[.,]\d{1,2}$", "", token)
    s = re.sub(r"[^\d]", "", s)
    return int(s) if s else None


def _fmt_like(token: str, value: int) -> str:
    """Render value with the same separator style as the original token."""
    if "," in token:  # VN style: dots thousands, comma decimals
        if token.endswith(",00"):
            return f"{value:,}".replace(",", ".") + ",00"
        return f"{value:,}".replace(",", ".")
    if "." in token:
        if token.endswith(".00"):
            return f"{value:,}.00"
        return f"{value:,}"
    return str(value)


def _amount_of(line: str) -> str | None:
    """The line-amount money token of an invoice row: last token, or the
    token right before '%' when the row carries a tax rate."""
    if "%" in line:
        head = line.split("%", 1)[0]
        toks = _MONEY_TOKEN.findall(head)
        return toks[-1] if len(toks) >= 2 else None
    toks = _MONEY_TOKEN.findall(line)
    return toks[-1] if len(toks) >= 3 else None


def _line_rows(text: str) -> list[tuple[int, str, str | None, str | None]]:
    """(row_start, line, amount_token, tax_token) for invoice rows —
    lines starting with a row number carrying money columns."""
    rows = []
    for m in re.finditer(r"^\s*\d+\s+\D.*$", text, re.M):
        line = m.group(0)
        amt = _amount_of(line)
        if amt is None:
            continue
        tax = None
        if "%" in line:
            post = _MONEY_TOKEN.findall(line.split("%", 1)[1])
            tax = post[0] if post else None
        rows.append((m.start(), line, amt, tax))
    return rows


def _replace_token_at(text: str, start: int, old: str, new: str) -> str:
    """Replace the first occurrence of `old` at/after `start`."""
    idx = text.find(old, start)
    return text if idx < 0 else text[:idx] + new + text[idx + len(old):]


def scramble_vat(raw: str) -> str:
    """Arithmetic-consistent anonymization for VAT invoice text.

    Every money token scales by one deterministic factor; the labeled
    subtotal is then DERIVED from the scaled line amounts (subtotal =
    sum(lines) by construction), tax = round(sub*rate), total = sub+tax —
    a correct recon pipeline must not flag our own fixtures.
    """
    if not _VAT_MARK.search(raw):
        return raw
    h = int(hashlib.sha256(raw.encode()).hexdigest(), 16)
    factor = 0.6 + (h % 600) / 1000  # 0.6x–1.2x of original magnitude

    m_sub, m_tax, m_tot = (
        _LABELED_SUB.search(raw), _LABELED_TAX.search(raw),
        _LABELED_TOT.search(raw))
    rate = 0.0
    if m_sub and m_tax:
        raw_sub, raw_tax = _num(m_sub.group(1)), _num(m_tax.group(1))
        if raw_sub and raw_tax is not None:
            rate = raw_tax / raw_sub

    def _scale(m):
        v = _num(m.group(0))
        return _fmt_like(m.group(0), int(round(v * factor))) if v else m.group(0)
    out = _MONEY_TOKEN.sub(_scale, raw)

    rows = _line_rows(out)
    if rows and m_sub and m_tax and m_tot:
        sub_total = sum(_num(a) or 0 for _, _, a, _ in rows)
        tax_total = round(sub_total * rate)
        grand = sub_total + tax_total
        # relabel the (already scaled) labeled tokens to exact values
        for pattern, value in (
            (_LABELED_SUB, sub_total), (_LABELED_TAX, tax_total),
            (_LABELED_TOT, grand),
        ):
            mm = pattern.search(out)
            if mm:
                out = (out[:mm.start(1)]
                       + _fmt_like(mm.group(1), value)
                       + out[mm.end(1):])
        # line-level tax column: nudge largest so sum == labeled tax
        tax_rows = [(pos, t) for pos, _, _, t in rows if t]
        delta_t = tax_total - sum(_num(t) or 0 for _, t in tax_rows)
        if tax_rows and delta_t:
            pos, tok = max(tax_rows, key=lambda x: _num(x[1]) or 0)
            out = _replace_token_at(
                out, pos, tok, _fmt_like(tok, (_num(tok) or 0) + delta_t))
    return out


def scrub(text: str) -> str:
    # Static maps first: originals -> fakes everywhere (VAT-invoice amounts
    # get anonymized a second time by the scaler below — still consistent).
    for k, v in {**REAL, **MONEY, **DATES}.items():
        text = text.replace(k, v)
    if _VAT_MARK.search(text):
        # The scaler rewrites every remaining money token by one ratio and
        # re-derives the labeled triple — keeps sub+tax==total and
        # sum(lines)==subtotal. Applying MONEY afterwards instead would
        # corrupt scaled tokens that collide with original keys.
        text = scramble_vat(text)
    # generic: any remaining 10-11 digit MST-like run -> fake
    text = re.sub(r"\b01\d{8}\b", lambda m: fake_mst(m.group(0)), text)
    return text


def _leak_tokens() -> set[str]:
    """Every original token, plus its digits-only form — catches the same
    value written with different separators (1018172029 vs 101-817-2029)."""
    toks = set()
    for k in {**REAL, **MONEY, **DATES}:
        toks.add(k)
        # separator-variant coverage only for pure-digit keys — a normalized
        # form of a text/date key collides inside unrelated digit runs
        if k.isdigit() and len(k) >= 8:
            toks.add(re.sub(r"\D", "", k))
    return toks


def main() -> None:
    src = sorted(glob.glob(os.path.join(SRC_DIR, "*.pdf")))
    if not src:
        sys.exit(f"no source PDFs under {SRC_DIR!r} — refusing to touch {OUT}")
    os.makedirs(OUT, exist_ok=True)

    raws, cleaned = {}, {}
    manifest = []
    for p in src:
        name = os.path.basename(p)
        if name.startswith("z777"):  # scanned, no text layer
            manifest.append({"file": name, "skipped": "no text layer (scan)"})
            continue
        raw = "\n".join(pg.extract_text() or "" for pg in PdfReader(p).pages)
        clean = scrub(raw)
        out_name = name.replace(".pdf", ".txt").replace(" ", "_")
        with open(os.path.join(OUT, out_name), "w") as f:
            f.write(clean)
        raws[out_name], cleaned[out_name] = raw, clean
        manifest.append({
            "file": name, "fixture": out_name,
            "pages": len(PdfReader(p).pages),
            "sha256": hashlib.sha256(clean.encode()).hexdigest()[:16],
        })
    if not cleaned:
        sys.exit("no PDFs produced text — manifest left untouched")

    # leak check: flag a token only when the ORIGINAL raw text carried it —
    # fake_mst/fake_money can generate strings equal to tokens that were
    # never in this doc set (collision ≠ leak). Digit-normalized compare
    # catches the same value written with different separators.
    toks = _leak_tokens()
    leaks = []
    for name, clean in cleaned.items():
        raw = raws[name]
        raw_digits = re.sub(r"\D", "", raw)
        clean_digits = re.sub(r"\D", "", clean)
        for tok in toks:
            if tok.isdigit() and len(tok) >= 8:
                # pure-digit keys (accounts, MSTs): separator variants count
                digits = re.sub(r"\D", "", tok)
                if digits in raw_digits and digits in clean_digits:
                    leaks.append((name, f"{tok} (digits-normalized)"))
                continue
            if "." in tok or "," in tok:
                # money-shaped tokens: standalone occurrences only — a bare
                # substring match trips inside longer digit runs
                pat = re.compile(
                    r"(?<![\d.,])" + re.escape(tok) + r"(?![\d.,])"
                )
                if pat.search(raw) and pat.search(clean):
                    leaks.append((name, tok))
            elif tok in raw and tok in clean:
                leaks.append((name, tok))
    if leaks:
        print("LEAKS — fixtures rejected:", leaks)
        sys.exit(1)

    with open(os.path.join(OUT, "_manifest.json"), "w") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
    print("leaks: NONE")
    print("files:", len(os.listdir(OUT)))


if __name__ == "__main__":
    main()
