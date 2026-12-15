"""Actual rendering and projection checks for GitHub project screens."""
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from jinja2 import Environment, FileSystemLoader, select_autoescape
from app.services.github_workspace import workspace

ROOT=Path(__file__).resolve().parents[1]
class GitHubWorkspaceTests(unittest.TestCase):
    def setUp(self):
        snap={"repository":"owner/repo","source_commit_sha":"a"*40,"description":"Real repo",
              "fetched_at":"2026-12-10T00:00:00Z","issues":[
              {"number":1,"title":"Fix UI","state":"open","milestone_number":3,"milestone":"v2","labels":["karel:status:working"]},
              {"number":2,"title":"Unassigned","state":"open"},
              {"number":3,"title":"Closed","state":"closed"}],
              "local_kanban":{"1":"working"},
              "projects_v2":[{"items":[{"repository":"owner/repo","number":1,"fields":{"Status":"In Progress"}},
                 {"repository":"different/repo","number":2,"fields":{"Status":"Done"}}]}],
              "milestones_available":True,"milestones":[{"number":3,"title":"v2","state":"open","due_on":"2026-12-20","open_issues":1,"closed_issues":0}],
              "releases_available":True,"releases":[{"id":4,"tag_name":"v1","name":"v1","published_at":"2026-11-20"}],
              "documentation_excerpts":[{"path":"README.md","excerpt":"Technical description"}]}
        self.link=SimpleNamespace(repository_full_name="owner/repo",snapshot_json=json.dumps(snap),last_error=None)
        self.board=workspace(self.link)
    def test_manager_documents_are_selected_even_from_old_reference_index(self):
        snap=json.loads(self.link.snapshot_json)
        snap["documentation_paths"]=["README.md","docs/PROJECT_SCHEDULE.md","docs/PRODUCT_SPECIFICATION.md","docs/IMPLEMENTATION_PLAN.md","docs/ARCHITECTURE_AND_SYNCHRONIZATION.md"]
        self.link.snapshot_json=json.dumps(snap)
        board=workspace(self.link)
        self.assertEqual([d["path"] for d in board["docs"]],["docs/PRODUCT_SPECIFICATION.md","docs/IMPLEMENTATION_PLAN.md","docs/ARCHITECTURE_AND_SYNCHRONIZATION.md"])
        self.assertTrue(all(d["reference_only"] for d in board["docs"]))
        self.assertTrue(all("/blob/"+"a"*40 in d["url"] for d in board["docs"]))
        env=Environment(loader=FileSystemLoader([str(ROOT/"app"/"templates"),str(ROOT/"app"/"static")]),autoescape=select_autoescape(["html"]))
        from app.main import render_message_text
        env.filters["message_md"]=render_message_text
        html=env.get_template("_github_workspace.html").render(view="docs",project=SimpleNamespace(id=1,name="Example"),gh_workspace=board,project_spec={},can_edit=True)
        self.assertIn("Realizační plán",html)
        self.assertIn("Načíst celý dokument",html)
        self.assertLess(html.index("Schválené zadání"),html.index("Lokální návrhy"))

    def test_real_issue_and_milestone_mapping(self):
        self.assertEqual(self.board["open_count"],2)
        self.assertEqual(self.board["lanes"][2]["items"][0]["number"],1)
        self.assertEqual(self.board["lanes"][0]["items"][0]["number"],2)
        self.assertEqual(self.board["next_release"]["issues"][0]["number"],1)
        self.assertEqual(self.board["unassigned"][0]["number"],2)
        self.assertTrue(self.board["issues"][0]["movable"])
        self.assertTrue(self.board["issues"][1]["movable"])
        self.assertFalse(self.board["issues"][2]["movable"])
    def test_legacy_board_never_sets_local_workflow(self):
        snap=json.loads(self.link.snapshot_json)
        snap.pop("local_kanban")
        snap["issues"][0].pop("labels")
        snap["partial"]={"projects":True}
        self.link.snapshot_json=json.dumps(snap)
        board=workspace(self.link)
        self.assertEqual(board["issues"][0]["lane"],"backlog")
        self.assertTrue(board["issues"][0]["movable"])
        self.assertTrue(board["board_available"])
        self.assertFalse(board["partial"])

    def test_missing_and_wrong_repository_are_not_reported_as_verified(self):
        self.assertFalse(workspace(None)["available"])
        self.link.repository_full_name="owner/other"
        self.assertFalse(workspace(self.link)["available"])
    def test_four_project_pages_render_actual_data(self):
        env=Environment(loader=FileSystemLoader([str(ROOT/"app"/"templates"),str(ROOT/"app"/"static")]),autoescape=select_autoescape(["html"]))
        from app.main import render_message_text
        env.filters["message_md"]=render_message_text
        tpl=env.get_template("_github_workspace.html")
        for view, expected in (("development","v2"),("docs","Technical description"),("tasks","Fix UI"),("testing","2026-12-20")):
            with self.subTest(view=view):
                html=tpl.render(view=view,project=SimpleNamespace(id=1,name="Example"),gh_workspace=self.board,
                                project_spec={"business_goal":"Goal"},can_edit=True,pending_schedule=None)
                self.assertIn(expected,html)
                self.assertNotIn("chatComposer",html)
        html=tpl.render(view="testing",project=SimpleNamespace(id=1,name="Example"),gh_workspace=self.board,project_spec={},can_edit=True)
        self.assertIn("Neověřeno",html)
        self.assertIn("GitHub release není důkaz nasazení",html)
    def test_project_route_uses_real_template_without_legacy_initialization(self):
        from unittest.mock import patch
        from starlette.requests import Request
        from sqlalchemy import create_engine, select, func
        from sqlalchemy.orm import sessionmaker
        from app.database import Base
        from app.models import User, Project, GitHubRepoLink, Chat, ProjectStage
        from app import main
        engine=create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine)
        with sessionmaker(bind=engine)() as db:
            user=User(email="owner@example.invalid",password_hash="x",role="user")
            db.add(user); db.flush()
            project=Project(owner_id=user.id,name="Example")
            db.add(project); db.flush()
            db.add(GitHubRepoLink(project_id=project.id,repository_full_name=self.link.repository_full_name,
                                 snapshot_json=self.link.snapshot_json))
            db.commit()
            request=Request({"type":"http","method":"GET","path":"/projects/"+str(project.id),
                             "query_string":b"","headers":[],"scheme":"https","server":("example.invalid",443)})
            def context(request,user,**extra):
                return dict(request=request,user=user,app_name="Karel",sidebar_projects=[project],
                            fresh_chat_pilot=False,fresh_chat_app_code="karel",**extra)
            with patch.object(main,"require_user",return_value=user), patch.object(main,"ctx",side_effect=context), \
                 patch.object(main,"project_link_state",side_effect=AssertionError("legacy network call")):
                for view, expected in (("development","v2"),("docs","Technical description"),("tasks","Fix UI"),("testing","2026-12-20")):
                    with self.subTest(view=view):
                        response=main.project_view(request,project.id,view=view,db=db)
                        html=response.body.decode()
                        self.assertEqual(response.status_code,200)
                        self.assertIn(expected,html)
                        self.assertNotIn('class="karel-workspace-tabs"',html)
                        self.assertNotIn("Projektové workflow · 7 etap",html)
            self.assertEqual(db.scalar(select(func.count(Chat.id))),0)
            self.assertEqual(db.scalar(select(func.count(ProjectStage.id))),0)
        engine.dispose()

if __name__=="__main__":
    unittest.main()
