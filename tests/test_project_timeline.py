"""Regression tests for dated milestone Pipeline and truthful approval state."""
import json
import unittest
from unittest.mock import patch
from datetime import date
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models import Project, ProjectMemory, User
from app.services.project_timeline import (
    DRAFT_PATH, parse_checked_in_schedule, normalize_milestones,
    timeline_view, load_project_timeline,
)


LEGACY_PATH=Path(__file__).resolve().parent/"fixtures"/"project_schedule_2026-11-20.md"

class ProjectTimelineTests(unittest.TestCase):
    def setUp(self):
        legacy=patch('app.services.project_timeline.DRAFT_PATH',LEGACY_PATH)
        legacy.start();self.addCleanup(legacy.stop)
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = sessionmaker(bind=self.engine)()
        user = User(email="test@example.cz", password_hash="hash", role="superadmin")
        self.db.add(user)
        self.db.flush()
        self.project = Project(owner_id=user.id, name="Karel")
        self.other = Project(owner_id=user.id, name="Jiná aplikace")
        self.db.add_all((self.project, self.other))
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_real_schedule_document_has_seven_dated_milestones(self):
        self.assertTrue(LEGACY_PATH.is_file())
        rows = normalize_milestones(
            parse_checked_in_schedule(LEGACY_PATH.read_text(encoding="utf-8"))
        )
        self.assertEqual([row["id"] for row in rows],
                         ["M0", "M1", "M2", "M3", "M4", "M5", "M6"])
        self.assertEqual(rows[0]["due_date"], "2026-11-25")
        self.assertEqual(rows[-1]["due_date"], "2027-01-29")
        self.assertIn(20, rows[2]["issue_numbers"])
        self.assertIn("M3", rows[4]["dependencies"])

    def test_current_plan_does_not_revive_superseded_dates(self):
        with patch("app.services.project_timeline.DRAFT_PATH",DRAFT_PATH):
            actual=load_project_timeline(self.db,self.project,is_admin=True,linked_repo="soufekladislav/Karel")
        self.assertEqual(actual["items"],[])
        self.assertFalse(actual["approved"])

    def test_draft_is_never_reported_overdue_even_after_deadline(self):
        snapshot = load_project_timeline(
            self.db, self.project, is_admin=True, linked_repo="soufekladislav/Karel"
        )
        self.assertFalse(snapshot["approved"])
        self.assertEqual(snapshot["source"], "checked_in_draft")
        later = timeline_view(snapshot["items"], approved=False,
                              today=date(2027, 2, 10))
        self.assertEqual(later["overdue"], 0)
        self.assertTrue(all(x["view_status"] == "planned" for x in later["items"]))

    def test_draft_is_not_leaked_to_unrelated_projects_or_users(self):
        self.assertFalse(load_project_timeline(
            self.db, self.other, is_admin=True)["items"])
        self.assertFalse(load_project_timeline(
            self.db, self.project, is_admin=False)["items"])
        self.assertFalse(load_project_timeline(
            self.db, self.project, is_admin=True,
            linked_repo="other-person/OtherProject")["items"])

    def test_approved_plan_overrides_checked_in_document(self):
        payload = {"version": 1, "milestones": [{
            "id": "M9", "title": "Nový schválený milník",
            "start_date": "2026-12-01", "due_date": "2026-12-04",
            "acceptance": "Uživatelsky ověřeno", "dependencies": "",
            "issue_numbers": [12], "status": "planned"
        }]}
        self.db.add(ProjectMemory(
            project_id=self.project.id, kind="project_schedule",
            title="Schválený harmonogram",
            content=json.dumps(payload), verified=True,
        ))
        self.db.commit()
        snapshot = load_project_timeline(self.db, self.project, is_admin=True)
        self.assertTrue(snapshot["approved"])
        self.assertEqual(snapshot["source"], "approved")
        self.assertEqual(len(snapshot["items"]), 1)
        self.assertEqual(snapshot["items"][0]["id"], "M9")
        later = timeline_view(snapshot["items"], approved=True,
                              today=date(2026, 12, 5))
        self.assertEqual(later["overdue"], 1)

    def test_invalid_approved_dates_do_not_render_false_timeline(self):
        self.db.add(ProjectMemory(
            project_id=self.other.id, kind="project_schedule",
            title="Nesprávný harmonogram",
            content='{"milestones":[{"id":"M1","title":"x","start_date":"2026-12-08","due_date":"2026-12-02"}]}',
            verified=True,
        ))
        self.db.commit()
        result = load_project_timeline(self.db, self.other, is_admin=False)
        self.assertEqual(result["items"], [])
        self.assertFalse(result["approved"])

    def test_actual_jinja_pipeline_fragment_renders_draft_and_approved(self):
        # This is the regression that the previous static assertion missed.
        # Jinja resolves a dict's .items as the method, not the "items" key.
        from jinja2 import Environment, FileSystemLoader, select_autoescape
        template_dir = Path(__file__).resolve().parents[1] / "app" / "templates"
        template = Environment(
            loader=FileSystemLoader(str(template_dir)),
            autoescape=select_autoescape(["html"]),
        ).get_template("_project_timeline.html")
        draft = load_project_timeline(
            self.db, self.project, is_admin=True,
            linked_repo="soufekladislav/Karel")
        html = template.render(project=self.project, project_timeline=draft)
        self.assertIn("Harmonogram projektu", html)
        self.assertIn("Návrh – čeká na schválení", html)
        self.assertIn("M0", html)
        self.assertIn("29.01.2027", html)
        self.assertIn("Issue #20", html)
        # A different project can have an empty timeline without an exception.
        empty = load_project_timeline(self.db, self.other, is_admin=True)
        empty_html = template.render(project=self.other, project_timeline=empty)
        self.assertIn("Časovou osu teprve připravíme", empty_html)
        # Approved plans must render too, not just the local Karel draft.
        self.db.add(ProjectMemory(
            project_id=self.other.id, kind="project_schedule",
            title="Schválený harmonogram", verified=True,
            content=json.dumps({"milestones": [{
                "id": "M1", "title": "Akceptace uživatelem",
                "start_date": "2026-11-23", "due_date": "2026-11-25",
                "acceptance": "Funkční stránka Pipeline", "dependencies": "",
                "issue_numbers": [], "status": "planned",
            }]}),
        ))
        self.db.commit()
        approved = load_project_timeline(self.db, self.other, is_admin=True)
        approved_html = template.render(
            project=self.other, project_timeline=approved)
        self.assertIn("Schválený plán", approved_html)
        self.assertIn("Akceptace uživatelem", approved_html)

    def test_frontend_contains_timeline_in_pipeline_not_a_new_page(self):
        template = (Path(__file__).resolve().parents[1] /
                    "app" / "templates" / "project.html").read_text(encoding="utf-8")
        fragment = (Path(__file__).resolve().parents[1] /
                    "app" / "templates" / "_project_timeline.html").read_text(
                        encoding="utf-8")
        self.assertIn("{% include '_project_timeline.html' %}", template)
        self.assertIn("Harmonogram projektu", fragment)
        self.assertIn("Návrh – čeká na schválení", fragment)
        self.assertIn("item.date_label", fragment)
        self.assertIn("project_timeline['items']", fragment)
        self.assertNotIn("project_timeline.items", fragment)
        self.assertIn("project_timeline.approved", fragment)


if __name__ == "__main__":
    unittest.main()
