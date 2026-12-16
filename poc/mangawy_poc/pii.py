"""PII handling: upstream hash-on-write (documents) and runtime masking (live chat).

Hash-on-write replaces personal data with keyed HMAC tokens BEFORE ingestion, so the
RAG pipeline never sees raw PII. A keyed HMAC (not a plain hash) is used because a
14-digit Egyptian national ID is predictable enough to brute-force from a plain hash.
"""
import hmac
import hashlib
import re

from . import config

NATIONAL_ID = re.compile(r"\b[23]\d{13}\b")              # 14 digits, starts with century digit
PHONE = re.compile(r"\b01[0125]\d{8}\b")                  # Egyptian mobile: 010/011/012/015 + 8
NAME_FIELD = re.compile(r"(Second party|الطرف الثاني)\s*:\s*([^—\-\n,]+)")


def _token(prefix: str, value: str) -> str:
    digest = hmac.new(config.PII_HMAC_KEY, value.encode(), hashlib.sha256).hexdigest()[:8]
    return f"{prefix}_{digest}"


def hash_on_write(text: str) -> tuple[str, int]:
    """Data Engineering's job in the PII zone: returns (clean_text, n_replaced)."""
    n = 0

    def rep_name(m):
        nonlocal n
        n += 1
        return f"{m.group(1)}: {_token('NM', m.group(2).strip())} "

    text = NAME_FIELD.sub(rep_name, text)
    for pattern, prefix in ((NATIONAL_ID, "ID"), (PHONE, "PH")):
        def rep(m, prefix=prefix):
            nonlocal n
            n += 1
            return _token(prefix, m.group(0))
        text = pattern.sub(rep, text)
    return text, n


def mask_runtime(text: str) -> tuple[str, bool]:
    """Input/output safeguard masking for live chat: returns (masked_text, found_any)."""
    found = bool(NATIONAL_ID.search(text) or PHONE.search(text))
    text = NATIONAL_ID.sub("[ID]", text)
    text = PHONE.sub("[PHONE]", text)
    return text, found


def contains_pii(text: str) -> bool:
    return bool(NATIONAL_ID.search(text) or PHONE.search(text))
