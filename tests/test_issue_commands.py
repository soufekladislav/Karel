import unittest
from unittest.mock import Mock, patch
from app.services import issue_commands as work
from app.services.github_connector import GitHubSyncError
from scripts import karel_coding as coding


class Commands(unittest.TestCase):
    def setUp(self):
        self.row=dict(number=40,state='open',title='Oprava',body='Dnes',labels=[])
        self.reader=Mock()
        self.repo='soufekladislav/Karel'
        self.owner='soufekladislav'

    def test_examples(self):
        self.assertEqual(work.parse('Přesuň #40 a začni programovat'),dict(op='run',number=40))
        self.assertEqual(work.parse('pesuň a začni programovat','Ukaž issue 40')['number'],40)
        self.assertEqual(work.parse('Přesuň úkol #40 do testování')['lane'],'testing')
        self.assertEqual(work.parse('Vytvoř úkol: Oprav tlačítko\nOvěř mobil')['body'],'Ověř mobil')
        self.assertEqual(work.parse('Doplň do #40: detail')['op'],'append')
        self.assertEqual(work.parse('Zastav programování #40')['op'],'stop')
        self.assertEqual(work.parse('Stav programování #40')['op'],'runs')
        self.assertIsNone(work.parse('Jak přesunu #40?'))

    def test_ambiguity(self):
        for msg in ('Přesuň #20 a #40 do vývoje','Přesuň a začni programovat',
                    'Přepiš v úkolu #40: detail','Přesuň cizi/repo#40 do testování'):
            with self.assertRaises(GitHubSyncError):
                work.parse(msg)

    def test_edit_readback(self):
        cmd=work.parse('Přepiš v úkolu #40 „Dnes“ na „Zítra“')
        updated=dict(self.row,body='Zítra')
        self.reader._request.side_effect=[self.row,self.row,self.row,updated,updated]
        work.prepare(self.reader,self.repo,self.owner,cmd)
        result,_,ok=work.execute(self.reader,self.repo,self.owner,cmd)
        self.assertTrue(ok)
        self.assertEqual(result,updated)
        self.reader._request.assert_any_call('PATCH','/repos/'+self.repo+'/issues/40',data={'body':'Zítra'})

    def test_conflict(self):
        cmd=work.parse('Přepiš název #40: Zítra')
        self.reader._request.side_effect=[self.row,dict(self.row,title='changed')]
        work.prepare(self.reader,self.repo,self.owner,cmd)
        with self.assertRaises(GitHubSyncError):
            work.execute(self.reader,self.repo,self.owner,cmd)
        self.assertTrue(all(c.args[0]=='GET' for c in self.reader._request.call_args_list))

    def test_run(self):
        cmd=work.parse('Přesuň #40 a začni programovat')
        none={'workflow_runs':[]}
        sha={'sha':'a'*40}
        self.reader._request.side_effect=[self.row,none,sha,self.row,none,sha,None]
        work.prepare(self.reader,self.repo,self.owner,cmd)
        with patch.object(work.status,'move',return_value=dict(self.row,labels=['karel:status:ready'])) as move:
            _,_,ok=work.execute(self.reader,self.repo,self.owner,cmd)
            self.assertTrue(ok)
            self.assertEqual(move.call_args.args[-1],'ready')
            self.assertEqual(self.reader._request.call_args.kwargs['data']['inputs']['digest'],work.content_hash(self.row))

    def test_no_model_shell_or_workflow(self):
        for path in ('../app/main.py','.github/workflows/ci.yml','.env','scripts/karel_coding.py'):
            with self.assertRaises(ValueError):
                coding.validate([dict(path=path,old='a',new='b')],{path})

    def test_generated_edit(self):
        path='app/services/issue_commands.py'
        result=coding.validate([dict(path=path,old='Fresh Chat proposals.',new='Pilot.')],{path})
        self.assertIn('Pilot.',result[path])


