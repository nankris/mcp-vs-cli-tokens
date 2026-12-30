"""Extra analysis: rendered tool-definition overhead (chat-template tokens, from measure_overhead.py),
token breakdown, failure causes, numeric-tolerant sensitivity regrade. Writes results/strong/extra/*, charts/strong/*."""
import csv, json, glob, re, math
from pathlib import Path
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
ROOT = Path(__file__).resolve().parent; RES = ROOT/'results/strong'; EX = RES/'extra'; CH = ROOT/'charts/strong'
COL = {'mcp-full': '#d62728', 'mcp-minimal': '#1f77b4', 'cli': '#2ca02c', 'cli-unrestricted': '#9467bd'}
manifest = json.loads((RES/'manifest.json').read_text())
ARMS = manifest['arms']
R = [json.load(open(f)) for f in glob.glob(str(RES/'per-task/*.json'))]
R = [r for r in R if r.get('complete') and r.get('fingerprint') == manifest['fingerprint'] and r['task'] in manifest['tasks']]
ov = {r['arm']: r for r in csv.DictReader(open(EX/'rendered-overhead.csv'))}
from fixtures import TASKS
expected = {t[0]: t[2] for t in TASKS}
def wilson(k, n, z=1.96):
    p = k/n; d = 1+z*z/n; c = (p+z*z/(2*n))/d; h = z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d
    return max(0, c-h), min(1, c+h)
def num_ok(r):  # sensitivity: accept numerically equal answers (e.g. 45.0 for 45); state checks unchanged
    if r['success']: return True
    e, a = expected[r['task']], (r.get('answer') or '').strip()
    try: return re.fullmatch(r'-?\d+', e) is not None and float(a) == float(e)
    except ValueError: return False
rows = []
for arm in ARMS:
    rs = [r for r in R if r['arm'] == arm]; n = len(rs)
    o = int(ov[arm]['rendered_overhead_tokens']); turns = sum(r['turns'] for r in rs)/n
    prompt = sum(r['prompt_tokens'] for r in rs)/n; comp = sum(r['completion_tokens'] for r in rs)/n
    k = sum(r['success'] for r in rs); k2 = sum(num_ok(r) for r in rs); lo, hi = wilson(k, n)
    defs = o*turns
    errs = {}
    for r in rs:
        for kk, v in r['errors'].items():
            if kk != 'connection_retries': errs[kk] = errs.get(kk, 0)+v
    rows.append(dict(arm=arm, n=n, tools=int(ov[arm]['tools']), success=k, success_rate=k/n, ci_low=lo, ci_high=hi,
        success_numeric_tolerant=k2, rendered_overhead_per_request=o, json_tokenize_overhead=rs[0]['static_tool_definition_tokens'],
        mean_requests=turns, mean_tool_calls=sum(r['tool_calls'] for r in rs)/n, mean_prompt_tokens=prompt,
        mean_definition_tokens=defs, definition_share_of_prompt=defs/prompt, mean_other_prompt_tokens=prompt-defs,
        mean_completion_tokens=comp, mean_total_tokens=prompt+comp, tokens_per_success=sum(r['prompt_tokens']+r['completion_tokens'] for r in rs)/k,
        mean_wall_seconds=sum(r['wall_seconds'] for r in rs)/n, disallowed_command=errs.get('disallowed_command', 0),
        bad_tool_call=errs.get('bad_tool_call', 0), protocol_error=errs.get('protocol_error', 0)))
