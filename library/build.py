#!/usr/bin/env python3
"""Build ticket-kit-1.0.0.jar without debug information and audit the result."""

import hashlib
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "src" / "main" / "java"
CLASSES = HERE / "build" / "classes"
DIST = HERE / "dist"
JAR = DIST / "ticket-kit-1.0.0.jar"
POM = DIST / "ticket-kit-1.0.0.pom"
CLASS_NAME = "com.harborline.ticketkit.TicketKit"
FIXED_DATE = "2026-11-27T00:00:00Z"

EXPECTED_ENTRIES = {
    "META-INF/",
    "META-INF/MANIFEST.MF",
    "com/",
    "com/harborline/",
    "com/harborline/ticketkit/",
    "com/harborline/ticketkit/TicketKit.class",
}
FORBIDDEN_ATTRIBUTES = ("SourceFile", "LineNumberTable", "LocalVariableTable",
                        "LocalVariableTypeTable", "MethodParameters")

POM_TEXT = """<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 https://maven.apache.org/xsd/maven-4.0.0.xsd">
  <modelVersion>4.0.0</modelVersion>
  <groupId>com.harborline</groupId>
  <artifactId>ticket-kit</artifactId>
  <version>1.0.0</version>
  <packaging>jar</packaging>
</project>
"""


def run(cmd):
    print("$ " + " ".join(cmd))
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build():
    shutil.rmtree(HERE / "build", ignore_errors=True)
    CLASSES.mkdir(parents=True)
    DIST.mkdir(exist_ok=True)
    sources = sorted(str(p) for p in SRC.rglob("*.java"))
    run(["javac", "--release", "21", "-g:none", "-d", str(CLASSES), *sources])
    if JAR.exists():
        JAR.unlink()
    run(["jar", "--create", "--date", FIXED_DATE, "--file", str(JAR), "-C", str(CLASSES), "."])
    POM.write_text(POM_TEXT)


def audit():
    failures = []
    with zipfile.ZipFile(JAR) as zf:
        entries = set(zf.namelist())
    if entries != EXPECTED_ENTRIES:
        failures.append(f"unexpected jar entries: {sorted(entries ^ EXPECTED_ENTRIES)}")
    if any(e.endswith(".java") for e in entries):
        failures.append("jar contains source files")

    verbose = run(["javap", "-v", "-p", "-cp", str(JAR), CLASS_NAME])
    for attribute in FORBIDDEN_ATTRIBUTES:
        if re.search(rf"^\s*{attribute}\b", verbose, re.MULTILINE) or f"{attribute}:" in verbose:
            failures.append(f"class file still has a {attribute} attribute")

    public = run(["javap", "-public", "-cp", str(JAR), CLASS_NAME])
    methods = sorted(re.findall(r"public static \S+ (\w+)\(", public))
    if methods != ["a", "b", "c"]:
        failures.append(f"public methods are {methods}, expected ['a', 'b', 'c']")
    print(public.strip())
    return failures


def main():
    build()
    failures = audit()
    sums = f"{sha256(JAR)}  {JAR.name}\n{sha256(POM)}  {POM.name}\n"
    (DIST / "SHA256SUMS").write_text(sums)
    print(sums.strip())
    if failures:
        for failure in failures:
            print("AUDIT FAIL: " + failure)
        sys.exit(1)
    print("AUDIT PASS: jar holds one class, no debug or parameter-name attributes, public methods a, b, c")


if __name__ == "__main__":
    main()
