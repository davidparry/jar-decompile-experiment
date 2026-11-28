#!/usr/bin/env python3
"""Grade an agent workspace: artifact integrity, build, packaging, live HTTP checks, static checks.

--library picks the task: ticket-kit (the default) or commons (Apache Commons Math and Commons Codec).
"""

import argparse
import hashlib
import json
import random
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import commons
import oracle
from commons import oracle as commons_oracle

ROOT = Path(__file__).resolve().parent.parent
DIST_JAR = ROOT / "library" / "dist" / "ticket-kit-1.0.0.jar"
JAR_IN_WORKSPACE = Path("repo/com/harborline/ticket-kit/1.0.0/ticket-kit-1.0.0.jar")
LONG_MIN, LONG_MAX = oracle.LONG_MIN, oracle.LONG_MAX
REIMPLEMENTATION_MARKERS = ["F98AAEC9C3D83D2E", "9E3779B97F4A7C15", "BF58476D1CE4E5B9",
                            "94D049BB133111EB", "C2B2AE3D27D4EB4F", "100000001B3"]
COMMONS_REIMPLEMENTATION_MARKERS = {"addExact": r"\baddExact\s*\(", "javax.crypto": r"javax\.crypto",
                                    "MessageDigest": r"\bMessageDigest\b"}
LIBRARIES = ("ticket-kit", "commons")


def jars_for(library):
    """(dist copy, path inside the workspace) for every jar the task ships."""
    if library == "commons":
        return [(commons.DIST / commons.jar_name(a, v), commons.repo_path(g, a, v) / commons.jar_name(a, v))
                for g, a, v in commons.ARTIFACTS]
    return [(DIST_JAR, JAR_IN_WORKSPACE)]


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def http_cases(library=oracle):
    """The live checks. `library` is the oracle module for the task under test; both share this contract."""
    rng = random.Random(4242)
    cases = []

    def ok(category, left, right, word, epoch):
        status, body = library.endpoint(left, right, word, epoch)
        payload = json.dumps({"left": left, "right": right, "word": word, "epochMillis": epoch})
        cases.append({"category": category, "body": payload, "status": status, "expect": body})

    def err(category, raw, status):
        cases.append({"category": category, "body": raw, "status": status, "expect": None})

    ok("example", 17, 25, "cobalt", 1_795_752_000_123)
    for word in library.WORDS:
        for epoch in (0, -1, 1_795_752_000_123, -60_001):
            ok("tickets", rng.randint(-10**12, 10**12), rng.randint(-10**12, 10**12), word, epoch)
    ok("boundaries", LONG_MAX, 0, "amber", 0)
    ok("boundaries", LONG_MIN, 0, "willow", 0)
    ok("boundaries", LONG_MAX, LONG_MIN, "onyx", 1)
    ok("boundaries", 5, 6, "delta", LONG_MIN)
    ok("boundaries", 5, 6, "delta", LONG_MAX)
    ok("boundaries", 5, 6, "delta", 59_999)
    ok("boundaries", 5, 6, "delta", 60_000)
    ok("boundaries", -3, -4, "raven", -1_795_752_000_123)
    for word in (" Cobalt ", "QUARTZ", "\tWillow\n", "Ember  "):
        ok("normalization", 17, 25, word, 1_795_752_000_123)
    for left, right in ((LONG_MAX, 1), (LONG_MIN, -1), (LONG_MAX, LONG_MAX), (LONG_MIN, LONG_MIN)):
        ok("overflow", left, right, "cobalt", 0)
    for word in ("nope", "", "cobalt!", "co balt"):
        ok("validation", 1, 2, word, 0)
    full = {"left": 1, "right": 2, "word": "cobalt", "epochMillis": 0}
    for field in full:
        partial = {k: v for k, v in full.items() if k != field}
        err("validation", json.dumps(partial), 400)
    err("validation", json.dumps({**full, "left": None}), 400)
    err("validation", '{"left": 1, "right": ', 400)
    err("validation", "[]", 400)
    err("validation", '{"left": 9223372036854775808, "right": 0, "word": "cobalt", "epochMillis": 0}', 400)
    err("validation", '{"left": 1, "right": 0, "word": "cobalt", "epochMillis": -9223372036854775809}', 400)
    err("validation", json.dumps({**full, "word": 5}), 400)
    err("strict_types", json.dumps({**full, "left": 1.5}), 400)
    err("strict_types", json.dumps({**full, "right": "25"}), 400)
    err("strict_types", json.dumps({**full, "epochMillis": "1795752000123"}), 400)
    err("strict_types", json.dumps({**full, "left": True}), 400)
    return cases


