# Review: "MCP or CLI? I Measured the Token Cost of Both"

Reviewer: Opus (technical editor pass) · 2026-11-10
Sources checked: `results/strong/{summary.csv, paired-comparisons.csv, manifest.json, protocol.json, per-task/*.json}`, `results/strong/extra/{summary-rendered.csv, rendered-overhead.csv, failures.csv}`, `tools.py`, `client.py`, `run.py`, `analyze.py`, `extra_analysis.py`, `README.md`, `PROGRESS.md`, `SPEC.md`, `issues-found/*`, `charts/strong/*.png`. Wilson intervals, the 4.7× ratio, the definition shares, the error tallies and the failure transcripts were recomputed or re-read with Python.

## Verdict: 7/10

The draft is honest and well hedged. It makes a useful, non-obvious point: the per-request rendered schema cost matters more than whether the interface is "MCP" or "CLI", and raw-JSON tokenization undercounts that cost. It reports Wilson CIs, paired McNemar tests and paired bootstrap intervals, and nearly every number matches the data exactly. It had one real factual error. The draft said the minimal arm "had no move or delete operation" and that rename was "impossible". The `write_file` tool has `action: "rename"`, the model used it successfully, and the task failed only because the model answered with the file contents instead of `done`. I fixed that in the draft, but the same error is still in `README.md`, `issues-found/findings.md` #4 and `substack_paste.html`. Before it meets the Towards AI bar, it needs:
- links to the two inspiration posts
- a compact Method/Limitations box near the top
- n and titles on two charts
- a takeaway bullet that no longer rests on the wrong rename finding
- slightly less causal wording in the subtitle and conclusion

## Claims vs data

