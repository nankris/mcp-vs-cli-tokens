#!/bin/bash
# wait for Exp5 runner to exit, then launch Exp6 full run (resumable)
while kill -0 347060 2>/dev/null; do sleep 30; done
cd /workspace/experiments/mcp-vs-cli-tokens
echo "$(date) launching Exp6 full run" >> runs/full-run.log
exec /workspace/experiments/_tools/retry_job.sh runs/full-run.log python3 run.py --limit 20 --models strong
