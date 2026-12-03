# MCP-style tools versus one CLI tool

This experiment compares tool-definition token costs and task success on 20 deterministic file/data chores. It uses Python 3, the standard library, and matplotlib. All inference stays on localhost; scripts never manage servers.

```bash
python3 -m unittest discover -s tests -v
./run_all.sh --limit 2                 # strong smoke: two tasks × three arms
./run_all.sh                          # full run; invoke explicitly when servers are available
./run_all.sh --models cheap --limit 2 # optional secondary model
python3 analyze.py --models strong   # offline analysis only
python3 fixtures.py runs/example     # inspect deterministic fixtures
```

`run_all.sh` defaults to strong, 20 tasks. The implementation validation runs only the two-task strong smoke. :8082 uses `../../_models/qwen3-4b-2507-q4km.gguf`; optional cheap uses :8081 and discovers its model ID from the local `/v1/models` endpoint. No requests use :8083 or hosted APIs. HTTP proxy environment settings are bypassed. The static token measurement always uses `http://127.0.0.1:8082/tokenize`.

Each task starts with a fresh generated sandbox under `results/<label>/sandboxes/<arm>/<task>/`. The fixture generator has a fixed seed and no timestamps or external inputs. The three arms are `mcp-full` (26 filesystem/search/CSV/JSON/text tools), `mcp-minimal` (five generic tools), and `cli` (one `run` tool). All tool definitions are sent on every native turn. Temperature is zero, with a maximum of eight turns and 768 generated tokens per turn. Tasks require `FINAL: <answer>`; checkers normalize case and whitespace and verify exact filesystem state for writes.

The first run verifies a native function call and a tool-result round trip. If the probe fails, **all arms for that model** use the same documented JSON-in-text protocol, with definitions in the system message and tool results as user messages. The probe and its reason are saved in `protocol.json`; its tokens are excluded from task metrics. Fallback calls have this form:

```json
{"tool_calls":[{"name":"read_file","arguments":{"path":"app.log"}}]}
```

The CLI is a shell-free, intentionally restricted interpreter. It supports `ls cat head tail wc grep sort uniq cut awk find python3`, including pipelines and shell-style quoting. `jq` is replaced by `python3 -c` using `json`/`csv`. Python code may use safe `open`, `stdin`, `rename(source,destination)`, common builtins and an attribute allowlist; other imports and introspection are rejected. `awk` supports `{print $N}` and `END {print NR}`; use Python for other transformations. Shell control operators, redirection, external execution and network access are unavailable. Absolute paths, traversal and symlink escapes are rejected for every arm. All calls have a five-second deadline and 2,000-character returned-output limit. This is a constrained experimental interpreter, not a general POSIX shell or OS-level adversarial-code isolation facility.

Results live in `results/strong/` or `results/cheap/`:

- `requests.jsonl`: resumable responses keyed by SHA-256 of the full canonical URL and request body (including model, messages, generation settings and definitions). Connection errors and transient HTTP failures retry with exponential backoff, up to six attempts. Interrupted JSONL tails are tolerated.
- `per-task/<arm>--<task>.json`: success, answer, turns, tool calls, summed server prompt/completion usage, static definition tokens, wall seconds, errors by category, transcript, protocol and implementation fingerprint. Infrastructure failures remain incomplete for resumption. Completed compatible records are skipped. Cached requests are replayed into fresh sandboxes when a task must resume.
- `manifest.json`, `per-task.csv`, `summary.csv`, `paired-comparisons.csv`: only the current manifest's tasks and compatible complete records enter analysis. Tokens per successful task means **all task tokens divided by successful tasks**, including failed-task effort; undefined if no successes.

`charts/<label>/` contains `headline.png` (a table), `tokens-per-task.png` (stacked overhead and remaining tokens), `success.png` (Wilson 95% intervals), `tokens-vs-success.png`, and `overhead-per-turn.png`.

Prompt and completion token counts are server-reported usage summed over all turns, including cached turns. Static definition tokens are the exact `/tokenize` count of the canonical serialized definitions, using the strong tokenizer for comparability. **Static count × turns is an overhead proxy**, not an exact decomposition of the server's templated prompt: chat templates may transform JSON definitions. The stacked chart subtracts that proxy from total prompt plus completion tokens. It does not claim isolated causal savings. Wall time measures the observed execution, including retries; `cached_requests` records cache hits, which are faster than live inference. Matplotlib stores its configuration cache under `runs/` inside this folder.

Success comparisons use paired exact McNemar tests; token comparisons use 10,000 deterministic paired bootstrap resamples of total-token differences and percentile 95% intervals. Comparisons align by task ID within a model. Small smoke samples verify plumbing, not the experimental claim; no multiple-comparison adjustment is applied.

## Findings (full run, Qwen3-4B-Instruct-2507, 20 tasks x 3 arms, temperature 0, native tool calling)
- Success: mcp-full 16/20 (80%), mcp-minimal 16/20 (80%), cli 15/20 (75%); all paired McNemar p=1.0.
- Mean tokens per task: mcp-full 9,274, mcp-minimal 2,246, cli 1,969. Paired bootstrap token delta: full-cli +7,304 [4,673, 10,526]; minimal-cli +277 [-613, 1,046].
- Rendered tool-definition overhead per request (prompt-token delta with vs without tools): 3,025 (26 tools) / 829 (5 tools) / 218 (1 tool). Raw-JSON /tokenize undercounts it (2,265 / 580 / 125). Definitions were 94% / 86% / 47% of prompt tokens.
- CLI failures came from the allowlist: the model reached for jq, diff, echo >, test, os.rename (34 disallowed-command errors). mcp-minimal had no move/delete tool, so `rename` was impossible for it.
- Numeric-tolerant regrade (sensitivity): mcp-full 17/20 (answered 45.0 for 45).
- Extra: `measure_overhead.py` -> results/strong/extra/rendered-overhead.csv; `extra_analysis.py` -> extra/summary-rendered.csv, extra/failures.csv, and charts headline/tokens-breakdown/overhead-per-turn/tool-errors (overwrites analyze.py's headline and overhead charts).

## Write-up

A write-up is intended for [Tech in General](https://nandigamharikrishna.substack.com).
