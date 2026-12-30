import json
from pathlib import Path
import tempfile
import unittest
from fixtures import TASKS, check, generate
from tools import Sandbox, definitions, execute
from client import Client, canonical

class ExperimentTests(unittest.TestCase):
    def setUp(self):
        (Path(__file__).resolve().parents[1] / "runs").mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]/'runs')
        self.root = Path(self.temp.name)
        generate(self.root)
        self.s = Sandbox(self.root)
    def tearDown(self): self.temp.cleanup()
    def test_determinism(self):
        before = {str(p.relative_to(self.root)):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        generate(self.root)
        self.assertEqual(before, {str(p.relative_to(self.root)):p.read_bytes() for p in self.root.rglob('*') if p.is_file()})
        self.assertEqual(len(TASKS),20)
        self.assertEqual(len(list(self.root.rglob('*.txt'))),8)
    def test_paths(self):
        for path in ('../SPEC.md','/etc/passwd','docs/../../SPEC.md'):
            with self.assertRaises(ValueError): self.s.path(path)
        (self.root/'escape').symlink_to(self.root.parent)
        with self.assertRaises(ValueError): self.s.path('escape/outside')
        for action in ('write','rename'):
            _, error=execute(self.s,'mcp-minimal','write_file',{'path':'draft.txt','action':action,'destination':'../outside'} if action=='rename' else {'path':'../outside','content':'x'})
            self.assertEqual(error,'bad_tool_call')
    def test_cli_allowlist(self):
        for command in ('curl http://localhost','cat /etc/passwd','cat ../SPEC.md','find . -exec cat {} ;','cat app.log > x','cat app.log; ls','sh -c ls',"awk 'BEGIN {system(\"id\")}'",'python3 -c "import os"','python3 -c "print((1).__class__)"','python3 -c "import json; json.loads = open"'):
            _,error=execute(self.s,'cli','run',{'command':command})
            self.assertIsNotNone(error,command)
    def test_cli(self):
        self.assertEqual(self.s.cli('grep -c ERROR app.log').strip(),'3')
        self.assertEqual(self.s.cli('sort -nr numbers.txt | head -n 3').strip(),'14\n11\n9')
        self.assertEqual(self.s.cli("find . -name '*.txt' | wc -l").strip(),'8')
        self.assertEqual(self.s.cli('python3 -c \'import json; print(json.load(open("config.json"))["service"]["port"])\'').strip(),'9090')
        self.s.cli('python3 -c \'rename("draft.txt", "released.txt")\'')
        self.assertTrue(check(TASKS[10],'done',self.root))
    def test_checkers(self):
        for task in TASKS:
            self.assertFalse(check(task,'incorrect',self.root))
            if task[0] not in ('rename','write_summary'): self.assertTrue(check(task,'  '+task[2].upper()+'  ',self.root))
        self.assertFalse(check(TASKS[10],'done',self.root))
        self.s.write_file('draft.txt',action='rename',destination='released.txt')
        self.assertTrue(check(TASKS[10],'done',self.root))
        self.assertFalse(check(TASKS[18],'done',self.root))
        self.s.write('summary.txt','west=45\n')
        self.assertTrue(check(TASKS[18],'done',self.root))
        self.s.write('summary.txt','west=45')
        self.assertFalse(check(TASKS[18],'done',self.root))
    def test_answers_from_fixture(self):
        self.assertEqual(len(self.s.search('app.log','ERROR')),3)
        self.assertEqual(self.s.csv_query('sales.csv','sum','amount','region','west'),45)
        self.assertEqual(self.s.invoke('json_sum',{'path':'events.json','key':'score'}),23)
        self.assertEqual(self.s.invoke('compare_files',{'path':'left.txt','other':'right.txt'}),[2])
    def test_schemas_and_truncation(self):
        self.assertEqual(len(definitions('mcp-full')),27)
        self.assertEqual(len(definitions('mcp-minimal')),7)
        self.assertEqual(len(definitions('cli')),1)
        self.s.write('large.txt','x'*3000)
        self.assertEqual(len(execute(self.s,'mcp-minimal','read_file',{'path':'large.txt'})[0]),2000)
        self.assertIsNotNone(execute(self.s,'mcp-minimal','read_file',{'path':'app.log','extra':1})[1])
        self.assertIsNotNone(execute(self.s,'mcp-minimal','json_sum',{'path':'events.json','key':'score'})[1])
    def test_full_request_cache(self):
        import hashlib
        cache=self.root/'cache.jsonl'
        req={'url':'http://127.0.0.1:8082/v1/chat/completions','body':{'messages':[{'role':'user','content':'one'}]}}
        key=hashlib.sha256(canonical(req).encode()).hexdigest()
        cache.write_text(json.dumps({'key':key,'response':{'cached':True}})+'\n{partial')
        c=Client(cache)
        self.assertEqual(c.post(req['url'],req['body']),{'cached':True})
        with self.assertRaises(ValueError): c.post('https://example.com',{})

if __name__=='__main__': unittest.main()
