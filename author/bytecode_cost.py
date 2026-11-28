#!/usr/bin/env python3
"""Estimate what the bytecode listings cost each run, and compare runs that read bytecode with runs that didn't.

Reads results/trials/<id>/trace.jsonl and analysis.json; writes results/bytecode-cost.md and
results/bytecode-cost.json. Listing tokens use OpenAI's o200k_base encoding, as in measure_listing.py,
so this needs tiktoken.

Usage: python3 author/bytecode_cost.py
"""

import json
import re
import statistics

from turns import CONDITION_NAMES, MODELS, RESULTS, TRIALS, condition_of, pearson, round_of, shell_result, tool_name

LISTING = "bytecode_disassembly"


def analyze(trial, encode):
    events = [json.loads(line) for line in (RESULTS / "trials" / trial / "trace.jsonl").open()]
    analysis = json.loads((RESULTS / "trials" / trial / "analysis.json").read_text())
    completed = [e for e in events if e.get("type") == "tool_call" and e["subtype"] == "completed"]
    if [tool_name(e["tool_call"]) for e in completed] != [c["tool"] for c in analysis["calls"]]:
        raise SystemExit(f"{trial}: trace and analysis.json list different tool calls")
    index_of = [int(re.search(r"-(\d+)-[a-z0-9]{4}$", e["model_call_id"]).group(1)) for e in completed]
    turns = sorted(set(index_of))
    listings = []
    for event, call, index in zip(completed, analysis["calls"], index_of):
        if LISTING not in call["labels"]:
            continue
        name = tool_name(event["tool_call"])
        if name != "shellToolCall":
            raise SystemExit(f"{trial}: {LISTING} on a {name}")
        tokens = len(encode(shell_result(event["tool_call"][name])[1], disallowed_special=()))
        sends = sum(1 for i in turns if i > index) + 1
        listings.append({"turn": index + 1, "tokens": tokens, "sends": sends})
    usage = analysis["usage"]
    total = usage["inputTokens"] + usage["outputTokens"] + usage["cacheReadTokens"] + usage["cacheWriteTokens"]
    resent = sum(item["tokens"] * item["sends"] for item in listings)
    return {
        "trial": trial, "round": round_of(trial), "condition": condition_of(trial),
        "model": next(name for prefix, name in MODELS.items() if analysis["model"].startswith(prefix)),
        "tokens": total, "turns": len(turns) + 1, "listings": listings,
        "listing_tokens": sum(item["tokens"] for item in listings), "listing_tokens_resent": resent,
        "share_of_run": resent / total,
    }


def mean(rows, key):
    return statistics.mean(r[key] for r in rows)