class PilotLifecycle(unittest.TestCase):
    def test_handoff_preserves_unrelated_labels(self):
        import os, hashlib
        from unittest.mock import patch
        row={'title':'Malý úkol','body':'Ověřit výsledek','state':'open','labels':[{'name':'bug'},{'name':'karel:status:working'}]}
        env={'ISSUE':'40','GITHUB_REPOSITORY':'soufekladislav/Karel','GH_TOKEN':'test','DIGEST':hashlib.sha256('Malý úkol\nOvěřit výsledek'.encode()).hexdigest()}
        import copy
        def request(url,key,payload=None,method=None):
            if '/issues/40/labels/' in url and method=='DELETE':
                row['labels']=[x for x in row['labels'] if x['name']!='karel:status:working']; return None
            if url.endswith('/issues/40/labels'):
                row['labels']+=[{'name':x} for x in payload['labels']]; return None
            if '/labels/' in url:return {'name':'karel:status:testing'}
            return copy.deepcopy(row)
        with patch.dict(os.environ,env),patch.object(coding,'request',side_effect=request):
            coding.transition('working','testing')
            self.assertEqual({x['name'] for x in row['labels']},{'bug','karel:status:testing'})
            with self.assertRaises(ValueError):coding.transition('working','testing')

    def test_changed_issue_cannot_handoff(self):
        import os
        row={'title':'edited','body':'changed','state':'open','labels':[{'name':'karel:status:working'}]}
        with patch.dict(os.environ,{'ISSUE':'40','GITHUB_REPOSITORY':'soufekladislav/Karel','GH_TOKEN':'test','DIGEST':'stale'}),patch.object(coding,'request',return_value=row) as request:
            with self.assertRaises(ValueError):coding.transition('working','testing')
            self.assertEqual(request.call_count,1)

    def test_luna_is_required_and_no_cost_printed(self):
        import os, io, contextlib
        result={'status':'completed','provider':'openai','model':'not-luna-model','output':'{}','estimated_cost_usd':1.23}
        result['model']='gpt-other'
        with patch.dict(os.environ,{'ENGINE_KEY':'test'}),patch.object(coding,'request',return_value=result),contextlib.redirect_stdout(io.StringIO()) as out:
            with self.assertRaises(ValueError):coding.model('check',100,'openai')
            result['model']='gpt-6-luna'
            self.assertEqual(coding.model('check',100,'openai'),{})
            self.assertEqual(out.getvalue(),'')

    def test_dispatch_failure_stays_ready(self):
        row=dict(number=40,state='open',title='Oprava',body='Dnes',labels=['karel:status:ready'])
        reader=Mock();reader._request.side_effect=[{'workflow_runs':[]},{'sha':'a'*40},GitHubSyncError('unavailable')]
        message,ok=work.dispatch_ready(reader,'soufekladislav/Karel',row)
        self.assertFalse(ok);self.assertIn('K realizaci',message)

    def test_preflight_rejects_bad_scope_before_deepseek(self):
        import os
        with patch.dict(os.environ,{'ENGINE_KEY':'test'}),patch.object(coding,'issue',return_value='Nejasný úkol'),patch.object(coding,'request',return_value={'coding_provider_filter':True}),patch.object(coding,'files',return_value={'tests/test_issue_commands.py'}),patch.object(coding,'model',return_value={'approved':True,'paths':['.github/workflows/ci.yml'],'criteria':['test']}) as model:
            with self.assertRaises(ValueError):coding.preflight()
            self.assertEqual(model.call_args.args[-1],'openai')
            self.assertEqual(model.call_count,1)

    def test_preflight_program_review_and_handoff_contract(self):
        import os, tempfile, json
        from pathlib import Path
        path='tests/test_issue_commands.py'
        plan={'approved':True,'paths':[path],'criteria':['Přidat komentář bez jiné změny']}
        change=[{'path':path,'old':'class Commands(unittest.TestCase):','new':'# Regressions\nclass Commands(unittest.TestCase):'}]
        # Work locally with mocks, never call a paid model or GitHub.
        with tempfile.TemporaryDirectory() as temp:
            cwd=Path.cwd();os.chdir(temp)
            try:
                for name in ('app/static/library/fresh-development/v1/prompt.txt','docs/PRODUCT_SPECIFICATION.md','docs/GITHUB_ISSUE_WORKFLOW.md','app/static/library/manifest.json',path):
                    f=Path(name);f.parent.mkdir(parents=True,exist_ok=True);f.write_text('class Commands(unittest.TestCase):\n    pass\n' if name==path else (cwd/name).read_text())
                with patch.dict(os.environ,{'ENGINE_KEY':'test','GITHUB_OUTPUT':str(Path(temp)/'out')}),patch.object(coding,'issue',return_value='Malý úkol'),patch.object(coding,'request',return_value={'coding_provider_filter':True}),patch.object(coding,'files',return_value={path}),patch.object(coding,'model',side_effect=[plan,change,{'approved':False,'feedback':'Oprav'},change,{'approved':True,'feedback':''}]) as model:
                    coding.preflight();coding.generate(1);self.assertFalse(Path('changes.json').exists())
                    coding.generate(2);self.assertEqual(json.loads(Path('changes.json').read_text()),change)
                    self.assertEqual([x.args[-1] for x in model.call_args_list if len(x.args)==3],['openai','openai','openai'])
                    self.assertEqual(Path('out').read_text(),'approved=false\napproved=true\n')
                    with patch.object(coding.subprocess,'run'):
                        self.assertEqual(coding.apply(),[path])
            finally:os.chdir(cwd)
