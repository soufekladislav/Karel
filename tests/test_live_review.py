import unittest
from unittest.mock import Mock,patch

from app.services import live_review as live, issue_commands as commands
from app.services.github_connector import GitHubSyncError


class LiveReview(unittest.TestCase):
    def setUp(self):
        self.repo='soufekladislav/Karel'
        self.sha='a'*40
        self.row=dict(number=40,state='open',title='Předávání',body='Uložit na GitHub',
                      labels=[{'name':'karel:status:ready'}])
        self.reader=Mock()
        self.reader.pages.return_value=[dict(number=57,body='Refs #40',state='closed',merged_at='date',base={'ref':'main'})]
        self.runs=[{'head_sha':self.sha,'status':'completed','conclusion':'success'}]
        self.reader._request.side_effect=self.request

    def request(self,method,path,**kwargs):
        self.assertEqual(method,'GET')
        if path.endswith('/commits/main'):
            return {'sha':self.sha}
        if path.endswith('/actions/runs'):
            return {'workflow_runs':self.runs}
        if path.endswith('/issues/40'):
            return self.row
        if path.endswith('/files'):
            return [{'filename':'app/main.py'}]
        return {'full_name':path[7:],'default_branch':'main'}

    def test_live_counts_and_conflicts(self):
        lines,groups=live.summary([self.row,self.row,dict(number=57,pull_request={},state='open'),
                dict(number=7,state='closed'),dict(number=9,state='open',labels=['karel:status:done']),
                dict(number=10,state='open',labels=['karel:status:testing','karel:status:ready'])],True)
        self.assertIn('otevřeno 3 · uzavřeno 1',lines[0])
        self.assertIn('Neúplný',lines[0])
        self.assertEqual(groups['ready'],[40])
        self.assertEqual(groups['conflict'],[10])
        self.assertEqual(groups['done'],[9])

    def test_implementation_evidence_requires_same_head(self):
        with patch.object(live,'_read_file',return_value=('/v1/chat/work issue_commands.handle signer.loads editor.create editor.save','ok')) as read:
            def check():
                return live.review(self.reader,self.repo,'soufekladislav',40)['suggestion']
            self.assertEqual(check(),'testing')
            self.assertTrue(all(c.args[2]==self.sha for c in read.call_args_list))
            self.runs[0]['head_sha']='b'*40
            self.assertIsNone(check())
            self.runs[0]['head_sha']=self.sha
            self.runs[0]['conclusion']='failure'
            self.assertIsNone(check())
            self.runs[0]['conclusion']='success'
            read.return_value=(None,'unavailable')
            self.assertIsNone(check())

    def test_compare_diff_against_head(self):
        patch='@@ -2 +2 @@\n+def still_present():\n+def removed_later():\n-previous'
        self.assertEqual(live.compare_patch('def still_present():',patch),(1,2))
        self.assertIsNone(live.compare_patch(None,patch))

    def test_cross_repo_references(self):
        self.assertFalse(live.linked({'title':'other/repo#40 nebo #400'},self.repo,40))
        self.assertTrue(live.linked({'body':'Refs soufekladislav/Karel#40.'},self.repo,40))

    def test_health_returns_only_recognized_service(self):
        with patch.object(live.httpx,'get') as get:
            get.return_value.json.return_value={'service':'fake','ok':True,'version':'2.0.60'}
            self.assertIsNone(live.runtime('https://example.test','karel'))
            self.assertFalse(get.call_args.kwargs['follow_redirects'])
            get.return_value.json.return_value={'service':'fresh-ai-engine','ok':True,'version':'0.8.24-cpanel-wsgi'}
            self.assertEqual(live.runtime('https://example.test','fresh-ai-engine'),'0.8.24')

    def test_deployment(self):
        with patch.object(live,'runtime',side_effect=['2.0.59',None,'0.8.24']),patch.object(
                live,'_read_file',side_effect=[("APP_VERSION = '2.0.60'",'ok'),('APP_VERSION = "0.6.26.13"','ok'),("VERSION = '0.8.24'",'ok')]):
            text=live.review(self.reader,self.repo,'soufekladislav',deploy_only=True)['output']
            for marker in ('rozdíl verzí','neověřeno','shoda verze'):
                self.assertIn(marker,text)
        with patch.object(live,'runtime') as probe:
            self.assertIn('není nastavena',live.deployment(self.reader,'other/Karel','other',Mock())[0])
            probe.assert_not_called()

    def test_czech_requests(self):
        for msg,expected in [('Udělej mi prosím revizi v Karlovi co máme a co nemáme hotové. Díky.',(None,False)),
                             ('Kontrola realizace #40',(40,False)),('Zkontroluj nasazení',(None,True))]:
            self.assertEqual(commands.audit_request({'message':msg}),expected)
        for msg in ('Přesuň mi #40 do vývoje. Díky','Změň stav #40 na Ve vývoji','Nastav úkol 40 do vývoje'):
            self.assertEqual(commands.parse(msg),dict(op='move',number=40,lane='working'))
        self.assertEqual(commands.parse('Přesuň #40 a začni programovat')['op'],'run')
        self.assertIsNone(commands.audit_request({'message':'Doplň do #40: revize projektu'}))
        with self.assertRaises(GitHubSyncError):
            commands.audit_request({'message':'Zkontroluj realizaci #40 a #10'})
