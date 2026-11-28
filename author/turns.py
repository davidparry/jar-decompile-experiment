#!/usr/bin/env python3
"""Count each trial's model turns, sort them by what they did, and compare the conditions.

Reads results/trials/<id>/trace.jsonl and analysis.json; writes results/turns.md and results/turns.json.

Usage: python3 author/turns.py
"""

import json
import re
import statistics
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
TRIALS = [f"{arm}{i}" for arm in "JSKD" for i in range(1, 19)] + [f"{arm}{i}" for arm in "JSD" for i in range(19, 28)]
CONDITIONS = {"J": "jar-only", "S": "source", "K": "known-jar", "D": "known-jar-context7"}
ROUND3_CONDITIONS = {"J": "jar-only-docs", "S": "source-docs", "D": "known-jar-docs"}
CONDITION_NAMES = {"jar-only": "ticket-kit, jar only", "source": "ticket-kit, with source",
                   "known-jar": "Apache Commons", "known-jar-context7": "Apache Commons, Context7 configured",
                   "jar-only-docs": "ticket-kit, jar only, docs servers",
                   "source-docs": "ticket-kit, with source, docs servers",
                   "known-jar-docs": "Apache Commons, Context7 and javadocs.dev"}
MODELS = {"Claude": "Claude Opus 5.5", "Composer": "Composer 2.5", "GPT": "GPT-5.6 Sol"}
CATEGORIES = ["look", "library", "docs", "write", "build", "fix", "app", "checksum"]
PRECEDENCE = ["library", "docs", "fix", "build", "write", "app", "checksum", "look"]
BUILT_IN_MCP = "cursor"

MVN = re.compile(r"(^|[;&|(\s])(\./mvnw|mvn)\b")
GOAL = re.compile(r"(?<![\w-])(clean|compile|test-compile|test|package|verify|install|spring-boot:run|dependency:[\w-]+)\b")
PROBE = re.compile(r"cat\s*>\s*/tmp/\w+\.java|\bjshell\b|\bjavac\b|java\s+(-cp|-classpath|--class-path)\b|java\s+\S*/tmp/\S+\.java")
INSPECT = re.compile(r"\b(javap|unzip|zipinfo|zipgrep|strings|xxd|hexdump)\b|\bjar\s+-?[tx]v?f\b")
APP_JAR = re.compile(r"\btarget/[\w.-]+\.jar")
LIBRARY_JAR = re.compile(r"(repo|\.m2)/[\w/.-]*\.jar")
CHECKSUM = re.compile(r"shasum|sha1sum|sha256sum|\bmd5\b|openssl\s+dgst|repo1\.maven\.org")
APP = re.compile(r"java\s+-jar|spring-boot:run|curl\s[^\n]*(localhost|127\.0\.0\.1)|\bkill\b|\bps\s+-|\blsof\b|pkill|\bsleep\b")
LIBRARY_NAMES = re.compile(r"org\.apache\.commons|com\.harborline\.ticketkit|ArithmeticUtils|MathUtils|HmacUtils|HmacAlgorithms|TicketKit\b")
WORKSPACE = re.compile(r"/private/tmp/hl-[a-z0-9]+/ticket-service/")


def is_build(command):
    return any(MVN.search(part) and GOAL.search(part) for part in re.split(r"&&|\|\||;|\||\n", command))


def shell_category(command):
    if PROBE.search(command) or (INSPECT.search(command) and (LIBRARY_JAR.search(command) or not APP_JAR.search(command))):
        return "library"
    if is_build(command):
        return "build"
    if APP.search(command) or (APP_JAR.search(command) and INSPECT.search(command)):
        return "app"
    if CHECKSUM.search(command):
        return "checksum"
    return "look"


FRAMEWORK = re.compile(r"springframework|jackson|DeserializationContext|AutoConfigureMockMvc")


COMPILE_ERROR = re.compile(r"cannot find symbol|incompatible types|does not exist|illegal|not a statement")


def compile_errors(lines):
    for i, line in enumerate(lines):
        if COMPILE_ERROR.search(line):
            detail = []
            for following in lines[i + 1:i + 6]:
                if COMPILE_ERROR.search(following):
                    break
                if following.startswith(("symbol:", "location:")):
                    detail.append(following)
            yield re.sub(r"\s+", " ", " ".join([line] + detail))