with open(EX/'summary-rendered.csv', 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
fails = sorted([dict(task=r['task'], arm=r['arm'], answer=(r.get('answer') or '')[:60], requests=r['turns'],
    errors=';'.join(f'{k}={v}' for k, v in r['errors'].items() if k != 'connection_retries' and v), numeric_tolerant_pass=num_ok(r))
    for r in R if not r['success']], key=lambda x: (x['task'], x['arm']))
with open(EX/'failures.csv', 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=list(fails[0])); w.writeheader(); w.writerows(fails)
# headline table
cells = [[r['arm'], r['tools'], f"{r['success']}/20 ({100*r['success_rate']:.0f}%)", f"{100*r['ci_low']:.0f}-{100*r['ci_high']:.0f}%",
          f"{r['rendered_overhead_per_request']:,}", f"{r['mean_requests']:.2f}", f"{r['mean_total_tokens']:,.0f}",
          f"{100*r['definition_share_of_prompt']:.0f}%", f"{r['tokens_per_success']:,.0f}", f"{r['mean_wall_seconds']:.1f}"] for r in rows]
cols = ['arm', 'tools', 'success', '95% CI', 'def. tokens\nper request', 'requests\nper task', 'tokens\nper task', 'defs share\nof prompt', 'tokens per\nsuccess', 'sec per\ntask']
fig, ax = plt.subplots(figsize=(12, 1.9)); ax.axis('off')
t = ax.table(cellText=cells, colLabels=cols, loc='center', cellLoc='center'); t.auto_set_font_size(False); t.set_fontsize(9); t.scale(1, 2.0)
fig.savefig(CH/'headline.png', dpi=160, bbox_inches='tight'); plt.close(fig)
# token breakdown
fig, ax = plt.subplots(figsize=(7, 4.2)); x = range(len(rows))
d = [r['mean_definition_tokens'] for r in rows]; o = [r['mean_other_prompt_tokens'] for r in rows]; c = [r['mean_completion_tokens'] for r in rows]
ax.bar(x, d, label='tool definitions (re-sent every request)', color='#d62728')
ax.bar(x, o, bottom=d, label='conversation (task, tool calls, results)', color='#1f77b4')
ax.bar(x, c, bottom=[a+b for a, b in zip(d, o)], label='completion', color='#ff7f0e')
for i, r in enumerate(rows): ax.text(i, r['mean_total_tokens']+120, f"{r['mean_total_tokens']:,.0f}", ha='center')
ax.set_xticks(list(x)); ax.set_xticklabels([r['arm'] for r in rows]); ax.set_ylabel('mean tokens per task (n=20)')
ax.set_title('Where the tokens went (Qwen3-4B, real usage)'); ax.legend(fontsize=8); fig.tight_layout(); fig.savefig(CH/'tokens-breakdown.png', dpi=160); plt.close(fig)
# overhead per request: rendered vs raw json
fig, ax = plt.subplots(figsize=(7, 4)); w_ = 0.38
ax.bar([i-w_/2 for i in x], [r['rendered_overhead_per_request'] for r in rows], w_, label='as rendered by chat template (prompt-token delta)', color='#d62728')
ax.bar([i+w_/2 for i in x], [r['json_tokenize_overhead'] for r in rows], w_, label='raw JSON schemas via /tokenize', color='#999999')
for i, r in enumerate(rows):
    ax.text(i-w_/2, r['rendered_overhead_per_request']+40, f"{r['rendered_overhead_per_request']:,}", ha='center', fontsize=8)
    ax.text(i+w_/2, r['json_tokenize_overhead']+40, f"{r['json_tokenize_overhead']:,}", ha='center', fontsize=8)
ax.set_xticks(list(x)); ax.set_xticklabels([f"{r['arm']}\n({r['tools']} tools)" for r in rows]); ax.set_ylabel('tokens per request')
ax.set_title('Tool-definition overhead per model request'); ax.legend(fontsize=8); fig.tight_layout(); fig.savefig(CH/'overhead-per-turn.png', dpi=160); plt.close(fig)
# failure causes
fig, ax = plt.subplots(figsize=(7, 4))
cats = ['disallowed_command', 'bad_tool_call', 'protocol_error']
for j, cat in enumerate(cats):
    ax.bar([i+(j-1)*0.27 for i in x], [r[cat] for r in rows], 0.27, label=cat.replace('_', ' '))
    for i, r in enumerate(rows): ax.text(i+(j-1)*0.27, r[cat]+0.5, r[cat], ha='center', fontsize=8)
ax.set_xticks(list(x)); ax.set_xticklabels([r['arm'] for r in rows]); ax.set_ylabel('count over 20 tasks'); ax.set_title('Tool errors returned to the model')
ax.legend(fontsize=8); fig.tight_layout(); fig.savefig(CH/'tool-errors.png', dpi=160); plt.close(fig)
for r in rows: print({k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items()})
print(open(EX/'failures.csv').read())
