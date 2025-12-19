from __future__ import annotations

import os
import time


_CROCKFORD32 = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def new_ulid() -> str:
    """
    Generate a ULID string (26 chars, Crockford Base32).
    Lexicographically sortable by time.
    """
    ts_ms = int(time.time() * 1000)
    ts = ts_ms.to_bytes(6, byteorder="big", signed=False)  # 48-bit timestamp
    rand = os.urandom(10)  # 80-bit randomness
    data = ts + rand  # 16 bytes = 128 bits
    return _encode_crockford_base32(data)


def _encode_crockford_base32(data: bytes) -> str:
    # 128 bits -> 26 base32 chars (130 bits with leading zeros)
    value = int.from_bytes(data, byteorder="big", signed=False)
    chars = []
    for i in range(26):
        idx = (value >> (5 * (25 - i))) & 0x1F
        chars.append(_CROCKFORD32[idx])
    return "".join(chars)


def new_customer_id() -> str:
    return f"CUST-{new_ulid()}"

