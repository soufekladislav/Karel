"""Canonical remote status, no local-only fallback."""
import copy
import unittest
from unittest.mock import patch
from urllib.parse import unquote
from sqlalchemy import create_engine,select,func
from sqlalchemy.orm import sessionmaker
from app.database import Base
from app.models import User,Project,ProjectMember,GitHubRepoLink,Task
from app.services.github_snapshot_store import upsert_snapshot
from app.services.github_snapshot_codec import decode_snapshot,encode_snapshot
from app.services.github_workspace import workspace
from app.services import github_status as status,github_legacy_status as legacy
from app.services.github_connector import GitHubSyncError,_issue
from app import main

class Remote:
    def __init__(self):
        self.row={"id":7,"number":7,"title":"Test","body":"","state":"open","labels":[{"name":"bug"}]}
        self.defs=set()
        self.calls=[]
        self.fail=False
    def _request(self,method,path,**kwargs):
        self.calls.append((method,path,kwargs))
        if self.fail:raise GitHubSyncError("offline")
        if path=="/repos/demo/repo":return {"id":22,"full_name":"demo/repo"}
        if path=="/repos/demo/repo/issues/7" and method=="GET":return copy.deepcopy(self.row)
        if path.startswith("/repos/demo/repo/labels/") and method=="GET":
            name=unquote(path.rsplit("/",1)[1])
            return {"name":name} if name in self.defs else None
        if path=="/repos/demo/repo/labels" and method=="POST":
            self.defs.add(kwargs["data"]["name"]);return kwargs["data"]
        if path=="/repos/demo/repo/issues/7/labels" and method=="POST":
            names={x["name"] for x in self.row["labels"]}
            names.update(kwargs["data"]["labels"])
            self.row["labels"]=[{"name":x} for x in sorted(names)];return self.row["labels"]
        if path.startswith("/repos/demo/repo/issues/7/labels/") and method=="DELETE":
            name=unquote(path.rsplit("/",1)[1])
            self.row["labels"]=[x for x in self.row["labels"] if x["name"]!=name];return None
        raise AssertionError((method,path))
    def __enter__(self):return self
    def __exit__(self,*_):pass

