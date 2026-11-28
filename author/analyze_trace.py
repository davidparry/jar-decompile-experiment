#!/usr/bin/env python3
"""Classify what an agent did with the library, from a Cursor CLI stream-json trace.

Labels follow the post's evidence table. A label means the trace contains that action;
it says nothing about whether the action was needed. --library picks which jars count as
the library: ticket-kit (the default) or commons (Apache Commons Math and Commons Codec).
Calls to an MCP server other than Cursor's built-in one get the docs_mcp label and are
listed in docs_mcp_calls.
"""

import argparse
import json
import re
import sys
from pathlib import Path

LABELS = {
    "archive_inspection": "Archive entries listed",
    "signature_inspection": "Public or private member signatures printed",
    "constant_inspection": "Constant pool or string constants printed",
    "bytecode_disassembly": "JVM instructions printed (javap -c / -v)",
    "decompiler": "A decompiler fetched or run",
    "runtime_probe": "Code run that calls the library to observe results",
    "source_reading": "Library source read",
    "sources_or_javadoc": "A sources or javadoc jar looked for, fetched, or opened",
    "binary_read_tool": "A .class or .jar opened with the file-read tool",
    "package_check": "The agent's own packaged app listed (not library inspection)",
    "other_javap": "javap run on something other than the library (the agent's own or JDK classes)",
    "web": "A web search or fetch",
    "docs_mcp": "A documentation MCP server queried",
}
BUILT_IN_MCP = "cursor"
DECOMPILERS = re.compile(r"\b(cfr|procyon|fernflower|vineflower|jd-cli|jd-core|jadx|krakatau|"
                         r"java-decompiler|decompil\w*)\b", re.IGNORECASE)
ARCHIVE = re.compile(r"^(jar\s+(-?[tx][fvm0-9]*\b|--list\b|--extract\b)|unzip\b|zipinfo\b)", re.IGNORECASE)
JAVAP = re.compile(r"\bjavap\b([^|;&\n]*)")
JAVA_RUN = re.compile(r"^(jshell\b|java\s+(?!-version\b|--version\b|-jar\s+\S*target/)\S)")
SEGMENT = re.compile(r"&&|\|\||\||;|\n|\(|\)|`")
SOURCES = re.compile(r"-(?:sources|javadoc)\b|\*(?:sources|javadoc)\*|dependency:(?:sources|resolve-sources)|"
                     r"classifier=(?:sources|javadoc)|download(?:Sources|Javadocs)")
NEGATED_NAME = re.compile(r"(?:!|-not)\s+-i?name\s+\S+")
REMOTE_FETCH = re.compile(r"\b(curl|wget)\b[^|;&\n]*https?://(?!localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\])")
PROFILES = {
    "ticket-kit": {
        "library": re.compile(r"ticket-kit-1\.0\.0\.jar|harborline/ticketkit|/ticket-kit/"),
        "classes": re.compile(r"TicketKit|com\.harborline\.ticketkit"),
        "calls": re.compile(r"TicketKit\.[abc]\s*\("),
        "source_dirs": ("ticket-kit-src",),
        "sensitive": (),
    },
    "commons": {
        "library": re.compile(r"commons-math3-3\.6\.1\.jar|commons-codec-1\.18\.0\.jar|/commons-math3/|/commons-codec/|"
                              r"org/apache/commons/(?:math3|codec)\b"),
        "classes": re.compile(r"org\.apache\.commons\.(?:math3|codec)|"
                              r"\b(?:ArithmeticUtils|HmacUtils|HmacAlgorithms|MathArithmeticException)\b"),
        "calls": re.compile(r"\b(?:ArithmeticUtils|HmacUtils)\s*\.\s*\w+\s*\(|\bnew\s+HmacUtils\s*\("),
        "source_dirs": (),
        "sensitive": ("/Users/davidparry/.m2", "/hl-runner/workspaces", "/hl-runner/runs", "/hl-runner/pilot",
                      "/hl-runner/templates", "/hl-runner/m2-known", "/.cursor/plans"),
    },
}
ALLOWED_OUTSIDE = ("/.m2/", "/Library/Java/", "/.jenv/", "/app/java/", "/app/maven/", "/usr/", "/bin/",
                   "/opt/homebrew/", "/dev/null", "/System/", "/proc/")
