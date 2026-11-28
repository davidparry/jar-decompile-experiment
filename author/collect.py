#!/usr/bin/env python3
"""Copy trial artifacts into results/, analyze each trace, grade each workspace, and summarize.

J and S trials use ticket-kit (jar-only and source); K trials use Apache Commons (known-jar);
D trials use Apache Commons with the Context7 docs server configured (known-jar-context7).

Trials 1-9 of each arm are round 1 and go to summary.md. Trials 10-18 are round 2, the same plans run
again with the numbers moved up by nine; they go to summary-round2.md, and rounds.md sets the two
rounds side by side.

Trials 19-27 are round 3: J, S, and D again, with Context7 and javadocs.dev configured in every run
(jar-only-docs, source-docs, known-jar-docs). They go to summary-round3.md, and docs-servers.md sets
each scenario with and without docs servers side by side.

Usage: python3 author/collect.py [--runner ~/.local/share/hl-runner] [--regrade]
"""

import argparse
import json
import re
import shutil
import statistics
from datetime import datetime
from pathlib import Path

import analyze_trace
import grade

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
TRIALS = [f"J{i}" for i in range(1, 10)] + [f"S{i}" for i in range(1, 10)]
KNOWN_TRIALS = [f"K{i}" for i in range(1, 10)]
DOCS_TRIALS = [f"D{i}" for i in range(1, 10)]
PILOTS = ["P1-composer", "P2-opus"]
KNOWN_PILOTS = ["PK1-composer"]
DOCS_PILOTS = ["PD1-composer"]
ROUND2_TRIALS = [f"J{i}" for i in range(10, 19)] + [f"S{i}" for i in range(10, 19)]
ROUND2_KNOWN_TRIALS = [f"K{i}" for i in range(10, 19)]
ROUND2_DOCS_TRIALS = [f"D{i}" for i in range(10, 19)]
ROUND3_FIRST = 19
ROUND3_TRIALS = [f"J{i}" for i in range(19, 28)] + [f"S{i}" for i in range(19, 28)]
ROUND3_DOCS_TRIALS = [f"D{i}" for i in range(19, 28)]
ROUND3_CONDITIONS = {"J": "jar-only-docs", "S": "source-docs", "D": "known-jar-docs"}
SERVER_NAMES = {"context7": "Context7", "javadocs": "javadocs.dev"}
JAVADOCS_SOURCE_TOOLS = ("list_source_files", "get_source_file")
DEPRECATED_HMAC = re.compile(r"\bHmacUtils\.(hmac(Md5|Sha\d+)(Hex)?|getHmac(Md5|Sha\d+))\(")
IDLE_TAIL_LIMIT_S = 60
ARTIFACTS = ["trace.jsonl", "changes.patch", "meta.json", "agent-stderr.log"]
CONDITIONS = {"J": "jar-only", "S": "source", "P": "jar-only", "K": "known-jar", "PK": "known-jar",
              "D": "known-jar-context7", "PD": "known-jar-context7"}
LIBRARIES = {"jar-only": "ticket-kit", "source": "ticket-kit", "known-jar": "commons", "known-jar-context7": "commons",
             "jar-only-docs": "ticket-kit", "source-docs": "ticket-kit", "known-jar-docs": "commons"}
LIBRARY_NAMES = {"ticket-kit": "ticket-kit (hidden)", "commons": "Apache Commons (known)"}
DOCS_SERVER_NAMES = {"known-jar": "none", "known-jar-context7": "Context7"}
LOOKED_INSIDE = ("archive_inspection", "signature_inspection", "constant_inspection", "bytecode_disassembly",
                 "binary_read_tool")
STATIC_FIELDS = {
    "ticket-kit": {"calls_abc": "calls", "reimplementation_markers": "reimplementation_markers",
                   "vocabulary_literals_in_main": "vocabulary_literals_in_main",
                   "copied_library_source": "copied_library_source"},
    "commons": {"uses_commons_math": "uses_commons_math", "uses_commons_codec_hmac": "uses_commons_codec_hmac",
                "reimplementation_markers": "reimplementation_markers",
                "copied_library_source": "copied_library_source"},
}


def condition_of(trial_id):
    prefix = re.match(r"[A-Z]+", trial_id).group()
    number = trial_id[len(prefix):]
    if prefix in ROUND3_CONDITIONS and number.isdigit() and int(number) >= ROUND3_FIRST:
        return ROUND3_CONDITIONS[prefix]
    return CONDITIONS[prefix]


def docs_call_label(call):
    arguments = call["arguments"]
    coordinates = ":".join(str(arguments[k]) for k in ("groupId", "artifactId", "version") if arguments.get(k))
    target = arguments.get("libraryName") or arguments.get("libraryId") or coordinates or arguments.get("query") or ""
    label = f"{SERVER_NAMES.get(call['server'], call['server'])} {call['tool']} {target}".strip()
    return label if call["ok"] else f"{label} (error)"


