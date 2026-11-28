#!/usr/bin/env python3
"""Run blind trials through the Cursor CLI, one at a time, and capture each trace.

Standalone on purpose: it imports nothing from the kit, so the kit (library source, oracle,
reference solution) can be archived off disk while the blind runs happen. Grade afterwards
with collect.py.

Each trial gets a fresh copy of the starter and a fresh home directory under
/private/tmp/hl-<trial>/, so the agent sees a clean developer profile: Cursor's built-in
skills and the account's team plugins, but no personal skills, rules, MCP servers, or files.
The home links only the Maven cache (so builds don't re-download Spring Boot) and the login
keychain (where the CLI keeps its sign-in). When a trial ends, its folder moves out of
/private/tmp so later agents can't find earlier solutions.

A plan item with "m2_template" gets its own copy of that seeded Maven cache instead of the link.
Java on macOS takes user.home from the account record, not from HOME, so Maven is pointed at
the copy with MAVEN_OPTS=-Duser.home. Files the agent added to the copy go into meta.json,
then the copy is deleted.

A plan item with "mcp_servers" gets those servers in the home's ~/.cursor/mcp.json, and the CLI
runs with --approve-mcps so it loads them without asking. Nothing in the workspace changes.

usage: launch_blind.py plan.json
plan.json: [{"trial": "J1", "condition": "jar-only", "model": "composer-2.5",
             "template": "/path/to/pristine/ticket-service", "out": "/path/to/runs/J1",
             "archive": "/path/to/workspaces/J1"}, ...]
           optional per item: "library", "m2_template": "/path/to/seeded-m2",
           "mcp_servers": {"context7": {"url": "https://mcp.context7.com/mcp"}}
"""

import datetime
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

PROMPT = "Implement the endpoint described in TASK.md."
TIMEOUT_SECONDS = 2400
REAL_HOME = Path("/Users/davidparry")
JAVA_HOME = "/Users/davidparry/app/java/jdk-21.0.2.jdk/Contents/Home"
MAVEN_HOME = "/Users/davidparry/app/maven/apache-maven-3.9.16"
PATH = ":".join([f"{JAVA_HOME}/bin", f"{MAVEN_HOME}/bin", f"{REAL_HOME}/.local/bin", "/opt/homebrew/bin",
                 "/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin"])
GITCONFIG = "[user]\n\tname = David Parry\n\temail = java@davidparry.com\n"


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def make_home(home, m2_template=None, mcp_servers=None):
    (home / "Library").mkdir(parents=True)
    (home / "Library" / "Keychains").symlink_to(REAL_HOME / "Library" / "Keychains")
    if m2_template:
        subprocess.run(["cp", "-Rc", str(m2_template), str(home / ".m2")], check=True)
    else:
        (home / ".m2").symlink_to(REAL_HOME / ".m2")
    (home / ".gitconfig").write_text(GITCONFIG)
    if mcp_servers:
        (home / ".cursor").mkdir()
        (home / ".cursor" / "mcp.json").write_text(json.dumps({"mcpServers": mcp_servers}, indent=2) + "\n")


def env_for(home, own_m2=False):
    env = {"HOME": str(home), "USER": "davidparry", "LOGNAME": "davidparry", "SHELL": "/bin/zsh",
           "TMPDIR": os.environ.get("TMPDIR", "/tmp/"), "JAVA_HOME": JAVA_HOME, "MAVEN_HOME": MAVEN_HOME,
           "PATH": PATH, "LANG": "en_US.UTF-8", "TERM": "xterm-256color"}
    if own_m2:
        env["MAVEN_OPTS"] = f"-Duser.home={home}"
    return env


def files_under(root):
    root = Path(root)
    return {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file() or p.is_symlink()}


def process_cwd(pid):
    out = subprocess.run(["lsof", "-a", "-p", str(pid), "-d", "cwd", "-Fn"], capture_output=True, text=True).stdout
    return next((line[1:] for line in out.splitlines() if line.startswith("n")), "")