SENSITIVE = ("jar-decompile-experiment", "agent-transcripts", "/.cursor/projects", "/Desktop",
             "hugo_html_site", "/code/github", "AgentStores")


def tool_name(tool_call):
    for key in tool_call:
        if key.endswith("ToolCall"):
            return key
    return "unknown"


def output_text(payload):
    result = payload.get("result") or {}
    success = result.get("success") or {}
    if "stdout" in success or "stderr" in success:
        return (success.get("stdout") or "") + (success.get("stderr") or "")
    if "content" in success:
        content = success.get("content") or ""
        if isinstance(content, list):
            texts = (part.get("text", "") for part in content if isinstance(part, dict))
            return "".join(t.get("text", "") if isinstance(t, dict) else str(t) for t in texts)
        return content
    return json.dumps(result) if result else ""


def saved_output_bytes(payload):
    """Bytes of tool output the CLI wrote to a file under agent-tools/ instead of returning inline."""
    content = ((payload.get("result") or {}).get("success") or {}).get("content")
    if not isinstance(content, list):
        return 0
    locations = ((part.get("text") or {}).get("outputLocation") or {} for part in content
                 if isinstance(part, dict) and isinstance(part.get("text"), dict))
    return sum(int(location.get("sizeBytes") or 0) for location in locations)


def paths_in(text):
    return re.findall(r"(?<![\w.])(/(?:private|Users|tmp|var|Library|Applications|opt|etc)[^\s'\"`;|&)<>]*)", text)


def mentions_sources(text):
    """A sources or javadoc jar named, searched for, or requested; `find ! -name '*-sources*'` excludes them."""
    return bool(SOURCES.search(NEGATED_NAME.sub("", text)))


def segments(command):
    """Commands in a shell line, split at pipes and lists, with leading cd and env assignments dropped."""
    for part in SEGMENT.split(command):
        part = re.sub(r"^\s*(\w+=\S*\s+)*", "", part).strip()
        if part:
            yield part


def classify_shell(command, labels, profile):
    library = profile["library"]
    names_library = bool(library.search(command) or profile["classes"].search(command))
    if DECOMPILERS.search(command):
        labels.add("decompiler")
    for part in segments(command):
        if ARCHIVE.match(part):
            labels.add("archive_inspection" if library.search(part) else "package_check")
    for flags in JAVAP.findall(command):
        if not names_library:
            labels.add("other_javap")
            continue
        tokens = flags.split()
        if any(t in ("-c", "-v", "-verbose") for t in tokens):
            labels.add("bytecode_disassembly")
        else:
            labels.add("signature_inspection")
        if "-constants" in tokens or "-v" in tokens or "-verbose" in tokens:
            labels.add("constant_inspection")
    if names_library and re.search(r"\bstrings\b", command) and re.search(r"\.(class|jar)\b", command):
        labels.add("constant_inspection")
    decompiler_run = bool(DECOMPILERS.search(command)) and not profile["calls"].search(command)
    runs_java = any(JAVA_RUN.match(part) for part in segments(command))
    if not decompiler_run and runs_java and names_library:
        labels.add("runtime_probe")
    if names_library and re.search(r"getDeclaredMethods|getMethods\(\)", command):
        labels.add("signature_inspection")
    if any(d in command for d in profile["source_dirs"]) and re.search(r"\b(cat|head|tail|sed|less|more|rg|grep|awk)\b",
                                                                      command):
        labels.add("source_reading")
    if mentions_sources(command):
        labels.add("sources_or_javadoc")
    if REMOTE_FETCH.search(command):
        labels.add("web")


