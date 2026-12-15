"""Local Kanban persistence without GitHub Projects or remote write rights."""
import json
import unittest
from unittest.mock import patch
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker
from app.database import Base
from app.models import User, Project, ProjectMember, GitHubRepoLink, Task
from app.services.github_snapshot_store import upsert_snapshot
from app.services.github_snapshot_codec import decode_snapshot, encode_snapshot
from app.services.github_workspace import workspace
from app import main

class LocalKanbanTests(unittest.TestCase):
    def setUp(self):
        engine=create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine)
        self.db=sessionmaker(bind=engine)()
        self.addCleanup(engine.dispose)
        self.addCleanup(self.db.close)
        self.owner=User(email="owner@example.invalid",password_hash="x",role="user")
        self.viewer=User(email="viewer@example.invalid",password_hash="x",role="user")
        self.db.add_all([self.owner,self.viewer]);self.db.flush()
        self.project=Project(owner_id=self.owner.id,name="Test")
        self.db.add(self.project);self.db.flush()
        self.db.add(ProjectMember(project_id=self.project.id,user_id=self.viewer.id,role="viewer"))
        self.snap={"repository":"demo/repo","issues":[{"number":7,"state":"open","title":"Test"},
                  {"number":8,"state":"closed","title":"Closed"}],"partial":{"projects":True}}
        self.link=GitHubRepoLink(project_id=self.project.id,repository_full_name="demo/repo",snapshot_json=encode_snapshot(self.snap))
        self.db.add(self.link);self.db.commit()

    def move(self,lane="testing",expected="backlog",number=7,repo="demo/repo",user=None):
        with patch.object(main,"require_user",return_value=user or self.owner), patch.object(main,"GitHubReader",side_effect=AssertionError("Remote write")):
            return main.github_board_move(None,self.project.id,{"number":number,"lane":lane,"expected":expected,"repository":repo},self.db)

    def test_move_persists_without_projects_or_task_copies(self):
        result=self.move()
        self.assertEqual(result.status_code,200)
        self.db.expire_all()
        self.assertEqual(workspace(self.link)["issues"][0]["lane"],"testing")
        self.assertEqual(self.db.scalar(select(func.count(Task.id))),0)
        upsert_snapshot(self.db,self.project.id,self.owner.id,dict(self.snap,overview_source=True))
        self.db.expire_all()
        self.assertEqual(workspace(self.link)["issues"][0]["lane"],"testing")
        self.assertEqual(self.move("release","testing").status_code,200)
        self.assertEqual(workspace(self.link)["issues"][0]["lane"],"release")

    def test_stale_move_and_wrong_repo_do_not_overwrite(self):
        self.assertEqual(self.move().status_code,200)
        self.assertEqual(self.move("working").status_code,409)
        self.assertEqual(self.move("working","testing",repo="other/repo").status_code,409)
        self.assertEqual(workspace(self.link)["issues"][0]["lane"],"testing")

    def test_closed_and_viewer_rejected(self):
        from fastapi import HTTPException
        self.assertEqual(self.move(number=8).status_code,409)
        with self.assertRaises(HTTPException) as ctx:
            self.move(user=self.viewer)
        self.assertEqual(ctx.exception.status_code,403)
        self.assertEqual(workspace(self.link)["issues"][0]["lane"],"backlog")

    def test_repo_change_does_not_transfer_states(self):
        self.move()
        upsert_snapshot(self.db,self.project.id,self.owner.id,dict(self.snap,repository="demo/other"))
        self.assertNotIn("local_kanban",decode_snapshot(self.link.snapshot_json))

if __name__=="__main__":
    unittest.main()
