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
        with patch.object(work.status,'move',return_value=self.row) as move:
            _,_,ok=work.execute(self.reader,self.repo,self.owner,cmd)
            self.assertTrue(ok)
            self.assertEqual(move.call_args.args[-1],'working')
            self.assertEqual(self.reader._request.call_args.kwargs['data']['inputs']['digest'],work.content_hash(self.row))

    def test_no_model_shell_or_workflow(self):
        for path in ('../app/main.py','.github/workflows/ci.yml','.env','scripts/karel_coding.py'):
            with self.assertRaises(ValueError):
                coding.validate([dict(path=path,old='a',new='b')],{path})

    def test_generated_edit(self):
        path='app/services/issue_commands.py'
        result=coding.validate([dict(path=path,old='Fresh Chat proposals.',new='Pilot.')],{path})
        self.assertIn('Pilot.',result[path])
