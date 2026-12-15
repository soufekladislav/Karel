"""Real catalogue search and account isolation regression tests."""
import json
import unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.database import Base
from app.models import User, LibraryItem
from app.services import library_catalog
from app import main

class LibraryCatalogTests(unittest.TestCase):
    def test_search_is_accent_insensitive_and_uses_structured_records(self):
        for q in ("vyhledavani","Fresh Search Filter","Ema","autocomplete"):
            with self.subTest(q=q):
                self.assertEqual(library_catalog.search_components(q)[0]["id"],"fresh-search-filter")
        self.assertEqual(library_catalog.search_components("neexistujici-komponenta"),[])
        self.assertIn("specification",library_catalog.context_catalog()[0])
        self.assertIn("github.com/search?",library_catalog.github_discovery_url("python ui"))

    def test_shared_standards_are_searchable_and_have_real_files(self):
        root=Path(__file__).resolve().parents[1]/"app"
        for query,ident in (("manifest","fresh-operational-manifest"),("párování","fresh-chat-host"),("Poppins","fresh-typography"),("formulář","fresh-form")):
            with self.subTest(query=query):
                item=next(c for c in library_catalog.search_components(query) if c["id"]==ident)
                self.assertTrue((root/item["spec"].lstrip("/")).is_file())
                for asset in item["assets"]:
                    self.assertTrue((root/asset["url"].lstrip("/")).is_file())
        admin=(root/"templates"/"admin.html").read_text(encoding="utf-8")
        base=(root/"templates"/"base.html").read_text(encoding="utf-8")
        typography=(root/"static"/"library"/"fresh-typography"/"v1"/"typography.css").read_text(encoding="utf-8")
        tokens=(root/"static"/"library"/"fresh-design"/"v1"/"tokens.css").read_text(encoding="utf-8")
        self.assertIn('href="https://aiengine.freshcrackers.cz/admin/diagnostics"',admin)
        self.assertIn("Lokální technický manifest Karla",admin)
        self.assertIn("/static/library/fresh-typography/v1/typography.css",base)
        self.assertIn("--fc-type-base:14px",tokens)
        self.assertIn("var(--fc-font-family)",typography)
        self.assertIn("--fc-type-meta:12px",tokens)

    def test_automation_standard_is_searchable_and_registered(self):
        item=next(c for c in library_catalog.search_components("automatizace soubeh") if c["id"]=="fresh-automation")
        self.assertEqual(item["version"],"1.0.0")
        root=Path(__file__).resolve().parents[1]/"app"
        spec=(root/item["spec"].lstrip("/")).read_text(encoding="utf-8")
        self.assertIn("100 úloh různých aplikací splatných v 07:00",spec)
        self.assertIn("Globální atomická rezervace kapacity",spec)
        self.assertTrue(any(c["id"]==item["id"] for c in library_catalog.context_catalog()))

    def test_incomplete_overlay_is_explicit_and_does_not_break_library(self):
        import tempfile
        from starlette.requests import Request
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with patch.object(library_catalog,"LIBRARY_ROOT",root),patch.object(library_catalog,"DEVELOPMENT_ROOT",root/"fresh-development/v1"):
                self.assertEqual(library_catalog.search_components(""),[])
                self.assertFalse(library_catalog.health()["ok"])
                self.assertIn("nedostupný",library_catalog.development_prompt())
                (root/"manifest.json").write_text("{broken",encoding="utf-8")
                self.assertEqual(library_catalog.context_catalog(),[])
                engine=create_engine("sqlite+pysqlite:///:memory:")
                Base.metadata.create_all(engine)
                try:
                    with sessionmaker(bind=engine)() as db:
                        user=User(email="library@example.invalid",password_hash="x")
                        db.add(user);db.flush()
                        db.add(LibraryItem(owner_id=user.id,title="Vlastní podklad",category="design"))
                        db.commit()
                        req=Request({"type":"http","method":"GET","path":"/library","query_string":b"","headers":[],"scheme":"https","server":("example.invalid",443),"session":{}})
                        with patch.object(main,"require_user",return_value=user),patch.object(main,"ctx",side_effect=lambda request,u,**kw:dict(request=request,user=u,app_name="Karel",**kw)):
                            response=main.library_page(req,db=db)
                        self.assertEqual(response.status_code,200)
                        self.assertIn("Neúplná instalace Fresh Library",response.body.decode())
                        self.assertIn("Vlastní podklad",response.body.decode())
                finally:engine.dispose()

    def test_suggestions_do_not_expose_other_accounts(self):
        engine=create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine)
        try:
            with sessionmaker(bind=engine)() as db:
                one=User(email="one@example.invalid",password_hash="x")
                two=User(email="two@example.invalid",password_hash="x")
                db.add_all([one,two]);db.flush()
                db.add_all([LibraryItem(owner_id=one.id,title="Search OWN",category="design"),
                            LibraryItem(owner_id=two.id,title="Search FOREIGN",category="design")])
                db.commit()
                req=SimpleNamespace(session={"library_search_csrf":"test-token"},headers={"X-CSRF-Token":"test-token"})
                with patch.object(main,"require_user",return_value=one):
                    response=main.library_suggest(req,{"q":"search"},db)
                    data=json.loads(response.body)
                    titles=[i["title"] for i in data["results"]]
                    self.assertIn("Fresh Search Filter",titles)
                    self.assertIn("Search OWN",titles)
                    self.assertNotIn("Search FOREIGN",titles)
                    req.headers={}
                    with self.assertRaises(main.HTTPException) as cm:
                        main.library_suggest(req,{"q":"search"},db)
                    self.assertEqual(cm.exception.status_code,403)
        finally:
            engine.dispose()

if __name__=="__main__":
    unittest.main()
