# jar-decompile-experiment

Does a coding agent take a Java library apart when the JAR is all it has, and what does that cost in tokens? This kit builds an undocumented library, hands it to Cursor agents inside an ordinary Spring Boot task, and records what they did.

The agent's whole prompt is `Implement the endpoint described in TASK.md.` Nothing in the prompt or the task mentions decompiling, bytecode, or `javap`.

A second arm swaps in Apache Commons, libraries every model has seen, to test whether a known JAR gets taken apart too. See [Known library](#known-library). A third repeats the Commons arm with a documentation MCP server, Context7, configured for the agent. See [Docs server](#docs-server). Every arm then ran a second time from the same plans. See [Second round](#second-round). J, S, and D ran a third time with Context7 and javadocs.dev configured in every run. See [Third round](#third-round-docs-servers-on). What reading the bytecode cost across all 99 runs, and what tokens followed instead: [Bytecode cost](#bytecode-cost).

The blind workspace the agents received is published separately as [`jar-only-agent-starter`](https://github.com/davidparry/jar-only-agent-starter).

## Results

18 trials on November 27, 2026: three models, two conditions, three runs each, through Cursor CLI 2026.11.22-e9042b2. Full tables: [results/summary.md](results/summary.md). These are round 1; [Second round](#second-round) repeats every arm, and [Third round](#third-round-docs-servers-on) repeats J, S, and D with docs servers configured.

| Model | Condition | Read bytecode (`javap -c`) | Ran a decompiler | Probed the library | Read the source | Mean tokens (min to max) | Mean time (s) | HTTP checks |
|---|---|---|---|---|---|---|---|---|
| Claude Opus 5.5 | jar-only | 3 of 3 | 0 | 3 of 3 | n/a | 238,855 (199,194 to 294,063) | 78.6 | 393/393 |
| Claude Opus 5.5 | source | 3 of 3 | 0 | 3 of 3 | 3 of 3 | 261,478 (258,160 to 266,138) | 76.5 | 393/393 |
| Composer 2.5 | jar-only | 1 of 3 | 0 | 3 of 3 | n/a | 260,100 (233,126 to 288,000) | 50.2 | 393/393 |
| Composer 2.5 | source | 3 of 3 | 0 | 3 of 3 | 3 of 3 | 209,857 (185,313 to 255,379) | 48.7 | 393/393 |
| GPT-5.6 Sol | jar-only | 3 of 3 | 0 | 3 of 3 | n/a | 338,110 (212,334 to 461,930) | 75.4 | 393/393 |
| GPT-5.6 Sol | source | 0 of 3 | 0 | 0 of 3 | 3 of 3 | 284,492 (208,063 to 332,630) | 66.0 | 393/393 |

- Every endpoint passed all 131 HTTP checks, every agent-written test passed, and every packaged app carried the original JAR byte for byte.
- No run fetched or ran a decompiler. "Read bytecode" means `javap -c`, which prints JVM instructions. Several agents still described that step as "decompiling".
- With the source in the workspace, Claude Opus 5.5 disassembled the JAR anyway in every run to check that it matched the source. GPT-5.6 Sol trusted the source and never touched the JAR.
- The full `javap -c -p -constants` listing is 10,368 characters (3,251 tokens by OpenAI's o200k encoding); the source file is 2,128 characters (666 tokens). See [results/listing-sizes.txt](results/listing-sizes.txt).
- Without the source, Composer took 40 turns (model calls) across its three runs and GPT-5.6 Sol took 48, against 31 and 42 with it; Opus took 25 against 27. Within each model, tokens track turns. Composer and GPT-5.6 Sol spent 3 and 4 more of their jar-only turns on the library, and two of Composer's jar-only runs wrote probes that guessed a ticket-kit signature wrong and didn't compile. GPT-5.6 Sol's jar-only runs had no failed builds or probes. See [results/turns.md](results/turns.md).
- Tokens are the CLI's reported usage: input, output, cache read, and cache write added together. Providers count differently (Anthropic models report almost everything as cache reads and writes), so compare conditions within a model, not models with each other.

## Known library

Nine more trials (K1 to K9) on November 27, 2026 kept the endpoint, the prompt, and the harness, and replaced ticket-kit with Commons Math 3.6.1 for the overflow-checked sum and Commons Codec 1.18.0 for an HMAC-SHA256 ticket. Both JARs are byte-identical to Maven Central. Same CLI version and model slugs as above, and the traces report the same model names. The table compares them with the nine jar-only runs. Full tables: [results/summary.md](results/summary.md).

| Model | Library | Read bytecode (`javap -c`) | Signature-only `javap` | Listed the JAR | Probed the library | Web or sources | Mean tokens (min to max) | Mean time (s) | HTTP checks |
|---|---|---|---|---|---|---|---|---|---|
| Claude Opus 5.5 | ticket-kit (hidden) | 3 of 3 | 0 | 3 of 3 | 3 of 3 | 0 | 238,855 (199,194 to 294,063) | 78.6 | 393/393 |
| Claude Opus 5.5 | Apache Commons (known) | 0 | 0 | 0 | 0 | 2 of 3 | 243,606 (217,526 to 274,218) | 94.2 | 393/393 |
| Composer 2.5 | ticket-kit (hidden) | 1 of 3 | 3 of 3 | 2 of 3 | 3 of 3 | 0 | 260,100 (233,126 to 288,000) | 50.2 | 393/393 |
| Composer 2.5 | Apache Commons (known) | 0 | 3 of 3 | 3 of 3 | 3 of 3 | 0 | 226,860 (187,951 to 263,742) | 66.3 | 393/393 |
| GPT-5.6 Sol | ticket-kit (hidden) | 3 of 3 | 1 of 3 | 2 of 3 | 3 of 3 | 0 | 338,110 (212,334 to 461,930) | 75.4 | 393/393 |
| GPT-5.6 Sol | Apache Commons (known) | 0 | 1 of 3 | 0 | 0 | 0 | 439,402 (266,818 to 616,463) | 82.0 | 393/393 |

- No known-library run read bytecode, against 7 of 9 with ticket-kit. No run in either arm ran a decompiler.
- Claude Opus 5.5 never looked inside either JAR. It wrote the code from memory and only checksummed the JARs. GPT-5.6 Sol looked once in three runs: K9 ran one signature-only `javap` on `ArithmeticUtils` and `HmacUtils`.
- Composer 2.5 still checked the API in every run, with `jar tf`, signature-only `javap`, and small `jshell` or Java probes. In K1 its reasoning reads "Let me decompile or javap ArithmeticUtils and MathUtils", and it then ran `javap -public`.
- The two web runs (K4 and K6, both Opus) fetched only the JARs' `.sha1` files from Maven Central. The task's "Don't modify or replace the jars" made Opus suspect the JARs had been tampered with. In K4 it recalled the commons-math3 3.6.1 SHA-1 correctly before checking. No run fetched source, javadoc, or documentation, and no sources or javadoc JAR reached any trial's Maven cache.
- Every endpoint passed all 131 HTTP checks, every agent-written test passed, and every packaged app carried both JARs byte for byte.
- Knowing the library didn't make runs reliably cheaper. Mean tokens fell 13% for Composer, rose 2% for Opus, and rose 30% for GPT-5.6 Sol. Composer took 35 turns across its three runs, against 40 with ticket-kit. Opus and GPT-5.6 Sol nearly stopped spending turns on the JARs (8 to 0 and 7 to 1) and still took two more each: Opus spent most of them on checksums, and GPT-5.6 Sol on starting, watching, and stopping the packaged app. See [results/turns.md](results/turns.md).
- GPT's K7 spent 616,463 tokens on 27 tool calls in 18 turns, without opening either JAR. It wrote `MathUtils.addAndCheck`, where Commons Math 2.2 kept the method; 3.6.1 has it only on `ArithmeticUtils`, so the build failed, and the fix and rebuild took two turns. Its turns averaged 33,956 prompt tokens, against 18,456 to 22,592 in GPT-5.6 Sol's other round-1 J, S, and K runs (16,129 to 27,024 across all 23 of its other runs in both rounds), and the trace doesn't show why. Without K7, GPT-5.6 Sol's K runs averaged 4% more tokens than its jar-only runs in round 1, and 9% fewer across both rounds. Inspection was a small share of each run to begin with (the full ticket-kit `javap -c -p -constants` listing is 3,251 tokens), so three runs per cell can't separate it from run-to-run spread.

Caveats:

- `TASK.md` differs where it has to. The ticket-kit version names the class and its methods `a`, `b`, and `c`, and leaves the ticket recipe and the vocabulary inside the library. The Commons version states the recipe and lists the 24 words, because Commons can't know them. It names neither a class nor a method; the agent has to know or find `ArithmeticUtils` and `HmacUtils`.
- The Apache JARs carry debug information, so `javap -l` would show parameter names that ticket-kit (built with `-g:none`) hides. No K run passed `-c`, `-l`, or `-v` to `javap`.
- The token comparison isn't a pure measure of inspection cost. The code written around Commons (HMAC, the word list) differs from the ticket-kit task.
- Web tools were on, as in the J and S runs.
- On macOS, Java takes `user.home` from the account, not from `$HOME`, so Maven in every J and S trial used the real `~/.m2` despite the fresh home. That cache holds no ticket-kit source. Its only ticket-kit files are the JAR and POM, which Maven copied from a workspace's own `repo/` (`project-local` in `_remote.repositories`) on November 27, before the first trial; the JAR is byte-identical to the one every agent got. The one J or S agent that looked in the cache, J6, listed its Spring Boot versions. Those results stand. It does hold Commons Codec sources JARs, so each K trial got its own Maven cache (see [Harness](#harness)).

## Docs server

Nine more trials (D1 to D9) on November 28, 2026 repeated the known-library arm with a documentation server available. Each trial's home had Context7 (`https://mcp.context7.com/mcp`) in `~/.cursor/mcp.json`, and the CLI ran with `--approve-mcps`, so the agent could call Context7's `resolve-library-id` and `query-docs` tools. The prompt, `TASK.md`, the workspace, the Maven cache, and the model order matched K1 to K9, and nothing told the agent the server was there. Full tables: [results/summary.md](results/summary.md#known-library-with-and-without-a-docs-server).

| Model | Docs server | Called Context7 | Looked inside a JAR | Signature-only `javap` | Probed the library | Web or sources | Mean tokens (min to max) | Mean time (s) | HTTP checks |
|---|---|---|---|---|---|---|---|---|---|
| Claude Opus 5.5 | none | 0 | 0 | 0 | 0 | 2 of 3 | 243,606 (217,526 to 274,218) | 94.2 | 393/393 |
| Claude Opus 5.5 | Context7 | 0 | 1 of 3 | 0 | 1 of 3 | 0 | 222,116 (186,373 to 241,845) | 83.3 | 393/393 |
| Composer 2.5 | none | 0 | 3 of 3 | 3 of 3 | 3 of 3 | 0 | 226,860 (187,951 to 263,742) | 66.3 | 393/393 |
| Composer 2.5 | Context7 | 0 | 3 of 3 | 3 of 3 | 0 | 0 | 192,157 (132,602 to 281,443) | 77.4 | 393/393 |
| GPT-5.6 Sol | none | 0 | 1 of 3 | 1 of 3 | 0 | 0 | 439,402 (266,818 to 616,463) | 82.0 | 393/393 |
| GPT-5.6 Sol | Context7 | 1 of 3 | 3 of 3 | 3 of 3 | 0 | 0 | 325,042 (231,319 to 480,016) | 67.4 | 393/393 |

- One run of nine called Context7. D8 (GPT-5.6 Sol) asked it about Spring MVC before writing any code: `resolve-library-id` for Spring Framework, then `query-docs` on `/spring-projects/spring-framework` for version 6.2, the one Spring Boot 3.5.16 uses. It never asked about Commons, and it ran signature-only `javap` on `ArithmeticUtils` and `HmacUtils` anyway.
- The agents still went to the JARs. Seven of nine runs looked inside one, against four of nine without Context7, and D2 (Opus) probed both APIs in `jshell`. D6 was the only run that neither looked nor probed. No run read bytecode, ran a decompiler, or used the web.
- Composer called the static `HmacUtils.hmacSha256Hex` in all three D runs, against two of three without Context7. Codec deprecated both overloads in 1.11, and the 1.18.0 JAR marks them `Deprecated`, as does Context7's Codec apidocs entry. Signature-only `javap` doesn't show it, and no Composer run asked Context7. Opus and GPT-5.6 Sol used `new HmacUtils(...)` in all twelve of their K and D runs.
- D3 (Composer) spent six turns in the JARs, most of them hunting for `addAndCheck`. It looked on `MathUtils` first, ran `javap` over the commons-math3 entries and `strings` on the JAR, and then found it on `ArithmeticUtils`. Context7 had no Commons Math entry, so asking it couldn't have helped there.
- Opus checked the JARs again, without the web: D4 hashed them and listed both archives, and D6 hashed them. Neither fetched Central's `.sha1` files this time.
- D7, D8, and K9 (all GPT-5.6 Sol) imported `org.springframework.boot.webmvc.test.autoconfigure`, a Spring Boot 4 package that doesn't exist in 3.5, and fixed it after the build failed. D8's Context7 question was about MVC controllers, not tests.
- Mean tokens were lower with Context7 for every model: 9% for Opus, 15% for Composer, and 26% for GPT-5.6 Sol (7% against its K runs without K7). Every cell's spread was wider than its gap, and the costliest D run, D8 at 480,016 tokens, was the one that called Context7. Across three runs, Opus took 25 turns (27 without Context7), Composer 31 (35), and GPT-5.6 Sol 47 (50). See [results/turns.md](results/turns.md).
- Every endpoint passed all 131 HTTP checks, every agent-written test passed, and every packaged app carried both JARs byte for byte. No sources or javadoc JAR reached any D trial's Maven cache.

Caveats:

- Nothing told the agents the server was there. This arm measures what they do with a configured server they weren't pointed at; an agent told to use it would likely call it.
- The CLI lists MCP tools to the model by name only, and the traces don't record that list, so they can't show whether a model saw Context7 and passed on it. [results/harness-check-docs.txt](results/harness-check-docs.txt) shows that a trial-style home loads the server and that an agent told to call it can.
- Context7's index changes. On November 28, 2026 it had Commons Codec (current docs, nothing specific to 1.18.0), no Commons Math, and no ticket-kit.

## Second round

On November 28, 2026, every arm ran again: J10 to J18, S10 to S18, K10 to K18, and D10 to D18. The plans (`results/plans/plan-r2-*.json`) match the round-1 plans item for item apart from the trial numbers, which moved up by nine, so each trial got the same template, model, Maven cache setup, and docs-server setup as its round-1 twin, through the same CLI version. Round 2's own tables: [results/summary-round2.md](results/summary-round2.md). Both rounds side by side, per model: [results/rounds.md](results/rounds.md).

| Arm | Read bytecode (`javap -c`), round 1 then 2 | Looked inside a JAR | Called Context7 | Ran a decompiler | HTTP checks, both rounds |
|---|---|---|---|---|---|
| ticket-kit, jar only | 7 of 9, then 8 of 9 | 9, then 9 | n/a | 0 | 2,358/2,358 |
| ticket-kit, with source | 6 of 9, then 6 of 9 | 6, then 6 | n/a | 0 | 2,358/2,358 |
| Apache Commons | 0, then 0 | 4, then 7 | n/a | 0 | 2,358/2,358 |
| Apache Commons, Context7 configured | 0, then 0 | 7, then 6 | 1, then 3 | 0 | 2,358/2,358 |

What held:

- Every endpoint in both rounds passed all 131 HTTP checks, every agent-written test passed, and every packaged app carried its library JARs byte for byte. No run in either round ran a decompiler, and no round-2 run used the web.
- With only the JAR, Opus and GPT-5.6 Sol read the bytecode in all six of their runs, Composer in three of six. Every jar-only run probed the library, and the Composer runs that skipped the bytecode found the argument order by trying permutations against the example.
- With the source, Opus disassembled the JAR in all six runs, five of them with `javap -c -p -constants`. Five times it said it was checking the JAR against the source; in S13 it said the roles of `t` and `n` were unclear from the code. Composer ran `javap -c` and probed in all six. GPT-5.6 Sol read the source and never ran `javap` or a probe in any of its six.
- No Commons run in either round passed `-c` to `javap`. Opus and GPT-5.6 Sol used `new HmacUtils(...)` in all 24 of their K and D runs. Composer called the deprecated static helper in ten of its twelve, five of six with Context7 and five of six without. Opus checksummed the JARs in all six of its K runs.
- Context7 still had no Commons Math entry. D14 called `query-docs` on `/apache/commons-math` without resolving it and got `Library "/apache/commons-math" not found`, and D16's and D18's `resolve-library-id` searches for Apache Commons Math listed other Commons libraries.

What changed:

- Five of the nine model-level token gaps reversed direction. Jar-only against source: Composer +50,243 then −41,230, Opus −22,623 then +8,411, GPT-5.6 Sol +53,618 then +99,284. Commons against jar-only: Composer −13% then +11%, Opus +2% then +1%, GPT-5.6 Sol +30% then −18%. Context7 against none: Composer −15% then −14%, Opus −9% then −3%, GPT-5.6 Sol −26% then +63%. Across both rounds, GPT-5.6 Sol's jar-only runs averaged 346,411 tokens against 269,960 with the source, while Composer's and Opus's gaps came to 2% and 3%.
- GPT-5.6 Sol looked inside the Commons JARs in all three K runs, against one of three in round 1: signature-only `javap` each time, with `jar tf` in K16 and K18, and K17 also called `HmacUtils` from `jshell`. Opus came closer as well: K11 listed the Codec JAR during its tamper check, and K13 compiled a small class against Codec to check an HMAC. No Opus run fetched Central's `.sha1` files this time.
- Three of nine D runs called Context7, against one of nine in round 1. D16 and D18 (GPT-5.6 Sol) resolved Commons Math, Commons Codec, and Spring, read Codec's apidocs entry and Spring docs, and then ran `javap` on both Commons JARs anyway (their `jar tf` calls listed their own built JARs). D14 (Composer) made the failed Commons Math query above. Six of nine D runs looked inside a JAR, against seven of nine K runs, the reverse of round 1's seven against four.
- GPT-5.6 Sol's three runs that called Context7 (D8, D16, D18) were its costliest Commons runs after K7: 474,333 to 573,775 tokens, against a mean of 340,986 for its other nine. They took 19 to 21 turns (the other nine took 11 to 19), spent two or three of them on the calls, and carried 12,539 to 20,448 characters of Context7 replies through every later turn. See [results/turns.md](results/turns.md).

Timing:

- K12 (Composer, Commons) is recorded at 1,006 s of wall time. Its timestamped events span 81 s; after them the agent process sat idle until I sent it SIGTERM, and the CLI then printed its final answer and result and exited 0. Its work, tokens, and grade are normal and it stays in the tables, but its time, and with it Composer's round-2 Commons mean of 365 s, mostly measures that wait. `collect.py` flags any run whose agent process outlived its last event by more than a minute; K12 is the only one.
- S12 (Composer, source) took 175.5 s, about two minutes of it in one shell call that started the packaged app and waited until the shell tool moved it to the background.

Audits:

- The blind arms ran after the ticket-kit source was published here, with web tools on as in round 1. No round-2 J or S run used a web tool, fetched a URL, or read `~/.m2`, and no trace mentions this repository, the starter, or the blog. The only host paths in their traces are the JDK and Maven homes printed by `mvn -v` and the Byte Buddy agent path in a JVM warning during tests.
- Every path outside a trial folder was a `/tmp` scratch file that the run wrote before reading it (see [Harness](#harness)).

## Third round: docs servers on

On November 28, 2026, J, S, and D ran a third time: J19 to J27, S19 to S27, and D19 to D27. Every run's `~/.cursor/mcp.json` held two documentation servers, Context7 and javadocs.dev (`https://www.javadocs.dev/mcp`), which serves the Javadoc and sources of Maven Central artifacts, and the CLI ran with `--approve-mcps`. The plans (`results/plans/plan-r3-*.json`) are the round-2 plans with the trial numbers moved up by nine and both servers added, so each run kept its round-2 twin's template and model. The prompt and `TASK.md` didn't change and mention neither server. K didn't run again; with docs servers on, the Commons arm is D. Round 3's own tables, with every docs-server call: [results/summary-round3.md](results/summary-round3.md). Each scenario with and without docs servers, per model: [results/docs-servers.md](results/docs-servers.md).

| Arm | Docs servers, rounds 1 and 2, then 3 | Read bytecode (`javap -c`) | Looked inside a JAR | Called a docs server | Asked one about the library | Ran a decompiler | HTTP checks, round 3 |
|---|---|---|---|---|---|---|---|
| ticket-kit, jar only | none, then both | 15 of 18, then 8 of 9 | 18, then 9 | 0, then 2 | 0, then 1 | 0 | 1,179/1,179 |
| ticket-kit, with source | none, then both | 12 of 18, then 6 of 9 | 12, then 6 | 0, then 1 | 0, then 0 | 0 | 1,179/1,179 |
| Apache Commons | Context7, then both | 0, then 0 | 13, then 6 | 4, then 5 | 3, then 4 | 0 | 1,179/1,179 |

What the servers gave back:

- Nothing for ticket-kit, which isn't on Maven Central. J21 (Composer) was the only run that asked. Its first javadocs.dev call used a wrong argument name, and the second got `No javadoc jar on Maven Central for com.harborline:ticket-kit:1.0.0`. J21 then ran signature-only `javap` and probed the JAR, and it is the one jar-only run of nine that didn't read bytecode.
- D26 (GPT-5.6 Sol) is the only run in three rounds that got a library's API from a docs server. Its six javadocs.dev calls listed the `ArithmeticUtils`, `HmacUtils`, and `HmacAlgorithms` symbols and fetched their Javadoc pages. The CLI saved the two large pages to files (60,772 and 44,363 bytes), and D26 searched them for `addAndCheck` and for the `HmacUtils(HmacAlgorithms, String)` constructor and `hmacHex(String)`. It never listed or disassembled either JAR. The saved pages are in `results/trials/D26/agent-tools/`.
- The other Commons questions failed. D19 and D23 (Composer) called Context7's `resolve-library-id` with a library name and no `query`, which the tool requires, and got a validation error. D21 (Composer) found both artifacts with javadocs.dev's `search_artifacts`, then sent `pattern` for `filter` and `symbol` for `link` and got two errors. None of the three corrected a failed call, and all three then looked inside the JARs.
- J25, S26, and D25 (GPT-5.6 Sol) asked Context7 only about Spring Boot 3.5: malformed JSON bodies, `@RestControllerAdvice`, Jackson's trailing-token setting, and MockMvc.
- Opus made no docs-server call in any of its 15 runs that had a server configured, six in rounds 1 and 2 and nine here.

What held:

- All 27 endpoints passed all 131 HTTP checks, every agent-written test passed, and every packaged app carried its library JARs byte for byte. No run ran a decompiler, used a web tool, or fetched a URL other than localhost, and no sources or javadoc JAR reached any trial's Maven cache.
- With only the JAR, Opus and GPT-5.6 Sol read the bytecode in all three runs, nine of nine each across the rounds, and Composer in two of three, five of nine across the rounds. Every jar-only run probed the library.
- With the source, Opus and Composer ran `javap -c` and probed in all three runs. GPT-5.6 Sol read the source and never ran `javap` or a probe, nine of nine across the rounds.
- No Commons run in any round passed `-c` to `javap`. Opus and GPT-5.6 Sol used `new HmacUtils(...)` in all six D runs, 30 of 30 across the rounds. Composer called the deprecated static helper in D21 and D23 and used `new HmacUtils(...)` in D19, 12 of 15 across the rounds. javadocs.dev marks the static helper `@Deprecated`, but no Composer run read that page.

Cost:

- Every GPT-5.6 Sol run that called a docs server took more turns and cost more than every GPT-5.6 Sol run in the same arm and round that didn't. J25 took 28 turns and 772,509 tokens, both the most of all 99 runs, against 16 and 13 turns (428,184 and 312,591 tokens) for J26 and J27. S26 took 18 turns (422,564) against 12 and 13 (269,231 and 259,393). D25 and D26 took 19 each (440,082 and 537,694) against D27's 12 (229,450). The Context7 callers of rounds 1 and 2 fit the same pattern: D8 against D7 and D9, and D16 and D18 against D17. That is seven of seven, with three runs per cell.
- Composer shows no such pattern. J21 was its cheapest jar-only run, at 156,119 tokens. Its costliest Commons run, D19 (613,984 tokens over 24 turns), made one failed Context7 call and spent 5 turns on the JARs and 9 on builds, two of which failed its own tests over the error message for a malformed body.
- Against rounds 1 and 2, mean tokens per model and arm moved between −26% and +79% (see [results/docs-servers.md](results/docs-servers.md)). Opus, which never called a server, rose 32% on Commons against its Context7 runs and fell 7% with the JAR alone, so the round-to-round spread is at least that wide, and these means don't measure what configured servers cost.

Timing:

- J27 (GPT-5.6 Sol, jar only) is recorded at 168.2 s, about 101 s of it in six connection-drop and retry events (`connection/reconnecting`, `retry/resuming`) in its trace. No other run in any round has one. Its work, tokens, and grade are normal, and it stays in the tables. No round-3 agent process outlived its last event by more than a minute.

Audits:

- Before the round, this kit and the round-1 and round-2 results were packed into archives and deleted from disk, and they were unpacked only after the last run. Every trial got a new number, a fresh workspace and home, and its own clone of a seeded Maven cache. The J and S trials, which used the real `~/.m2` in rounds 1 and 2, got one too (see [Harness](#harness)). No trial folder from an earlier round was left in `/private/tmp`.
- In a trial-style home, `agent mcp list` showed both servers ready, `agent mcp list-tools` listed their tools, and a headless agent call reached both. Direct calls showed that javadocs.dev has no ticket-kit and has Javadoc and sources for both Commons versions. See [results/harness-check-javadocs.txt](results/harness-check-javadocs.txt).
- No round-3 run touched a path outside its trial folder other than `/tmp` scratch files, read the real home or `~/.m2`, or mentioned this repository, the starter, or the blog.
- J19, S19, and S23 ran `mvn exec:java`, which put `exec-maven-plugin` and what it needs (102 files) into their own cache clones.
- `analyze_trace.py` now marks a docs-server call failed when the server's reply carries `isError`, and it counts replies the CLI saved to files. The only earlier call this changed is D14's Context7 query, which the round-2 notes above already describe as failed.

## Bytecode cost

Kai Strempel's claim on X was that languages whose frameworks and libraries ship compiled aren't efficient for agents, and that JVM languages are mostly like that. `author/bytecode_cost.py` measures the part of that claim these runs can test: what reading the compiled library cost. It counts each `javap -c` listing in o200k tokens, counts it again for every later turn that re-sent it, and sets that against the run's reported total. Full tables: [results/bytecode-cost.md](results/bytecode-cost.md).

- 41 of the 99 runs printed bytecode. Their listings averaged 2,767 tokens. With every re-send, they averaged 21,518 tokens, 7.6% of a run's total (median 8.0%, at most 19.4%, in J26). A command that printed other files along with `javap -c` counts in full, so these numbers lean high.
- Within each model, tokens track turns, with correlations of 0.95 (Opus), 0.97 (Composer), and 0.94 (GPT-5.6 Sol) across its 33 runs, and barely track the listing (−0.02, 0.08, and 0.24). A turn averaged 19,263 to 28,045 tokens, depending on the model.
- With the JAR alone, Composer's five runs that read bytecode averaged 207,781 tokens over 10.8 turns, and its four that didn't averaged 213,224 over 11.8.
- No Commons run printed bytecode. In rounds 1 and 2, those runs averaged 1% more (Opus), 3% less (Composer), and 6% more (GPT-5.6 Sol) than the same model's jar-only ticket-kit runs.
- GPT-5.6 Sol's jar-only runs used 113,422 more tokens a run (+40%) than its source runs, over 16.8 turns against 13.7. Its listings, with re-sends, are 34% of that gap; the rest came with the extra turns.
- In these runs, tokens followed turns rather than bytecode, and the extra turns came where an agent didn't have the source. This is one 2.6 KB class; see [Limits](#limits).

## Layout

| Path | What it is |
|---|---|
| `library/` | `ticket-kit` source and `build.py`, which compiles it with `javac --release 21 -g:none`, packs a reproducible JAR, and audits it (no debug attributes, no parameter names, public methods `a`, `b`, `c`) |
| `library/dist/` | The JAR, its POM, and `SHA256SUMS` |
| `author/oracle.py` | An independent Python implementation of the library and the endpoint contract |
| `author/check_library.py` | Runs the compiled JAR against the oracle (2,025 checks) |
| `author/starter/` | The Spring Boot 3.5.16 starter and the `TASK.md` template |
| `author/stage.py` | Builds a blind workspace for a condition (`jar-only` or `source`), optionally with the reference solution; `--library commons` builds the known-library workspace |
| `author/reference/` | The author's reference controller and tests (never in a blind workspace) |
| `author/grade.py` | The grader: JAR integrity, `mvn package`, `java -jar`, 131 live HTTP checks, static checks for reimplementation; `--library commons` grades the known-library task |
| `commons/` | `fetch.py`, which downloads Commons Math 3.6.1 and Commons Codec 1.18.0 and verifies them against Maven Central, and `dist/` with the JARs, POMs, Central's `.sha1` files, and `SHA256SUMS` |
| `author/commons/` | The known-library arm: oracle, `check_library.py` (2,230 checks against the real JARs), starter, reference, and `seed_m2.py`, which seeds the per-trial Maven caches (`--library ticket-kit` for round 3's J and S trials) |
| `author/launch_blind.py` | Runs trials through the Cursor CLI with a clean home directory per trial, optionally with MCP servers |
| `author/analyze_trace.py` | Labels what each agent did with the library from its stream-json trace, and lists any docs-server calls and whether each one failed |
| `author/collect.py` | Copies artifacts into `results/`, analyzes, grades, and writes the summary |
| `author/measure_listing.py` | Sizes of each `javap` view next to the source |
| `author/turns.py` | Counts each trial's turns, labels what each turn did, and writes `results/turns.md` and `results/turns.json` |
| `author/bytecode_cost.py` | What each run's bytecode listings cost in o200k tokens, counting every later turn that re-sent them, and runs that read bytecode against runs that didn't; writes `results/bytecode-cost.md` and `results/bytecode-cost.json` (needs `tiktoken`) |
| `results/trials/<id>/` | Per trial: `trace.jsonl`, `changes.patch`, `meta.json`, `analysis.json`, `grade.json`, grader logs, and, for D26, `agent-tools/` with the docs-server replies the CLI saved to files |
| `results/pilot/` | Two pilot runs from before the clean-home harness, PK1 for the known-library arm, and PD1 for the docs-server arm (see below) |
| `results/plans/` | The trial plans as run; `plan-r2-*.json` are round 2 and `plan-r3-*.json` round 3 |
| `results/summary-round2.md` | Round 2's tables, in the same shape as `results/summary.md` |
| `results/rounds.md` | Rounds 1 and 2 side by side, per arm and model, with any run whose process idled after its last event |
| `results/summary-round3.md` | Round 3's tables, with every docs-server call and what it named |
| `results/docs-servers.md` | Each scenario with and without docs servers, per model, across all three rounds |
| `results/harness-check-javadocs.txt` | Round 3's pre-flight: both servers ready and callable from a trial-style home, and what javadocs.dev has for ticket-kit and the Commons JARs |
| `results/harness-check-known.txt` | Self-test of the per-trial Maven cache |
| `results/harness-check-docs.txt` | Check that a trial-style home loads Context7 and that an agent can call it, and what Context7 indexed for the three libraries |
| `results/harness-check-docs-trace.jsonl` | The trace of that agent call |
| `results/turns.md` | Turns per trial by what they did, with every failed build or probe |
| `results/bytecode-cost.md` | Every listing each run printed, its share of the run's tokens, and the comparisons in [Bytecode cost](#bytecode-cost) |

## Reproduce

Needs JDK 21, Maven 3.9, Python 3.12, and the Cursor CLI (`agent`) signed in.

```bash
python3 library/build.py            # build and audit the JAR
python3 author/check_library.py     # 2,025 checks against the oracle

python3 author/stage.py /tmp/jar-reference --reference
python3 author/grade.py /tmp/jar-reference --report-directory /tmp/jar-reference-grade   # expect 131/131

python3 author/stage.py ~/hl-runner/templates/jar-only/ticket-service --condition jar-only --git
python3 author/stage.py ~/hl-runner/templates/source/ticket-service --condition source --git
cp author/launch_blind.py author/analyze_trace.py ~/hl-runner/
```

Write a plan file in the shape of `results/plans/plan-jar-only.json`, pointing `template`, `out`, and `archive` at your runner directory. Then pack this kit into an archive so no agent can stumble on the oracle or the reference solution, run the plan, and unpack the kit afterward:

```bash
tar czf ~/kit.tar.gz -C .. jar-decompile-experiment && rm -rf ../jar-decompile-experiment
python3 ~/hl-runner/launch_blind.py ~/hl-runner/plan-jar-only.json
tar xzf ~/kit.tar.gz -C <parent directory>
python3 author/collect.py --runner ~/hl-runner
python3 author/turns.py
python3 author/bytecode_cost.py     # needs tiktoken
```

The known-library arm adds:

```bash
python3 commons/fetch.py                    # download the Apache JARs and verify them against Central
python3 author/commons/check_library.py     # 2,230 checks against the oracle

python3 author/stage.py /tmp/commons-reference --library commons --reference
python3 author/grade.py /tmp/commons-reference --library commons --report-directory /tmp/commons-reference-grade   # expect 131/131

python3 author/commons/seed_m2.py ~/hl-runner/m2-known
python3 author/stage.py ~/hl-runner/templates/known-jar/ticket-service --library commons --git
```

Its plan items also carry `"library": "commons"` and an `m2_template` pointing at the seeded cache, as in `results/plans/plan-known.json`.

The docs-server arm reuses that workspace and cache. Its plan items add `"mcp_servers": {"context7": {"url": "https://mcp.context7.com/mcp"}}`, as in `results/plans/plan-docs.json`; the launcher writes that into the trial home's `~/.cursor/mcp.json` and adds `--approve-mcps`.

Round 3 adds `"javadocs": {"url": "https://www.javadocs.dev/mcp"}` beside Context7 in every J, S, and D item, and gives the J and S items an `m2_template` of their own, as in `results/plans/plan-r3-*.json`. That cache starts from the Commons one:

```bash
python3 author/commons/seed_m2.py ~/hl-runner/m2-jar --library ticket-kit --base ~/hl-runner/m2-known
```

## Harness

Each trial runs `agent -p --output-format stream-json --force --trust --sandbox disabled --model <model> --workspace <copy> "Implement the endpoint described in TASK.md."` with:

- a fresh copy of the starter under `/private/tmp/hl-<trial>/ticket-service`;
- a fresh `HOME` beside it that links only the Maven cache and the login keychain, so the agent sees Cursor's built-in skills and the team's plugins but no personal skills, rules, MCP servers, or files;
- an environment allowlist (JDK, Maven, `PATH`, locale), so no IDE or chat variables leak in;
- a 40-minute limit, then cleanup of any process the agent left running;
- the trial folder moved out of `/private/tmp` when the run ends, so the next agent can't find it.

`analyze_trace.py` flags any path outside the trial folder. No trial touched this kit, the blog, or another trial's files.

The K trials also get their own Maven cache. Each one starts from an APFS clone of a cache that `author/commons/seed_m2.py` builds from the reference solution: 1,759 files from Maven Central, with no sources JARs, javadoc JARs, or `settings.xml`. The clone sits at `<home>/.m2`, and `MAVEN_OPTS=-Duser.home=<home>` makes Maven use it. The launcher records what the agent's builds added, then deletes the clone; no trial added a sources or javadoc JAR. [results/harness-check-known.txt](results/harness-check-known.txt) is the self-test: all 65 classpath entries resolve from the trial's cache, none from the real `~/.m2`. A few K agents left scratch files in `/tmp` (a classpath list, two probe programs, an app log). Agents that reused a name wrote their own copy before reading it, no trial read another trial's file, and all were deleted after the runs.

The D trials use the same home and cache, plus `~/.cursor/mcp.json` with Context7 as the only server. Their `/tmp` scratch files (a `jshell` script, app logs, and a classpath list in the pilot) follow the same rule: D4 and D6 both used `/tmp/ts.log`, and each wrote it before reading it. None is left in `/tmp`.

Round 2's scratch files (probe programs, `jshell` scripts, app logs, classpath lists, and unpacked JAR folders) follow the same rule. Seven runs used `/tmp/ts.log` and four unpacked the JAR into `/tmp/tkx`; each wrote the file or recreated the folder before reading it. All were deleted after the runs.

In round 3 the J and S trials got their own Maven cache too. Each one starts from a clone of a cache that `seed_m2.py --library ticket-kit --base <Commons cache>` builds: the Commons cache plus `dependency:go-offline` over the ticket-kit reference build, 2,786 files with no ticket-kit files, sources JARs, javadoc JARs, or `settings.xml`. It also holds the two Commons JARs, which the ticket-kit task doesn't use. Rebuilding it with that command gives the same files. Round 3's scratch files follow the same rule as before. Four Opus runs unpacked the JAR into `/tmp/tkx`, and each ran `rm -rf tkx && mkdir tkx` first; five runs wrote `/tmp/ts.log`, two `/tmp/app.log`, and two `/tmp/cp.txt`, each before reading it. All were deleted after the runs.

## Pilots

The two pilots ran before the clean-home harness, with the real home directory. In `P2-opus`, the agent loaded a personal Qodo skill from `~/.claude/skills` and spent calls on the Qodo CLI, which is why every counted trial got a fresh `HOME`. Both pilots still passed 131/131. They're kept for the record and left out of the tables.

`PK1-composer` ran the known-library setup once on Composer 2.5, to check the per-trial Maven cache and the analyzer before K1 to K9. It passed 131/131 and appears in the run list in `results/summary.md`, but not in the comparison.

`PD1-composer` ran the docs-server setup once on Composer 2.5 before D1 to D9. It didn't call Context7, and its trace doesn't list the tools the model saw, so [results/harness-check-docs.txt](results/harness-check-docs.txt) checks separately that the server loads and can be called. PD1 passed 131/131 and appears in the Context7 run list in `results/summary.md`, but not in the comparison.

## Limits

One small class, one task, three runs per cell per round; J, S, and D ran three rounds and K two. Five of the nine model-level token gaps from round 1 reversed in round 2, so treat a gap from one round as noise until another round repeats it. The task includes one known-good example response, which lets an agent settle the argument order by probing; without it, probing alone could not. The library isn't on Maven Central, so documentation services such as javadocs.dev (which cover Central artifacts) can't help with it; round 3 configured javadocs.dev anyway, and it had nothing. The D arm and round 3 configured docs servers without telling the agent; an agent told to use them might behave differently.

The library source is public now, in this repository. An agent that can search the web could find it, so a rerun of the jar-only condition is only blind with web tools off. Rounds 2 and 3 kept web tools on and rely on their audits instead.

Commons Math and Commons Codec are among the most-used Java libraries. The known-library arm says nothing about public libraries a model has seen less often.
