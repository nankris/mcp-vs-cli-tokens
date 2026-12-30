#!/usr/bin/env python3
"""Build with python colab.py --bundle ../r26_colab_run.py. Run the bundle in a fresh T4 runtime."""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.error

SOURCES = {}  # bundle insertion point
MODULES = ('client.py', 'fixtures.py', 'run.py', 'tools.py', 'shell_jail.py')
MODEL = 'Qwen/Qwen3-8B-AWQ'
VLLM = '0.10.2'
SERVER = ['serve', MODEL, '--host', '127.0.0.1', '--port', '8082',
          '--dtype', 'half', '--quantization', 'awq', '--max-model-len', '16384',
          '--max-num-seqs', '1', '--gpu-memory-utilization', '0.88', '--enforce-eager',
          '--enable-auto-tool-choice', '--tool-call-parser', 'hermes',
          '--no-enable-prefix-caching', '--generation-config', 'vllm', '--seed', '6027']


def bundle(path):
    source = Path(__file__).resolve()
    modules = {name: (source.parent / name).read_text() for name in MODULES}
    path.write_text(source.read_text().replace('SOURCES = {}  # bundle insertion point',
                                               'SOURCES = ' + repr(modules), 1))


def install():
    subprocess.run(['apt-get', 'update', '-qq'], check=True)
    subprocess.run(['apt-get', 'install', '-y', '-qq', 'jq', 'gawk', 'diffutils',
                    'python3', 'libseccomp2'], check=True)
    # Isolate vLLM's torch and transformers pins from the Colab kernel.
    subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', 'uv'], check=True)
    env = '/content/r26-vllm-' + VLLM
    if not Path(env, 'bin/python').exists():
        subprocess.run(['uv', 'venv', '--python', '3.12', env], check=True)
    subprocess.run(['uv', 'pip', 'install', '--python', env + '/bin/python',
                    'vllm==' + VLLM, 'transformers>=4.55,<4.57', 'huggingface-hub<1'], check=True)
    return env + '/bin/vllm'


@contextlib.contextmanager
def server(binary, directory, client):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 8082))  # Never reuse a smoke server.
    log = directory / 'vllm.log'
    with log.open('w') as output:
        proc = subprocess.Popen([binary, *SERVER], stdout=output, stderr=subprocess.STDOUT,
                                start_new_session=True, env=dict(os.environ, VLLM_USE_V1='0'))
        try:
            deadline = time.monotonic() + 1800
            while time.monotonic() < deadline and proc.poll() is None:
                try:
                    client.resolve_model()
                except (urllib.error.URLError, TimeoutError, ConnectionError):
                    time.sleep(3)
                    continue
                if client.model != MODEL:
                    raise RuntimeError(f'Unexpected server model {client.model}')
                yield
                return
            raise RuntimeError(f'vLLM failed to become ready. See {log}')
        finally:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()


def benchmark(client, directory, pilot):
    from client import canonical
    from fixtures import TASKS
    from run import ARMS, SYSTEM, protocol, run_task, save
    from tools import definitions

    tasks = TASKS[:3] if pilot else TASKS
    if protocol(client, directory) != 'native':
        raise RuntimeError('Native tool round trip failed. See protocol.json and vllm.log.')
    fingerprint = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    manifest = dict(model=client.model, vllm=VLLM, server=SERVER, protocol='native',
                    fingerprint=fingerprint, pilot=pilot, arms=ARMS, tasks=[t[0] for t in tasks],
                    response_cache=False, prefix_cache=False, enable_thinking=False,
                    temperature=0, max_tokens=768, max_turns=8, complete=False)
    save(directory / 'manifest.json', manifest)
    # Separate warm-up / rendered prompt deltas from all timed requests.
    messages = [{'role':'system', 'content':SYSTEM}, {'role':'user', 'content':tasks[0][1]}]
    base = client.chat(messages)['usage']['prompt_tokens']
    overhead = {}
    for arm in ARMS:
        defs = definitions(arm)
        rendered = client.chat(messages, defs)['usage']['prompt_tokens'] - base
        overhead[arm] = dict(schemas=len(defs), static=client.tokenize(canonical(defs)), rendered=rendered)
    save(directory / 'overhead.json', overhead)
    groups = {arm: [] for arm in ARMS}
    with (directory / 'per-task.jsonl').open('x') as output:
        for i, task in enumerate(tasks):
            # Rotate arm order across paired tasks.
            offset = i % len(ARMS)
            for arm in ARMS[offset:] + ARMS[:offset]:
                row = run_task(client, arm, task, directory, 'native', overhead[arm]['static'], fingerprint)
                row['total_tokens'] = row['prompt_tokens'] + row['completion_tokens']
                row['estimated_rendered_definition_tokens'] = overhead[arm]['rendered'] * row['turns']
                output.write(canonical(row) + '\n')
                output.flush()
                print(arm, task[0], row['success'], row['total_tokens'], round(row['wall_seconds'], 2), flush=True)
                if row['cached_requests'] or row['errors'].get('connection_retries') or not row['complete']:
                    raise RuntimeError(f'Invalid run, inspect {directory}/per-task.jsonl')
                groups[arm].append(row)
    summary = {}
    for arm, rows in groups.items():
        wins = sum(r['success'] for r in rows)
        stats = dict(n=len(rows), successes=wins, success_rate=wins/len(rows),
                     cached_requests=0, errors=sum(r['error_count'] for r in rows))
        for key in ('prompt_tokens', 'completion_tokens', 'total_tokens', 'turns', 'tool_calls',
                    'wall_seconds', 'estimated_rendered_definition_tokens'):
            values = [r[key] for r in rows]
            stats[key] = dict(sum=sum(values), mean=statistics.mean(values), median=statistics.median(values))
        summary[arm] = stats
    save(directory / 'summary.json', summary)
    save(directory / 'manifest.json', dict(manifest, complete=True))
    print('Saved', directory)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--pilot', action='store_true')
    if not SOURCES:
        parser.add_argument('--bundle', required=True, type=Path)
        return bundle(parser.parse_args().bundle)
    args = parser.parse_args()
    out = Path('/content/r26_out')
    out.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(dir=out, prefix='pilot-' if args.pilot else 'full-'))
    print('Run directory', directory, flush=True)
    code = directory / 'source'
    code.mkdir()
    for name, source in SOURCES.items():
        (code / name).write_text(source)
    sys.path.insert(0, str(code))
    from client import Client
    from shell_jail import preflight

    class VllmClient(Client):
        def post(self, url, body):
            if url.endswith('/chat/completions'):
                body = dict(body, chat_template_kwargs={'enable_thinking': False})
            return super().post(url, body)

        def tokenize(self, text):
            return self.post(self.base.removesuffix('/v1') + '/tokenize',
                             dict(model=self.model, prompt=text, add_special_tokens=False))['count']

    binary = install()
    preflight()
    client = VllmClient(None)
    with server(binary, directory, client):
        benchmark(client, directory, args.pilot)


if __name__ == '__main__':
    main()
