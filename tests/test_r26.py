import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from client import Client
from fixtures import TASKS, check, generate
from tools import Sandbox, definitions, execute


class Parity(unittest.TestCase):
    def test_move_delete(self):
        for arm in ('mcp-full', 'mcp-minimal'):
            with tempfile.TemporaryDirectory() as tmp:
                generate(tmp)
                box = Sandbox(tmp)
                self.assertEqual(execute(box, arm, 'move_file', dict(path='draft.txt', destination='released.txt')), ('ok', None))
                self.assertTrue(check(next(t for t in TASKS if t[0] == 'rename'), 'done', tmp))
                for path in ('../outside', '/etc/passwd', 'docs'):
                    self.assertEqual(execute(box, arm, 'delete_file', dict(path=path))[1], 'bad_tool_call')
                    self.assertEqual(execute(box, arm, 'move_file', dict(path='released.txt', destination=path))[1], 'bad_tool_call')
                self.assertEqual(execute(box, arm, 'delete_file', dict(path='released.txt')), ('ok', None))
                self.assertFalse(box.path('released.txt').exists())

    def test_no_cache(self):
        client = Client(None)
        with patch('urllib.request.build_opener') as opener:
            response = opener.return_value.open.return_value.__enter__.return_value
            response.read.side_effect = [b'{"n":1}', b'{"n":2}']
            self.assertEqual([client.post(client.base + '/chat/completions', {})['n'] for _ in range(2)], [1, 2])
        self.assertEqual((client.cache_hits, client.entries), (0, {}))

    def test_fail_closed(self):
        self.assertEqual([d['function']['name'] for d in definitions('cli-unrestricted')], ['run'])
        with tempfile.TemporaryDirectory() as tmp, patch('shell_jail.runtime', side_effect=PermissionError):
            self.assertIsNotNone(execute(Sandbox(tmp), 'cli-unrestricted', 'run', {'command':'touch unsafe'})[1])
            self.assertFalse(Path(tmp, 'unsafe').exists())


@unittest.skipUnless(sys.platform == 'linux' and os.geteuid() == 0, 'requires Linux chroot')
class Shell(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.box = Sandbox(Path(tmp.name) / 'task')
        generate(self.box.root)

    def shell(self, command):
        return execute(self.box, 'cli-unrestricted', 'run', {'command':command})

    def test_unix(self):
        from shell_jail import preflight
        preflight()
        self.assertEqual(self.shell("awk -F, '$2==\"west\" {s+=$3} END {print s}' sales.csv | sed 's/^/west=/' > summary.txt"), ('', None))
        self.assertTrue(check(TASKS[18], 'done', self.box.root))
        self.assertEqual(self.shell('id -u'), ('65534\n', None))
        self.assertEqual(self.shell('sed -i s/red/blue/g docs/alpha.txt'), ('', None))
        self.assertEqual(self.shell("diff left.txt right.txt | head -1"), ('2c2\n', None))
        self.assertEqual(self.shell('mv draft.txt released.txt'), ('', None))
        self.assertTrue(check(TASKS[10], 'done', self.box.root))
        self.assertEqual(len(self.shell("yes x | head -3000")[0]), 2000)

    def test_confinement(self):
        outside = self.box.root.parent / 'secret'
        outside.write_text('private')
        for command in ['cat ../secret', 'cat /etc/passwd', 'cat /proc/self/environ',
                        'echo bad > ../secret', 'ln -s ../secret link && cat link',
                        """python3 -c 'import os; os.symlink("../secret","link")'""",
                        """python3 -c 'print(open("../secret").read())'""",
                        """python3 -c 'import socket; socket.socket()'"""]:
            output, error = self.shell(command)
            self.assertEqual(error, 'command_failed', (command, output))
            self.assertNotIn('private', output)
        self.assertEqual(outside.read_text(), 'private')
        (self.box.root / 'link').symlink_to(outside)
        self.assertIsNotNone(self.shell('cat link')[1])

    def test_timeout(self):
        self.assertEqual(self.shell('sleep 20')[1], 'timeout')


class Colab(unittest.TestCase):
    def test_standalone_pilot_and_full(self):
        import contextlib
        import io
        import runpy
        import colab
        from run import ARMS

        class Offline:
            model = colab.MODEL
            retries = cache_hits = 0

            def tokenize(self, text):
                return len(text)

            def chat(self, messages, definitions=None):
                message = {'role': 'assistant', 'content': 'FINAL: 3'}
                if definitions and definitions[0]['function']['name'] == 'probe':
                    message['content'] = 'FINAL: native-ok'
                    if len(messages) == 1:
                        message['tool_calls'] = [{'id':'a', 'type':'function', 'function':{
                            'name':'probe', 'arguments':'{"marker":"native-ok"}'}}]
                return {'choices':[{'message':message}], 'usage':{
                    'prompt_tokens':100 + len(definitions or []), 'completion_tokens':4}}

        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / 'standalone.py'
            colab.bundle(script)
            code = runpy.run_path(str(script))
            for name in colab.MODULES:
                self.assertEqual(code['SOURCES'][name], Path(colab.__file__).with_name(name).read_text())
            for pilot in [True, False]:
                directory = Path(tmp) / str(pilot)
                directory.mkdir()
                with contextlib.redirect_stdout(io.StringIO()):
                    code['benchmark'](Offline(), directory, pilot)
                rows = [json.loads(line) for line in (directory / 'per-task.jsonl').read_text().splitlines()]
                expected = {(a, t[0]) for a in ARMS for t in (TASKS[:3] if pilot else TASKS)}
                self.assertEqual(len(rows), 12 if pilot else 80)
                self.assertEqual({(r['arm'],r['task']) for r in rows}, expected)
                for r in rows:
                    self.assertEqual(r['cached_requests'], 0)
                    self.assertEqual(r['total_tokens'], 104 + len(definitions(r['arm'])))
                    self.assertGreater(r['wall_seconds'], 0)
                    self.assertTrue(r['messages'] and r['usage_by_turn'])
                self.assertTrue(json.loads((directory / 'manifest.json').read_text())['complete'])
                summary = json.loads((directory / 'summary.json').read_text())
                self.assertEqual(sum(s['n'] for s in summary.values()), len(rows))
