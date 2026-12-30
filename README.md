# MCP or CLI? I Measured the Uncached Token Cost, Accuracy, and Speed of Four Tool Architectures

A controlled **four-arm, zero-cache benchmark** comparing **MCP-Full (`27` tool schemas)**, **MCP-Minimal (`7` schemas)**, **Restricted CLI (`1` allowlisted command runner)**, and **Unrestricted CLI (`1` real Bash tool inside an isolated seccomp `chroot` jail)** across **20 deterministic file and data tasks** (`80` uncached conversations) on **`Qwen/Qwen3-8B-AWQ`** (`vLLM 0.10.2`, native Hermes tool calling, `temperature = 0`, `enable_thinking = False`, prefix caching OFF, response cache OFF).

---

## Executive Summary

Adding a real, unrestricted Bash sandbox (`cli-unrestricted`) eliminated the allowlist handicap of earlier 3-arm tests and exposed the exact economics of tool schemas:

1. **Unrestricted CLI cut total tokens by `90.8%` vs. MCP-Full (`10.9×` fewer tokens)** and **`84.9%` vs. MCP-Minimal (`6.6×` fewer tokens)** while running **`3.1×` faster** (`3.98 s` vs `12.52 s` mean uncached wall time):
   - **`cli-unrestricted`:** **`809`** mean tokens/task, **`3.98 s`**, **`12/20 (60%)`** solved, `9` tool errors.
   - **`mcp-full` (`27` schemas):** **`8,796`** mean tokens/task (**`−7,988` paired Δ, 95% CI `[−10,561, −6,100]`**), **`12.52 s`** (`−8.53 s` `[−13.05, −5.24]`), **`13/20 (65%)`** solved, `1` tool error.
   - **`mcp-minimal` (`7` schemas):** **`5,355`** mean tokens/task, **`10.91 s`**, `9/20 (45%)` solved, `33` tool errors.
   - **`cli` (restricted allowlist):** **`2,470`** mean tokens/task, **`11.97 s`**, `8/20 (40%)` solved, **`72` tool errors**.
2. **`94.5%` of MCP-Full's token bill was pure schema tax:** Across all 20 tasks, `mcp-full` consumed `175,926` total tokens—of which **`166,266` (`8,313 / 8,796` per task)** were just re-sending 27 JSON tool definitions on every turn (`2.7` turns/task).
3. **Restricting a CLI with a fragile command allowlist backfires catastrophically:** Blocking standard Unix pipes and flags caused `cli` (restricted) to hit **`72` tool errors** (vs `9` on `cli-unrestricted`), burning `3.1×` more tokens (`2,470` vs `809`), `3.0×` more wall time (`11.97 s` vs `3.98 s`), and losing **`−20 pp` accuracy** (`8/20` vs `12/20`, 95% CI `[+0.0, +40.0]`).

![Four-arm MCP vs CLI token breakdown, task accuracy, and uncached wall latency](wave3-four-arm/figures/r26_four_arm_tokens_acc_latency.png)

---

## Headline Results (`n = 20` Deterministic Tasks, `80` Uncached Runs, `Qwen3-8B-AWQ`)

| Arm | Tool Schemas | Solved (`n=20`) | Mean Total Tok | Median Total Tok | Schema Tax / Task (% of Total) | Mean Turns | Tool Errors | Mean Wall Time |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **`mcp-full`** | 27 | **13/20 (65%)** | 8,796 | 6,388 | 8,313 (**94.5%**) | 2.70 | **1** | 12.52 s |
| **`mcp-minimal`** | 7 | 9/20 (45%) | 5,355 | 2,328 | 4,068 (76.0%) | 4.00 | 33 | 10.91 s |
| **`cli` (restricted)** | 1 | 8/20 (40%) | 2,470 | 1,600 | 1,036 (41.9%) | 4.75 | 72 | 11.97 s |
| **`cli-unrestricted` (chroot Bash)** | 1 | **12/20 (60%)** | **809** | **630** | **465** (57.5%) | **2.35** | 9 | **3.98 s** |

### Paired Contrasts (`cli-unrestricted` Minus Each Arm, `10,000` Bootstrap Resamples)

