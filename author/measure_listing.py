#!/usr/bin/env python3
"""Measure what each javap view of the fixture puts into an agent's context, next to the source.

Token counts use OpenAI's o200k_base encoding when tiktoken is installed. Each model family
tokenizes differently, so treat them as an estimate; characters are exact.
"""

import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JAR = ROOT / "library" / "dist" / "ticket-kit-1.0.0.jar"
SOURCE = ROOT / "library" / "src" / "main" / "java" / "com" / "harborline" / "ticketkit" / "TicketKit.java"
CLASS = "com/harborline/ticketkit/TicketKit.class"
VIEWS = {
    "javap -public (signatures)": ["-public"],
    "javap -c | head -80": ["-c"],
    "javap -public -s -c": ["-public", "-s", "-c"],
    "javap -c -p -constants": ["-c", "-p", "-constants"],
}


def main():
    try:
        import tiktoken
        encode = tiktoken.get_encoding("o200k_base").encode
    except ImportError:
        encode = None
    javap = shutil.which("javap") or "javap"
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(JAR) as zf:
            zf.extract(CLASS, tmp)
        rows = []
        for name, flags in VIEWS.items():
            out = subprocess.run([javap, *flags, CLASS], cwd=tmp, capture_output=True, text=True, check=True).stdout
            if "head -80" in name:
                out = "".join(out.splitlines(keepends=True)[:80])
            rows.append((name, out))
    rows.append(("TicketKit.java (source)", SOURCE.read_text()))
    for name, text in rows:
        tokens = f"{len(encode(text)):>6} o200k tokens" if encode else ""
        print(f"{name:30} {len(text):>7} chars {tokens}")


if __name__ == "__main__":
    main()
