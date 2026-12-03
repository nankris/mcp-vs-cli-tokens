# Exp6: MCP-style tool definitions vs a plain CLI tool - token use and success

Idea sources: "Xcode 27 Is Secretly the Best MCP Server" and "10 Modern CLI Tools You Should Try First Instead of MCPs" (Medium). Claim to test: exposing many MCP-style JSON-schema tools costs a lot of context tokens on every turn; a single shell tool with a short command list can do the same jobs with fewer tokens - but at what success rate?

## Infra
Local llama.cpp STRONG server :8082 (Qwen3-4B-Instruct-2507 Q4_K_M) with OpenAI-style tool calling (server runs with --jinja; send `tools` and parse `tool_calls`; verify tool calling works in a smoke test first; if native tool calls are unreliable, fall back to a documented JSON-in-text protocol for ALL arms equally). Kept alive by _tools/servers.sh; client must tolerate restarts with backoff; resumable JSONL cache keyed on full request. Optionally CHEAP :8081 Qwen3-0.6B for a small secondary run. $0, localhost only. Use the server's reported usage.prompt_tokens/completion_tokens per turn (real counts), plus /tokenize to count the static tool-definition overhead exactly.

## Sandbox
A generated fixture directory per task (copied fresh per run) with small text/CSV/JSON/log files (deterministic generator, seeded). Tools execute ONLY inside that sandbox (path checks; no network; timeouts 5s; output truncated to 2,000 chars).

## Tasks (20, deterministic answers)
File/data chores, e.g.: count ERROR lines in a log; find which file contains a token; sum a CSV column with a filter; top-3 values; count files by extension; find the newest entry in a JSON list; extract a field; compare two files; word count; find a line number; simple rename + verify. Each task asks the agent to finish with 'FINAL: <answer>'. Checker compares normalised answer (and for write tasks, checks sandbox state).

## Arms (temperature 0, max 8 turns)
A. mcp-full: ~25 MCP-style tools with realistic JSON schemas and descriptions (filesystem + search + csv + json + text tools, modelled on common MCP servers; write them as Python functions with schemas). All definitions sent every turn.
B. mcp-minimal: only the 5-6 generic tools actually needed across tasks (read_file, list_dir, search_text, csv_query, write_file...). Separates schema bloat from tool design.
C. cli: one tool `run(command: str)` executing an allowlisted command line in the sandbox (ls, cat, head, tail, wc, grep, sort, uniq, cut, awk, find, jq if available else python3 -c with no imports beyond json/csv; pipes allowed; no rm outside sandbox), with a 3-line description listing allowed commands.
Per task record: success, turns, tool calls, total prompt tokens (sum over turns, as billed), completion tokens, static tool-definition tokens, wall seconds, errors (bad tool call/args, disallowed command).

## Outputs
results/ per-task CSV/JSON + summary (success with Wilson CI, mean/median tokens per task, tokens per successful task, turns), paired comparisons (McNemar on success; paired bootstrap on tokens); charts/: headline.png (table), tokens-per-task.png (stacked: tool-definition overhead vs conversation tokens per arm), success.png, tokens-vs-success.png, overhead-per-turn.png (static definition tokens per turn by arm, measured with /tokenize). README, issues-found/, run_all.sh [--limit N]. Smoke test with --limit 2 only.
