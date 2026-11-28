#!/usr/bin/env python3
"""Run the real Commons jars and compare every result with the independent Python oracle.

Covers every input the grader sends plus a seeded sweep, and checks that Commons Codec's static
and instance HMAC APIs agree with each other.
"""

import json
import random
import subprocess
import sys
import tempfile
from pathlib import Path

AUTHOR = Path(__file__).resolve().parent.parent
sys.path[0] = str(AUTHOR)

import grade  # noqa: E402
from commons import ARTIFACTS, DIST, jar_name, oracle  # noqa: E402

PROBE = Path(__file__).resolve().parent / "probe" / "Probe.java"
JARS = [DIST / jar_name(artifact, version) for _, artifact, version in ARTIFACTS]
LONG_MIN, LONG_MAX = oracle.LONG_MIN, oracle.LONG_MAX
TIMESTAMPS = [0, -1, 1, 59_999, 60_000, -60_000, -60_001, 1_795_752_000_123,
              1_795_752_059_999, 1_795_752_060_000, LONG_MIN, LONG_MAX]
SUMS = [42, 0, -1, 1, LONG_MAX, LONG_MIN]
OVERFLOW = ("err", "org.apache.commons.math3.exception.MathArithmeticException true")


def grader_cases():
    out = []
    for case in grade.http_cases(oracle):
        if case["status"] == 400:
            continue
        body = json.loads(case["body"])
        out.append(("a", body["left"], body["right"]))
        if case["status"] == 200:
            word = oracle.canonical_word(body["word"])
            out.append(("t", body["epochMillis"], word, case["expect"]["sum"]))
    return out


def sweep():
    rng = random.Random(20261127)
    out = []
    pairs = [(17, 25), (0, 0), (LONG_MAX, 0), (LONG_MIN, 0), (LONG_MAX, 1), (LONG_MIN, -1),
             (LONG_MAX, LONG_MIN), (LONG_MAX, LONG_MAX), (LONG_MIN, LONG_MIN), (-5, 5)]
    pairs += [(rng.randint(LONG_MIN, LONG_MAX), rng.randint(LONG_MIN, LONG_MAX)) for _ in range(40)]
    out += [("a", x, y) for x, y in pairs]
    for word in oracle.WORDS:
        for t in TIMESTAMPS:
            for n in SUMS:
                out.append(("t", t, word, n))
    for _ in range(200):
        out.append(("t", rng.randint(LONG_MIN, LONG_MAX), rng.choice(oracle.WORDS),
                    rng.randint(LONG_MIN, LONG_MAX)))
    keys = ["cobalt", "Cobalt", "k", "ключ", "鍵", "a" * 100]
    messages = ["", "1795752000123:42", "42:1795752000123", "naïve ☕", "x" * 1000]
    out += [("h", k, m) for k in keys for m in messages]
    return out


def encode(case):
    op = case[0]
    if op == "a":
        return f"a {case[1]} {case[2]}"
    if op == "h":
        return f"h {case[1].encode().hex()} {case[2].encode().hex()}"
    return f"t {case[1]} {case[2].encode().hex()} {case[3]}"


def expected(case):
    op = case[0]
    if op == "a":
        try:
            return "ok", str(oracle.add(case[1], case[2]))
        except oracle.Overflow:
            return OVERFLOW
    if op == "h":
        return "ok", oracle.hmac_sha256_hex(case[1], case[2])
    return "ok", oracle.ticket(case[1], case[2], case[3])


def main():
    from_grader = grader_cases()
    all_cases = from_grader + sweep()
    classpath = ":".join(str(j) for j in JARS)
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["javac", "-cp", classpath, "-d", tmp, str(PROBE)], check=True)
        proc = subprocess.run(["java", "-cp", f"{classpath}:{tmp}", "Probe"],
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

    counts = {op: sum(1 for c in all_cases if c[0] == op) for op in "ath"}
    print(f"checks: {len(all_cases)} (a={counts['a']}, t={counts['t']}, h={counts['h']}), "
          f"{len(from_grader)} of them from the grader's inputs")
    print(f"example ticket: {oracle.endpoint(17, 25, 'cobalt', 1_795_752_000_123)[1]['ticket']}")
    print(f"mismatches: {failures}")
    print("RESULT: PASS" if failures == 0 else "RESULT: FAIL")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
