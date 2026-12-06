"""Measure the real per-request tool-definition overhead as rendered by the chat template:
prompt_tokens(with tools) - prompt_tokens(no tools), same messages, max_tokens=1."""
import json, urllib.request, csv
from tools import definitions
from run import SYSTEM
URL = 'http://127.0.0.1:8082/v1/chat/completions'
msgs = [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': 'Count lines containing ERROR in app.log. Finish with FINAL: <answer>.'}]
def pt(tools):
    body = dict(model='x', messages=msgs, max_tokens=1, temperature=0, **({'tools': tools} if tools else {}))
    req = urllib.request.Request(URL, json.dumps(body).encode(), {'Content-Type': 'application/json'})
    return json.load(urllib.request.urlopen(req, timeout=600))['usage']['prompt_tokens']
base = pt(None); rows = []
for arm in ['mcp-full', 'mcp-minimal', 'cli']:
    d = definitions(arm); p = pt(d)
    rows.append(dict(arm=arm, tools=len(d), prompt_tokens_no_tools=base, prompt_tokens_with_tools=p, rendered_overhead_tokens=p - base))
with open('results/strong/extra/rendered-overhead.csv', 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
print(open('results/strong/extra/rendered-overhead.csv').read())