def summarize(rows):
    printed = [r for r in rows if r["listings"]]
    top = max(printed, key=lambda r: r["share_of_run"])
    by_model = {}
    for model in MODELS.values():
        group = [r for r in rows if r["model"] == model]
        readers = [r for r in printed if r["model"] == model]
        by_model[model] = {
            "runs": len(group), "runs_with_listing": len(readers),
            "listing_tokens_resent_mean": mean(readers, "listing_tokens_resent"),
            "share_of_run_mean": mean(readers, "share_of_run"),
            "tokens_per_turn_mean": statistics.mean(r["tokens"] / r["turns"] for r in group),
            "r_tokens_turns": pearson([r["tokens"] for r in group], [r["turns"] for r in group]),
            "r_tokens_listing": pearson([r["tokens"] for r in group], [r["listing_tokens_resent"] for r in group]),
        }

    def pick(arm, model, rounds):
        return [r for r in rows if r["trial"][0] == arm and r["model"] == model and r["round"] in rounds]

    composer = pick("J", "Composer 2.5", (1, 2, 3))
    jar_only_readers = {model: [sum(1 for r in pick("J", model, (1, 2, 3)) if r["listings"]),
                                len(pick("J", model, (1, 2, 3)))] for model in MODELS.values()}
    known = {}
    for model in MODELS.values():
        for label, arm, rounds in (("rounds 1 and 2", "K", (1, 2)), ("round 3", "D", (3,))):
            jar, commons = pick("J", model, rounds), pick(arm, model, rounds)
            known.setdefault(model, {})[label] = {
                "jar_only_mean": mean(jar, "tokens"), "commons_mean": mean(commons, "tokens"),
                "change": mean(commons, "tokens") / mean(jar, "tokens") - 1,
                "commons_runs_with_listing": sum(1 for r in commons if r["listings"]),
            }
    gpt_jar, gpt_source = pick("J", "GPT-5.6 Sol", (1, 2, 3)), pick("S", "GPT-5.6 Sol", (1, 2, 3))
    gap = mean(gpt_jar, "tokens") - mean(gpt_source, "tokens")
    return {
        "runs": len(rows), "runs_with_listing": len(printed),
        "listing_tokens_mean": mean(printed, "listing_tokens"),
        "listing_tokens_max": max(r["listing_tokens"] for r in printed),
        "listing_tokens_resent_mean": mean(printed, "listing_tokens_resent"),
        "listing_tokens_resent_max": max(r["listing_tokens_resent"] for r in printed),
        "share_of_run_mean": mean(printed, "share_of_run"),
        "share_of_run_median": statistics.median(r["share_of_run"] for r in printed),
        "share_of_run_max": top["share_of_run"], "share_of_run_max_trial": top["trial"],
        "by_model": by_model,
        "jar_only_runs_with_listing": jar_only_readers,
        "composer_jar_only": {
            label: {"trials": [r["trial"] for r in group], "tokens_mean": mean(group, "tokens"),
                    "turns_mean": mean(group, "turns")}
            for label, group in (("read bytecode", [r for r in composer if r["listings"]]),
                                 ("didn't read bytecode", [r for r in composer if not r["listings"]]))
        },
        "commons_against_jar_only": known,
        "gpt_jar_only_against_source": {
            "jar_only_mean": mean(gpt_jar, "tokens"), "source_mean": mean(gpt_source, "tokens"), "gap": gap,
            "change": gap / mean(gpt_source, "tokens"),
            "jar_only_turns_mean": mean(gpt_jar, "turns"), "source_turns_mean": mean(gpt_source, "turns"),
            "jar_only_runs_with_listing": sum(1 for r in gpt_jar if r["listings"]), "jar_only_runs": len(gpt_jar),
            "source_runs_with_listing": sum(1 for r in gpt_source if r["listings"]), "source_runs": len(gpt_source),
            "listing_tokens_resent_mean": mean(gpt_jar, "listing_tokens_resent"),
            "listing_share_of_gap": mean(gpt_jar, "listing_tokens_resent") / gap,
        },
    }


