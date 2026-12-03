#!/usr/bin/env python3
"""Descriptive summaries, paired inference, and static-overhead proxy charts."""
import argparse
import csv
import itertools
import json
import math
import os
from pathlib import Path
import random
import statistics as st
os.environ['MPLCONFIGDIR'] = str(Path(__file__).resolve().parent / 'runs' / 'matplotlib-cache')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent
ARMS = ('mcp-full', 'mcp-minimal', 'cli')

def write_csv(path, rows):
    if not rows: return
    with path.open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

def wilson(k, n):
    z = 1.959963984540054
    mid = (k/n + z*z/(2*n))/(1+z*z/n)
    half = z * math.sqrt(k/n*(1-k/n)/n + z*z/(4*n*n))/(1+z*z/n)
    return mid-half, mid+half

def paired(a, b):
    ids = sorted(a.keys() & b.keys())
    wins = sum(a[i]['success'] and not b[i]['success'] for i in ids)
    losses = sum(b[i]['success'] and not a[i]['success'] for i in ids)
    n = wins + losses
    p = min(1., 2 * sum(math.comb(n, k) for k in range(min(wins, losses)+1))/2**n) if n else 1.
    delta = [a[i]['prompt_tokens']+a[i]['completion_tokens']-b[i]['prompt_tokens']-b[i]['completion_tokens'] for i in ids]
    rng = random.Random(6027)
    boot = sorted(st.mean(rng.choices(delta, k=len(delta))) for _ in range(10000))
    return {'paired_n':len(ids),'a_only_success':wins,'b_only_success':losses,'mcnemar_exact_p':p,'mean_total_token_delta_a_minus_b':st.mean(delta),'bootstrap_low':boot[249],'bootstrap_high':boot[9749]}

def main():
    p = argparse.ArgumentParser(); p.add_argument('--models', choices=['strong','cheap'],default='strong'); args=p.parse_args()
    directory = ROOT/'results'/args.models
    manifest = json.loads((directory/'manifest.json').read_text())
    rows = [json.loads(f.read_text()) for f in sorted((directory/'per-task').glob('*.json'))]
    rows = [r for r in rows if r['task'] in manifest['tasks'] and r['fingerprint']==manifest['fingerprint'] and r['complete']]
    if not rows: raise SystemExit('No complete records to analyze')
    flat = [{k:v for k,v in r.items() if k not in ('messages','errors','usage_by_turn')} for r in rows]
    for r, source in zip(flat, rows): r['errors_json']=json.dumps(source['errors'],sort_keys=True)
    write_csv(directory/'per-task.csv', flat)
    summaries=[]
    for arm in ARMS:
        group=[r for r in rows if r['arm']==arm]
        if not group: continue
        n=len(group); k=sum(r['success'] for r in group); lo,hi=wilson(k,n)
        totals=[r['prompt_tokens']+r['completion_tokens'] for r in group]
        summaries.append({'arm':arm,'n':n,'successes':k,'success_rate':k/n,'wilson_low':lo,'wilson_high':hi,'mean_prompt_tokens':st.mean(r['prompt_tokens'] for r in group),'mean_completion_tokens':st.mean(r['completion_tokens'] for r in group),'mean_total_tokens':st.mean(totals),'median_total_tokens':st.median(totals),'tokens_per_successful_task':sum(totals)/k if k else None,'mean_turns':st.mean(r['turns'] for r in group),'mean_wall_seconds':st.mean(r['wall_seconds'] for r in group),'static_tool_definition_tokens':group[0]['static_tool_definition_tokens'],'mean_definition_overhead_tokens':st.mean(r['definition_overhead_tokens'] for r in group),'error_count':sum(r['error_count'] for r in group)})
    write_csv(directory/'summary.csv', summaries)
    comparisons=[]
    for a,b in itertools.combinations(ARMS,2):
        aa={r['task']:r for r in rows if r['arm']==a}; bb={r['task']:r for r in rows if r['arm']==b}
        if aa.keys() & bb.keys(): comparisons.append({'arm_a':a,'arm_b':b,**paired(aa,bb)})
    write_csv(directory/'paired-comparisons.csv',comparisons)
    charts=ROOT/'charts'/args.models; charts.mkdir(parents=True,exist_ok=True)
    labels=[r['arm'] for r in summaries]
    def finish(name):
        plt.tight_layout(); plt.savefig(charts/name,dpi=160); plt.close()
    plt.figure(figsize=(10,2.6)); plt.axis('off')
    cells=[[r['arm'],f"{r['successes']}/{r['n']}",f"{r['wilson_low']:.0%}–{r['wilson_high']:.0%}",f"{r['mean_total_tokens']:.0f}",f"{r['mean_turns']:.1f}"] for r in summaries]
    table=plt.table(cellText=cells,colLabels=['Arm','Success','Wilson 95% CI','Mean total tokens','Mean turns'],loc='center'); table.auto_set_font_size(False); table.set_fontsize(10); table.scale(1,1.6)
    plt.title(f'{args.models}: {len(manifest["tasks"])} paired tasks (descriptive)'); finish('headline.png')
    plt.figure(figsize=(8,5))
    overhead=[r['mean_definition_overhead_tokens'] for r in summaries]
    conversation=[r['mean_total_tokens']-r['mean_definition_overhead_tokens'] for r in summaries]
    plt.bar(labels,overhead,label='Serialized definitions × turns (proxy)')
    plt.bar(labels,conversation,bottom=overhead,label='Remaining prompt + completion')
    plt.ylabel('Mean tokens per task'); plt.legend(fontsize=8); finish('tokens-per-task.png')
    plt.figure(figsize=(7,4)); rates=[r['success_rate'] for r in summaries]
    plt.bar(labels,rates,yerr=[[r['success_rate']-r['wilson_low'] for r in summaries],[r['wilson_high']-r['success_rate'] for r in summaries]],capsize=5); plt.ylim(0,1.08); plt.ylabel('Success rate (Wilson 95% CI)'); finish('success.png')
    plt.figure(figsize=(7,4))
    for r in summaries:
        plt.scatter(r['mean_total_tokens'],r['success_rate']); plt.annotate(r['arm'],(r['mean_total_tokens'],r['success_rate']),xytext=(4,5),textcoords='offset points')
    plt.xlabel('Mean total tokens per task'); plt.ylabel('Success rate'); plt.ylim(0,1.15); plt.margins(x=.2); finish('tokens-vs-success.png')
    plt.figure(figsize=(7,4)); plt.bar(labels,[r['static_tool_definition_tokens'] for r in summaries]); plt.ylabel('Static serialized definition tokens / turn'); finish('overhead-per-turn.png')
    print(f'Analysis: {directory}/summary.csv; {charts}/headline.png',flush=True)

if __name__=='__main__': main()