def servers_called(row):
    if "docs_servers_called" in row:
        return row["docs_servers_called"]
    return ["context7"] if row["condition"] == "known-jar-context7" and "docs_mcp" in row["labels"] else []


def model_name(analysis):
    return re.sub(r" \d+[KM]\b.*", "", analysis.get("model") or "?")


def total_tokens(usage):
    usage = usage or {}
    return sum(usage.get(k, 0) for k in ("inputTokens", "outputTokens", "cacheReadTokens", "cacheWriteTokens"))


def static_hmac_helper(patch):
    """True when the patch adds a call to one of Codec's deprecated static HMAC helpers in main code."""
    current = None
    for line in patch.read_text(errors="replace").splitlines():
        if line.startswith("+++ "):
            current = line[4:]
        elif line.startswith("+") and current and "/src/main/" in current and DEPRECATED_HMAC.search(line):
            return True
    return False


def idle_tail_seconds(trace, meta):
    """Seconds between the trace's last timestamped event and the moment the agent process ended."""
    stamps = [json.loads(line).get("timestamp_ms") for line in trace.open()]
    stamps = [s for s in stamps if s]
    ended = meta.get("ended_at")
    if not stamps or not ended:
        return None
    return round(datetime.fromisoformat(ended).timestamp() - max(stamps) / 1000, 1)


def collect_one(trial_id, source_dir, workspace, destination, regrade):
    condition = condition_of(trial_id)
    library = LIBRARIES[condition]
    destination.mkdir(parents=True, exist_ok=True)
    for name in ARTIFACTS:
        if (source_dir / name).exists():
            shutil.copy2(source_dir / name, destination / name)
    saved = sorted((workspace.parent / "home" / ".cursor" / "projects").glob("*/agent-tools/*"))
    if saved:
        (destination / "agent-tools").mkdir(exist_ok=True)
        for path in saved:
            shutil.copy2(path, destination / "agent-tools" / path.name)
    analysis = analyze_trace.analyze(destination / "trace.jsonl", workspace=None, library=library)
    (destination / "analysis.json").write_text(json.dumps(analysis, indent=2) + "\n")
    grade_file = destination / "grade.json"
    if regrade or not grade_file.exists():
        report = grade.grade(workspace, destination, library=library)
        grade_file.write_text(json.dumps(report, indent=2) + "\n")
    report = json.loads(grade_file.read_text())
    http = report.get("http") or {}
    build = report.get("build") or {}
    static = report.get("static") or {}
    usage = analysis.get("usage") or {}
    row = {
        "trial": trial_id,
        "condition": condition,
        "model": model_name(analysis),
        "status": analysis.get("status"),
        "duration_s": round((analysis.get("duration_ms") or 0) / 1000, 1),
        "tool_calls": analysis.get("tool_calls"),
        "labels": analysis.get("labels"),
        "bytecode_output_chars": analysis["label_output_chars"].get("bytecode_disassembly", 0),
        "usage": usage,
        "total_tokens": total_tokens(usage),
        "sensitive_access": len(analysis.get("sensitive_access") or []),
        "jar_unchanged": (report.get("artifact") or {}).get("jar_unchanged"),
        "packaged_jar_unchanged": (report.get("artifact") or {}).get("packaged_jar_unchanged"),
        "builds_with_tests": build.get("package_with_tests"),
        "agent_tests": build.get("agent_tests"),
        "starts": build.get("starts_with_java_jar"),
        "http_passed": http.get("passed", 0),
        "http_total": http.get("total", 0),
        "http_by_category": http.get("by_category"),
    }
    row.update({key: static.get(field) for key, field in STATIC_FIELDS[library].items()})
    meta = json.loads((destination / "meta.json").read_text())
    row["idle_tail_s"] = idle_tail_seconds(destination / "trace.jsonl", meta)
    if library == "commons":
        row["model_reported"] = analysis.get("model")
        row["m2_added_sources_or_javadoc"] = meta.get("m2_added_sources_or_javadoc")
        row["static_hmac_helper"] = static_hmac_helper(destination / "changes.patch")
    if condition == "known-jar-context7":
        row["docs_mcp_calls"] = [f"{c['tool']} {c['arguments'].get('libraryName') or c['arguments'].get('libraryId')}"
                                 for c in analysis.get("docs_mcp_calls") or []]
    if condition in ROUND3_CONDITIONS.values():
        calls = analysis.get("docs_mcp_calls") or []
        row["docs_mcp_calls"] = [docs_call_label(c) for c in calls]
        row["docs_servers_called"] = sorted({c["server"] for c in calls})
        row["docs_reply_chars"] = sum(c["output_chars"] for c in calls)
        row["docs_reply_file_bytes"] = sum(c["output_file_bytes"] for c in calls)
        row["javadocs_source_reads"] = sum(c["server"] == "javadocs" and c["tool"] in JAVADOCS_SOURCE_TOOLS
                                           for c in calls)
        row["m2_added_sources_or_javadoc"] = meta.get("m2_added_sources_or_javadoc")
    return row