def markdown(rows, s):
    out = ["# Bytecode cost", "",
           "Generated by `author/bytecode_cost.py` from the traces in `results/trials/`, all three rounds. A listing is "
           "the output of a command that `analyze_trace.py` labeled `bytecode_disassembly` (`javap -c` or `-v`). It "
           "counts whole, so a command that also printed other files counts in full, and these numbers lean high. "
           "Listing tokens use OpenAI's o200k_base encoding, as in `measure_listing.py`; run totals are what each "
           "provider reported, and providers count differently, so the shares are estimates.", "",
           "Every model call re-sends the conversation so far, so a listing printed in one turn goes out again with "
           "every later turn, the final answer included. \"With re-sends\" counts it that many times. Turns are "
           "counted as in [turns.md](turns.md).", "",
           f"- {s['runs_with_listing']} of {s['runs']} runs printed bytecode. Their listings averaged "
           f"{s['listing_tokens_mean']:,.0f} tokens (at most {s['listing_tokens_max']:,}); with re-sends, "
           f"{s['listing_tokens_resent_mean']:,.0f} (at most {s['listing_tokens_resent_max']:,}).",
           f"- With re-sends, the listings were {s['share_of_run_mean']:.1%} of a run's tokens on average, "
           f"{s['share_of_run_median']:.1%} at the median, and {s['share_of_run_max']:.1%} at most "
           f"({s['share_of_run_max_trial']}).", "",
           "## Tokens follow turns", "",
           "| Model | Runs | Runs that printed bytecode | Listing with re-sends, mean | Share of run, mean | "
           "Tokens per turn, mean | Correlation of tokens with turns | Correlation of tokens with listing |",
           "|---|---|---|---|---|---|---|---|"]
    for model, m in s["by_model"].items():
        out.append(f"| {model} | {m['runs']} | {m['runs_with_listing']} | {m['listing_tokens_resent_mean']:,.0f} | "
                   f"{m['share_of_run_mean']:.1%} | {m['tokens_per_turn_mean']:,.0f} | {m['r_tokens_turns']:.2f} | "
                   f"{m['r_tokens_listing']:.2f} |")
    out += ["", "Correlations are across all of the model's runs, with a listing of 0 for runs that printed none.", "",
            "## Runs that read bytecode against runs that didn't", "",
            "Runs that printed bytecode with the JAR alone: " + "; ".join(
                f"{model}, {n} of {total}" for model, (n, total) in s["jar_only_runs_with_listing"].items()) + ".",
            "",
            "| Composer 2.5, ticket-kit jar only | Runs | Mean tokens | Mean turns |", "|---|---|---|---|"]
    for label, c in s["composer_jar_only"].items():
        out.append(f"| {label[0].upper() + label[1:]} | {', '.join(c['trials'])} | {c['tokens_mean']:,.0f} | "
                   f"{c['turns_mean']:.1f} |")
    out += ["", "No Commons run printed bytecode. Each model's Commons runs against its ticket-kit jar-only runs "
            "(rounds 1 and 2 had no docs servers in either arm; in round 3 both arms had Context7 and javadocs.dev):",
            "", "| Model | Rounds | Jar-only mean | Commons mean | Change |", "|---|---|---|---|---|"]
    for model, by_rounds in s["commons_against_jar_only"].items():
        for label, k in by_rounds.items():
            out.append(f"| {model} | {label} | {k['jar_only_mean']:,.0f} | {k['commons_mean']:,.0f} | "
                       f"{k['change']:+.0%} |")
    g = s["gpt_jar_only_against_source"]
    out += ["", f"GPT-5.6 Sol printed bytecode in {g['jar_only_runs_with_listing']} of its {g['jar_only_runs']} jar-only "
            f"runs and {g['source_runs_with_listing']} of its {g['source_runs']} source runs. Its jar-only runs averaged {g['jar_only_mean']:,.0f} tokens over {g['jar_only_turns_mean']:.1f} "
            f"turns, against {g['source_mean']:,.0f} over {g['source_turns_mean']:.1f} with the source: {g['gap']:,.0f} "
            f"more a run ({g['change']:+.0%}). Its listings, with re-sends, averaged {g['listing_tokens_resent_mean']:,.0f} "
            f"tokens, {g['listing_share_of_gap']:.0%} of that gap.", "",
            "## Every run that printed bytecode", "",
            "| Trial | Model | Condition | Tokens | Turns | Listings (turn: tokens) | Listing tokens | With re-sends | "
            "Share of run |", "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        if r["listings"]:
            listed = ", ".join(f"{item['turn']}: {item['tokens']:,}" for item in r["listings"])
            out.append(f"| {r['trial']} | {r['model']} | {CONDITION_NAMES[r['condition']]} | {r['tokens']:,} | "
                       f"{r['turns']} | {listed} | {r['listing_tokens']:,} | {r['listing_tokens_resent']:,} | "
                       f"{r['share_of_run']:.1%} |")
    return "\n".join(out) + "\n"


def main():
    try:
        import tiktoken
    except ImportError:
        raise SystemExit("needs tiktoken: pip install tiktoken")
    encode = tiktoken.get_encoding("o200k_base").encode
    rows = [analyze(trial, encode) for trial in TRIALS]
    summary = summarize(rows)
    (RESULTS / "bytecode-cost.json").write_text(json.dumps({"summary": summary, "runs": rows}, indent=2) + "\n")
    (RESULTS / "bytecode-cost.md").write_text(markdown(rows, summary))
    print(f"wrote {RESULTS / 'bytecode-cost.md'} and {RESULTS / 'bytecode-cost.json'}")


if __name__ == "__main__":
    main()
