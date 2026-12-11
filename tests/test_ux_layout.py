"""Template/navigation contract checks for the initial six-screen Karel workspace."""
import unittest
from pathlib import Path

from jinja2 import Environment, FileSystemLoader


ROOT = Path(__file__).resolve().parents[1]


class WorkspaceUxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        env = Environment(loader=FileSystemLoader(str(ROOT / 'app' / 'templates')))
        env.filters['message_md'] = lambda value: value
        cls.templates = env

    def test_existing_templates_remain_parseable(self):
        for name in ('base.html', '_sidebar.html', 'project.html', 'dashboard.html',
                     'library.html', 'github.html', '_project_journey.html', 'settings.html', 'account.html', 'admin.html'):
            with self.subTest(template=name):
                self.templates.get_template(name)

    def test_exact_primary_project_screen_groups_are_present(self):
        menu = (ROOT / 'app' / 'templates' / '_sidebar.html').read_text(encoding='utf-8')
        for name in ('Nástěnka','Projekt','Úkoly','Testování a release'):
            self.assertIn(name,menu)
        self.assertIn("{% if nav_mode != 'github' %}",menu)
        self.assertIn('href="/settings"',menu)
        self.assertIn('href="/library"',menu)
        self.assertNotIn('Nástroje a nastavení',menu)

    def test_github_view_has_real_route_without_legacy_placeholder(self):
        page = (ROOT / 'app' / 'templates' / 'project.html').read_text(encoding='utf-8')
        github = (ROOT / 'app' / 'templates' / 'github.html').read_text(encoding='utf-8')
        main = (ROOT / 'app' / 'main.py').read_text(encoding='utf-8')
        self.assertIn("view == 'github'", page)
        self.assertNotIn('zatím není schválený ani nasazený', page)
        self.assertIn("/projects/{{ project.id }}/github", github)
        self.assertIn("@app.get('/projects/{project_id}/github'", main)
        self.assertIn("github_status=gh_status", main)
        self.assertIn("github_status.kind", github)

    def test_three_focus_surfaces_are_present(self):
        dashboard = (ROOT / 'app' / 'templates' / 'dashboard.html').read_text(encoding='utf-8')
        project = (ROOT / 'app' / 'templates' / 'project.html').read_text(encoding='utf-8')
        github = (ROOT / 'app' / 'templates' / 'github.html').read_text(encoding='utf-8')
        self.assertIn('karel-project-cards', dashboard)
        self.assertIn('item.goal_preview', dashboard)
        self.assertIn('item.next_step.label', dashboard)
        self.assertIn('karel-project-focus', project)
        self.assertIn('<summary>Souhrn a rozsah projektu</summary>', project)
        self.assertIn('<summary>Harmonogram projektu', project)
        self.assertIn('{% if pending_schedule %}open{% endif %}', project)
        self.assertIn('<summary>Další možnosti projektu</summary>', dashboard)
        self.assertIn('project_goal_preview', project)
        self.assertNotIn("<p>{{ project_spec.get('functional_goal')", project)
        self.assertIn('karel-github-connection', github)
        self.assertIn("('synced','error')", github)
        self.assertIn('karel-snapshot-disclaimer', github)

    def test_single_navigation_is_shared_on_desktop_and_mobile(self):
        base=(ROOT/'app'/'templates'/'base.html').read_text(encoding='utf-8')
        page=(ROOT/'app'/'templates'/'project.html').read_text(encoding='utf-8')
        github=(ROOT/'app'/'templates'/'github.html').read_text(encoding='utf-8')
        self.assertEqual(base.count("include '_sidebar.html'"),1)
        self.assertIn('aria-controls="karel-navigation"',base)
        self.assertNotIn('account-mobile-nav',base)
        for template in (page,github):
            self.assertNotIn("include '_sidebar.html'",template)
            self.assertNotIn("include '_project_mobile_nav.html'",template)
            self.assertNotIn('class="karel-workspace-tabs"',template)

    def test_same_footer_and_project_navigation_on_global_pages(self):
        from types import SimpleNamespace
        p=SimpleNamespace(id=2,name='Karel',status='active')
        u=SimpleNamespace(name='Owner',email='owner@example.invalid',role='user')
        menu=self.templates.get_template('_sidebar.html')
        for path,view,actual in (('/projects/2','tasks',p),('/library','',None),('/settings','',None),('/account','',None)):
            with self.subTest(path=path):
                rendered=menu.render(request=SimpleNamespace(url=SimpleNamespace(path=path)),
                    user=u,project=actual,view=view,sidebar_projects=[p],
                    navigation_project=p,navigation_project_mode='github')
                self.assertEqual(rendered.count('href="/library"'),1)
                self.assertEqual(rendered.count('href="/settings"'),1)
                self.assertEqual(rendered.count('href="/account"'),1)
                self.assertIn('Owner',rendered)
                self.assertIn('href="/projects/2?view=tasks"',rendered)
                self.assertNotIn('Další části projektu',rendered)
                self.assertNotIn('Admin konzole',rendered)
        root=menu.render(request=SimpleNamespace(url=SimpleNamespace(path='/')),
                         user=u,project=None,sidebar_projects=[p],navigation_project=None)
        self.assertNotIn('href="/projects/2?view=tasks"',root)
        self.assertIn('href="/library"',root)

    def test_github_import_is_user_facing_but_server_token_remains_restricted(self):
        repo_import = (ROOT / 'app' / 'templates' / 'github_import.html').read_text(encoding='utf-8')
        github = (ROOT / 'app' / 'templates' / 'github.html').read_text(encoding='utf-8')
        main = (ROOT / 'app' / 'main.py').read_text(encoding='utf-8')
        admin = (ROOT / 'app' / 'templates' / 'admin.html').read_text(encoding='utf-8')
        self.assertIn('action="/github/import"', repo_import)
        self.assertIn('name="map_{{ item.full_name }}"', repo_import)
        self.assertIn('href="/github/import"', github)
        self.assertIn("@app.get('/github/import'", main)
        self.assertIn("@app.post('/github/import')", main)
        self.assertIn("if not is_superadmin(u):", main)
        self.assertNotIn('href="/admin/github-import"', admin)

    def test_github_workspace_and_archive_are_distinct(self):
        page=(ROOT/'app'/'templates'/'project.html').read_text(encoding='utf-8')
        self.assertIn("include '_github_workspace.html'",page)
        self.assertIn('Archiv komunikace',page)
        self.assertNotIn('id="chatComposer"',page)

    def test_empty_project_and_library_have_guided_actions(self):
        project = (ROOT / 'app' / 'templates' / 'project.html').read_text(encoding='utf-8')
        library = (ROOT / 'app' / 'templates' / 'library.html').read_text(encoding='utf-8')
        settings = (ROOT / 'app' / 'templates' / 'settings.html').read_text(encoding='utf-8')
        self.assertIn("{% if not project_has_activity and project_mode == 'general' %}", project)
        self.assertIn('class="karel-project-empty-start"', project)
        self.assertIn('Projektové workflow · 7 etap', project)
        self.assertIn('karel-library-empty', library)
        self.assertIn('Přidat první položku', library)
        self.assertNotIn('<details class="fresh-detail" open><summary>Fresh Key', settings)

    def test_wordpress_and_github_have_distinct_workflows_in_ui(self):
        dashboard=(ROOT/'app'/'templates'/'dashboard.html').read_text(encoding='utf-8')
        project=(ROOT/'app'/'templates'/'project.html').read_text(encoding='utf-8')
        nav=(ROOT/'app'/'templates'/'_sidebar.html').read_text(encoding='utf-8')
        journey=(ROOT/'app'/'templates'/'_project_journey.html').read_text(encoding='utf-8')
        main=(ROOT/'app'/'main.py').read_text(encoding='utf-8')
        self.assertIn('Mám WordPress web', dashboard)
        self.assertIn('Vyvíjím aplikaci nebo web', dashboard)
        self.assertIn('name="project_mode_choice"', dashboard)
        self.assertIn('name="website_url"', dashboard)
        self.assertIn("view == 'website'", project)
        self.assertIn("www.freshcrackers.cz/produkt/fresh-core/", project)
        self.assertIn('Fresh Core', project)
        self.assertIn("include '_project_journey.html'", project)
        self.assertIn('Připravujeme', journey)
        self.assertIn('Můj WordPress', nav)
        self.assertIn("nav_mode=='wordpress'", nav)
        self.assertIn("@app.post('/projects/{project_id}/mode')", main)
        self.assertIn("@app.post('/projects/{project_id}/website-url')", main)

    def test_context_chat_is_central_only(self):
        base=(ROOT/'app'/'templates'/'base.html').read_text(encoding='utf-8')
        drawer=(ROOT/'app'/'templates'/'_fresh_chat_drawer.html').read_text(encoding='utf-8')
        script=(ROOT/'app'/'static'/'library'/'fresh-widgets'/'v1'/'widgets.js').read_text(encoding='utf-8')
        self.assertIn("include '_fresh_chat_drawer.html'",base)
        self.assertNotIn("include '_assistant_drawer.html'",base)
        self.assertIn('fresh-chat-connector.js',drawer)
        self.assertIn('data-grant-url="/fresh-chat/bootstrap"',drawer)
        self.assertIn('fw-chat-resize',script)
        self.assertIn('data-fw-feedback',base)
        self.assertIn('fresh-widgets/v1/widgets.js',base)

if __name__ == '__main__':
    unittest.main()