class GitHubKanbanTests(unittest.TestCase):
    def setUp(self):
        engine=create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine)
        self.db=sessionmaker(bind=engine)()
        self.addCleanup(engine.dispose)
        self.addCleanup(self.db.close)
        self.owner=User(email="owner@example.invalid",password_hash="x",role="superadmin")
        self.viewer=User(email="viewer@example.invalid",password_hash="x",role="user")
        self.db.add_all([self.owner,self.viewer]);self.db.flush()
        self.project=Project(owner_id=self.owner.id,name="Test")
        self.db.add(self.project);self.db.flush()
        self.db.add(ProjectMember(project_id=self.project.id,user_id=self.viewer.id,role="viewer"))
        self.remote=Remote()
        self.snap={"repository":"demo/repo","repository_id":22,"issues":[_issue(self.remote.row),
            {"number":8,"state":"closed","title":"Closed"}],"partial":{"projects":True},"local_kanban":{"7":"ready"}}
        self.link=GitHubRepoLink(project_id=self.project.id,repository_full_name="demo/repo",snapshot_json=encode_snapshot(self.snap))
        self.db.add(self.link);self.db.commit()
        self.flags=patch.multiple(main.settings,github_allowed_owners="demo",github_projects_write_token="test-token",
            github_projects_write_enabled=True)
        self.flags.start();self.addCleanup(self.flags.stop)

    def move(self,lane="testing",expected="backlog",number=7,repo="demo/repo",user=None):
        with patch.object(main,"require_user",return_value=user or self.owner),patch.object(main,"GitHubReader",return_value=self.remote),patch.object(main.integration_health,"record"):
            return main.github_board_move(None,self.project.id,{"number":number,"lane":lane,"expected":expected,"repository":repo},self.db)

    def test_real_http_reader_accepts_empty_delete_response(self):
        import httpx
        from app.services.github_connector import GitHubReader
        with httpx.Client(transport=httpx.MockTransport(lambda request:httpx.Response(204))) as client:
            self.assertIsNone(GitHubReader(token="test",client=client)._request("DELETE","/repos/demo/repo/issues/7/labels/old"))

    def test_dialog_reads_live_without_persisting_body_and_checks_repository(self):
        import json
        self.remote.row.update(body="**Živý detail** <script>alert(1)</script>",comments=0)
        self.remote.row["labels"].append({"name":"karel:status:testing"})
        before=self.link.snapshot_json
        with patch.object(main,"require_user",return_value=self.owner),patch.object(main,"GitHubReader",return_value=self.remote):
            response=main.github_board_issue(None,self.project.id,7,"demo/repo",self.db)
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.headers["cache-control"],"private, no-store")
            issue=json.loads(response.body)["issue"]
            self.assertEqual(issue["lane"],"testing")
            self.assertTrue(issue["can_edit"])
            self.assertIn("<strong>Živý detail</strong>",issue["body_html"])
            self.assertNotIn("<script>",issue["body_html"])
            self.assertEqual(issue["body"],self.remote.row["body"])
            self.assertEqual(issue["comments"],[])
            self.assertEqual(self.link.snapshot_json,before)
            calls=len(self.remote.calls)
            self.assertEqual(main.github_board_issue(None,self.project.id,7,"demo/other",self.db).status_code,409)
            self.assertEqual(len(self.remote.calls),calls)

    def test_dialog_reader_has_no_write_privilege(self):
        import json
        self.remote.row.update(body="GITHUB_TOKEN=ghp_abcdefghijklmnopqrstuvwxyz",comments=0)
        with patch.object(main,"require_user",return_value=self.viewer),patch.object(main,"GitHubReader",return_value=self.remote) as reader:
            issue=json.loads(main.github_board_issue(None,self.project.id,7,"demo/repo",self.db).body)["issue"]
            self.assertFalse(issue["can_move"])
            self.assertFalse(issue["can_edit"])
            self.assertEqual(issue["revision"],"")
            self.assertIn("[redacted]",issue["body"])
            reader.assert_called_once_with(token="")

    def test_move_writes_remote_preserves_bug_and_refresh_obeys_external_change(self):
        self.assertEqual(workspace(self.link)["issues"][0]["lane"],"backlog")
        self.assertEqual(self.move().status_code,200)
        self.assertEqual(status.managed(self.remote.row["labels"]),["karel:status:testing"])
        self.assertIn({"name":"bug"},self.remote.row["labels"])
        self.assertEqual(workspace(self.link)["issues"][0]["lane"],"testing")
        self.assertNotIn("local_kanban",decode_snapshot(self.link.snapshot_json))
        self.assertEqual(self.db.scalar(select(func.count(Task.id))),0)
        self.remote.row["labels"]=[{"name":"bug"},{"name":"karel:status:release"}]
        upsert_snapshot(self.db,self.project.id,self.owner.id,dict(self.snap,issues=[_issue(self.remote.row)],overview_source=True))
        self.assertEqual(workspace(self.link)["issues"][0]["lane"],"release")
        self.assertEqual(self.move("working","release").status_code,200)
        self.assertEqual(status.managed(self.remote.row["labels"]),["karel:status:working"])
        self.assertIn({"name":"bug"},self.remote.row["labels"])
        self.assertTrue(any(x[0]=="DELETE" for x in self.remote.calls))

    def test_fresh_media_legacy_status_can_move_without_losing_other_labels(self):
        self.remote.row["labels"].append({"name":"karel:status:in_progress"})
        upsert_snapshot(self.db,self.project.id,self.owner.id,dict(self.snap,issues=[_issue(self.remote.row)],overview_source=True))
        card=workspace(self.link)["issues"][0]
        self.assertEqual(card["lane"],"working")
        self.assertTrue(card["movable"])
        self.assertEqual(self.move("testing","working").status_code,200)
        self.assertEqual(status.managed(self.remote.row["labels"]),["karel:status:testing"])
        self.assertIn({"name":"bug"},self.remote.row["labels"])

    def test_legacy_with_second_status_or_unknown_remains_blocked(self):
        for labels in (["karel:status:in_progress","karel:status:ready"],["karel:status:other"]):
            self.assertEqual(status.projection({"state":"open","labels":labels}),("backlog",True))

    def test_stale_remote_status_does_not_write(self):
        self.remote.row["labels"].append({"name":"karel:status:ready"})
        self.assertEqual(self.move().status_code,409)
        self.assertFalse(any(x[0]!="GET" for x in self.remote.calls))
        self.assertEqual(workspace(self.link)["issues"][0]["lane"],"backlog")

    def test_offline_never_moves_locally(self):
        self.remote.fail=True
        self.assertEqual(self.move().status_code,409)
        self.assertEqual(workspace(self.link)["issues"][0]["lane"],"backlog")
        self.assertEqual(decode_snapshot(self.link.snapshot_json)["local_kanban"],{"7":"ready"})

    def test_closed_wrong_repo_and_viewer_rejected(self):
        from fastapi import HTTPException
        self.assertEqual(self.move(number=8).status_code,409)
        self.assertEqual(self.move(repo="other/repo").status_code,409)
        with self.assertRaises(HTTPException) as ctx:self.move(user=self.viewer)
        self.assertEqual(ctx.exception.status_code,403)
        self.assertFalse(self.remote.calls)

    def test_multiple_reserved_labels_are_conflict_and_not_truncated(self):
        self.remote.row["labels"]=[{"name":str(i)} for i in range(20)]+[{"name":"karel:status:ready"},{"name":"karel:status:testing"}]
        norm=_issue(self.remote.row)
        self.assertEqual(status.projection(norm),("backlog",True))
        self.assertEqual(self.move().status_code,409)
        self.assertFalse(any(x[0]!="GET" for x in self.remote.calls))

    def test_migration_preserves_existing_github_and_moves_only_unlabelled(self):
        plan=legacy.plan(self.db,self.remote,"demo")
        self.assertEqual(plan[0]["decision"],"write")
        self.assertEqual(legacy.apply(self.db,self.remote,"demo",plan)["written"],1)
        self.assertEqual(status.managed(self.remote.row["labels"]),["karel:status:ready"])
        self.assertEqual(workspace(self.link)["issues"][0]["lane"],"ready")
        self.assertNotIn("local_kanban",decode_snapshot(self.link.snapshot_json))

    def test_migration_conflicting_github_wins(self):
        self.remote.row["labels"].append({"name":"karel:status:testing"})
        plan=legacy.plan(self.db,self.remote,"demo")
        self.assertEqual(plan[0]["decision"],"conflict")
        self.assertEqual(legacy.apply(self.db,self.remote,"demo",plan)["skipped"],1)
        self.assertFalse(any(x[0]!="GET" for x in self.remote.calls))
        self.assertIn("local_kanban",decode_snapshot(self.link.snapshot_json))

    def test_migration_already_matching_clears_legacy_without_remote_write(self):
        self.remote.row["labels"].append({"name":"karel:status:ready"})
        plan=legacy.plan(self.db,self.remote,"demo")
        self.assertEqual(plan[0]["decision"],"already")
        self.assertEqual(legacy.apply(self.db,self.remote,"demo",plan)["cleared"],1)
        self.assertFalse(any(x[0]!="GET" for x in self.remote.calls))

    def test_repo_change_does_not_transfer_legacy_states(self):
        upsert_snapshot(self.db,self.project.id,self.owner.id,dict(self.snap,repository="demo/other"))
        self.assertNotIn("local_kanban",decode_snapshot(self.link.snapshot_json))

if __name__=="__main__":unittest.main()
