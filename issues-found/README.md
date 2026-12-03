# Issues and validation status

## Live smoke blocked by execution permissions (2026-11-10)

Exactly one smoke command was launched: `./run_all.sh --limit 2` (default strong, :8082 only). Socket creation was denied by the execution environment:

```text
PermissionError: [Errno 1] Operation not permitted
urllib.error.URLError: <urlopen error [Errno 1] Operation not permitted>
```

The smoke exited 1 during the initial native-tool probe, before any inference response, task record, or token measurement. Full output is in `runs/smoke-output.txt`. Native tool calling therefore remains **unverified**; there are no empirical success/token results or published result charts. No additional smoke, full run, server management, or requests to :8081/:8083 were performed. The client now fails immediately on permission errors rather than treating them as server restarts.

Native and JSON-in-text execution paths, fallback selection, usage aggregation, and all five chart outputs were tested offline using fake responses. Fake analysis artifacts are isolated in temporary directories under `runs/` and removed after tests; they are not experimental results. The JSON-in-text fallback automatically applies to all arms when a reachable server rejects native tools or fails the native probe. A connection failure cannot establish protocol compatibility and does not persist a protocol decision.

## Measurement limitations

The exact tokenizer count applies to canonical serialized JSON tool definitions, not to the server's internal chat-template expansion. Definition tokens multiplied by turns are explicitly labeled an overhead proxy in analysis. Server usage totals remain the authoritative prompt/completion measurements. The CLI is a restricted command interpreter rather than a system shell; supported syntax is documented in README.md. This is a tool-design difference to consider when interpreting success.

Wall seconds from cached replays include little inference time; per-task cache-hit counts make this visible. A two-task smoke is only a plumbing check; statistical comparisons from such a sample do not establish the claim.

## Offline validation

Twelve tests passed: deterministic fixtures, answer/state checkers, path and symlink escapes, command/import/introspection restrictions, schema validation, output truncation, full-request caching and interrupted-tail reading, both execution protocols, fallback selection, a real five-second tool timeout, usage sums, CSV generation and all required PNGs (including the headline table).
- [findings.md](findings.md): sandbox sockets, FINAL parsing, overhead measurement, minimal toolset gap, CLI allowlist, exact-match grading
