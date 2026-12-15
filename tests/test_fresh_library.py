"""Canonical registry, source reuse and template rendering contracts."""
import json
import unittest
from pathlib import Path
from jinja2 import Environment,FileSystemLoader,select_autoescape
from app.services import library_catalog as lib

ROOT=Path(__file__).resolve().parents[1]
LIB=ROOT/"app/static/library"
class FreshLibraryTests(unittest.TestCase):
    def test_manifest_is_actual_registry_and_all_files_exist(self):
        manifest=json.loads((LIB/"manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(list(lib.BUILTIN_COMPONENTS),manifest["components"])
        self.assertEqual(manifest["components"][0]["id"],"fresh-development")
        ids={c["id"] for c in manifest["components"]}
        self.assertEqual(len(ids),len(manifest["components"]))
        for c in manifest["components"]:
            self.assertTrue(set(c["dependencies"])<=ids)
            self.assertEqual(set(c["files"]),{str(p.relative_to(LIB)) for p in (LIB/c["directory"]).rglob("*") if p.is_file()})
            for file in c["files"]:self.assertTrue((LIB/file).is_file())
            self.assertTrue((ROOT/"app"/c["spec"].lstrip("/")).is_file())
            for a in c["assets"]:self.assertTrue((ROOT/"app"/a["url"].lstrip("/")).is_file())
    def test_one_prompt_source_and_no_old_kanban_implementation(self):
        self.assertIn("REUSE FIRST",lib.development_prompt())
        self.assertIn("fresh-development/v1/prompt.txt",(ROOT/"AGENTS.md").read_text())
        self.assertIn("development_prompt()",(ROOT/"app/services/context_builder.py").read_text())
        self.assertIn("development_prompt()",(ROOT/"app/services/fresh_chat_host.py").read_text())
        view=(ROOT/"app/templates/_github_workspace.html").read_text()
        self.assertIn("fresh_kanban.render(",view)
        self.assertNotIn('class="dev-issue"',view)
        self.assertNotIn('id="dev-issue-dialog"',view)
        for file in ("app.css","workspace.css","library/fresh-typography/v1/typography.css"):
            css=(ROOT/"app/static"/file).read_text()
            self.assertNotIn(".dev-lane{",css)
            self.assertNotIn(".dev-issue-dialog{",css)
            self.assertNotRegex(css,r"font-family:\s*Poppins")
        adapter=(ROOT/"app/static/karel-kanban.js").read_text()
        self.assertIn("FreshKanban.mount",adapter)
        self.assertNotIn("dragstart",adapter)
        widget=(LIB/"fresh-kanban/v1/kanban.js").read_text()
        self.assertNotIn("/projects/",widget)
        self.assertNotIn("fetch(",widget)
        self.assertIn("transport.move",widget)
    def test_same_component_supports_different_number_of_columns(self):
        env=Environment(loader=FileSystemLoader([str(ROOT/"app/templates"),str(ROOT/"app/static")]),
            autoescape=select_autoescape(["html"]))
        template=env.from_string("{% import 'library/fresh-kanban/v1/kanban.html' as k %}{{ k.render(lanes,'demo',true,true,'CRM','Úkol') }}")
        lanes=[{"key":str(n),"label":str(n),"items":[]} for n in range(3)]
        lanes[0]["items"]=[dict(number=1,title="<script>bad()</script>",state="open",movable=True,milestone_key="",assignees=[],status_conflict=False)]
        html=template.render(lanes=lanes)
        self.assertEqual(html.count('class="dev-lane"'),3)
        self.assertIn("--fresh-kanban-lanes:3",html)
        self.assertIn("&lt;script&gt;",html)
        self.assertNotIn("<script>bad()",html)
        self.assertEqual(html.count('id="dev-issue-dialog"'),1)
        self.assertIn("Kanban CRM",html)
        self.assertNotIn("/projects/",html)
if __name__=="__main__":unittest.main()
