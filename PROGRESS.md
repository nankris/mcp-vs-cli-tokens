# Progress
- [x] SPEC
- [ ] Implementation - Codex ~/.codex2 scheduled 04:57 IST (usage reset)
- [ ] Full run, analysis, blog

## 2026-11-10 implementation status
- Implemented deterministic fixtures, 20 tasks/checkers, 26-tool full / 5-tool minimal / sandboxed CLI arms, resumable local client, runner, analysis, five charts, scripts, tests and documentation.
- Offline validation: 12 tests passed. Analysis/chart generation and both tool protocols verified with offline fake responses only.
- One authorized smoke attempted: `./run_all.sh --limit 2`; exited 1 because socket creation was denied (`Operation not permitted`). Native tool compatibility and live token counts remain unverified. Output: `runs/smoke-output.txt`; details: `issues-found/README.md`.
- No full run launched and no servers started, stopped, or restarted. IMPLEMENTATION DONE; live validation blocked by environment permissions.

## 2026-11-10 05:37 IST — Smoke from Grok Bot shell
- Codex sandbox blocked sockets; reran smoke from own shell. Native tool calling verified.
- Bug found: answers with prose before "FINAL: x" were rejected as protocol errors (mcp-full find_token looped 7x). Fixed: accept last FINAL: anywhere. Rerunning smoke (request cache reused).
- 05:42 IST Smoke OK after fix (limit 2, strong): mcp-full 1/2 (6.2k prompt tok/task), mcp-minimal 2/2 (~2-4k), cli 2/2 (0.6-1.4k). Full run deferred until skills-vs-subagents frees :8082.
- 07:15 IST Full run launched automatically when Exp5 finished (07:14 IST): retry_job.sh PID 376362 -> run.py PID 401520, log runs/full-run.log, results/strong/per-task/.
- 07:34 IST Full run done (60/60, 07:32 IST). analyze.py + measure_overhead.py + extra_analysis.py run. Strong success 16/16/15 of 20; tokens/task 9274/2246/1969. Blog next.
- 07:36 IST blog/DRAFT.md final: drafted by codex2 (gpt-5.6-sol), reviewed by Grok Bot (numbers checked vs summary/paired/extra CSVs; checkbox bullets -> plain bullets; reproduce wording). 6 images present. Experiment COMPLETE.
- 07:36 IST Stopped our llama servers (:8081/:8082) and servers.sh keep-alive; _tools/STOP_SERVERS created.

## v3 GPU scale-up (2026-11-10)
- 18:00 IST Claude Opus 5.5 (claude-opus-5-5) review of the draft: blog/REVIEW_opus.md; obvious factual/typo fixes applied to blog/DRAFT.md (backup blog/DRAFT.pre_opus.md); substack_paste.html regenerated (old copy substack_paste.pre_opus.html). The Substack draft is NOT yet updated with these fixes.
- 18:40 IST v3 plan: ../GPU_PLAN.md. Models: cheap = Qwen3-4B-Instruct-2507 Q4_K_M (byte-identical to the v1/v2 strong model), strong = Qwen3-30B-A3B-Instruct-2507 Q4_K_M, llama.cpp b12230 CUDA on Kaggle T4 x2. Group: agentic (verifier loop + MCP), notebook ../prompt-vs-verifier-loop/gpu/agentic_v3_kaggle.ipynb, driver ../_gpu/gpu_driver.py. CPU smoke tests (0.6B) passed for this group's phases.
- 18:40 IST Kaggle push queued (both GPU batch slots held by another project's kernels); _gpu/kaggle_queue.sh retries every 5 min. Results will be imported into v3/ with _gpu/import_v3.py. v1/v2 results untouched.
