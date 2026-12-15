import unittest
from unittest.mock import Mock
from app.services import github_issue_editor as editor
from app.services.github_connector import GitHubSyncError

class IssueCreateTests(unittest.TestCase):
    def test_create_once_and_read_back(self):
        reader=Mock()
        row={"number":23,"title":"Úkol","body":"Popis","state":"open"}
        reader._request.side_effect=[row,row]
        self.assertEqual(editor.create(reader,"demo/repo","demo"," Úkol ","Popis"),row)
        self.assertEqual(reader._request.call_count,2)
        reader._request.assert_any_call("POST","/repos/demo/repo/issues",data={"title":"Úkol","body":"Popis"})
        reader._request.assert_any_call("GET","/repos/demo/repo/issues/23")

    def test_wrong_owner_and_invalid_title_never_write(self):
        reader=Mock()
        for repo,title in [("other/repo","Úkol"),("demo/repo","  ")]:
            with self.assertRaises(GitHubSyncError):
                editor.create(reader,repo,"demo",title,"")
        reader._request.assert_not_called()

    def test_uncertain_write_not_retried(self):
        reader=Mock()
        reader._request.side_effect=GitHubSyncError("timeout")
        with self.assertRaises(GitHubSyncError):
            editor.create(reader,"demo/repo","demo","Úkol","")
        self.assertEqual(reader._request.call_count,1)

    def test_unverified_readback_is_not_success(self):
        reader=Mock()
        reader._request.side_effect=[{"number":23},{"number":23,"title":"Jiné","body":"","state":"open"}]
        with self.assertRaises(GitHubSyncError):
            editor.create(reader,"demo/repo","demo","Úkol","")
        self.assertEqual(reader._request.call_count,2)

class IssueCreateRouteTests(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from app.database import Base
        from app.models import User, Project, GitHubRepoLink
        from app.services.github_snapshot_codec import encode_snapshot
        from app import main
        from unittest.mock import patch
        self.main=main
        engine=create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine)
        self.db=sessionmaker(bind=engine)()
        self.addCleanup(engine.dispose)
        self.addCleanup(self.db.close)
        self.user=User(email="admin@example.invalid",password_hash="x",role="superadmin")
        self.db.add(self.user);self.db.flush()
        self.project=Project(owner_id=self.user.id,name="Repository")
        self.db.add(self.project);self.db.flush()
        self.link=GitHubRepoLink(project_id=self.project.id,repository_full_name="demo/repo",
            snapshot_json=encode_snapshot({"repository":"demo/repo","issues":[],"counts":{"open_issues":0},"overview_only":True}))
        self.db.add(self.link);self.db.commit()
        self.flags=patch.multiple(main.settings,github_allowed_owners="demo",github_projects_write_token="test-token",
            github_projects_write_enabled=True)
        self.flags.start();self.addCleanup(self.flags.stop)
        self.auth=patch.object(main,"require_user",return_value=self.user)
        self.auth.start();self.addCleanup(self.auth.stop)

    def signed(self,repo="demo/repo",nonce="test-once"):
        from itsdangerous import URLSafeTimedSerializer
        return URLSafeTimedSerializer(self.main.settings.secret,salt="karel-new-issue-v1").dumps({
            "user":self.user.id,"project":self.project.id,"repo":repo,"nonce":nonce})

    def test_create_adds_one_card_and_replay_is_rejected(self):
        from fastapi import HTTPException
        from sqlalchemy import select,func
        from app.models import Task
        from app.services.github_workspace import workspace
        from unittest.mock import patch
        row={"number":23,"title":"Úkol","body":"Popis","state":"open"}
        token=self.signed()
        with patch.object(self.main,"GitHubReader"),patch.object(editor,"create",return_value=row) as create,patch.object(self.main.integration_health,"record"):
            response=self.main.github_issue_create_save(None,self.project.id,token,"Úkol","Popis",self.db)
            self.assertEqual(response.status_code,303)
            with self.assertRaises(HTTPException) as ctx:
                self.main.github_issue_create_save(None,self.project.id,token,"Úkol","Popis",self.db)
            self.assertEqual(ctx.exception.status_code,409)
            create.assert_called_once()
        self.assertEqual(self.db.scalar(select(func.count(Task.id))),0)
        board=workspace(self.link)
        self.assertEqual(board["open_count"],1)
        self.assertEqual(board["issues"][0]["lane"],"backlog")

    def test_mismatched_repository_never_writes(self):
        from fastapi import HTTPException
        from unittest.mock import patch
        with patch.object(self.main,"GitHubReader") as reader:
            with self.assertRaises(HTTPException) as ctx:
                self.main.github_issue_create_save(None,self.project.id,self.signed("demo/other"),"Úkol","",self.db)
            self.assertEqual(ctx.exception.status_code,409)
            reader.assert_not_called()

if __name__=="__main__":
    unittest.main()
