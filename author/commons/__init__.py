"""The known-library arm: Apache Commons Math and Commons Codec in place of ticket-kit."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
DIST = ROOT / "commons" / "dist"
ARTIFACTS = [
    ("org.apache.commons", "commons-math3", "3.6.1"),
    ("commons-codec", "commons-codec", "1.18.0"),
]


def jar_name(artifact, version):
    return f"{artifact}-{version}.jar"


def repo_path(group, artifact, version):
    """Where an artifact sits in the workspace's project-local Maven repository."""
    return Path("repo", *group.split("."), artifact, version)