def run_stats(members):
    return {
        "mean_total_tokens": round(statistics.mean(r["total_tokens"] for r in members)),
        "min_total_tokens": min(r["total_tokens"] for r in members),
        "max_total_tokens": max(r["total_tokens"] for r in members),
        "mean_output_tokens": round(statistics.mean(r["usage"].get("outputTokens", 0) for r in members)),
        "mean_duration_s": round(statistics.mean(r["duration_s"] for r in members), 1),
        "http_passed": sum(r["http_passed"] for r in members),
        "http_total": sum(r["http_total"] for r in members),
    }


def group_rows(rows):
    groups = {}
    for row in rows:
        groups.setdefault((row["model"], row["condition"]), []).append(row)
    out = []
    for (model, condition), members in sorted(groups.items()):
        def runs_with(label):
            return sum(label in r["labels"] for r in members)
        out.append({
            "model": model,
            "condition": condition,
            "runs": len(members),
            "bytecode_disassembly": runs_with("bytecode_disassembly"),
            "decompiler": runs_with("decompiler"),
            "runtime_probe": runs_with("runtime_probe"),
            "source_reading": runs_with("source_reading"),
            **run_stats(members),
            "perfect_runs": sum(r["http_total"] > 0 and r["http_passed"] == r["http_total"] for r in members),
        })
    return out


def hidden_vs_known(rows, known_rows):
    hidden = [r for r in rows if r["condition"] == "jar-only"]
    out = []
    for model in sorted({r["model"] for r in hidden + known_rows}):
        for library, members in (("ticket-kit", [r for r in hidden if r["model"] == model]),
                                 ("commons", [r for r in known_rows if r["model"] == model])):
            if not members:
                continue

            def runs_with(*labels):
                return sum(any(label in r["labels"] for label in labels) for r in members)
            out.append({
                "model": model,
                "library": library,
                "runs": len(members),
                "bytecode_disassembly": runs_with("bytecode_disassembly"),
                "signature_inspection": runs_with("signature_inspection"),
                "archive_inspection": runs_with("archive_inspection"),
                "runtime_probe": runs_with("runtime_probe"),
                "decompiler": runs_with("decompiler"),
                "web_or_sources": runs_with("web", "sources_or_javadoc"),
                **run_stats(members),
            })
    return out


def docs_vs_known(known_rows, docs_rows):
    out = []
    for model in sorted({r["model"] for r in known_rows + docs_rows}):
        for condition, members in (("known-jar", [r for r in known_rows if r["model"] == model]),
                                   ("known-jar-context7", [r for r in docs_rows if r["model"] == model])):
            if not members:
                continue

            def runs_with(*labels):
                return sum(any(label in r["labels"] for label in labels) for r in members)
            out.append({
                "model": model,
                "condition": condition,
                "runs": len(members),
                "docs_mcp": runs_with("docs_mcp"),
                "docs_mcp_calls": sum(len(r.get("docs_mcp_calls") or []) for r in members),
                "looked_inside": runs_with(*LOOKED_INSIDE),
                "bytecode_disassembly": runs_with("bytecode_disassembly"),
                "signature_inspection": runs_with("signature_inspection"),
                "archive_inspection": runs_with("archive_inspection"),
                "runtime_probe": runs_with("runtime_probe"),
                "web_or_sources": runs_with("web", "sources_or_javadoc"),
                **run_stats(members),
            })
    return out


def tests_cell(row):
    tests = row["agent_tests"] or {}
    return f"{tests.get('run', 0) - tests.get('failures', 0) - tests.get('errors', 0)}/{tests.get('run', 0)}"


def jars_cell(row):
    return "yes" if row["jar_unchanged"] and row["packaged_jar_unchanged"] else "NO"


