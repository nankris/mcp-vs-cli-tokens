# Issues found in smoke/full run
1. **Codex sandbox blocks sockets.** The implementation smoke inside Codex failed (`URLError [Errno 1] Operation not permitted`); smoke and full run were run from Grok Bot's own shell.
2. **FINAL parsing too strict (fixed before full run).** Replies with prose before `FINAL: x` were counted as protocol errors; mcp-full/find_token looped 7 times. Now the last `FINAL:` anywhere in the reply is accepted.
3. **Static overhead via /tokenize of raw JSON undercounts.** The chat template wraps schemas in extra text: rendered overhead is 3,025 / 829 / 218 tokens vs 2,265 / 580 / 125 from raw JSON. Blog uses the rendered numbers.
4. **mcp-minimal lacks a move/delete tool**, so `rename` cannot succeed in that arm (it answered with the file contents).
5. **CLI allowlist vs model habits.** The model repeatedly tried jq, diff, `echo >`, `test`, `ls -la`, `import os`, all blocked (34 disallowed-command errors; 4 of 5 CLI failures). A real shell would allow most of these; this is a sandbox-design effect.
6. **Exact-match grading.** mcp-full answered `45.0` for `45` (csv_sum); numeric-tolerant regrade lifts mcp-full to 17/20.
7. **Tool error messages leak absolute host paths** (e.g. `/workspace/experiments/.../results/st...`) to the model; harmless here, would be worth sanitising.
