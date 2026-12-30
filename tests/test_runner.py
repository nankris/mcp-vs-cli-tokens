"""Offline runner/protocol/statistics checks; never connects to a server."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import analyze
import run
from fixtures import TASKS
from tools import Sandbox, execute

class FakeClient:
    model='offline-test'
    retries=0
    cache_hits=0
    def __init__(self, mode='native'): self.n=0; self.mode=mode
    def chat(self, messages, definitions=None):
        self.n+=1
        if self.n==1:
            if self.mode=='native':
                msg={'role':'assistant','content':None,'tool_calls':[{'id':'one','type':'function','function':{'name':'search_text','arguments':json.dumps({'path':'app.log','pattern':'ERROR'})}}]}
            else:
                msg={'role':'assistant','content':json.dumps({'tool_calls':[{'name':'search_text','arguments':{'path':'app.log','pattern':'ERROR'}}]})}
        else: msg={'role':'assistant','content':'FINAL: 3'}
        return {'choices':[{'message':msg}],'usage':{'prompt_tokens':100,'completion_tokens':10}}

class RunnerTests(unittest.TestCase):
    def setUp(self):
        (Path(__file__).resolve().parents[1] / "runs").mkdir(exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=run.ROOT/'runs'); self.root=Path(self.temp.name)
    def tearDown(self): self.temp.cleanup()
    def test_both_protocols_usage(self):
        for mode in ('native','json-text'):
            record=run.run_task(FakeClient(mode),'mcp-minimal',TASKS[0],self.root,mode,20,'offline')
            self.assertTrue(record['success'])
            self.assertEqual(record['prompt_tokens'],200)
            self.assertEqual(record['completion_tokens'],20)
            self.assertEqual(record['tool_calls'],1)
            self.assertEqual(record['turns'],2)
            self.assertEqual(record['error_count'],0)
    def test_fallback_selection(self):
        class NoTools:
            def chat(self,*args): return {'choices':[{'message':{'content':'not a tool call'}}]}
        self.assertEqual(run.protocol(NoTools(),self.root),'json-text')
        self.assertEqual(json.loads((self.root/'protocol.json').read_text())['protocol'],'json-text')
    def test_timeout(self):
        _,error=execute(Sandbox(self.root),'cli','run',{'command':"python3 -c 'while True: pass'"})
        self.assertEqual(error,'timeout')
    def test_analysis_outputs(self):
        directory=self.root/'results'/'strong'; directory.mkdir(parents=True)
        run.save(directory/'manifest.json',{'tasks':['error_count'],'fingerprint':'offline'})
        for arm in run.ARMS:
            record=run.run_task(FakeClient(),'mcp-minimal',TASKS[0],self.root,'native',20,'offline')
            record['arm']=arm
            run.save(directory/'per-task'/f'{arm}.json',record)
        with patch.object(analyze,'ROOT',self.root), patch('sys.argv',['analyze.py']): analyze.main()
        for name in ('headline.png','tokens-per-task.png','success.png','tokens-vs-success.png','overhead-per-turn.png'):
            self.assertGreater((self.root/'charts'/'strong'/name).stat().st_size,1000)
        for name in ('per-task.csv','summary.csv','paired-comparisons.csv'):
            self.assertTrue((directory/name).is_file())
        lo,hi=analyze.wilson(1,2)
        self.assertLess(lo,.5); self.assertGreater(hi,.5)

if __name__=='__main__': unittest.main()
