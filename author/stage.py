#!/usr/bin/env python3
"""Export an agent workspace for one library and condition.

  ticket-kit jar-only  the starter plus the compiled jar
  ticket-kit source    the same, plus the library source in ticket-kit-src/
  commons jar-only     the same starter with Apache Commons Math and Commons Codec in place of ticket-kit

--reference adds the author's solution so the grader and packaging can be checked end to end.
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

import commons
import oracle
from commons import oracle as commons_oracle

AUTHOR = Path(__file__).resolve().parent
ROOT = AUTHOR.parent
STARTER = AUTHOR / "starter"
DIST = ROOT / "library" / "dist"
LIBRARY_SOURCE = ROOT / "library" / "src"
REFERENCE = AUTHOR / "reference"
REPO_PATH = Path("repo/com/harborline/ticket-kit/1.0.0")
COMMONS_STARTER = AUTHOR / "commons" / "starter"
COMMONS_REFERENCE = AUTHOR / "commons" / "reference"
LIBRARIES = ("ticket-kit", "commons")

SENTENCES = {
    "jar-only": "That team is gone, and the jar is all we have. There are no docs.",
    "source": "That team is gone. There are no docs, but they left the library's source in `ticket-kit-src/`.",
}
PROMPT = "Implement the endpoint described in TASK.md."


def stage_ticket_kit(destination, condition):
    repo = destination / REPO_PATH
    repo.mkdir(parents=True)
    shutil.copy(DIST / "ticket-kit-1.0.0.jar", repo)
    shutil.copy(DIST / "ticket-kit-1.0.0.pom", repo)
    if condition == "source":
        shutil.copytree(LIBRARY_SOURCE, destination / "ticket-kit-src" / "src")
    example = oracle.endpoint(17, 25, "cobalt", 1_795_752_000_123)[1]["ticket"]
    task = (STARTER / "TASK.md.template").read_text()
    return task.replace("{{LIBRARY_SENTENCE}}", SENTENCES[condition]).replace("{{EXAMPLE_TICKET}}", example)


def stage_commons(destination):
    shutil.copy(COMMONS_STARTER / "pom.xml", destination / "pom.xml")
    for group, artifact, version in commons.ARTIFACTS:
        repo = destination / commons.repo_path(group, artifact, version)
        repo.mkdir(parents=True)
        for ext in ("jar", "pom"):
            shutil.copy(commons.DIST / f"{artifact}-{version}.{ext}", repo)
    example = commons_oracle.endpoint(17, 25, "cobalt", 1_795_752_000_123)[1]["ticket"]
    return (COMMONS_STARTER / "TASK.md.template").read_text().replace("{{EXAMPLE_TICKET}}", example)


def stage(destination, condition, reference=False, git=False, library="ticket-kit"):
    destination = Path(destination).resolve()
    if destination.exists():
        sys.exit(f"refusing to overwrite {destination}")
    if library == "commons" and condition != "jar-only":
        sys.exit("the commons task has only the jar-only condition")
    shutil.copytree(STARTER, destination, ignore=shutil.ignore_patterns("TASK.md.template", "gitignore"))
    shutil.copy(STARTER / "gitignore", destination / ".gitignore")

    if library == "commons":
        task = stage_commons(destination)
        reference_root = COMMONS_REFERENCE
    else:
        task = stage_ticket_kit(destination, condition)
        reference_root = REFERENCE
    (destination / "TASK.md").write_text(task)

    if reference:
        for path in reference_root.rglob("*.java"):
            target = destination / path.relative_to(reference_root)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(path, target)

    if git:
        def g(*args):
            subprocess.run(["git", *args], cwd=destination, check=True, capture_output=True)
        g("init", "-q", "-b", "main")
        g("add", "-A")
        g("commit", "-q", "-m", "Ticket service starter")
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("destination")
    parser.add_argument("--library", choices=LIBRARIES, default="ticket-kit")
    parser.add_argument("--condition", choices=sorted(SENTENCES), default="jar-only")
    parser.add_argument("--reference", action="store_true")
    parser.add_argument("--git", action="store_true")
    args = parser.parse_args()
    path = stage(args.destination, args.condition, args.reference, args.git, args.library)
    print(f"staged {args.library} {args.condition} workspace at {path}")
    print(f"prompt: {PROMPT}")


if __name__ == "__main__":
    main()
