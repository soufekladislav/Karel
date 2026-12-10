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
if __name__=="__main__":
    unittest.main()
