#!/usr/bin/env python3
"""Download the two Apache Commons artifacts from Maven Central and verify them.

The jars and POMs stay byte for byte as Central serves them. Each file is checked against
Central's published SHA-1 (and SHA-256 or SHA-512 when Central has one), then SHA256SUMS is written.
"""

import hashlib
import sys
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
DIST = HERE / "dist"
CENTRAL = "https://repo1.maven.org/maven2"
ARTIFACTS = [
    ("org.apache.commons", "commons-math3", "3.6.1"),
    ("commons-codec", "commons-codec", "1.18.0"),
]
DIGESTS = ("sha1", "sha256", "sha512")


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "jar-decompile-experiment/1.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def published(url):
    try:
        return fetch(url).decode().split()[0].strip().lower()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def main():
    DIST.mkdir(exist_ok=True)
    failures = []
    sums = []
    for group, artifact, version in ARTIFACTS:
        base = f"{CENTRAL}/{group.replace('.', '/')}/{artifact}/{version}/{artifact}-{version}"
        for ext in ("jar", "pom"):
            name = f"{artifact}-{version}.{ext}"
            data = fetch(f"{base}.{ext}")
            checked = []
            for algorithm in DIGESTS:
                expected = published(f"{base}.{ext}.{algorithm}")
                if expected is None:
                    continue
                if expected != hashlib.new(algorithm, data).hexdigest():
                    failures.append(f"{name}: {algorithm.upper()} does not match Central")
                checked.append(algorithm.upper())
                if algorithm == "sha1":
                    (DIST / f"{name}.sha1").write_text(expected + "\n")
            if "SHA1" not in checked:
                failures.append(f"{name}: Central publishes no SHA-1")
            (DIST / name).write_bytes(data)
            sums.append(f"{hashlib.sha256(data).hexdigest()}  {name}")
            print(f"{name}: {len(data):,} bytes, verified against Central's {' and '.join(checked)}")
    (DIST / "SHA256SUMS").write_text("\n".join(sums) + "\n")
    print((DIST / "SHA256SUMS").read_text().strip())
    if failures:
        for failure in failures:
            print("FAIL: " + failure)
        sys.exit(1)
    print("PASS: every file matches Maven Central")


if __name__ == "__main__":
    main()
