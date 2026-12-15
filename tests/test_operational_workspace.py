import unittest
from unittest.mock import Mock,patch
from app.services import github_issue_editor as editor
from app.services.github_connector import GitHubSyncError,graphql_error_code
from app.services.staging_preview import preview_url
from app.services import staging_preview

class OperationalWorkspaceTests(unittest.TestCase):
    def test_graphql_safe_failure(self):
        self.assertEqual(graphql_error_code({"errors":[{"type":"FORBIDDEN","message":"secret"}]}),"permissions")
    def test_staging_not_production_or_same_origin(self):
        with patch.object(staging_preview.settings,"app_url","https://karel-stage.freshcrackers.cz"):
            self.assertEqual(preview_url("https://ema-stage.freshcrackers.cz/"),"https://ema-stage.freshcrackers.cz")
            for url in ("https://karel-stage.freshcrackers.cz","https://hub.freshcrackers.cz","https://ema-stage.freshcrackers.cz/?x=1","https://evil.example","https://user:pass@ema-stage.freshcrackers.cz"):
                self.assertEqual(preview_url(url),"")
    def test_issue_write_uses_full_revision_and_verifies(self):
        old={"number":1,"title":"Old","body":"x"*4000,"state":"open","updated_at":"a"}
        new=dict(old,title="New",updated_at="b")
        reader=Mock()
        reader._request.side_effect=[old,new,new]
        self.assertEqual(editor.save(reader,"demo/repo",1,"demo",editor.revision(old),"New",old["body"],"open"),new)
        self.assertEqual(reader._request.call_args_list[1].args[0],"PATCH")
        self.assertEqual(reader._request.call_args_list[1].kwargs["data"],{"title":"New"})
    def test_conflict_never_overwrites(self):
        old={"number":1,"title":"Old","body":"x","state":"open","updated_at":"a"}
        reader=Mock()
        reader._request.return_value=dict(old,body="Changed")
        with self.assertRaises(GitHubSyncError):
            editor.save(reader,"demo/repo",1,"demo",editor.revision(old),"New","x","open")
        self.assertEqual(reader._request.call_count,1)
    def test_issue_metadata_readback_and_revision(self):
        old={"number":1,"title":"Old","body":"x","state":"open","updated_at":"a","labels":[{"name":"old"}],"assignees":[{"login":"alice"}]}
        new=dict(old,labels=[{"name":"new"}],assignees=[{"login":"bob"}],milestone={"number":3},updated_at="b")
        reader=Mock()
        reader._request.side_effect=[old,new,new]
        with patch.object(editor,"choices",return_value={"labels":["old","new"],"assignees":["alice","bob"],"milestones":[{"number":3}]}):
            out=editor.save(reader,"demo/repo",1,"demo",editor.revision(old),"Old","x","open",metadata={"labels":["new"],"assignees":["bob"],"milestone":3})
        self.assertEqual(out,new)
        self.assertEqual(reader._request.call_args_list[1].kwargs["data"],{"labels":["new"],"assignees":["bob"],"milestone":3})
        self.assertNotEqual(editor.revision(old),editor.revision(dict(old,labels=[{"name":"new"}])))
    def test_doc_proposal_conflict_does_not_write(self):
        from app.services import github_project_editor as doc
        reader=Mock()
        with patch.object(doc,"load",return_value={"sha":"a"*40,"head":"b"*40,"body":"Original","branch":"main"}):
            with self.assertRaises(GitHubSyncError):
                doc.propose(reader,"demo/repo","demo","README.md","c"*40,"b"*40,"New")
        reader._request.assert_not_called()
    def test_doc_proposal_creates_branch_not_main_write(self):
        from app.services import github_project_editor as doc
        import base64
        reader=Mock()
        reader._request.side_effect=[{"ref":"refs/heads/karel/docs-test"},{"commit":{"sha":"c"*40}},
            {"encoding":"base64","content":base64.b64encode(b"New").decode()},{"number":5}]
        with patch.object(doc,"load",return_value={"sha":"a"*40,"head":"b"*40,"body":"Original","branch":"main"}),patch.object(doc.secrets,"token_hex",return_value="test"):
            out=doc.propose(reader,"demo/repo","demo","README.md","a"*40,"b"*40,"New")
        self.assertEqual(out["number"],5)
        self.assertEqual(reader._request.call_args_list[1].kwargs["data"]["branch"],"karel/docs-test")
        self.assertEqual(reader._request.call_args_list[3].kwargs["data"]["base"],"main")
    def test_legacy_board_does_not_control_local_projection(self):
        from app.services.github_workspace import workspace
        from app.services.github_board_write import membership
        from types import SimpleNamespace
        import json
        snap={"repository":"demo/repo","issues":[{"number":1,"state":"open"}],
            "projects_v2_status":"ok","selected_board_id":"P2","projects_v2":[
                {"id":"P1","items":[{"id":"I1","number":1,"repository":"demo/repo","fields":{"Status":"Done"}}]},
                {"id":"P2","items":[{"id":"I2","number":1,"repository":"demo/repo","fields":{"Status":"In Progress"}}]}]}
        result=workspace(SimpleNamespace(repository_full_name="demo/repo",snapshot_json=json.dumps(snap),last_error=None))
        self.assertEqual(result["issues"][0]["lane"],"backlog")
        snap["local_kanban"]={"1":"working"}
        result=workspace(SimpleNamespace(repository_full_name="demo/repo",snapshot_json=json.dumps(snap),last_error=None))
        self.assertEqual(result["issues"][0]["lane"],"backlog")
        snap["issues"][0]["labels"]=["karel:status:working"]
        result=workspace(SimpleNamespace(repository_full_name="demo/repo",snapshot_json=json.dumps(snap),last_error=None))
        self.assertEqual(result["issues"][0]["lane"],"working")
        self.assertEqual(membership(snap,"demo/repo",1),[("P2","I2")])

if __name__=="__main__":
    unittest.main()