| Contrast | Δ Total Tokens (95% CI) | Δ Wall Latency (95% CI) | Δ Success Rate (95% CI) |
|---|---:|---:|---:|
| **`cli-unrestricted − mcp-full`** | **−7,988** `[−10,561, −6,100]` | **−8.53 s** `[−13.05, −5.24]` | −5.0 pp `[−25.0, +15.0]` |
| **`cli-unrestricted − mcp-minimal`** | **−4,546** `[−6,463, −2,779]` | **−6.92 s** `[−10.74, −3.32]` | +15.0 pp `[−15.0, +45.0]` |
| **`cli-unrestricted − cli (restricted)`** | **−1,661** `[−2,478, −893]` | **−7.99 s** `[−12.08, −4.08]` | **+20.0 pp** `[+0.0, +40.0]` |

---

## Historical 3-Arm CPU Pilot (`results/strong/`, `Qwen3-4B-Instruct-2507`)

Retained for provenance from [`results/strong/summary.csv`](results/strong/summary.csv) (note: `6/60` historical transcripts had cached requests and lacked `cli-unrestricted`):

| Historical Arm (`Qwen3-4B`, llama.cpp CPU) | Solved | Mean Total Tokens | Rendered Definition Tokens / Request |
|---|---:|---:|---:|
| MCP-style full (`26` schemas) | 16/20 | 9,274 | 3,025 |
| MCP-style minimal (`5` schemas) | 16/20 | 2,246 | 829 |
| Restricted CLI (`1` tool) | 15/20 | 1,969 | 218 |

---

## Repository Structure

```text
mcp-vs-cli-tokens/
├── README.md                                       # This report
├── editorial/
│   └── substack_224246665_v4.md                    # Substack essay (4-arm uncached findings)
├── wave3-four-arm/
│   ├── results/
│   │   ├── manifest.json                           # Full vLLM config, fingerprint, complete=true
│   │   ├── summary.json                            # 4-arm uncached token, error & latency stats
│   │   ├── paired_contrasts.json                   # 10,000-bootstrap paired CIs
│   │   ├── per-task.jsonl                          # All 80 uncached full transcripts & grades
│   │   ├── overhead.json                           # Measured static & rendered schema overhead
│   │   └── protocol.json                           # Native Hermes tool-call verification
│   └── figures/
│       └── r26_four_arm_tokens_acc_latency.png     # 3-panel token tax, accuracy & latency chart
├── colab.py, run.py, client.py, tools.py, fixtures.py  # Harness & chroot sandbox builder
├── results/strong/                                 # Historical 3-arm CPU pilot archive
└── tests/                                          # Unit & sandbox isolation tests
```

---

## Reproducing on Colab T4

```bash
python3 colab.py --bundle r26_colab_run.py
# Upload r26_colab_run.py to a fresh Colab T4 runtime (chroot + libseccomp2 + vLLM 0.10.2) and run:
python3 -u /content/r26_colab_run.py
```

Each run spins up a fresh `vLLM 0.10.2` server (`Qwen/Qwen3-8B-AWQ`, `--tool-call-parser hermes`, `--no-enable-prefix-caching`, `temperature=0`, zero response cache), verifies native tool calling, rotates arm order per task across all 20 deterministic tasks (`80` runs, ~`19.6 min` / `0.35 CU` on T4), and verifies `complete: true` in `manifest.json`.

---

## Scope & Limitations

- **Uncached baseline (`prefix_cache = False`):** Production providers with automatic KV-prefix caching discount repeated tool definitions by `50%–90%` on turns 2+; however, turn 1 still pays full prefill latency, and bloated schemas still consume context window and increase KV-cache memory pressure.
- **Sample size (`n = 20` tasks, 1 model):** The `12/20` vs `13/20` difference between `cli-unrestricted` and `mcp-full` has a wide 95% CI (`[−25 pp, +15 pp]`), while the token savings (`−7,988` `[−10,561, −6,100]`) and wall-time speedup (`−8.53 s` `[−13.05, −5.24]`) are overwhelmingly separated from zero.
- **Safety boundary:** Real Bash requires OS-level isolation (seccomp `chroot`, container, or microVM)—never an allowlist regex on a host shell.
