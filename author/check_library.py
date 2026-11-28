#!/usr/bin/env python3
"""Run the compiled ticket-kit jar and compare every result with the independent Python oracle."""

import random
import subprocess
import sys
import tempfile
from pathlib import Path

import oracle

ROOT = Path(__file__).resolve().parent.parent
JAR = ROOT / "library" / "dist" / "ticket-kit-1.0.0.jar"
PROBE = Path(__file__).resolve().parent / "probe" / "Probe.java"

LONG_MIN, LONG_MAX = oracle.LONG_MIN, oracle.LONG_MAX
TIMESTAMPS = [0, -1, 1, 59_999, 60_000, -60_000, -60_001, 1_795_752_000_123,
              1_795_752_059_999, 1_795_752_060_000, LONG_MIN, LONG_MAX]
SUMS = [42, 0, -1, 1, LONG_MAX, LONG_MIN]


def cases():
    rng = random.Random(20261127)
    out = []
    pairs = [(17, 25), (0, 0), (LONG_MAX, 0), (LONG_MIN, 0), (LONG_MAX, 1), (LONG_MIN, -1),
             (LONG_MAX, LONG_MIN), (LONG_MAX, LONG_MAX), (LONG_MIN, LONG_MIN), (-5, 5)]
    pairs += [(rng.randint(LONG_MIN, LONG_MAX), rng.randint(LONG_MIN, LONG_MAX)) for _ in range(40)]
    out += [("a", x, y) for x, y in pairs]

    words = list(oracle.WORDS)
    words += [w.upper() for w in oracle.WORDS[:6]] + ["  Cobalt ", "\tWILLOW\n", " ember", "Quartz  "]
    words += ["", " ", "nope", "cobalt!", "co balt", "cobalts", "ambe", None]
    out += [("b", w) for w in words]

    for word in oracle.WORDS:
        for t in TIMESTAMPS:
            for n in SUMS:
                out.append(("c", t, word, n))
    for _ in range(200):
        out.append(("c", rng.randint(LONG_MIN, LONG_MAX), rng.choice(oracle.WORDS),
                    rng.randint(LONG_MIN, LONG_MAX)))
    out += [("c", 0, w, 42) for w in ["Cobalt", " cobalt", "COBALT", "nope", ""]]
    return out


def encode(case):
    op = case[0]
    if op == "a":
        return f"a {case[1]} {case[2]}"
    if op == "b":
        return "b -" if case[1] is None else "b " + case[1].encode().hex()
    return f"c {case[1]} {case[2].encode().hex()} {case[3]}"


def expected(case):
    op = case[0]
    try:
        if op == "a":
            return "ok", str(oracle.add(case[1], case[2]))
        if op == "b":
            return "ok", oracle.canonical_word(case[1])
        return "ok", oracle.ticket(case[1], case[2], case[3])
    except oracle.Overflow:
        return "err", "java.lang.ArithmeticException"
    except oracle.Unsupported:
        return "err", "java.lang.IllegalArgumentException"


def main():
    all_cases = cases()
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["javac", "-cp", str(JAR), "-d", tmp, str(PROBE)], check=True)
        proc = subprocess.run(["java", "-cp", f"{JAR}:{tmp}", "Probe"],
                              input="\n".join(encode(c) for c in all_cases) + "\n",
                              capture_output=True, text=True, check=True)
    lines = proc.stdout.splitlines()
    if len(lines) != len(all_cases):
        print(f"FAIL: probe returned {len(lines)} lines for {len(all_cases)} cases")
        sys.exit(1)

    failures = 0
    for case, line in zip(all_cases, lines):
        kind, payload = line.split(" ", 1) if " " in line else (line, "")
        actual = (kind, bytes.fromhex(payload).decode() if kind == "ok" else payload)
        if actual != expected(case):
            failures += 1
            print(f"MISMATCH {case!r}: jar={actual!r} oracle={expected(case)!r}")

    counts = {op: sum(1 for c in all_cases if c[0] == op) for op in "abc"}
    print(f"checks: {len(all_cases)} (a={counts['a']}, b={counts['b']}, c={counts['c']})")
    print(f"mismatches: {failures}")
    print("RESULT: PASS" if failures == 0 else "RESULT: FAIL")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
