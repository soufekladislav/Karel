"""Source search regression tests: do not call production GitHub."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from app.services.github_issue_search import live_search,cached_result,suggestions
from app.services.github_connector import GitHubSyncError

def item(number=999,repo="owner/repo",state="open"):
    return {"number":number,"state":state,"title":"Source-only result","body":"Older content",
            "repository_url":"https://api.github.com/repos/"+repo}

class Reader:
    def __init__(self,result):self.result=result;self.calls=[]
    def _request(self,method,path,**kw):
        self.calls.append((method,path,kw))
        return self.result

class SourceSearchTests(unittest.TestCase):
    def test_remote_issue_not_in_snapshot_is_returned(self):
        reader=Reader({"total_count":67,"items":[item()],"incomplete_results":False})
        result=live_search(reader,"owner/repo","owner","older content","open",2)
        self.assertEqual(result["items"][0]["number"],999)
        self.assertEqual(result["total"],67)
        self.assertTrue(result["more"])
        self.assertEqual(reader.calls[0][1],"/search/issues")
        self.assertEqual(reader.calls[0][2]["params"]["page"],2)
        self.assertEqual(reader.calls[0][2]["params"]["q"],'repo:owner/repo is:issue is:open in:title,body "older" "content"')
    def test_number_lookup(self):
        reader=Reader(item())
        result=live_search(reader,"owner/repo","owner","#999","all",1)
        self.assertEqual(result["total"],1)
        self.assertEqual(reader.calls[0][1],"/repos/owner/repo/issues/999")
    def test_unauthorized_scope_and_wrong_repo_result(self):
        reader=Reader({"total_count":1,"items":[item(repo="other/private")]})
        with self.assertRaises(GitHubSyncError):
            live_search(reader,"owner/repo","other","test","all",1)
        self.assertEqual(reader.calls,[])
        with self.assertRaises(GitHubSyncError):
            live_search(reader,"owner/repo","owner","test","all",1)
        reader.result={"total_count":1,"items":[dict(item(),pull_request={})]}
        with self.assertRaises(GitHubSyncError):
            live_search(reader,"owner/repo","owner","test","all",1)
    def test_partial_and_cache_fallback(self):
        reader=Reader({"total_count":2000,"items":[item()],"incomplete_results":True})
        result=live_search(reader,"owner/repo","owner","test","all",34)
        self.assertTrue(result["partial"])
        self.assertFalse(result["more"])
        board={"issues":[dict(item(1),title="Fix OAuth",body_excerpt="Login")],"fetched_at":"old"}
        result=cached_result(board,"OAuth","all",1,"API unavailable")
        self.assertEqual(result["source"],"cache")
        self.assertEqual(result["fetched_at"],"old")
        self.assertTrue(result["partial"])
        self.assertEqual(suggestions(board,3,"OAuth","all")["results"][0]["url"],"/projects/3?view=tasks&q=%231&state=all")

    def test_project_route_uses_live_source_and_checks_acl(self):
        from app import main
        from app.database import Base
        from app.models import User, Project, GitHubRepoLink
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from starlette.requests import Request
        engine=create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine)
        try:
            with sessionmaker(bind=engine)() as db:
                owner=User(email="one@example.invalid",password_hash="x",role="user")
                other=User(email="two@example.invalid",password_hash="x",role="user")
                db.add_all([owner,other]);db.flush()
                p=Project(owner_id=owner.id,name="Example")
                db.add(p);db.flush()
                db.add(GitHubRepoLink(project_id=p.id,repository_full_name="owner/repo",
                    snapshot_json=json.dumps({"repository":"owner/repo","issues":[]})))
                db.commit()
                req=Request({"type":"http","method":"GET","path":"/projects/"+str(p.id),
                    "query_string":b"view=tasks&q=source","headers":[],"scheme":"https",
                    "server":("example.invalid",443),"session":{"issue_search_csrf":"test"}})
                def context(request,user,**extra):
                    return dict(request=request,user=user,app_name="Karel",sidebar_projects=[p],
                                fresh_chat_pilot=False,fresh_chat_app_code="karel",**extra)
                with patch.object(main,"require_user",return_value=owner),patch.object(main,"ctx",side_effect=context),patch.object(main.GitHubReader,"_request",return_value={"total_count":1,"items":[item()]}):
                    response=main.project_view(req,p.id,view="tasks",db=db)
                    self.assertIn(b"Source-only result",response.body)
                    self.assertEqual(response.headers["Cache-Control"],"private, no-store")
                with patch.object(main,"require_user",return_value=other),patch.object(main.GitHubReader,"_request",side_effect=AssertionError("unauthorized source access")):
                    with self.assertRaises(main.HTTPException):
                        main.project_view(req,p.id,view="tasks",db=db)
        finally:engine.dispose()
