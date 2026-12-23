"""Indian GST helpers: GSTIN validation (format + checksum) and tax-split rules.

Rates are configuration: the GST rate structure changes by notification (the September 2025 rationalisation
moved most goods to 5% / 18%, with 40% for a small set of goods). Confirm against current notifications."""
import re

CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
VALID_RATES = {0.0, 0.25, 3.0, 5.0, 18.0, 40.0}
STATE_CODES = {"07": "Delhi", "09": "Uttar Pradesh", "24": "Gujarat", "27": "Maharashtra", "29": "Karnataka",
               "32": "Kerala", "33": "Tamil Nadu", "36": "Telangana", "19": "West Bengal", "06": "Haryana"}


def checksum_char(first14):
    total = 0
    for i, ch in enumerate(first14):
        v = CHARS.index(ch) * (1 if i % 2 == 0 else 2)
        total += v // 36 + v % 36
    return CHARS[(36 - total % 36) % 36]


def make_gstin(state_code, pan, entity="1"):
    base = f"{state_code}{pan}{entity}Z"
    return base + checksum_char(base)


def validate_gstin(g):
    """Return (ok, reason)."""
    g = (g or "").strip().upper()
    if not GSTIN_RE.match(g):
        return False, "format"
    if g[:2] not in STATE_CODES:
        return False, "unknown state code"
    if checksum_char(g[:14]) != g[14]:
        return False, "checksum"
    return True, "ok"


def expected_tax(taxable, rate, supplier_state, place_of_supply):
    """Intra-state supply: CGST + SGST (half each). Inter-state: IGST."""
    t = round(taxable * rate / 100, 2)
    if supplier_state == place_of_supply:
        half = round(t / 2, 2)
        return {"cgst": half, "sgst": half, "igst": 0.0}
    return {"cgst": 0.0, "sgst": 0.0, "igst": t}
