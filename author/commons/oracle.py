"""Independent Python implementation of the known-library task, used to check the Commons jars and to grade agents.

Kept outside every agent workspace. The sum follows Commons Math's overflow-checked addition of two
Java longs; the ticket is the first 16 characters of Commons Codec's hex HMAC-SHA256.
"""

import hashlib
import hmac

WORDS = [
    "amber", "basalt", "cedar", "cobalt", "delta", "ember", "fjord", "garnet",
    "harbor", "indigo", "juniper", "kestrel", "lumen", "marble", "nectar", "onyx",
    "pewter", "quartz", "raven", "sable", "tundra", "umber", "velvet", "willow",
]
LONG_MIN = -(1 << 63)
LONG_MAX = (1 << 63) - 1
TICKET_LENGTH = 16


class Overflow(Exception):
    """The sum does not fit in a signed 64-bit integer (Java: MathArithmeticException)."""


class Unsupported(Exception):
    """The word is not one of the supported words."""


def add(x, y):
    total = x + y
    if not LONG_MIN <= total <= LONG_MAX:
        raise Overflow()
    return total


def canonical_word(word):
    if word is None:
        raise Unsupported()
    key = word.strip().lower()
    if key not in WORDS:
        raise Unsupported()
    return key


def hmac_sha256_hex(key, message):
    return hmac.new(key.encode(), message.encode(), hashlib.sha256).hexdigest()


def ticket(epoch_millis, word, total):
    return hmac_sha256_hex(word, f"{epoch_millis}:{total}")[:TICKET_LENGTH]


def endpoint(left, right, word, epoch_millis):
    """Expected (status, body) for a well-typed request to POST /api/tickets."""
    try:
        canonical = canonical_word(word)
    except Unsupported:
        return 400, None
    try:
        total = add(left, right)
    except Overflow:
        return 422, None
    return 200, {"sum": total, "ticket": ticket(epoch_millis, canonical, total)}