def error_summary(output, cause):
    lines = [WORKSPACE.sub("", re.sub(r"^\[ERROR\]\s*", "", line.strip())) for line in output.splitlines()]
    errors = list(compile_errors(lines))
    wanted = {"library call": LIBRARY_NAMES, "Spring or Jackson API": FRAMEWORK}.get(cause)
    for error in errors:
        if wanted is None or wanted.search(error):
            return error[:260]
    for i, line in enumerate(lines):
        if "AssertionError" in line:
            detail = [x for x in lines[i + 1:i + 4] if x.startswith(("JSON path", "Expected", "but:"))]
            return re.sub(r"\s+", " ", " ".join([line] + detail))[:260]
    for pattern in (r"expected:<.*> but was:<.*>|Status expected:<\d+> but was:<\d+>",
                    r"JSON path \S+ expected", r"<<< FAILURE!", r"Exception in thread|\w+Exception: "):
        for line in lines:
            if re.search(pattern, line):
                return line[:260]
    for line in lines:
        match = re.search(r"there is no POM in this directory \(([^)]*)\)", line)
        if match:
            return f"no POM in this directory ({match.group(1)})"
    return next((line for line in lines if line), "")[:260]


def failure_cause(command, output):
    text = "\n".join(line for line in output.splitlines()
                     if re.search(r"error:|\[ERROR\]|FAILURE|expected|symbol|location:|Exception", line))
    if PROBE.search(command) and LIBRARY_NAMES.search(command):
        return "library probe"
    if LIBRARY_NAMES.search(text):
        return "library call"
    if FRAMEWORK.search(text):
        return "Spring or Jackson API"
    if re.search(r"expected:<|but was:<|Status expected|JSON path", text):
        return "test assertion"
    if re.search(r"no POM in this directory|MissingProjectException", text):
        return "wrong directory"
    return "own code"


def tool_name(tool_call):
    return next(key for key in tool_call if key.endswith("ToolCall"))


def shell_result(body):
    result = body.get("result", {})
    data = result.get("success") or result.get("failure") or {}
    output = data.get("interleavedOutput") or (data.get("stdout") or "") + (data.get("stderr") or "")
    return data.get("exitCode"), output


def round_of(trial):
    number = int(trial[1:])
    return 1 if number < 10 else 2 if number < 19 else 3


def condition_of(trial):
    return (ROUND3_CONDITIONS if round_of(trial) == 3 else CONDITIONS)[trial[0]]


def analyze(trial):
    events = [json.loads(line) for line in (RESULTS / "trials" / trial / "trace.jsonl").open()]
    analysis = json.loads((RESULTS / "trials" / trial / "analysis.json").read_text())
    usage = analysis["usage"]
    turns = {}
    for event in events:
        if event.get("type") != "tool_call" or event["subtype"] != "completed":
            continue
        index = int(re.search(r"-(\d+)-[a-z0-9]{4}$", event["model_call_id"]).group(1))
        name = tool_name(event["tool_call"])
        body = event["tool_call"][name]
        args = body.get("args", {})
        target = str(args.get("command") or args.get("path") or args.get("globPattern") or args.get("pattern") or "")
        turns.setdefault(index, []).append((name.removesuffix("ToolCall"), target, body, args))

    broken, last_background, categories, failures = None, "build", [], []
    for index in sorted(turns):
        labels = []
        for kind, target, body, args in turns[index]:
            if kind == "shell":
                exit_code, output = shell_result(body)
                if args.get("isBackground") or "backgroundReason" in json.dumps(body.get("result", {})):
                    last_background = "app" if APP.search(target) else "build"
                ran_code = is_build(target) or PROBE.search(target)
                failed = exit_code not in (0, None) or "BUILD FAILURE" in output or "COMPILATION ERROR" in output
                if ran_code and failed:
                    cause = failure_cause(target, output)
                    failures.append({"turn": index + 1, "cause": cause, "error": error_summary(output, cause)})
                    broken = cause
                elif ran_code:
                    broken = None
                labels.append(shell_category(target))
            elif kind in ("read", "glob", "grep"):
                labels.append("library" if "ticket-kit-src" in target or LIBRARY_JAR.search(target)
                              else "app" if "/terminals/" in target else "look")
            elif kind in ("edit", "delete"):
                labels.append("fix" if broken else "write")
            elif kind in ("mcp", "getMcpTools") and (args.get("serverIdentifier") or args.get("server")) != BUILT_IN_MCP:
                labels.append("docs")
            elif kind in ("await", "getMcpTools"):
                labels.append(last_background)
            else:
                labels.append("look")
        categories.append(next(c for c in PRECEDENCE if c in labels))

    model = next(name for prefix, name in MODELS.items() if analysis["model"].startswith(prefix))
    prompt = usage["inputTokens"] + usage["cacheReadTokens"] + usage["cacheWriteTokens"]
    turn_count = len(turns) + 1
    last_tool = max(i for i, e in enumerate(events) if e.get("type") == "tool_call")
    late_notice = any(e.get("type") == "system" and e.get("subtype") == "task_notification"
                      for e in events[last_tool + 1:])
    return {
        "trial": trial, "round": round_of(trial), "model": model, "condition": condition_of(trial),
        "tokens": prompt + usage["outputTokens"], "turns": turn_count,
        "prompt_tokens_per_turn": round(prompt / turn_count), "tool_output_chars": analysis["tool_output_chars"],
        "categories": {c: categories.count(c) for c in CATEGORIES},
        "sequence": categories, "failures": failures, "late_background_notice": late_notice,
    }


