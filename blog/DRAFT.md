# MCP or CLI? I Measured the Token Cost of Both
### Twenty sandboxed file chores showed similar success, but tool count—not the MCP label—drove prompt tokens.

I kept seeing a practical argument about tools for coding agents.

One side says a model should get explicit, typed tools. The other says it already knows the command line, so give it one shell-shaped tool and get out of the way.

The argument is often framed as MCP versus CLI. I wanted to put numbers on a narrower question: what happens when I expose many MCP-style JSON schemas, a small set of schemas, or one restricted command runner to the same small model?

The short answer is that all three approaches solved about the same number of tasks. The large tool set, however, used far more tokens. The important variable was not MCP versus CLI. It was how many definitions I sent on every request.

This is the final experiment in a batch. Earlier, I worked through an eval harness, a router, judge-versus-verifier decisions, a prompt-versus-verifier loop, and skills versus subagents. This time I focused on the tool boundary itself.

## The claim I tested

This experiment was inspired by the Medium posts “Xcode 27 Is Secretly the Best MCP Server” and “10 Modern CLI Tools You Should Try First Instead of MCPs.” I am crediting those pieces for the question, not treating either title as the answer.

My claim was simple: sending many tool schemas on every turn can consume a large part of the context, while one compact CLI tool may do the same work with fewer tokens. The open question was whether the smaller interface would hurt task success.

There is an important naming detail. My tools used MCP-style JSON schemas served inside the experiment process. I did not run a real MCP server or measure MCP transport. This is a comparison of tool interfaces and repeated schema cost, not a benchmark of the MCP protocol.

## Setup

I ran llama.cpp locally on a shared CPU box with Qwen3-4B-Instruct-2507 Q4_K_M. The model used native OpenAI-style tool calling, temperature 0, and at most 8 requests per task.

The benchmark had 20 deterministic file and data chores. They included counting log lines, searching for text, summing and sorting CSV data, reading JSON, comparing files, counting words, renaming a file, and writing an exact result. Each arm received a fresh sandbox. Expected answers were deterministic, and write tasks also checked filesystem state.

I tested three arms:

- `mcp-full`: 26 MCP-style tools for filesystem, search, CSV, JSON, and text operations.

- `mcp-minimal`: 5 generic tools: read, list, search, CSV query, and write.

- `cli`: one `run` tool with allowlisted commands, pipes, and a restricted `python3 -c` path.

The CLI was not a normal shell. It allowed `ls`, `cat`, `head`, `tail`, `wc`, `grep`, `sort`, `uniq`, `cut`, `awk`, `find`, and restricted Python. It blocked shell redirection, other commands, network access, and unsafe Python operations.

I used the server-reported prompt and completion usage for each request, then summed those values across a task. For schema overhead, I measured the prompt-token difference between the same request with tools and without tools. I also kept the raw serialized JSON `/tokenize` count so I could see how much the chat template added.

For success rates, I report Wilson 95% confidence intervals. For paired success differences, I use exact McNemar tests. For paired token differences, I use deterministic paired bootstrap 95% intervals.

![Headline results table](../charts/strong/headline.png)

## Similar success, very different token use

The full arm solved 16 of 20 tasks, or 80%, with a Wilson 95% interval of 58.4% to 91.9%. The minimal arm also solved 16 of 20, with the same interval. CLI solved 15 of 20, or 75%, with an interval of 53.1% to 88.8%.

Every pairwise McNemar comparison had p=1.0. With this sample, I could not distinguish the success rates statistically.

![Success rates with Wilson intervals](../charts/strong/success.png)

Token use told a different story. The full arm averaged 9,274 total tokens per task. The minimal arm averaged 2,246. CLI averaged 1,969. Full therefore used about 4.7 times as many tokens as CLI.

Because the tasks were paired, I also compared each task directly. The mean full-minus-CLI difference was 7,304 tokens, with a paired bootstrap 95% interval from 4,673 to 10,526. The minimal-minus-CLI difference was only 277 tokens, with an interval from -613 to 1,046.

That second interval crosses zero. In this run, shrinking the schema set from 26 tools to 5 brought the MCP-style interface close to the one-tool CLI.

![Tokens and success by arm](../charts/strong/tokens-vs-success.png)

The minimal arm was also fastest: 6.4 seconds per task, compared with 19.9 seconds for CLI and 27.1 seconds for full. These timings came from a contended shared CPU, so I treat them as descriptive rather than portable.

The request counts help explain the result. Minimal averaged 2.25 requests per task, while CLI averaged 3.80. CLI needed more interaction to assemble commands, recover from rejected commands, and finish. It also averaged 212 completion tokens per task, versus 66 for minimal and 107 for full.