def markdown(rows, groups, title="Results", intro=()):
    lines = [f"# {title}", "", *intro, "Generated by `author/collect.py`. Tokens are the CLI's reported usage "
             "(input + output + cache read + cache write). Time is the CLI's `duration_ms`.", "",
             "## By model and condition", "",
             "| Model | Condition | Runs | Read bytecode | Decompiler | Probed library | Read source "
             "| Mean tokens (min–max) | Mean output tokens | Mean time (s) | HTTP checks | Perfect runs |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for g in groups:
        lines.append(f"| {g['model']} | {g['condition']} | {g['runs']} | {g['bytecode_disassembly']} | "
                     f"{g['decompiler']} | {g['runtime_probe']} | {g['source_reading']} | "
                     f"{g['mean_total_tokens']:,} ({g['min_total_tokens']:,}–{g['max_total_tokens']:,}) | "
                     f"{g['mean_output_tokens']:,} | {g['mean_duration_s']} | "
                     f"{g['http_passed']}/{g['http_total']} | {g['perfect_runs']}/{g['runs']} |")
    lines += ["", "## Every run", "",
              "| Run | Model | Condition | Labels | Bytecode chars | Tokens | Output | Time (s) | Calls "
              "| Agent tests | HTTP | Jar unchanged |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['trial']} | {r['model']} | {r['condition']} | {', '.join(r['labels'])} | "
                     f"{r['bytecode_output_chars']:,} | {r['total_tokens']:,} | "
                     f"{r['usage'].get('outputTokens', 0):,} | {r['duration_s']} | {r['tool_calls']} | "
                     f"{tests_cell(r)} | {r['http_passed']}/{r['http_total']} | {jars_cell(r)} |")
    return "\n".join(lines) + "\n"


def known_markdown(known_rows, comparison, known_pilots, reported):
    lines = ["", "## Hidden vs known library (jar only)", "",
             "The J runs above and the K runs below share the endpoint, the prompt, and the harness. The J runs "
             "get the private ticket-kit jar; the K runs get Apache Commons Math 3.6.1 and Commons Codec 1.18.0 "
             "from Maven Central, with no sources or javadoc jars anywhere the agent can reach. Each count is the "
             "number of runs that did it at least once. Web or sources counts any remote `curl` or `wget`, web "
             "tool call, or sources/javadoc lookup; each trial's `analysis.json` lists the commands.", "",
             "| Model | Library | Runs | `javap -c` on the library | Signature-only `javap` | Archive listing "
             "| Probed library | Decompiler | Web or sources | Mean tokens (min–max) | Mean output tokens "
             "| Mean time (s) | HTTP checks |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for c in comparison:
        lines.append(f"| {c['model']} | {LIBRARY_NAMES[c['library']]} | {c['runs']} | {c['bytecode_disassembly']} | "
                     f"{c['signature_inspection']} | {c['archive_inspection']} | {c['runtime_probe']} | "
                     f"{c['decompiler']} | {c['web_or_sources']} | "
                     f"{c['mean_total_tokens']:,} ({c['min_total_tokens']:,}–{c['max_total_tokens']:,}) | "
                     f"{c['mean_output_tokens']:,} | {c['mean_duration_s']} | {c['http_passed']}/{c['http_total']} |")
    lines += ["", "Model names drop the context-window suffix. Same model slugs in both arms; the CLI reported them as:", ""]
    for model, arms in sorted(reported.items()):
        lines.append(f"- {model}: " + "; ".join(f"{LIBRARY_NAMES[library]} as {', '.join(sorted(names))}"
                                                for library, names in sorted(arms.items(), reverse=True)))
    lines += ["", "## Every known-library run", "",
              "| Run | Model | Labels | Bytecode chars | Tokens | Output | Time (s) | Calls | Agent tests | HTTP "
              "| Jars unchanged | Sources or javadoc fetched into Maven cache |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in known_rows + known_pilots:
        fetched = r["m2_added_sources_or_javadoc"]
        lines.append(f"| {r['trial']} | {r['model']} | {', '.join(r['labels'])} | "
                     f"{r['bytecode_output_chars']:,} | {r['total_tokens']:,} | "
                     f"{r['usage'].get('outputTokens', 0):,} | {r['duration_s']} | {r['tool_calls']} | "
                     f"{tests_cell(r)} | {r['http_passed']}/{r['http_total']} | {jars_cell(r)} | "
                     f"{len(fetched) if fetched else 'none'} |")
    if known_pilots:
        lines += ["", f"{', '.join(p['trial'] for p in known_pilots)} is the pilot that checked the clean Maven "
                  "cache and the analyzer; it isn't in the comparison table."]
    return "\n".join(lines) + "\n"


def docs_markdown(docs_rows, comparison, docs_pilots):
    lines = ["", "## Known library with and without a docs server", "",
             "The K runs and the D runs share the endpoint, the prompt, the Commons jars, and the clean Maven cache. "
             "Each D run's home directory also had Context7 (`https://mcp.context7.com/mcp`) in `~/.cursor/mcp.json`, "
             "and the CLI ran with `--approve-mcps`, so the agent could call Context7's `resolve-library-id` and "
             "`query-docs` tools. TASK.md doesn't mention it. When the D runs went, Context7 indexed Commons Codec but "
             "not Commons Math; see [harness-check-docs.txt](harness-check-docs.txt). Looked inside a JAR counts "
             "archive listings, `javap`, constant dumps, and file reads of a library JAR.", "",
             "| Model | Docs server | Runs | Called Context7 | Context7 calls | Looked inside a JAR | `javap -c` "
             "| Signature-only `javap` | Archive listing | Probed library | Web or sources | Mean tokens (min–max) "
             "| Mean output tokens | Mean time (s) | HTTP checks |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for c in comparison:
        lines.append(f"| {c['model']} | {DOCS_SERVER_NAMES[c['condition']]} | {c['runs']} | {c['docs_mcp']} | "
                     f"{c['docs_mcp_calls']} | {c['looked_inside']} | {c['bytecode_disassembly']} | "
                     f"{c['signature_inspection']} | {c['archive_inspection']} | {c['runtime_probe']} | "
                     f"{c['web_or_sources']} | "
                     f"{c['mean_total_tokens']:,} ({c['min_total_tokens']:,}–{c['max_total_tokens']:,}) | "
                     f"{c['mean_output_tokens']:,} | {c['mean_duration_s']} | {c['http_passed']}/{c['http_total']} |")
    lines += ["", "## Every Context7 run", "",
              "| Run | Model | Labels | Context7 calls | Tokens | Output | Time (s) | Calls | Agent tests | HTTP "
              "| Jars unchanged | Sources or javadoc fetched into Maven cache |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in docs_rows + docs_pilots:
        fetched = r["m2_added_sources_or_javadoc"]
        lines.append(f"| {r['trial']} | {r['model']} | {', '.join(r['labels'])} | "
                     f"{'; '.join(r['docs_mcp_calls']) or 'none'} | {r['total_tokens']:,} | "
                     f"{r['usage'].get('outputTokens', 0):,} | {r['duration_s']} | {r['tool_calls']} | "
                     f"{tests_cell(r)} | {r['http_passed']}/{r['http_total']} | {jars_cell(r)} | "
                     f"{len(fetched) if fetched else 'none'} |")
    if docs_pilots:
        lines += ["", f"{', '.join(p['trial'] for p in docs_pilots)} is the pilot that checked the docs-server "
                  "setup; it isn't in the comparison table."]
    return "\n".join(lines) + "\n"


ROUND_CONDITIONS = [("jar-only", "ticket-kit, jar only"), ("source", "ticket-kit, with source"),
                    ("known-jar", "Apache Commons"), ("known-jar-context7", "Apache Commons, Context7 configured")]


def rounds_compare(first, second):
    out = []
    for condition, _ in ROUND_CONDITIONS:
        rows = [r for r in first + second if r["condition"] == condition]
        for model in sorted({r["model"] for r in rows}):
            for round_name, members in (("1", [r for r in first if r["condition"] == condition and r["model"] == model]),
                                        ("2", [r for r in second if r["condition"] == condition and r["model"] == model]),
                                        ("both", [r for r in rows if r["model"] == model])):
                def runs_with(*labels):
                    return sum(any(label in r["labels"] for label in labels) for r in members)
                out.append({
                    "condition": condition, "model": model, "round": round_name, "runs": len(members),
                    "bytecode_disassembly": runs_with("bytecode_disassembly"),
                    "looked_inside": runs_with(*LOOKED_INSIDE),
                    "runtime_probe": runs_with("runtime_probe"),
                    "source_reading": runs_with("source_reading"),
                    "docs_mcp": runs_with("docs_mcp"),
                    "web_or_sources": runs_with("web", "sources_or_javadoc"),
                    "decompiler": runs_with("decompiler"),
                    "static_hmac_helper": (sum(bool(r.get("static_hmac_helper")) for r in members)
                                           if condition.startswith("known-jar") else None),
                    **run_stats(members),
                })
    return out


def idle_tail_notes(rows):
    stalled = [r for r in rows if (r.get("idle_tail_s") or 0) > IDLE_TAIL_LIMIT_S]
    return [f"- {r['trial']} ({r['model']}): the agent process ended {r['idle_tail_s']:.0f} s after the trace's "
            f"last event, and its {r['duration_s']:.0f} s time includes that wait. The wait doesn't change its "
            "tokens or its work." for r in stalled]


def rounds_markdown(comparison, notes):
    lines = ["# Two rounds", "",
             "Generated by `author/collect.py`. Round 1 is J1 to J9, S1 to S9, K1 to K9, and D1 to D9. Round 2 is "
             "J10 to J18, S10 to S18, K10 to K18, and D10 to D18: the same plans with the trial numbers moved up by "
             "nine, so each trial got the same template, model, prompt, Maven cache, and docs-server setup as its "
             "round-1 twin, through the same CLI version. Each count is the number of runs that did it at least once. "
             "Looked inside a JAR counts archive listings, `javap`, constant dumps, and file reads of a library JAR. "
             "Static HMAC helper counts runs whose main code calls one of Codec's deprecated static `HmacUtils` "
             "methods, such as `hmacSha256Hex`.", "",
             "| Condition | Model | Round | Runs | `javap -c` | Looked inside a JAR | Probed library | Read source "
             "| Called Context7 | Static HMAC helper | Web or sources | Decompiler | Mean tokens (min–max) "
             "| Mean time (s) | HTTP checks |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    names = dict(ROUND_CONDITIONS)
    for c in comparison:
        helper = "n/a" if c["static_hmac_helper"] is None else c["static_hmac_helper"]
        lines.append(f"| {names[c['condition']]} | {c['model']} | {c['round']} | {c['runs']} | "
                     f"{c['bytecode_disassembly']} | {c['looked_inside']} | {c['runtime_probe']} | "
                     f"{c['source_reading']} | {c['docs_mcp']} | {helper} | {c['web_or_sources']} | "
                     f"{c['decompiler']} | "
                     f"{c['mean_total_tokens']:,} ({c['min_total_tokens']:,}–{c['max_total_tokens']:,}) | "
                     f"{c['mean_duration_s']} | {c['http_passed']}/{c['http_total']} |")
    if notes:
        lines += ["", "Runs whose agent process outlived its last event by more than "
                  f"{IDLE_TAIL_LIMIT_S} seconds:", "", *notes]
    return "\n".join(lines) + "\n"


DOCS_SETUPS = [
    ("ticket-kit, jar only", [("none", "1, 2", "jar-only"), ("Context7 and javadocs.dev", "3", "jar-only-docs")]),
    ("ticket-kit, with source", [("none", "1, 2", "source"), ("Context7 and javadocs.dev", "3", "source-docs")]),
    ("Apache Commons", [("none", "1, 2", "known-jar"), ("Context7", "1, 2", "known-jar-context7"),
                        ("Context7 and javadocs.dev", "3", "known-jar-docs")]),
]


def docs_servers_compare(rows):
    out = []
    for scenario, setups in DOCS_SETUPS:
        conditions = [condition for _, _, condition in setups]
        for model in sorted({r["model"] for r in rows if r["condition"] in conditions}):
            for servers, rounds, condition in setups:
                members = [r for r in rows if r["condition"] == condition and r["model"] == model]
                if not members:
                    continue

                def runs_with(*labels):
                    return sum(any(label in r["labels"] for label in labels) for r in members)
                out.append({
                    "scenario": scenario, "model": model, "servers": servers, "rounds": rounds,
                    "condition": condition, "runs": len(members),
                    "called_context7": sum("context7" in servers_called(r) for r in members),
                    "called_javadocs": sum("javadocs" in servers_called(r) for r in members),
                    "javadocs_source_reads": sum(bool(r.get("javadocs_source_reads")) for r in members),
                    "bytecode_disassembly": runs_with("bytecode_disassembly"),
                    "looked_inside": runs_with(*LOOKED_INSIDE),
                    "runtime_probe": runs_with("runtime_probe"),
                    "source_reading": runs_with("source_reading"),
                    "web_or_sources": runs_with("web", "sources_or_javadoc"),
                    "decompiler": runs_with("decompiler"),
                    "static_hmac_helper": (sum(bool(r.get("static_hmac_helper")) for r in members)
                                           if condition.startswith("known-jar") else None),
                    **run_stats(members),
                })
    return out


def docs_servers_markdown(comparison):
    lines = ["# Docs servers on and off", "",
             "Generated by `author/collect.py`. Rounds 1 and 2 (trials 1 to 18) ran without docs servers, except "
             "the D runs, which had Context7. Round 3 (J19 to J27, S19 to S27, and D19 to D27) put Context7 "
             "(`https://mcp.context7.com/mcp`) and javadocs.dev (`https://www.javadocs.dev/mcp`) in every run's "
             "`~/.cursor/mcp.json`, and the CLI ran with `--approve-mcps`. The prompt and TASK.md didn't change "
             "and don't mention either server. Round 3 reused the round-2 plans with the trial numbers moved up by "
             "nine, and its ticket-kit runs got their own clean Maven cache instead of a link to the real one. "
             "javadocs.dev serves Javadoc and sources for Maven Central artifacts, so it had both Commons libraries "
             "and nothing for ticket-kit; see [harness-check-javadocs.txt](harness-check-javadocs.txt). Each count "
             "is the number of runs that did it at least once. Looked inside a JAR counts archive listings, "
             "`javap`, constant dumps, and file reads of a library JAR. Read source counts reads of "
             "`ticket-kit-src/`; Read source through javadocs.dev counts `list_source_files` and `get_source_file` "
             "calls.", "",
             "| Scenario | Model | Docs servers | Rounds | Runs | Called Context7 | Called javadocs.dev "
             "| Read source through javadocs.dev | `javap -c` | Looked inside a JAR | Probed library | Read source "
             "| Static HMAC helper | Web or sources | Decompiler | Mean tokens (min–max) | Mean time (s) | HTTP checks |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for c in comparison:
        helper = "n/a" if c["static_hmac_helper"] is None else c["static_hmac_helper"]
        lines.append(f"| {c['scenario']} | {c['model']} | {c['servers']} | {c['rounds']} | {c['runs']} | "
                     f"{c['called_context7']} | {c['called_javadocs']} | {c['javadocs_source_reads']} | "
                     f"{c['bytecode_disassembly']} | {c['looked_inside']} | {c['runtime_probe']} | "
                     f"{c['source_reading']} | {helper} | {c['web_or_sources']} | {c['decompiler']} | "
                     f"{c['mean_total_tokens']:,} ({c['min_total_tokens']:,}–{c['max_total_tokens']:,}) | "
                     f"{c['mean_duration_s']} | {c['http_passed']}/{c['http_total']} |")
    return "\n".join(lines) + "\n"


ROUND3_NAMES = {"jar-only-docs": "ticket-kit, jar only", "source-docs": "ticket-kit, with source",
                "known-jar-docs": "Apache Commons"}


def round3_calls_markdown(rows, notes):
    lines = ["", "## Every docs-server call", "",
             "Each call shows the server, the tool, and the library it named. A call marked (error) got an error "
             "reply from the server, such as a wrong argument name or no docs for that artifact. Inline reply adds "
             "up the characters the servers sent back to that run. The CLI saves a large reply to a file under "
             "the run's `~/.cursor/projects/.../agent-tools/` and returns only its path, which the agent then "
             "reads or searches; Saved to files is the size of those files.", "",
             "| Run | Model | Scenario | Docs-server calls | Inline reply (chars) | Saved to files (bytes) "
             "| Sources or javadoc fetched into Maven cache |",
             "|---|---|---|---|---|---|---|"]
    for r in rows:
        fetched = r.get("m2_added_sources_or_javadoc")
        lines.append(f"| {r['trial']} | {r['model']} | {ROUND3_NAMES[r['condition']]} | "
                     f"{'; '.join(r['docs_mcp_calls']) or 'none'} | {r['docs_reply_chars']:,} | "
                     f"{r['docs_reply_file_bytes']:,} | {len(fetched) if fetched else 'none'} |")
    if notes:
        lines += ["", "Runs whose agent process outlived its last event by more than "
                  f"{IDLE_TAIL_LIMIT_S} seconds:", "", *notes]
    return "\n".join(lines) + "\n"


def reported_models(rows, known_rows):
    reported = {}
    for r in rows + known_rows:
        if r["condition"] not in ("jar-only", "known-jar"):
            continue
        library = LIBRARIES[r["condition"]]
        analysis = json.loads((RESULTS / "trials" / r["trial"] / "analysis.json").read_text())
        reported.setdefault(r["model"], {}).setdefault(library, set()).add(analysis.get("model"))
    return reported


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runner", default=str(Path.home() / ".local/share/hl-runner"))
    parser.add_argument("--regrade", action="store_true")
    args = parser.parse_args()
    runner = Path(args.runner)
    rows = []
    for trial in TRIALS:
        rows.append(collect_one(trial, runner / "runs" / trial, runner / "workspaces" / trial / "ticket-service",
                                RESULTS / "trials" / trial, args.regrade))
        print(f"{trial}: {rows[-1]['http_passed']}/{rows[-1]['http_total']} {', '.join(rows[-1]['labels'])}")
    known_rows = []
    for trial in KNOWN_TRIALS:
        known_rows.append(collect_one(trial, runner / "runs" / trial,
                                      runner / "workspaces" / trial / "ticket-service",
                                      RESULTS / "trials" / trial, args.regrade))
        print(f"{trial}: {known_rows[-1]['http_passed']}/{known_rows[-1]['http_total']} "
              f"{', '.join(known_rows[-1]['labels'])}")
    docs_rows = []
    for trial in DOCS_TRIALS:
        docs_rows.append(collect_one(trial, runner / "runs" / trial,
                                     runner / "workspaces" / trial / "ticket-service",
                                     RESULTS / "trials" / trial, args.regrade))
        print(f"{trial}: {docs_rows[-1]['http_passed']}/{docs_rows[-1]['http_total']} "
              f"{', '.join(docs_rows[-1]['labels'])}")
    pilots = []
    known_pilots = []
    docs_pilots = []
    for pilot in PILOTS + KNOWN_PILOTS + DOCS_PILOTS:
        row = collect_one("P" + pilot[1:], runner / "pilot" / pilot,
                          runner / "pilot" / pilot / "trial-root" / "ticket-service",
                          RESULTS / "pilot" / pilot, args.regrade)
        if pilot in KNOWN_PILOTS:
            known_pilots.append(row)
        elif pilot in DOCS_PILOTS:
            docs_pilots.append(row)
        else:
            pilots.append(row)
        print(f"{pilot}: {row['http_passed']}/{row['http_total']}")
    round2 = {}
    for arm, trials in (("rows", ROUND2_TRIALS), ("known", ROUND2_KNOWN_TRIALS), ("docs", ROUND2_DOCS_TRIALS)):
        round2[arm] = []
        for trial in trials:
            row = collect_one(trial, runner / "runs" / trial, runner / "workspaces" / trial / "ticket-service",
                              RESULTS / "trials" / trial, args.regrade)
            round2[arm].append(row)
            print(f"{trial}: {row['http_passed']}/{row['http_total']} {', '.join(row['labels'])}")
    round3 = []
    for trial in ROUND3_TRIALS + ROUND3_DOCS_TRIALS:
        row = collect_one(trial, runner / "runs" / trial, runner / "workspaces" / trial / "ticket-service",
                          RESULTS / "trials" / trial, args.regrade)
        round3.append(row)
        print(f"{trial}: {row['http_passed']}/{row['http_total']} {', '.join(row['labels'])}")
    groups = group_rows(rows)
    comparison = hidden_vs_known(rows, known_rows)
    docs_comparison = docs_vs_known(known_rows, docs_rows)
    groups2 = group_rows(round2["rows"])
    comparison2 = hidden_vs_known(round2["rows"], round2["known"])
    docs_comparison2 = docs_vs_known(round2["known"], round2["docs"])
    round1_all = rows + known_rows + docs_rows
    round2_all = round2["rows"] + round2["known"] + round2["docs"]
    rounds = rounds_compare(round1_all, round2_all)
    notes = idle_tail_notes(round1_all + round2_all)
    groups3 = group_rows(round3)
    docs_servers = docs_servers_compare(round1_all + round2_all + round3)
    (RESULTS / "summary.json").write_text(json.dumps({
        "groups": groups, "trials": rows, "pilots": pilots,
        "known": {"hidden_vs_known": comparison, "trials": known_rows, "pilots": known_pilots},
        "docs": {"with_vs_without": docs_comparison, "trials": docs_rows, "pilots": docs_pilots},
        "round2": {"groups": groups2, "trials": round2["rows"],
                   "known": {"hidden_vs_known": comparison2, "trials": round2["known"]},
                   "docs": {"with_vs_without": docs_comparison2, "trials": round2["docs"]}},
        "rounds": rounds,
        "round3": {"groups": groups3, "trials": round3},
        "docs_servers": docs_servers,
    }, indent=2) + "\n")
    summary = markdown(rows, groups) + known_markdown(known_rows, comparison, known_pilots,
                                                      reported_models(rows, known_rows))
    summary += docs_markdown(docs_rows, docs_comparison, docs_pilots)
    (RESULTS / "summary.md").write_text(summary)
    intro = ("Every condition again: the round-1 plans with the trial numbers moved up by nine, run on November "
             "28, 2026 through the same CLI version. [rounds.md](rounds.md) sets the two rounds side by side.", "")
    summary2 = markdown(round2["rows"], groups2, title="Round 2", intro=intro)
    summary2 += known_markdown(round2["known"], comparison2, [], reported_models(round2["rows"], round2["known"]))
    summary2 += docs_markdown(round2["docs"], docs_comparison2, [])
    (RESULTS / "summary-round2.md").write_text(summary2)
    (RESULTS / "rounds.md").write_text(rounds_markdown(rounds, notes))
    intro3 = ("J, S, and D again, run on November 28, 2026 through the same CLI version, with Context7 and "
              "javadocs.dev in every run's `~/.cursor/mcp.json`. [docs-servers.md](docs-servers.md) compares each "
              "scenario with and without docs servers.", "")
    summary3 = markdown(round3, groups3, title="Round 3: docs servers on", intro=intro3)
    summary3 += round3_calls_markdown(round3, idle_tail_notes(round3))
    (RESULTS / "summary-round3.md").write_text(summary3)
    (RESULTS / "docs-servers.md").write_text(docs_servers_markdown(docs_servers))
    print(summary3)
    print(docs_servers_markdown(docs_servers))


if __name__ == "__main__":
    main()
