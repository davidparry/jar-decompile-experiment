#!/usr/bin/env python3
"""Seed a Maven cache for the trials from Maven Central, with no sources, javadoc, or settings.

Builds the reference workspace into a fresh local repository, so agent builds work from the cache,
then checks that nothing in it could hand an agent library source. The ticket-kit cache (round 3's
J and S trials) leaves out ticket-kit too; each build installs it from the workspace's own repo/.
Round 3's ticket-kit cache started as a copy of the Commons cache (--base) and added
dependency:go-offline, so it also holds the Commons JARs, which the ticket-kit task doesn't use.

usage: seed_m2.py DESTINATION [--library commons|ticket-kit] [--base SEEDED_CACHE]
       (creates DESTINATION/repository; DESTINATION must not exist)
"""

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

AUTHOR = Path(__file__).resolve().parent.parent
sys.path[0] = str(AUTHOR)

import stage  # noqa: E402

GOALS = ["clean", "install", "dependency:tree", "dependency:build-classpath"]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("destination")
    parser.add_argument("--library", choices=["commons", "ticket-kit"], default="commons")
    parser.add_argument("--base", help="copy this seeded cache first and build on top of it")
    args = parser.parse_args()
    destination = Path(args.destination).resolve()
    if destination.exists():
        sys.exit(f"refusing to overwrite {destination}")
    if args.base:
        shutil.copytree(Path(args.base).resolve(), destination, symlinks=True)
    repository = destination / "repository"
    goals = GOALS + (["dependency:go-offline"] if args.library == "ticket-kit" else [])
    with tempfile.TemporaryDirectory() as tmp:
        workspace = stage.stage(Path(tmp) / "ticket-service", "jar-only", reference=True, library=args.library)
        settings = Path(tmp) / "settings.xml"
        settings.write_text("<settings/>\n")
        result = subprocess.run(["mvn", "-B", "-s", str(settings), f"-Dmaven.repo.local={repository}", *goals],
                                cwd=workspace, capture_output=True, text=True)
        if result.returncode != 0:
            print(result.stdout[-4000:] + result.stderr[-2000:])
            sys.exit("FAIL: the seeding build failed")
    shutil.rmtree(repository / "com" / "harborline", ignore_errors=True)

    files = [p for p in destination.rglob("*") if p.is_file()]
    leaks = [str(p.relative_to(destination)) for p in files
             if p.name.endswith(("-sources.jar", "-javadoc.jar")) or p.name == "settings.xml"]
    size = sum(p.stat().st_size for p in files)
    print(f"seeded {destination}: {len(files):,} files, {size / 1e6:.0f} MB")
    if leaks:
        print("FAIL: " + ", ".join(leaks))
        sys.exit(1)
    print("PASS: no sources jars, no javadoc jars, no settings.xml")


if __name__ == "__main__":
    main()