def pearson(xs, ys):
    mx, my = statistics.mean(xs), statistics.mean(ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    return sxy / (sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys)) ** 0.5


def markdown(rows):
    late = [r["trial"] for r in rows if r["late_background_notice"]]
    out = ["# Turns", "",
           "Generated by `author/turns.py` from the traces in `results/trials/`. Round 1 is trials 1 to 9 of each "
           "arm, and round 2 is trials 10 to 18, the same plans run again (see [rounds.md](rounds.md)). Round 3 is "
           "J, S, and D trials 19 to 27, with Context7 and javadocs.dev in every run (see "
           "[docs-servers.md](docs-servers.md)).", "",
           "A turn is one model call. Every call re-sends the conversation so far, which is why tokens track turns. "
           "Each tool event in a trace carries the id of the call that made it; the turn count is the number of "
           f"distinct ids plus one for the final answer. In {len(late)} runs ({', '.join(late)}), a background job "
           "finished after the last tool call and its notice reached the model before the run ended; any reply "
           "to that notice isn't counted as a turn.", "",
           "Each tool-using turn gets one label, the first that applies in this order:", "",
           "- `library`: listed, disassembled, or probed a library JAR (`jar tf`, `unzip`, `javap`, `jshell`, a "
           "Java probe), or read `ticket-kit-src/`",
           "- `docs`: called a documentation MCP server or fetched one of its tool schemas (Context7 in the "
           "round-1 and round-2 D trials; Context7 or javadocs.dev in round 3)",
           "- `fix`: edited code after a failed build or probe, before the next one succeeded",
           "- `build`: ran a Maven goal",
           "- `write`: edited code",
           "- `app`: started, checked, or stopped the packaged app (`java -jar`, `curl` to localhost, `kill`, its "
           "log, its contents)",
           "- `checksum`: hashed a JAR, fetched a `.sha1` from Maven Central, or computed the example HMAC with "
           "`openssl`",
           "- `look`: read or searched the workspace", "",
           "Tokens are input, output, cache read, and cache write added together. Prompt tokens per turn leave "
           "output out.", ""]
    for model in MODELS.values():
        group = [r for r in rows if r["model"] == model]
        out += [f"## {model}", "",
                "| Trial | Condition | Tokens | Turns | Prompt tokens per turn | "
                + " | ".join(CATEGORIES) + " | Failed builds or probes |",
                "|---|---|---|---|---|" + "---|" * len(CATEGORIES) + "---|"]
        for r in group:
            failed = "; ".join(f"turn {f['turn']}, {f['cause']}: `{f['error']}`" for f in r["failures"]) or ""
            out.append(f"| {r['trial']} | {CONDITION_NAMES[r['condition']]} | {r['tokens']:,} | {r['turns']} | "
                       f"{r['prompt_tokens_per_turn']:,} | "
                       + " | ".join(str(r["categories"][c]) for c in CATEGORIES) + f" | {failed} |")
        out += ["", "| Round | Condition | Mean tokens | Turns, all three runs | "
                + " | ".join(CATEGORIES) + " |",
                "|---|---|---|---|" + "---|" * len(CATEGORIES)]
        for round_no, conditions in ((1, CONDITIONS), (2, CONDITIONS), (3, ROUND3_CONDITIONS)):
            for condition in conditions.values():
                runs = [r for r in group if r["condition"] == condition and r["round"] == round_no]
                out.append(f"| {round_no} | {CONDITION_NAMES[condition]} | "
                           f"{statistics.mean(r['tokens'] for r in runs):,.0f} | {sum(r['turns'] for r in runs)} | "
                           + " | ".join(str(sum(r["categories"][c] for r in runs)) for c in CATEGORIES) + " |")
        r_all = pearson([r["turns"] for r in group], [r["tokens"] for r in group])
        line = f"Correlation between turns and tokens across its {len(group)} runs: {r_all:.2f}."
        if model == "GPT-5.6 Sol":
            rest = [r for r in group if r["trial"] != "K7"]
            line += f" Without K7: {pearson([r['turns'] for r in rest], [r['tokens'] for r in rest]):.2f}."
        out += ["", line, ""]

    gpt = [r for r in rows if r["model"] == "GPT-5.6 Sol"]
    k7 = next(r for r in gpt if r["trial"] == "K7")
    k9 = next(r for r in gpt if r["trial"] == "K9")
    others = [r["prompt_tokens_per_turn"] for r in gpt if r["trial"] != "K7" and r["round"] <= 2]
    known_rest = statistics.mean(r["tokens"] for r in gpt if r["condition"] == "known-jar" and r["trial"] != "K7"
                                 and r["round"] == 1)
    jar_only = statistics.mean(r["tokens"] for r in gpt if r["condition"] == "jar-only" and r["round"] == 1)
    out += ["## Notes", "",
            f"- K7 (GPT-5.6 Sol) is the costliest run of rounds 1 and 2, at {k7['tokens']:,} tokens. Its turns "
            f"averaged {k7['prompt_tokens_per_turn']:,} prompt tokens, against {min(others):,} to {max(others):,} "
            f"in GPT-5.6 Sol's other {len(others)} runs in those rounds. The user prompt was the same, and tool output doesn't explain it: K7's "
            f"tools returned {k7['tool_output_chars']:,} characters, and K9's returned {k9['tool_output_chars']:,} "
            f"with turns averaging {k9['prompt_tokens_per_turn']:,}. The trace doesn't show where K7's extra context "
            f"came from. In round 1, without K7, GPT-5.6 Sol's Commons runs without Context7 averaged "
            f"{known_rest:,.0f} tokens, {100 * (known_rest / jar_only - 1):.0f}% more than its jar-only ticket-kit "
            f"runs ({jar_only:,.0f}).",
            "- K7 wrote `MathUtils.addAndCheck` in turn 4. Commons Math 2.2 has that method on `MathUtils`; 3.6.1 "
            "has it only on `ArithmeticUtils` (check either JAR with `javap`). The build in turn 7 failed, turn 8 "
            "changed the call to `ArithmeticUtils`, and the build in turn 9 passed. K5 (Composer) made the same "
            "call in a probe in turn 3, then used `jar tf`, `javap`, and `zipgrep` to find `ArithmeticUtils`.",
            "- In J3 and J5 (Composer), the `ticket-kit` probes that didn't compile had guessed a signature wrong: "
            "`b` returns the normalized word as a `String`, and `c` takes `(long, String, long)`, the timestamp "
            "first and the sum last. Their other failed probes threw on inputs chosen to fail, an unsupported word "
            "and an overflow.",
            "- The labels come from regular expressions over the commands and paths, so a turn that does two "
            "things gets the first label in the order above. `turns.json` keeps each run's labels in order.", ""]
    return "\n".join(out)


def main():
    rows = [analyze(trial) for trial in TRIALS]
    (RESULTS / "turns.json").write_text(json.dumps(rows, indent=2) + "\n")
    (RESULTS / "turns.md").write_text(markdown(rows))
    print(f"wrote {RESULTS / 'turns.md'} and {RESULTS / 'turns.json'}")


if __name__ == "__main__":
    main()