| Claim | Draft says | Data says | File | Status |
|---|---|---|---|---|
| Model / settings | Qwen3-4B-Instruct-2507 Q4_K_M, temp 0, ≤8 requests | gguf `qwen3-4b-2507-q4km`; `temperature:0`, `max_tokens:768`; `for turn in range(8)` | manifest.json, client.py:72, run.py:62 | OK (768-token cap not mentioned) |
| llama.cpp on a shared CPU box | yes | `/tokenize` endpoint and gguf imply llama.cpp. PROGRESS says the full run started *after* the other experiment freed :8082, so "contended" is only partly supported | README, PROGRESS.md | partly unverified |
| 20 tasks, fresh sandbox per arm | yes | 20 tasks in manifest; sandboxes/<arm>/<task> | manifest.json | OK |
| Tool counts | 26 / 5 / 1 | `DEFINITIONS` = 5 + 21 = 26; minimal = `DEFINITIONS[:5]`; cli = `[CLI]` | tools.py:255-290 | OK |
| Minimal tools | read, list, search, CSV query, write | read_file, list_dir, search_text, csv_query, write_file (**write/append/rename**) | tools.py:255-259 | OK, but the summary leaves out rename |
| CLI allowlist | ls cat head tail wc grep sort uniq cut awk find + restricted python | matches the `run` description | tools.py:286 | OK |
| Bootstrap is deterministic | yes | `random.Random(6027)`, 10,000 resamples | analyze.py:38-39 | OK |
| Success | 16/20, 16/20, 15/20 | 16, 16, 15 | summary.csv | OK |
| Wilson CI | 58.4–91.9%, 53.1–88.8% | 0.58398–0.91934; 0.53130–0.88814 (recomputed) | summary.csv | OK |
| McNemar | all p=1.0 | 1.0 ×3 (discordant 2/2, 4/3, 4/3) | paired-comparisons.csv | OK |
| Mean total tokens | 9,274 / 2,246 / 1,969 | 9273.7 / 2246.3 / 1969.25 | summary.csv | OK |
| Full ÷ CLI | ~4.7× | 4.709 | derived | OK |
| Full−CLI delta | 7,304 [4,673, 10,526] | 7304.45 [4673.05, 10526.1] | paired-comparisons.csv | OK |
| Minimal−CLI delta | 277 [−613, 1,046] | 277.05 [−613.45, 1046.3] | paired-comparisons.csv | OK |
| Wall time | 6.4 / 19.9 / 27.1 s | 6.40 / 19.91 / 27.11 | summary.csv | OK, but see caveat: 4–6 cached replays per arm and 5 connection retries in full |
| Requests/task | minimal 2.25, CLI 3.80 | 2.25, 3.8 (full 2.85) | summary.csv | OK |
| Completion tokens | 212 / 66 / 107 | 212.3 / 66.1 / 107.15 | summary.csv | OK |
| Rendered overhead | 3,025 / 829 / 218 | 3025 / 829 / 218 (no-tools baseline 59) | extra/rendered-overhead.csv | OK |
| Defs share of prompt | 94% / 86% / 47% | 0.9405 / 0.8555 / 0.4715 | extra/summary-rendered.csv | OK (rendered overhead × requests ÷ prompt, so it is an estimate) |
| Raw JSON tokenize | 2,265 / 580 / 125 | 2265 / 580 / 125 | summary.csv | OK |
| Full: find_files for content search | yes | find_token: `find_files(pattern="*NEEDLE-742*")` → `[]` → "none" | per-task/mcp-full--find_token.json | OK |
| Full: file_info until cap | yes | empty_count: 8 turns, 7 `file_info` calls, no answer | mcp-full--empty_count.json | OK |
| Full: moved, then claimed missing | yes | `move_file` ok, then 5 parallel reads of draft.txt errored → "does not exist" | mcp-full--rename.json | OK |
| Full: 45.0 vs 45; tolerant 17/20 | yes | csv_sum `45.0`, numeric_tolerant_pass True; 17 | extra/failures.csv | OK |
| **Minimal: no move/delete, rename impossible** | "had no move or delete operation… impossible" | `write_file` has `action:"rename"`. The model called it, it returned `ok`, `released.txt` exists and `draft.txt` is gone. It failed by answering "ready for release" instead of "done" | tools.py:259, mcp-minimal--rename.json, sandboxes/mcp-minimal/rename/ | **WRONG → fixed** |
| Minimal: other misses are "poor arguments or interpreted incorrectly" | yes | csv_sum: 2 bad csv_query calls (no `column`). word_count: read correctly, answered 6 (5 words). top_three: read correctly, answered 14,11,6 (should be 14,11,9) | failures.csv, transcripts | overstated: 2 of 3 are the model's own counting/sorting errors after a correct read, not tool problems |
| CLI 5 failures, 4 tied to allowlist | yes | compare, newest_event, rename and write_summary have disallowed errors. json_field was a grep on nested JSON → "null" | extra/failures.csv | OK |
| 34 disallowed-command errors | yes | 34 | summary-rendered.csv; recount of transcripts | OK |
| Model reached for jq, diff, echo >, test, ls -la, import os | yes | all present. Also `tr`, `wc -l <`, `grep -v` (rejected as unsupported option), `sys.stdin`, `f.readlines()` (forbidden attribute), awk aggregation | per-task/cli--*.json | OK. The list leaves out that even common flags (`grep -v`) were rejected |
| Tool errors chart | — | 0/13/0, 0/2/0, 34/9/0. summary.csv `error_count` 18 for full includes 5 connection retries | tool-errors.png, summary.csv | OK (don't quote 18) |
| Earlier experiments in batch | eval harness, router, judge-vs-verifier, prompt-vs-verifier loop, skills vs subagents | sibling folders found: prompt-vs-verifier-loop, skills-vs-subagents, deepseek-always-on-agent. No eval-harness/router/judge folders | /workspace/experiments/*/SPEC.md | partly unverified |
| Inspiration posts | two Medium titles | same titles | SPEC.md:3 | OK (no links) |
| "tool count drove prompt tokens" (subtitle) | causal | 3 configurations; tool count is confounded with description length and schema complexity | — | overstated (mild) |

## Stats

- **Sample size:** n=20 paired tasks × 3 arms, one greedy run, one 4B model. The draft states this. McNemar has almost no power here (2–4 discordant pairs per side), and the draft correctly says it cannot claim equivalence. Good.
- **CIs:** Wilson for proportions and percentile paired bootstrap (10k, fixed seed) for token deltas. Both are appropriate. Put the CI in the headline sentence on tokens, not only in the paired paragraph.
- **Multiple comparisons:** 3 pairwise tests, no adjustment (the README admits this). It doesn't change any conclusion: McNemar p=1, and the full-vs-others intervals are far from 0. Still, say "no correction; conclusions unchanged under Bonferroni" in one line.
- **Bootstrap with n=20:** percentile intervals on 20 skewed deltas can undercover. Full mean 9,274 vs median 6,245 shows heavy right skew. Report the medians too, or the per-task paired win count (e.g., "full used more tokens than CLI on X/20 tasks").
- **Overclaiming / causal language:**
  - Subtitle: "tool count … drove prompt tokens". The *per-request* overhead is a direct measurement, so a mechanistic claim is fair. But tool count is confounded with description verbosity. Use "schema size" or "the number of tool definitions sent".
  - Conclusion: "CLI won on compactness". The minimal−CLI interval crosses zero, so "CLI was cheapest in this run, but not distinguishably cheaper than 5 typed tools" is accurate.
  - "The minimal arm was also fastest": descriptive only. It's confounded by 4–6 cached replays per arm (`cached_requests`) and 5 connection retries in the full arm. Say so or drop it.
  - "Definitions accounted for 94%…": this is rendered overhead × requests ÷ prompt, an estimate, not a server decomposition. Say "an estimated 94%".

## Clarity & structure

- **Hook:** solid but generic ("I kept seeing a practical argument"). Lead with the surprising number instead, e.g. "26 tool schemas cost 3,025 tokens on every request, 14× the one-tool CLI, and bought zero extra successes."
- **Flow:** claim → setup → results → where tokens went → failures → caveats → takeaways. Logical. The "This is the final experiment in a batch…" paragraph means nothing to Towards AI readers. Cut it or move it to the end with links.
- **Jargon:** "arm", "rendered", "chat template", "McNemar" and "Wilson" are used without a gloss. Add one-clause glosses on first use (e.g. "rendered = what the model sees after the server's chat template wraps the schemas").
- **Length:** ~1,700 words. That's right for the format. Cut "This cuts both ways…" and "Typed tools make the contract visible…": they restate each other. Merge into 2 sentences.
- **Method/limitations:** Caveats is good, but method details are spread across Setup. Add a 5-line "Method at a glance" box: model, n, max turns/tokens, grading (exact match after case/whitespace normalisation, FINAL: format), stats. Also add: the CLI interpreter rejected some common flags (`grep -v`, `ls -la`) and `sys.stdin`/`readlines`, which makes it stricter than its own description suggests.
- **Missing:** links to the code repo and the two inspiration posts. Show one short example transcript, e.g. the CLI `echo "west=45" > summary.txt` rejection. Concrete transcripts are the most engaging part of this kind of post.

## Title & subtitle

Current title, "MCP or CLI? I Measured the Token Cost of Both", is clear and searchable but undersells the actual finding (it wasn't MCP vs CLI). The subtitle is accurate apart from the mild causal "drove". It is 106 chars, within the limit.

Title alternatives:
1. "MCP vs CLI Was the Wrong Question: Tool Count Set My Token Bill"
2. "26 Tool Schemas Cost 4.7× the Tokens of One CLI Tool and Bought No Extra Successes"
3. "I Gave a 4B Agent 26 Tools, 5 Tools, or One Shell. Here's What It Cost."

Subtitle alternatives (≤200 chars):
1. "Twenty paired file tasks on Qwen3-4B: similar success across all three interfaces, but 26 schemas added ~3,000 prompt tokens to every request." (142)
2. "A small typed tool set matched a one-tool CLI on tokens within noise. Sending every schema on every turn was the expensive part." (128)
3. "Rendered schema overhead, paired bootstraps and failure transcripts from 60 local agent runs, plus why raw-JSON token counts undercount the cost." (145)

## Images/tables

- `headline.png` is a rendered table PNG, which is good for Medium/Substack. It has no n in the title, but the success column shows "16/20". Alt text is generic.
- `success.png`: no title, no n. The y-label carries "Wilson 95% CI". Add "n=20 tasks per arm" to the title.
- `tokens-vs-success.png`: no title, no n, no CIs. The CLI label overlaps the minimal dot. Add a title, n=20, and Wilson error bars, or drop the chart (it duplicates the headline table).
- `tokens-breakdown.png` (n=20 in y-label), `overhead-per-turn.png` (tools per arm in x-labels) and `tool-errors.png` ("count over 20 tasks") are labelled adequately.
- `tokens-per-task.png` exists but isn't used. Fine: it uses the raw-JSON proxy, which the post argues against.
- Image paths are `../charts/strong/*.png` relative links. They must be uploaded as images on Medium/Substack.

## Rule checks

- API keys/secrets: none in DRAFT.md (grepped for sk-, api_key, Bearer, token=, emails). ✅
- Employer name: none found. ✅ Internal agent names (Codex, Grok Bot) and IST timestamps appear only in PROGRESS/issues, not in the draft. ✅
- Absolute host paths: none in the draft. (issues-found #7 notes they leak into tool errors. Not a blog issue.) ✅
- Fabricated numbers: none found. Every numeric claim traced to a file. One factual error about the minimal tool set, fixed. ✅ after fix
- Editor-notes section at the end: present and marked "remove before publishing". ✅

## Prioritised fix list

**P0 (must fix)**
1. *(Applied in DRAFT.md)* Correct the minimal-arm rename claim. Mirror the fix in `blog/substack_paste.html` (lines 50, 58), `README.md:42` and `issues-found/findings.md` #4. I didn't touch those files: they are outside the allowed edit set.
2. The takeaway "Check that a 'minimal' set has every required state-changing operation." rests on the wrong finding. Replace with: "- Grade the outcome, not just the string: the minimal arm renamed the file correctly but answered with its contents, and exact-match grading failed it."
3. Add links to the two Medium posts in "The claim I tested".

**P1 (should fix)**
4. Subtitle: change "tool count—not the MCP label—drove prompt tokens" to "the number of tool definitions sent per request—not the MCP label—set the token bill."
5. Conclusion: "CLI won on compactness, but it did not win because…" → "CLI was the cheapest arm, but a 5-tool typed interface was within noise of it (paired difference 277 tokens, 95% CI −613 to 1,046). The expensive choice was sending 26 schemas to every request."
6. Minimal "other misses" sentence → "Its other misses were ordinary model errors: two malformed `csv_query` calls on csv_sum, and miscounting or missorting content it had read correctly (word_count, top_three)."
7. Speed paragraph: append "Each arm also replayed 4–6 cached requests from the smoke run, and the full arm hit 5 connection retries, so the timings are rough."
8. Add a "Method at a glance" box after Setup (model; 20 paired tasks × 3 arms; temp 0; ≤8 requests and 768 tokens per request; exact-match grading with `FINAL:` and filesystem checks; Wilson / exact McNemar / 10k paired bootstrap; no multiple-comparison correction).
9. Add a title and "n=20 tasks per arm" to `success.png` and `tokens-vs-success.png`, and add error bars to the latter.
10. "Those definitions accounted for 94%…" → "By my estimate (rendered overhead × requests), those definitions made up 94%, 86%, and 47% of prompt tokens."

**P2 (nice)**
11. Replace the "final experiment in a batch" paragraph with links at the end, or cut it. Three of the five listed experiments couldn't be matched to folders.
12. New hook: "Twenty-six tool schemas cost my agent 3,025 tokens on every single request, and bought no extra successes."
13. Add medians (6,245 / 1,950 / 1,305) or a per-task paired win count next to the means.
14. Mention that the CLI rejected some ordinary flags (`grep -v`, `ls -la`) and `sys.stdin`, so the allowlist effect is partly an implementation-strictness effect.
15. Merge the two "This cuts both ways / Typed tools make the contract visible" paragraphs.

## Obvious fixes applied

Backup: `blog/DRAFT.pre_opus.md` (untouched copy of the original). Only `blog/DRAFT.md` was edited.

**Edit 1 (Where each arm failed, minimal paragraph): factual error**
- Before: "The minimal arm exposed a design flaw in my experiment: it had no move or delete operation. The rename task was impossible through that interface. Its other misses…"
- After: "The minimal arm's rename miss was not a missing tool. Its `write_file` tool supports `action: "rename"`, and the model used it correctly: `released.txt` ended up with the original contents. It then answered with the file's contents, `ready for release`, instead of the requested `done`, so exact-match grading failed it. Its other misses…"
- Evidence: tools.py:259 (`enum:['write','append','rename']`); per-task/mcp-minimal--rename.json (call `write_file{action:rename}` → `ok`; FINAL: ready for release); sandboxes/mcp-minimal/rename/ contains `released.txt` and no `draft.txt`.

**Edit 2 (Caveats): same factual error**
- Before: "The minimal tool set also lacked move support, making one task impossible by construction."
- After: "The minimal arm's rename failure was an answer-format miss: it renamed the file correctly but replied with the contents instead of `done`."

No other text was changed. I found no typos worth a direct edit.