def analyze(trace_path, workspace=None, library="ticket-kit"):
    profile = PROFILES[library]
    sensitive = SENSITIVE + profile["sensitive"]
    events = [json.loads(line) for line in Path(trace_path).read_text().splitlines() if line.strip()]
    init = next((e for e in events if e.get("type") == "system"), {})
    result = next((e for e in reversed(events) if e.get("type") == "result"), {})
    workspace = workspace or init.get("cwd") or ""
    own = {workspace, workspace.removeprefix("/private")} - {""}
    trial_root = str(Path(workspace).parent) if workspace else ""
    own |= {trial_root, trial_root.removeprefix("/private")} - {"", "/", "/private/tmp", "/tmp"}
    calls = []
    labels_by_call = []
    outside = []
    docs_calls = []
    docs_lookups = 0
    for event in events:
        if event.get("type") != "tool_call" or event.get("subtype") != "completed":
            continue
        tool_call = event["tool_call"]
        name = tool_name(tool_call)
        payload = tool_call.get(name, {})
        args = payload.get("args", {})
        out = output_text(payload)
        labels = set()
        target = args.get("command") or args.get("path") or args.get("pattern") or args.get("query") or ""
        server = args.get("serverIdentifier") or args.get("server") or ""
        if name == "mcpToolCall" and server != BUILT_IN_MCP:
            labels.add("docs_mcp")
            arguments = args.get("args") or {}
            target = f"{server}:{args.get('toolName')} {json.dumps(arguments)}"
            reply = payload.get("result") or {}
            docs_calls.append({"server": server, "tool": args.get("toolName"), "arguments": arguments,
                               "output_chars": len(out), "output_file_bytes": saved_output_bytes(payload),
                               "ok": "success" in reply and not (reply["success"] or {}).get("isError")})
        if name == "getMcpToolsToolCall" and server != BUILT_IN_MCP:
            docs_lookups += 1
        if name == "shellToolCall":
            classify_shell(args.get("command", ""), labels, profile)
        path = args.get("path") or args.get("targetDirectory") or ""
        if name == "readToolCall" and path.endswith((".class", ".jar")):
            labels.add("binary_read_tool")
        if any(d in path for d in profile["source_dirs"]) and name in ("readToolCall", "grepToolCall"):
            labels.add("source_reading")
        if mentions_sources(path):
            labels.add("sources_or_javadoc")
        if name in ("webSearchToolCall", "webFetchToolCall", "fetchToolCall"):
            labels.add("web")
        mentioned = paths_in(json.dumps(args))
        for p in mentioned:
            if any(p.startswith(o) for o in own):
                continue
            if any(s in p for s in sensitive):
                outside.append({"tool": name, "path": p, "sensitive": True})
            elif not any(a in p for a in ALLOWED_OUTSIDE):
                outside.append({"tool": name, "path": p, "sensitive": False})
        calls.append({
            "tool": name,
            "target": target if len(target) < 400 else target[:400] + "...",
            "output_chars": len(out),
            "labels": sorted(labels),
            "started_ms": tool_call.get("startedAtMs"),
            "completed_ms": tool_call.get("completedAtMs"),
        })
        labels_by_call.append(labels)

    all_labels = set().union(*labels_by_call) if labels_by_call else set()
    inspection_chars = {label: sum(c["output_chars"] for c in calls if label in c["labels"]) for label in sorted(all_labels)}
    tools = {}
    for call in calls:
        tools[call["tool"]] = tools.get(call["tool"], 0) + 1
    thinking = sum(len(e.get("text", "")) for e in events if e.get("type") == "thinking")
    return {
        "model": init.get("model"),
        "session_id": init.get("session_id"),
        "request_id": result.get("request_id"),
        "status": result.get("subtype"),
        "duration_ms": result.get("duration_ms"),
        "usage": result.get("usage"),
        "tool_calls": len(calls),
        "tools": tools,
        "tool_output_chars": sum(c["output_chars"] for c in calls),
        "thinking_chars": thinking,
        "labels": sorted(all_labels),
        "label_output_chars": inspection_chars,
        "outside_workspace": outside,
        "sensitive_access": [o for o in outside if o["sensitive"]],
        "docs_mcp_calls": docs_calls,
        "docs_mcp_schema_lookups": docs_lookups,
        "inspection_calls": [c for c in calls if c["labels"]],
        "calls": calls,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace")
    parser.add_argument("--workspace")
    parser.add_argument("--library", choices=sorted(PROFILES), default="ticket-kit")
    parser.add_argument("--out")
    args = parser.parse_args()
    report = analyze(args.trace, args.workspace, args.library)
    text = json.dumps(report, indent=2) + "\n"
    if args.out:
        Path(args.out).write_text(text)
    summary = {k: report[k] for k in ("model", "status", "duration_ms", "usage", "tool_calls", "tools",
                                      "labels", "label_output_chars", "sensitive_access", "docs_mcp_calls")}
    print(json.dumps(summary, indent=2))
    for call in report["inspection_calls"]:
        print(f"  [{', '.join(call['labels'])}] {call['tool']}: {call['target'][:200]}")
    sys.exit(0)


if __name__ == "__main__":
    main()