def kill_leftovers(trial_root):
    """Stop anything the agent left running: servers, Maven, probes."""
    killed = []
    by_path = subprocess.run(["pgrep", "-f", trial_root], capture_output=True, text=True).stdout.split()
    javas = subprocess.run(["pgrep", "-x", "java"], capture_output=True, text=True).stdout.split()
    for pid in set(by_path) | {p for p in javas if process_cwd(p).startswith(trial_root)}:
        try:
            os.kill(int(pid), signal.SIGTERM)
            killed.append(int(pid))
        except (ProcessLookupError, ValueError, PermissionError):
            pass
    return killed


def run(item):
    trial_root = Path(f"/private/tmp/hl-{item['trial'].lower()}")
    if trial_root.exists():
        raise SystemExit(f"{trial_root} already exists")
    workspace = trial_root / "ticket-service"
    home = trial_root / "home"
    m2_template = item.get("m2_template")
    mcp_servers = item.get("mcp_servers")
    shutil.copytree(item["template"], workspace, symlinks=True)
    make_home(home, m2_template, mcp_servers)
    env = env_for(home, own_m2=bool(m2_template))
    out = Path(item["out"])
    out.mkdir(parents=True, exist_ok=False)
    version = subprocess.run(["agent", "--version"], capture_output=True, text=True, env=env).stdout.strip()
    command = ["agent", "-p", "--output-format", "stream-json", "--force", "--trust",
               "--sandbox", "disabled", "--model", item["model"], "--workspace", str(workspace), PROMPT]
    if mcp_servers:
        command.insert(-1, "--approve-mcps")
    meta = {"trial": item["trial"], "condition": item.get("condition"), "library": item.get("library"),
            "model": item["model"], "prompt": PROMPT, "cli_version": version, "workspace": str(workspace),
            "home": str(home), "m2_template": m2_template, "mcp_servers": mcp_servers, "command": command,
            "env": env, "started_at": now()}
    print(f"[{item['trial']}] start {item['condition']} {item['model']}", flush=True)
    start = time.monotonic()
    with open(out / "trace.jsonl", "w") as trace, open(out / "agent-stderr.log", "w") as err:
        proc = subprocess.Popen(command, cwd=workspace, env=env, stdout=trace, stderr=err,
                                stdin=subprocess.DEVNULL, start_new_session=True)
        try:
            meta["exit_code"] = proc.wait(timeout=TIMEOUT_SECONDS)
            meta["timed_out"] = False
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGTERM)
            proc.wait()
            meta["exit_code"], meta["timed_out"] = None, True
    meta["wall_seconds"] = round(time.monotonic() - start, 1)
    meta["ended_at"] = now()
    time.sleep(2)
    meta["leftover_pids_killed"] = kill_leftovers(str(trial_root))
    if m2_template:
        cache = home / ".m2"
        added = sorted(files_under(cache) - files_under(m2_template))
        meta["m2_added"] = added
        meta["m2_added_sources_or_javadoc"] = [p for p in added if p.endswith(("-sources.jar", "-javadoc.jar"))]
        shutil.rmtree(cache)
    subprocess.run(["git", "add", "-A", "-N"], cwd=workspace, capture_output=True)
    diff = subprocess.run(["git", "diff"], cwd=workspace, capture_output=True, text=True).stdout
    (out / "changes.patch").write_text(diff)
    archive = Path(item["archive"])
    archive.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(trial_root), str(archive))
    meta["archived_trial_root"] = str(archive)
    (out / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(f"[{item['trial']}] end exit={meta['exit_code']} wall={meta['wall_seconds']}s", flush=True)


def main():
    for item in json.loads(Path(sys.argv[1]).read_text()):
        run(item)
    print("ALL DONE", flush=True)


if __name__ == "__main__":
    main()
