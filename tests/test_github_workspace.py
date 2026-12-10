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
              {"number":1,"title":"Fix UI","state":"open","milestone_number":3,"milestone":"v2"},
              {"number":2,"title":"Unassigned","state":"open"},
              {"number":3,"title":"Closed","state":"closed"}],
              "projects_v2":[{"items":[{"repository":"owner/repo","number":1,"fields":{"Status":"In Progress"}},
                 {"repository":"different/repo","number":2,"fields":{"Status":"Done"}}]}],
              "milestones_available":True,"milestones":[{"number":3,"title":"v2","state":"open","due_on":"2026-12-20","open_issues":1,"closed_issues":0}],
              "releases_available":True,"releases":[{"id":4,"tag_name":"v1","name":"v1","published_at":"2026-11-20"}],
              "documentation_excerpts":[{"path":"README.md","excerpt":"Technical description"}]}
        self.link=SimpleNamespace(repository_full_name="owner/repo",snapshot_json=json.dumps(snap),last_error=None)
        self.board=workspace(self.link)
    def test_real_issue_and_milestone_mapping(self):
        self.assertEqual(self.board["open_count"],2)
        self.assertEqual(self.board["lanes"][2]["items"][0]["number"],1)
        self.assertEqual(self.board["lanes"][0]["items"][0]["number"],2)
        self.assertEqual(self.board["next_release"]["issues"][0]["number"],1)
        self.assertEqual(self.board["unassigned"][0]["number"],2)
    def test_missing_and_wrong_repository_are_not_reported_as_verified(self):
        self.assertFalse(workspace(None)["available"])
        self.link.repository_full_name="owner/other"
        self.assertFalse(workspace(self.link)["available"])
    def test_four_project_pages_render_actual_data(self):
        env=Environment(loader=FileSystemLoader(str(ROOT/"app"/"templates")),autoescape=select_autoescape(["html"]))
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
if __name__=="__main__":
    unittest.main()