## Where the tokens went

The definitions were sent again on every request.

Rendered schema overhead was 3,025 prompt tokens per request for full, 829 for minimal, and 218 for CLI. Those definitions accounted for 94%, 86%, and 47% of all prompt tokens respectively.

![Prompt and completion token breakdown](../charts/strong/tokens-breakdown.png)

The raw JSON counts were lower: 2,265, 580, and 125 tokens. In other words, tokenizing the serialized schema alone understated what the model actually received after the chat template rendered the tools.

![Rendered tool overhead per request](../charts/strong/overhead-per-turn.png)

This is the central result for me. A one-tool interface was cheap, but a carefully chosen 5-tool interface was also cheap enough to be competitive. The large cost appeared when I exposed 26 definitions on every turn, whether or not a task needed them.

The obvious design question is therefore not only “MCP or CLI?” It is “Which tools should this request see?” Routing, tool grouping, and smaller task-specific surfaces may matter more than the label on the interface.

## Where each arm failed

The failures were more useful than the aggregate score.

The full arm sometimes chose a plausible but wrong specialist tool. For a content search, it picked `find_files`, which matches filename globs. On another task, it called `file_info` file by file until it hit the 8-request cap. During rename, it successfully moved the file and then claimed `draft.txt` did not exist. It also returned `45.0` when the exact expected answer was `45`. A numeric-tolerant sensitivity regrade would lift full from 16 of 20 to 17 of 20.

The minimal arm's rename miss was not a missing tool. Its `write_file` tool supports `action: "rename"`, and the model used it correctly: `released.txt` ended up with the original contents. It then answered with the file's contents, `ready for release`, instead of the requested `done`, so exact-match grading failed it. Its other misses show the cost of broad tools too: a generic operation can still be invoked with poor arguments or interpreted incorrectly.

CLI had 5 failures, and 4 were tied to the allowlist. Across the run it produced 34 disallowed-command errors. The model reached for `jq`, `diff`, `echo >`, `test`, `ls -la`, and `import os`. Most are natural choices in a real shell, but my interpreter rejected them. The model assumed a fuller shell than I had provided.

![Tool errors by arm](../charts/strong/tool-errors.png)

This cuts both ways. A CLI can compress many capabilities into one short schema, but its real contract is the available environment. If that environment differs from the shell patterns in the model's training data, the compact interface shifts complexity from schema tokens into retries and errors.

Typed tools make the contract visible. They can also create selection problems when names overlap or descriptions are too specific. The full set included more direct operations, yet those extra choices did not improve success here.

## Caveats

This was a small experiment: n=20, one greedy run, and one small local model. The tasks were my own short chores with small outputs. Long tool results, large files, or work that needs many shell transformations could change the balance.

The MCP arms were in-process schemas, not a real MCP server or transport. A hosted model with prompt caching could also bill repeated definitions differently from this local setup.

My CLI allowlist materially shaped its result. A real shell would have accepted many of the model's attempted commands. Conversely, a real shell would introduce a larger security surface. The minimal arm's rename failure was an answer-format miss: it renamed the file correctly but replied with the contents instead of `done`.

Wall times came from a contended CPU box and include the behavior of this particular run. Exact-match grading penalized `45.0` versus `45`, which is why I included the numeric-tolerant sensitivity result.

Finally, wide confidence intervals matter. Similar observed scores do not prove that the interfaces are equivalent. They say I did not find a success difference with these 20 paired tasks.

## My takeaways

- Measure rendered tool overhead, not only raw schema JSON.

- Send the smallest tool set that can actually complete the task.

- Check that a “minimal” set has every required state-changing operation.

- Treat a restricted CLI as its own API and document the gaps from a normal shell.

- Inspect retries and failure transcripts, not only final accuracy.

- Use paired tests when every interface receives the same tasks.

- Consider routing tools per request before replacing typed tools with a CLI.

## Reproduce it

From the experiments workspace, the full strong-model run is:

```bash
./mcp-vs-cli-tokens/run_all.sh --models strong
```

For a 2-task smoke check:

```bash
./mcp-vs-cli-tokens/run_all.sh --models strong --limit 2
```

My conclusion is modest. CLI won on compactness, but it did not win because typed tools were inherently expensive. A small typed interface came close on tokens, used fewer requests, and ran fastest in this setup. The expensive choice was sending 26 schemas to every request.

---
*Editor notes (remove before publishing): Alternative titles: “The Token Cost of Giving an AI Too Many Tools”; “MCP vs CLI Was the Wrong Question”*
