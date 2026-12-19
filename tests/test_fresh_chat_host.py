"""Central host pilot: only verified local project data may cross the boundary."""
import json
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models import User, Project, ProjectMember, Task, FreshChatHostSession, GitHubRepoLink, ProjectMemory, LibraryItem
from app.services import fresh_chat_host as host
from app import main


class FreshChatHostTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = sessionmaker(bind=self.engine)()
        self.owner = User(email="owner@example.invalid", password_hash="x", role="user")
        self.other = User(email="other@example.invalid", password_hash="x", role="user")
        self.db.add_all([self.owner, self.other]); self.db.flush()
        self.project = Project(owner_id=self.owner.id, name="Pilot")
        self.foreign = Project(owner_id=self.other.id, name="Foreign")
        self.db.add_all([self.project, self.foreign]); self.db.flush()
        self.db.add_all([
            Task(project_id=self.project.id, title="VISIBLE", status="todo"),
            Task(project_id=self.foreign.id, title="FOREIGN_SECRET", status="todo"),
        ])
        self.db.commit()
        self.flags = patch.multiple(host.settings, fresh_chat_enabled=True,
            fresh_chat_app_code="karel-stage", fresh_chat_secret="s" * 48,
            engine_api_key="engine-key-"+"x"*40,
            app_url="https://dev-karel.freshcrackers.cz",
            fresh_chat_user_ids=str(self.owner.id))
        self.flags.start()
        self.addCleanup(self.flags.stop)
        self.addCleanup(self.engine.dispose)
        self.addCleanup(self.db.close)

    def issue(self):
        return host.new_session(self.db, self.owner, self.project, "owner",
            "browser-group", "tasks", "a" * 32)

    def test_project_review_does_not_require_write_permission(self):
        self.owner.role='superadmin'
        self.db.add(GitHubRepoLink(project_id=self.project.id,repository_full_name='demo/Karel'))
        self.db.commit()
        req=SimpleNamespace(headers={'Authorization':'Bearer '+'s'*48})
        payload=dict(self.issue(),message='Udělej mi prosím revizi v Karlovi co máme a co nemáme hotové.')
        with patch.object(host.settings,'github_projects_write_enabled',False),patch(
                'app.services.issue_commands.run_review',return_value={'output':'OK'}) as review:
            self.assertEqual(main.fresh_chat_work(req,payload,self.db),{'output':'OK'})
            self.assertEqual(review.call_args.args[1:],(None,False))
            result=main.fresh_chat_work(req,dict(payload,message='Změň stav #40 na Ve vývoji'),self.db)
            self.assertIn('není povolen',result['output'])
            review.assert_called_once()

    def test_command_once_and_scoped(self):
        from uuid import uuid4
        self.owner.role='superadmin'
        link=GitHubRepoLink(project_id=self.project.id,repository_full_name='demo/Karel',
            snapshot_json=json.dumps({'repository':'demo/Karel','issues':[]}))
        self.db.add(link)
        self.db.commit()
        payload=dict(self.issue(),request_id=str(uuid4()),conversation_id=str(uuid4()))
        req=SimpleNamespace(headers={'Authorization':'Bearer '+'s'*48})
        row=dict(number=40,title='Oprava',body='Mobil',state='open')
        with patch.multiple(host.settings,github_projects_write_enabled=True,
                github_projects_write_token='testing',github_allowed_owners='demo'), patch(
                'app.services.issue_commands.GitHubReader') as cls:
            api=cls.return_value.__enter__.return_value
            api._request.side_effect=[row,row]
            plan=main.fresh_chat_work(req,dict(payload,message='Vytvoř úkol: Oprava\nMobil'),self.db)
            self.assertEqual(plan['work']['operation'],'github.create')
            api._request.assert_not_called()
            signed=dict(payload,approval_token=plan['approval_token'])
            wrong=dict(signed,conversation_id=str(uuid4()))
            self.assertNotIn('executed',main.fresh_chat_work(req,wrong,self.db))
            api._request.assert_not_called()
            self.assertTrue(main.fresh_chat_work(req,signed,self.db)['executed'])
            self.assertNotIn('executed',main.fresh_chat_work(req,signed,self.db))
            self.assertEqual(api._request.call_count,2)
            self.assertEqual(json.loads(link.snapshot_json)['issues'][0]['number'],40)

    def test_hash_and_read_scope(self):
        payload = self.issue()
        self.assertIsNone(self.db.get(FreshChatHostSession, payload["host_session_ref"]))
        out = host.authorize_context(self.db, payload, main.project_role)
        self.assertTrue(out["allowed"])
        self.assertEqual(out["billing_key_hash"],host.digest(host.settings.engine_api_key))
        self.assertNotIn(host.settings.engine_api_key,json.dumps(out))
        raw = json.dumps(out)
        self.assertIn("VISIBLE", raw)
        self.assertNotIn("FOREIGN_SECRET", raw)
        self.assertNotIn(payload["host_session_ref"], raw)
        self.assertNotIn("s" * 48, raw)

    def test_project_and_user_cannot_be_substituted(self):
        payload = self.issue()
        for key, value in (("project_id", str(self.foreign.id)),
            ("external_user_id", str(self.other.id)), ("app_code", "karel"),
            ("organization_id", "1"), ("module", "docs")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                host.authorize_context(self.db, dict(payload, **{key: value}), main.project_role)

    def test_revocation_and_expiry(self):
        payload = self.issue()
        row = self.db.get(FreshChatHostSession, host.digest(payload["host_session_ref"]))
        row.expires_at = datetime.utcnow() - timedelta(seconds=1)
        self.db.commit()
        with self.assertRaises(ValueError):
            host.authorize_context(self.db, payload, main.project_role)
        payload = self.issue()
        host.revoke(self.db, self.owner.id, "browser-group")
        with self.assertRaises(ValueError):
            host.authorize_context(self.db, payload, main.project_role)

    def test_changed_acl_invalidates_session(self):
        payload = self.issue()
        self.project.owner_id = self.other.id
        self.db.add(ProjectMember(project_id=self.project.id, user_id=self.owner.id, role="viewer"))
        self.db.commit()
        with self.assertRaises(ValueError):
            host.authorize_context(self.db, payload, main.project_role)

    def test_bearer_and_allowlist(self):
        self.assertTrue(host.enabled(self.owner))
        self.assertFalse(host.enabled(self.other))
        self.assertTrue(host.service_authorized({"Authorization": "Bearer " + "s" * 48}))
        self.assertFalse(host.service_authorized({"Authorization": "Bearer wrong"}))
        with patch.object(host.settings, "fresh_chat_enabled", False):
            self.assertFalse(host.enabled(self.owner))
            self.assertFalse(host.service_authorized({"Authorization": "Bearer " + "s" * 48}))

    def test_bootstrap_refuses_foreign_project_and_does_not_call_chat(self):
        request = SimpleNamespace(session={})
        with patch.object(main, "current_user", return_value=self.owner), \
             patch.object(host, "post_chat") as provider:
            response = main.fresh_chat_bootstrap(request, {"mode": "drawer",
                "nonce": "a" * 32, "context": {"project_id": str(self.foreign.id), "module": "tasks"}}, self.db)
        self.assertEqual(response.status_code, 403)
        provider.assert_not_called()

    def test_bootstrap_exposes_only_grant(self):
        request = SimpleNamespace(session={})
        with patch.object(main, "current_user", return_value=self.owner), \
             patch.object(host, "post_chat", return_value={"ok": True, "grant": "test-grant"}) as provider:
            response = main.fresh_chat_bootstrap(request, {"mode": "drawer",
                "nonce": "a" * 32, "context": {"project_id": str(self.project.id), "module": "tasks"}}, self.db)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.body), {"grant": "test-grant"})
        args = provider.call_args.args
        self.assertEqual(args[0], "/v1/embed/sessions")
        self.assertEqual(args[1]["external_user_id"], str(self.owner.id))

    def test_linked_project_callback_with_library_and_large_snapshot(self):
        self.db.add(ProjectMemory(project_id=self.project.id,kind="business_goal",
            title="Goal",content="Cíl "*1000,verified=True))
        self.db.add(GitHubRepoLink(project_id=self.project.id,repository_full_name="demo/Karel",
            snapshot_json=json.dumps({"repository":"demo/Karel","issues":[
                {"number":n,"title":"Úkol "*100,"state":"open"} for n in range(1,101)],
                "partial":{"issues":True,"projects":True}})))
        self.db.add_all([LibraryItem(owner_id=self.owner.id,title="Knihovna "*20) for _ in range(12)])
        self.db.commit()
        payload=self.issue()
        response=main.fresh_chat_context(SimpleNamespace(headers={"Authorization":"Bearer "+"s"*48}),payload,self.db)
        self.assertEqual(response.status_code,200)
        result=json.loads(response.body)
        self.assertTrue(result["allowed"])
        snap=result["scope_snapshot"]
        self.assertLessEqual(len(json.dumps(snap,ensure_ascii=False).encode()),16000)
        self.assertEqual(snap["open_tasks_count"],100)
        self.assertTrue(snap["github_snapshot_partial"])
        self.assertIn("reusable_components",snap)
        self.assertIn("REUSE FIRST",snap["development_standard"])

    def test_bootstrap_returns_safe_specific_failure_and_revokes_session(self):
        request=SimpleNamespace(session={})
        with patch.object(main,"current_user",return_value=self.owner), \
             patch.object(host,"post_chat",side_effect=host.ChatHostError("billing_changed")), \
             patch.object(main.integration_health,"record") as record:
            response=main.fresh_chat_bootstrap(request,{"mode":"drawer",
                "nonce":"a"*32,"context":{"project_id":str(self.project.id),"module":"tasks"}},self.db)
        self.assertEqual(response.status_code,503)
        self.assertEqual(json.loads(response.body)["code"],"billing_changed")
        self.assertEqual(record.call_args.args[1],"failed")
        self.assertEqual(self.db.query(FreshChatHostSession).count(),0)

    def test_remote_errors_are_exact_and_do_not_relay_unknown_content(self):
        self.assertEqual(host.remote_error("/v1/embed/sessions",403,"Provozní API klíč aplikace se změnil nebo není ověřený."),"billing_changed")
        self.assertEqual(host.remote_error("/v1/embed/sessions",503,"Pracovní kontext není dostupný."),"callback_unavailable")
        self.assertEqual(host.remote_error("/v1/embed/sessions",401,"secret unknown body"),"host_auth")
        self.assertEqual(host.remote_error("/v1/embed/sessions",503,"secret unknown body"),"remote_unavailable")
        self.assertEqual(host.activation_error(self.other),"user_not_enabled")
        with patch.object(host.settings,"fresh_chat_enabled",False):
            self.assertEqual(host.activation_error(self.owner),"disabled")

    def test_missing_session_table_is_specific_and_does_not_consume_pair_code(self):
        self.db.commit()
        FreshChatHostSession.__table__.drop(self.engine)
        self.assertEqual(host.session_schema_error(self.db),"session_schema_missing")
        with patch.object(host,"verify_engine_connector") as verify, patch.object(host,"post_chat") as remote:
            with self.assertRaises(host.ChatHostError) as ctx:
                host.pair_application(self.db,"p"*48)
            self.assertEqual(ctx.exception.code,"session_schema_missing")
            state,detail=host.probe_session(self.db,self.owner,self.project,"owner")
            self.assertEqual(state,"failed")
            self.assertEqual(detail,host.PAIR_ERRORS["session_schema_missing"])
            verify.assert_not_called()
            remote.assert_not_called()
            with patch.object(main,"current_user",return_value=self.owner):
                response=main.fresh_chat_bootstrap(SimpleNamespace(session={}),{"mode":"drawer",
                    "nonce":"a"*32,"context":{"project_id":str(self.project.id),"module":"tasks"}},self.db)
            self.assertEqual(json.loads(response.body)["code"],"session_schema_missing")

    def test_pair_checks_engine_before_consuming_code(self):
        with patch.object(host,"verify_engine_connector",side_effect=host.ChatHostError("engine_key_rejected")), patch.object(host,"post_chat") as remote:
            with self.assertRaises(host.ChatHostError) as ctx:
                host.pair_application(self.db,"p"*48)
            self.assertEqual(ctx.exception.code,"engine_key_rejected")
            remote.assert_not_called()
        with patch.object(host,"verify_engine_connector") as verify, patch.object(host,"post_chat",return_value={"ok":True}) as remote:
            self.assertTrue(host.pair_application(self.db,"p"*48)["ok"])
            verify.assert_called_once()
            self.assertEqual(remote.call_args.args[0],"/v1/embed/pair")

    def test_pairing_sends_existing_engine_key_server_side(self):
        with patch.object(host.httpx, "Client") as client:
            response=client.return_value.__enter__.return_value.stream.return_value.__enter__.return_value
            response.status_code=200
            response.iter_bytes.return_value=[b'{"ok":true}']
            host.post_chat("/v1/embed/pair", {"app_code":"karel-stage","pair_code":"p"*48})
            args=client.return_value.__enter__.return_value.stream.call_args
            self.assertEqual(args.kwargs["headers"]["X-Fresh-Engine-Key"],host.settings.engine_api_key)
            self.assertEqual(args.kwargs["headers"]["Authorization"],"Bearer "+"s"*48)

    def test_callback_requires_distinct_service_bearer(self):
        payload = self.issue()
        response = main.fresh_chat_context(SimpleNamespace(headers={}), payload, self.db)
        self.assertEqual(response.status_code, 403)
        response = main.fresh_chat_context(
            SimpleNamespace(headers={"Authorization": "Bearer " + "s" * 48}), payload, self.db)
        self.assertEqual(response.status_code, 200)


if __name__ == "__main__":
    unittest.main()
