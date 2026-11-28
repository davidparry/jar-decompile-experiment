"""Independent Python implementation of ticket-kit 1.0.0, used to check the jar and to grade agents.

Kept outside every agent workspace. Mirrors Java long semantics with explicit 64-bit masking.
"""

WORDS = [
    "amber", "basalt", "cedar", "cobalt", "delta", "ember", "fjord", "garnet",
    "harbor", "indigo", "juniper", "kestrel", "lumen", "marble", "nectar", "onyx",
    "pewter", "quartz", "raven", "sable", "tundra", "umber", "velvet", "willow",
]
SALT = 0xF98AAEC9C3D83D2E
MASK = (1 << 64) - 1
LONG_MIN = -(1 << 63)
LONG_MAX = (1 << 63) - 1
BASE36 = "0123456789abcdefghijklmnopqrstuvwxyz"


class Overflow(Exception):
    """The sum does not fit in a signed 64-bit integer (Java: ArithmeticException)."""


class Unsupported(Exception):
    """The word is not in the vocabulary (Java: IllegalArgumentException)."""


def _signed(x):
    x &= MASK
    return x - (1 << 64) if x >> 63 else x


def _rotl(x, r):
    x &= MASK
    r &= 63
    return ((x << r) | (x >> (64 - r))) & MASK if r else x


def _rotr(x, r):
    return _rotl(x, 64 - (r & 63))


def _mix(z):
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK
    return z ^ (z >> 31)


def _base36(x):
    if x == 0:
        return "0"
    digits = []
    while x:
        x, d = divmod(x, 36)
        digits.append(BASE36[d])
    return "".join(reversed(digits))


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


def ticket(epoch_millis, word, total):
    if word not in WORDS:
        raise Unsupported()
    i = WORDS.index(word)
    h = SALT ^ ((total * 0x9E3779B97F4A7C15) & MASK)
    h = _rotl(h, i + 7) ^ (i << 40)
    for j, ch in enumerate(word):
        h = (_rotl(h ^ ((ord(ch) * (j + 1) * 0x100000001B3) & MASK), 11) + j) & MASK
    bucket = epoch_millis // 60_000
    h ^= _rotr((bucket * 0xC2B2AE3D27D4EB4F) & MASK, bucket % 64)
    h = _mix(h)
    first = WORDS[_signed(h) % len(WORDS)]
    second = WORDS[(h >> 17) % len(WORDS)]
    return f"{first}~{second}:{_base36(h >> 23)}"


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