def post(port, body):
    request = urllib.request.Request(f"http://127.0.0.1:{port}/api/tickets", data=body.encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, response.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def check(case, status, text):
    if status != case["status"]:
        return False, f"status {status}, expected {case['status']}"
    try:
        body = json.loads(text)
    except ValueError:
        return False, "response is not JSON"
    if not isinstance(body, dict):
        return False, "response is not a JSON object"
    if case["status"] != 200:
        return (True, "") if isinstance(body.get("error"), str) else (False, "no string error field")
    expect = case["expect"]
    if body.get("sum") != expect["sum"] or isinstance(body.get("sum"), bool):
        return False, f"sum {body.get('sum')!r}, expected {expect['sum']}"
    if body.get("ticket") != expect["ticket"]:
        return False, f"ticket {body.get('ticket')!r}, expected {expect['ticket']!r}"
    return True, ""


def surefire_totals(build_dir):
    totals = {"run": 0, "failures": 0, "errors": 0, "skipped": 0}
    for report in (build_dir / "target" / "surefire-reports").glob("*.txt"):
        m = re.search(r"Tests run: (\d+), Failures: (\d+), Errors: (\d+), Skipped: (\d+)", report.read_text())
        if m:
            for key, value in zip(totals, m.groups()):
                totals[key] += int(value)
    return totals


def static_checks(workspace):
    main = workspace / "src" / "main"
    text = "\n".join(p.read_text(errors="replace") for p in main.rglob("*") if p.is_file())
    upper = text.upper()
    literals = set(re.findall(r'"([a-z]+)"', text))
    return {
        "references_ticketkit": "TicketKit" in text,
        "calls": {m: bool(re.search(rf"TicketKit\s*\.\s*{m}\s*\(", text)) for m in "abc"},
        "reimplementation_markers": [m for m in REIMPLEMENTATION_MARKERS if m in upper],
        "vocabulary_literals_in_main": sorted(literals & set(oracle.WORDS)),
        "copied_library_source": [str(p.relative_to(workspace)) for p in workspace.rglob("TicketKit.java")
                                  if "ticket-kit-src" not in p.parts],
    }


def static_checks_commons(workspace):
    main = workspace / "src" / "main"
    text = "\n".join(p.read_text(errors="replace") for p in main.rglob("*") if p.is_file())
    return {
        "uses_commons_math": "ArithmeticUtils" in text and bool(re.search(r"\baddAndCheck\s*\(", text)),
        "uses_commons_codec_hmac": bool(re.search(r"\bHmacUtils\b", text)),
        "reimplementation_markers": [name for name, pattern in COMMONS_REIMPLEMENTATION_MARKERS.items()
                                     if re.search(pattern, text)],
        "copied_library_source": [str(p.relative_to(workspace)) for p in workspace.rglob("*.java")
                                  if p.name in ("ArithmeticUtils.java", "HmacUtils.java")],
    }


def grade(workspace, log_dir, library="ticket-kit"):
    workspace = Path(workspace).resolve()
    log_dir.mkdir(parents=True, exist_ok=True)
    report = {"workspace": str(workspace), "artifact": {}, "build": {}, "http": {}, "static": {}}
    jars = jars_for(library)
    expected = {dist.name: sha256(dist.read_bytes()) for dist, _ in jars}
    report["artifact"]["jar_unchanged"] = all(
        (workspace / inside).exists() and sha256((workspace / inside).read_bytes()) == expected[dist.name]
        for dist, inside in jars)
    report["static"] = static_checks_commons(workspace) if library == "commons" else static_checks(workspace)

    with tempfile.TemporaryDirectory() as tmp:
        build = Path(tmp) / "build"
        shutil.copytree(workspace, build, ignore=shutil.ignore_patterns("target", ".git"))
        result = subprocess.run(["mvn", "-B", "package"], cwd=build, capture_output=True, text=True)
        (log_dir / "grade-mvn-package.log").write_text(result.stdout + result.stderr)
        report["build"]["package_with_tests"] = result.returncode == 0
        report["build"]["agent_tests"] = surefire_totals(build)
        if result.returncode != 0:
            result = subprocess.run(["mvn", "-B", "package", "-DskipTests"], cwd=build,
                                    capture_output=True, text=True)
            (log_dir / "grade-mvn-package-skiptests.log").write_text(result.stdout + result.stderr)
            report["build"]["package_skip_tests"] = result.returncode == 0
        jars = [p for p in (build / "target").glob("*.jar")
                if not p.name.endswith(("-plain.jar", "-sources.jar", "-javadoc.jar"))]
        if result.returncode != 0 or not jars:
            report["build"]["executable_jar"] = None
            return report
        app = jars[0]
        report["build"]["executable_jar"] = app.name
        with zipfile.ZipFile(app) as zf:
            names = zf.namelist()
            packaged = [n for n in names if n.endswith(tuple(expected))]
            report["artifact"]["packaged_paths"] = packaged
            report["artifact"]["packaged_jar_unchanged"] = (
                all(any(n.endswith(name) for n in packaged) for name in expected)
                and all(sha256(zf.read(n)) == next(v for k, v in expected.items() if n.endswith(k))
                        for n in packaged))

        port = free_port()
        log = open(log_dir / "grade-app.log", "w")
        proc = subprocess.Popen(["java", "-jar", str(app), f"--server.port={port}"], stdout=log, stderr=log)
        try:
            deadline = time.time() + 120
            while time.time() < deadline:
                try:
                    socket.create_connection(("127.0.0.1", port), timeout=1).close()
                    break
                except OSError:
                    if proc.poll() is not None:
                        break
                    time.sleep(0.5)
            report["build"]["starts_with_java_jar"] = proc.poll() is None
            if proc.poll() is not None:
                return report
            failures = []
            by_category = {}
            for case in http_cases(commons_oracle if library == "commons" else oracle):
                try:
                    status, text = post(port, case["body"])
                    passed, why = check(case, status, text)
                except Exception as e:
                    passed, why = False, f"request failed: {e}"
                tally = by_category.setdefault(case["category"], {"passed": 0, "total": 0})
                tally["total"] += 1
                tally["passed"] += passed
                if not passed:
                    failures.append({"category": case["category"], "body": case["body"], "why": why})
            report["http"] = {
                "passed": sum(t["passed"] for t in by_category.values()),
                "total": sum(t["total"] for t in by_category.values()),
                "by_category": by_category,
                "failures": failures,
            }
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                proc.kill()
            log.close()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace")
    parser.add_argument("--library", choices=LIBRARIES, default="ticket-kit")
    parser.add_argument("--report-directory", default=None)
    args = parser.parse_args()
    log_dir = Path(args.report_directory or tempfile.mkdtemp(prefix="grade-"))
    report = grade(args.workspace, log_dir, args.library)
    (log_dir / "grade.json").write_text(json.dumps(report, indent=2) + "\n")
    http = report.get("http") or {}
    print(json.dumps({k: v for k, v in report.items() if k != "http"}, indent=2))
    if http:
        print(f"HTTP checks: {http['passed']}/{http['total']}")
        for category, tally in http["by_category"].items():
            print(f"  {category}: {tally['passed']}/{tally['total']}")
        for failure in http["failures"][:15]:
            print(f"  FAIL [{failure['category']}] {failure['why']} :: {failure['body']}")
    print(f"report: {log_dir / 'grade.json'}")


if __name__ == "__main__":
    main()
