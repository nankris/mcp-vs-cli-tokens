import re
#!/usr/bin/env python3
"""Run paired tasks, replaying cached requests into a fresh sandbox on resume."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import shutil
import time
import urllib.error
from client import Client, canonical
from fixtures import TASKS, generate, check
from tools import Sandbox, definitions, execute

ROOT = Path(__file__).resolve().parent
ARMS = ('mcp-full','mcp-minimal','cli','cli-unrestricted')
SYSTEM = 'Complete the file task using the available tools. All paths are relative to the sandbox. Finish with exactly FINAL: <answer>. Do not guess file contents.'
FALLBACK = '\nTool protocol: respond with only {"tool_calls":[{"name":"tool_name","arguments":{...}}]} to call tools; otherwise FINAL: <answer>. Tool definitions:\n'

def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value, indent=2) + '\n')
    temp.replace(path)

def protocol(client, directory):
    path = directory / 'protocol.json'
    if path.exists(): return json.loads(path.read_text())['protocol']
    probe = [{'type':'function','function':{'name':'probe','description':'Return the requested marker.','parameters':{'type':'object','properties':{'marker':{'type':'string'}},'required':['marker'],'additionalProperties':False}}}]
    reason = ''
    try:
        result = client.chat([{'role':'user','content':'Call probe with marker native-ok. Do not answer in text.'}], probe)
        calls = result['choices'][0]['message'].get('tool_calls', [])
        valid = len(calls) == 1 and calls[0]['function']['name'] == 'probe' and json.loads(calls[0]['function']['arguments']) == {'marker':'native-ok'}
        if valid:
            messages = [{'role':'user','content':'Call probe with marker native-ok. Do not answer in text.'}, result['choices'][0]['message'], {'role':'tool','tool_call_id':calls[0]['id'],'content':'native-ok'}, {'role':'user','content':'Now finish with FINAL: native-ok without calling another tool.'}]
            follow = client.chat(messages, probe)
            valid = 'FINAL: native-ok' in (follow['choices'][0]['message'].get('content') or '')
        reason = 'native call and tool-result round trip verified' if valid else 'native probe or tool-result round trip did not follow protocol'
    except (ValueError, KeyError, IndexError, TypeError, urllib.error.HTTPError) as exc:
        valid = False
        reason = 'native probe rejected: ' + type(exc).__name__
    chosen = 'native' if valid else 'json-text'
    save(path, {'protocol':chosen,'reason':reason,'probe_excluded_from_task_metrics':True})
    print(f'Protocol: {chosen} ({reason})', flush=True)
    return chosen

def run_task(client, arm, task, directory, mode, static, fingerprint):
    sandbox_path = directory / 'sandboxes' / arm / task[0]
    if sandbox_path.exists(): shutil.rmtree(sandbox_path)
    generate(sandbox_path)
    sandbox = Sandbox(sandbox_path)
    defs = definitions(arm)
    messages = [{'role':'system','content':SYSTEM + (FALLBACK + canonical(defs) if mode == 'json-text' else '')}, {'role':'user','content':task[1] + ' Finish with FINAL: <answer>.'}]
    record = {'task':task[0], 'arm':arm, 'model':client.model, 'protocol':mode, 'fingerprint':fingerprint, 'success':False, 'turns':0, 'tool_calls':0, 'prompt_tokens':0, 'completion_tokens':0, 'static_tool_definition_tokens':static, 'errors':{}, 'answer':'', 'complete':False, 'usage_by_turn':[]}
    errors = Counter()
    start = time.monotonic()
    retries = client.retries
    cache_hits = client.cache_hits
    try:
        for turn in range(8):
            response = client.chat(messages, defs if mode == 'native' else None)
            usage = response['usage']
            record['usage_by_turn'].append({'prompt_tokens':usage['prompt_tokens'], 'completion_tokens':usage['completion_tokens']})
            record['prompt_tokens'] += usage['prompt_tokens']
            record['completion_tokens'] += usage['completion_tokens']
            record['turns'] += 1
            message = response['choices'][0]['message']
            content = message.get('content') or ''
            calls = message.get('tool_calls') or []
            if mode == 'json-text':
                try:
                    parsed = json.loads(content)
                    calls = [{'id':f'call-{turn}-{i}', 'function':{'name':c['name'],'arguments':canonical(c['arguments'])}} for i,c in enumerate(parsed['tool_calls'])]
                except (ValueError, KeyError, TypeError): calls = []
            finals = [f.strip() for f in re.findall(r'FINAL:[ \t]*([^\n]*)', content)]
            if not calls and finals:
                # Accept a FINAL: line anywhere in the message (last one wins); prose before it is allowed.
                messages.append({'role':'assistant','content':content})
                record['answer'] = finals[-1]
                record['success'] = check(task, record['answer'], sandbox_path)
                break
            messages.append({'role':'assistant','content':content, **({'tool_calls':calls} if mode == 'native' and calls else {})})
            if not calls:
                errors['protocol_error'] += 1
                messages.append({'role':'user','content':'Use a tool or finish with FINAL: <answer>.'})
                continue
            for call in calls:
                record['tool_calls'] += 1
                try:
                    args = json.loads(call['function']['arguments'])
                    output, error = execute(sandbox, arm, call['function']['name'], args)
                except (ValueError, KeyError, TypeError):
                    output, error = 'ERROR bad_tool_call: malformed function arguments', 'bad_tool_call'
                if error: errors[error] += 1
                messages.append({'role':'tool','tool_call_id':call['id'],'content':output} if mode == 'native' else {'role':'user','content':'Tool result: ' + output})
        record['complete'] = True
    except Exception as exc:
        errors['infrastructure_error'] += 1
        record['failure_type'] = type(exc).__name__
    record['wall_seconds'] = time.monotonic() - start
    record['cached_requests'] = client.cache_hits - cache_hits
    errors['connection_retries'] += client.retries - retries
    record['errors'] = dict(errors)
    record['error_count'] = sum(errors.values())
    record['definition_overhead_tokens'] = static * record['turns']
    record['messages'] = messages
    return record

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--limit', type=int, default=20)
    p.add_argument('--models', choices=['strong','cheap'], default='strong')
    args = p.parse_args()
    if not 1 <= args.limit <= 20: p.error('--limit must be between 1 and 20')
    from shell_jail import preflight
    preflight()
    directory = ROOT / 'results' / args.models
    directory.mkdir(parents=True, exist_ok=True)
    client = Client(directory / 'requests.jsonl', args.models)
    client.resolve_model()
    mode = protocol(client, directory)
    fingerprint = hashlib.sha256(b''.join((ROOT / name).read_bytes() for name in ('fixtures.py','tools.py','run.py','client.py','shell_jail.py'))).hexdigest()
    save(directory / 'manifest.json', {'model':client.model,'limit':args.limit,'protocol':mode,'fingerprint':fingerprint,'tasks':[t[0] for t in TASKS[:args.limit]],'arms':list(ARMS)})
    failed = False
    for arm in ARMS:
        static = client.tokenize(canonical(definitions(arm)))
        for task in TASKS[:args.limit]:
            path = directory / 'per-task' / f'{arm}--{task[0]}.json'
            if path.exists():
                record = json.loads(path.read_text())
                if record.get('complete') and record.get('fingerprint') == fingerprint and record.get('protocol') == mode:
                    print(f'{args.models}/{arm}/{task[0]} cached success={record["success"]}', flush=True)
                    continue
            record = run_task(client, arm, task, directory, mode, static, fingerprint)
            save(path, record)
            print(f'{args.models}/{arm}/{task[0]} success={record["success"]} turns={record["turns"]} calls={record["tool_calls"]} prompt={record["prompt_tokens"]} completion={record["completion_tokens"]} errors={record["error_count"]}', flush=True)
            failed |= not record['complete']
    if failed: raise SystemExit('Incomplete infrastructure failures; rerun to resume.')

if __name__ == '__main__':
    try:
        main()
    except (urllib.error.URLError, ConnectionError, TimeoutError, PermissionError) as exc:
        raise SystemExit('Local server unavailable: ' + str(exc))
