"""Browser acceptance of shared layout against a real local Karel ASGI app.

No production credentials, no external API calls. Synthetic project data only.
Run: pip install playwright; python -m playwright install chromium;
     python scripts/check-workspace-browser.py
"""
import os
import sys
import json
import copy
from urllib.parse import unquote
import tempfile
import threading
import time
from pathlib import Path
from datetime import datetime
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

def main():
    with tempfile.TemporaryDirectory() as tmp:
        origin="http://127.0.0.1:8765"
        os.environ.update(APP_URL=origin,KAREL_ENV="development",SESSION_HTTPS_ONLY="false",
            APP_SECRET="browser-acceptance-test-only-0123456789",DATABASE_URL="sqlite:///"+tmp+"/test.db",
            ADMIN_EMAIL="qa@example.invalid",ADMIN_PASSWORD="test-only-password",ADMIN_NAME="QA Admin",
            SUPERADMIN_EMAIL="qa@example.invalid",KAREL_FRESH_CHAT_ENABLED="false",GITHUB_ALLOWED_OWNERS="soufekladislav",
            GITHUB_READ_TOKEN="test-read",GITHUB_PROJECTS_WRITE_TOKEN="test-write",GITHUB_PROJECTS_WRITE_ENABLED="true",FRESH_AI_ENGINE_API_KEY="")
        from app.main import app
        from app import main as app_main
        from app.services.github_connector import _issue
        from app.database import SessionLocal
        from app.models import User,Project,ProjectMemory,GitHubRepoLink,Task
        from sqlalchemy import select
        import uvicorn
        from playwright.sync_api import sync_playwright
        with SessionLocal() as db:
            user=db.scalar(select(User).where(User.email=="qa@example.invalid"))
            p=Project(owner_id=user.id,name="Karel QA",description="Test rozložení")
            wp=Project(owner_id=user.id,name="WordPress QA")
            general=Project(owner_id=user.id,name="Obecný projekt QA")
            db.add_all([p,wp,general]);db.flush()
            ids=[p.id,wp.id,general.id]
            for project,kind in ((p,"Vývoj aplikace / GitHub"),(wp,"WordPress / WooCommerce"),(general,"Jiný digitální projekt")):
                db.add(ProjectMemory(project_id=project.id,kind="project_type",title="Typ",content=kind))
            db.add(ProjectMemory(project_id=p.id,kind="business_goal",title="Cíl",content="Ověření jednotného rozhraní."))
            db.add(GitHubRepoLink(project_id=p.id,repository_full_name="soufekladislav/Karel",
                last_synced_at=datetime.utcnow(),snapshot_json=json.dumps({
                    "repository":"soufekladislav/Karel","description":"Testovací repozitář",
                    "source_commit_sha":"a"*40,"fetched_at":"2026-01-01T10:00:00Z",
                    "counts":{"open_issues":20,"issues_loaded":20,"prs_loaded":0,"projects_loaded":0,"workflow_runs":0},
                    "pull_requests":[],"projects_v2":[],"workflow_runs":[],"milestones":[],"releases":[],
                    "issues":[{"number":n,"title":"Testovací úkol "+str(n),"state":"open",
                    "body_excerpt":"Podrobnosti testu"} for n in range(1,21)],
                    "documentation_excerpts":[{"path":"README.md","excerpt":"# Technický popis\n\n"+("Dlouhý dokument pro test scrollování.\n\n"*70)}],
                    "partial":{"projects":True},"projects_v2_status":"unavailable"})))
            source_snapshot=json.loads(next(x.snapshot_json for x in db.new if isinstance(x,GitHubRepoLink)))
            db.add(Task(project_id=general.id,title="Testovací úkol",status="todo"))
            db.commit()
        # Simulated GitHub independent of DB, used by the real write/read-back route.
        remote={n:{"number":n,"title":"Testovací úkol "+str(n),"state":"open","body":"Podrobnosti testu","labels":[],"comments":1,"updated_at":"2026-12-15T10:00:00Z"} for n in range(1,21)}
        remote[20]["state"]="closed"
        source_snapshot["issues"][-1]["state"]="closed"
        definitions=set()
        dispatched=[]
        from app.services import issue_commands,live_review
        live_review.runtime=lambda url,service: "2.0.60"

        class FakeGitHub:
            def __init__(self,**_):pass
            def __enter__(self):return self
            def __exit__(self,*_):pass
            def snapshot(self,*_,**__):return dict(copy.deepcopy(source_snapshot),issues=[_issue(x) for x in remote.values()])
            def pages(self,path,**kw):
                return list(remote.values()) if path.endswith('/issues') else []
            def _request(self,method,path,**kwargs):
                if path.endswith('/commits/main'):return {"sha":"a"*40}
                if path.count('/')==3:return {"full_name":path[7:],"default_branch":"main"}
                if path.endswith('/runs'):return {"workflow_runs":[]}
                if '/contents/' in path:return None
                if path.endswith('/dispatches') and method=="POST":
                    dispatched.append(kwargs["data"]["inputs"]["issue"])
                    return None
                if path.startswith("/repos/soufekladislav/Karel/labels/") and method=="GET":
                    name=unquote(path.rsplit("/",1)[1]);return {"name":name} if name in definitions else None
                if path=="/repos/soufekladislav/Karel/labels" and method=="POST":
                    definitions.add(kwargs["data"]["name"]);return kwargs["data"]
                if path.startswith("/repos/soufekladislav/Karel/issues/"):
                    parts=path.split("/");row=remote[int(parts[5])]
                    if len(parts)==6 and method=="GET":return copy.deepcopy(row)
                    if len(parts)==6 and method=="PATCH":
                        row.update(kwargs["data"]);return copy.deepcopy(row)
                    if len(parts)==7 and parts[6]=="comments" and method=="GET":
                        return [{"user":{"login":"qa"},"created_at":"2026-12-15T10:00:00Z","body":"Komentář ze zdroje"}]
                    if method=="POST" and parts[6]=="labels":
                        labels={x["name"] for x in row["labels"]};labels.update(kwargs["data"]["labels"]);row["labels"]=[{"name":x} for x in sorted(labels)];return row["labels"]
                    if method=="DELETE" and parts[6]=="labels":
                        name=unquote(parts[7]);row["labels"]=[x for x in row["labels"] if x["name"]!=name];return None
                raise AssertionError((method,path))
        app_main.GitHubReader=FakeGitHub
        issue_commands.GitHubReader=FakeGitHub
        server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=8765,log_level="warning"))
        thread=threading.Thread(target=server.run,daemon=True);thread.start()
        try:
            for _ in range(100):
                try:
                    with urllib.request.urlopen(origin+"/healthz",timeout=1) as res:
                        if res.status==200:break
                except OSError:time.sleep(.1)
            else:raise RuntimeError("Local app did not start")
            errors=[]
            output=ROOT/"qa-artifacts";output.mkdir(exist_ok=True)
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=os.getenv("KAREL_BROWSER") or None)
                for w,h in ((1440,900),(375,812)):
                    context=browser.new_context(viewport={"width":w,"height":h},device_scale_factor=1)
                    context.route("**/*",lambda route:route.continue_() if route.request.url.startswith(origin+"/") else route.abort())
                    page=context.new_page()
                    page_errors=[]
                    page.on("pageerror",lambda exc:page_errors.append(str(exc)))
                    page.goto(origin+"/login",wait_until="domcontentloaded")
                    page.locator("input[name=email]").fill("qa@example.invalid")
                    page.locator("input[name=password]").fill("test-only-password")
                    page.locator(".fresh-secret-toggle").click()
                    assert page.locator("input[name=password]").get_attribute("type")=="text"
                    page.locator(".fresh-secret-toggle").click()
                    assert page.locator("input[name=password]").get_attribute("type")=="password"
                    page.locator("button[type=submit]").first.click()
                    page.wait_for_url(origin+"/")
                    routes=[("portfolio","/"),("library","/library"),("settings","/settings"),
                            ("account","/account"),("admin","/admin"),("import","/github/import")]
                    routes += [("github-"+v,f"/projects/{ids[0]}?view={v}") for v in
                               ("development","docs","tasks","staging","testing","releases","manage","settings","files","history","components","outputs","chat")]
                    routes += [("github-source",f"/projects/{ids[0]}/github")]
                    routes += [("wp-"+v,f"/projects/{ids[1]}?view={v}") for v in ("development","docs","tasks","website","staging","testing","manage")]
                    routes += [("general-"+v,f"/projects/{ids[2]}?view={v}") for v in ("development","docs","tasks","staging","testing")]
                    for label,path in routes:
                        try:
                            page_errors.clear()
                            response=page.goto(origin+path,wait_until="domcontentloaded")
                            assert response and response.status==200, "HTTP "+str(response.status if response else "none")
                            page.wait_for_load_state("networkidle")
                            assert page.locator("#karel-navigation").count()==1,"Duplicate/missing shared navigation"
                            assert page.locator("main.page").count()==1,"Missing page"
                            metrics=page.evaluate("""() => ({
                              width:document.documentElement.clientWidth,
                              scrollWidth:document.documentElement.scrollWidth,
                              content:[...document.querySelectorAll('main.page,.project-app,.project-content,.content-view')].map(e=>[e.className,getComputedStyle(e).overflowY]),
                              side:document.querySelector('#karel-navigation').getBoundingClientRect().width
                            })""")
                            assert metrics["scrollWidth"]<=metrics["width"]+2, "Horizontal overflow "+str(metrics)
                            assert all(v=="visible" for _,v in metrics["content"]), "Nested scroll "+str(metrics)
                            assert not page_errors, "Browser JS error "+str(page_errors)
                            assert page.locator("[data-fw-chat]").count()==1,"Duplicate/missing shared chat"
                            assert page.locator("[data-fw-feedback]").count()==1,"Duplicate/missing global feedback"
                            if label=="github-docs":
                                docs=page.locator(".dev-panel").filter(has=page.get_by_role("heading",name="Schválené zadání a realizační plán · GitHub",exact=True))
                                docs.locator("details summary").first.click()
                                assert docs.locator(".dev-document").first.is_visible()
                                assert page.get_by_text("Lokální návrhy a dřívější projektové údaje Karla",exact=True).is_visible()
                                page.evaluate("window.scrollTo(0,document.documentElement.scrollHeight)")
                                assert page.evaluate("window.scrollY")>0,"Document does not scroll"
                                assert page.locator(".dev-document h3").count()>0,"Markdown headings not rendered"
                                page.screenshot(path=str(output/f"{w}-docs.png"))
                            if label=="library":
                                assert "REUSE FIRST" in page.locator("#fresh-development-prompt").input_value()
                                assert page.locator("[data-fresh-copy=fresh-development-prompt]").is_visible()
                                assert page.locator("#component-fresh-kanban").count()==1
                                assert page.locator("#component-fresh-dialog").count()==1
                                page.evaluate("document.documentElement.style.setProperty('--fc-font-family','monospace')")
                                assert page.locator("body").evaluate("(e)=>getComputedStyle(e).fontFamily")=="monospace"
                                assert page.locator("[data-fresh-copy=fresh-development-prompt]").evaluate("(e)=>getComputedStyle(e).fontFamily")=="monospace"
                                page.evaluate("document.documentElement.style.removeProperty('--fc-font-family')")
                            if label=="github-tasks":
                                assert page.locator("[data-fresh-kanban]").count()==1
                                assert page.locator("script[src*='fresh-kanban/v1/kanban.js']").count()==1
                                assert page.locator("script[src*='fresh-dialog/v1/dialog.js']").count()==1
                                assert page.locator("input[type=search][name=q]").bounding_box()["width"]>=120,"Collapsed search input"
                                assert page.locator(".dev-lane").count()==6,"Missing sixth lane"
                                assert page.locator(".dev-lane[data-lane=done] h3").inner_text().startswith("Hotovo")
                                board=page.locator("#dev-kanban")
                                if w==1440:
                                    assert board.evaluate("(e)=>e.scrollWidth<=e.clientWidth+2"),"Six desktop lanes not visible"
                                else:
                                    page.locator("#dev-lane-jump").select_option("done")
                                    page.wait_for_function("()=>document.getElementById('dev-kanban').scrollLeft>0")
                                    page.locator("#dev-lane-jump").select_option("backlog")
                                card=page.locator('.dev-issue[data-number="1"]')
                                source=card.locator("xpath=ancestor::section[contains(@class,'dev-lane')]")
                                assert card.get_attribute("draggable")=="true"
                                assert card.locator("details").count()==0,"Expanded card markup returned"
                                target="testing" if source.get_attribute("data-lane")!="testing" else "release"
                                if w==1440:
                                    dest=page.locator('.dev-lane[data-lane="'+target+'"] h3')
                                    held=[]
                                    page.route("**/github/board/move",lambda route:held.append(route))
                                    with page.expect_request("**/github/board/move"):
                                        card.drag_to(dest)
                                    card.locator(".dev-saving").wait_for(state="visible")
                                    assert source.get_attribute("data-lane")==target
                                    assert card.get_attribute("draggable")=="false"
                                    assert page.locator("#dev-sync").is_disabled()
                                    assert page.locator('.dev-issue[data-number="2"]').get_attribute("draggable")=="true"
                                    assert not card.evaluate("e=>e.dispatchEvent(new DragEvent('dragstart',{bubbles:true,cancelable:true,dataTransfer:new DataTransfer()}))")
                                    assert len(held)==1 and held[0].request.post_data_json["expected"]=="backlog"
                                    held[0].fulfill(status=409,json={"ok":False,"error":"Změna stavu."})
                                    card.locator(".dev-move-error").wait_for(state="visible")
                                    assert source.get_attribute("data-lane")=="backlog"
                                    assert page.locator("#dev-sync").is_enabled()
                                    page.unroute("**/github/board/move")
                                    card.drag_to(dest)
                                    card.locator(".dev-saving").wait_for(state="detached")
                                    assert not card.locator(".dev-move-error").count()
                                else:
                                    card.locator(".dev-open-issue").click()
                                    page.locator("#dev-dialog-data").wait_for(state="visible")
                                    assert page.locator("#dev-dialog-body").inner_text().strip()==remote[1]["body"]
                                    page.locator("#dev-dialog-move .dev-move").select_option(target)
                                    page.locator("#dev-dialog-move button").click()
                                    page.wait_for_function("()=>document.getElementById('dev-dialog-message').textContent.includes('potvrdil přesun')")
                                    page.locator(".dev-dialog-header .dev-dialog-close").click()
                                page.wait_for_function("(target)=>document.querySelector('.dev-issue[data-number=\"1\"]').closest('.dev-lane').dataset.lane===target",arg=target)
                                assert remote[1]["labels"]==[{"name":"karel:status:"+target}],"Remote status not updated"
                                # Dialog always reads the current source, not a stale board excerpt.
                                remote[1]["body"]="**Živý detail**\n\n- aktuální zadání"
                                card.locator(".dev-open-issue").click()
                                page.locator("#dev-dialog-data").wait_for(state="visible")
                                assert page.locator("#dev-issue-dialog").is_visible()
                                assert "Živý detail" in page.locator("#dev-dialog-body strong").inner_text()
                                assert "Komentář ze zdroje" in page.locator("#dev-dialog-comments").inner_text()
                                assert page.locator("#dev-dialog-lane").inner_text()==("K testování" if target=="testing" else "K nasazení")
                                page.locator("#dev-dialog-edit-toggle").click()
                                page.locator("#dev-dialog-edit input[name=title]").fill("Aktualizovaný úkol 1")
                                page.locator("#dev-dialog-edit textarea").fill("Uloženo z dialogu")
                                page.locator("#dev-dialog-edit button[type=submit]").click()
                                page.wait_for_function("()=>document.getElementById('dev-dialog-message').textContent.includes('potvrdil uložení')")
                                assert remote[1]["title"]=="Aktualizovaný úkol 1" and remote[1]["body"]=="Uloženo z dialogu"
                                assert "Aktualizovaný úkol 1" in card.inner_text()
                                page.locator(".dev-dialog-header .dev-dialog-close").click()
                                assert not page.locator("#dev-issue-dialog").is_visible()
                                page.wait_for_function("()=>document.getElementById('dev-dialog-body').textContent===''")
                                page.reload(wait_until="domcontentloaded")
                                page.wait_for_function("(target)=>document.querySelector('.dev-issue[data-number=\"1\"]').closest('.dev-lane').dataset.lane===target",arg=target)
                                page.wait_for_load_state("networkidle")
                                # External writer changes canonical labels; force a due cache refresh.
                                remote[1]["labels"]=[{"name":"karel:status:ready"}]
                                with SessionLocal() as db:
                                    link=db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.project_id==ids[0]))
                                    link.last_synced_at=None;db.commit()
                                with page.expect_navigation(wait_until="domcontentloaded"):
                                    page.locator("#dev-sync").click()
                                page.wait_for_function("""()=>document.querySelector('.dev-issue[data-number="1"]').closest('.dev-lane').dataset.lane==='ready'""")
                                page.wait_for_load_state("networkidle")
                                page.get_by_text("Revize projektu",exact=True).click()
                                page.locator("#dev-review-result").get_by_text("otevřeno 19",exact=False).wait_for(timeout=5000)
                                page.locator("#dev-review-result summary").click()
                                num="3" if w==1440 else "4"
                                page.locator('.dev-issue[data-number="'+num+'"] .dev-open-issue').click()
                                page.get_by_text("Kontrola realizace",exact=True).click()
                                page.locator("#dev-detail-extension").get_by_text("Kontrola zdrojů",exact=False).wait_for(timeout=5000)
                                page.get_by_text("Spustit realizaci",exact=True).click()
                                confirm=page.get_by_text("Potvrdit provedení",exact=True)
                                confirm.wait_for(timeout=5000)
                                assert num not in dispatched
                                confirm.click()
                                page.wait_for_function("()=>document.getElementById('dev-dialog-message').textContent.includes('přijal požadavek')",timeout=6000)
                                assert dispatched.count(num)==1
                                assert page.locator("#dev-dialog-lane").inner_text()=="K realizaci"
                                page.locator(".dev-dialog-header .dev-dialog-close").click()
                            if label=="settings" and w==1440:
                                assert page.locator(".fresh-card-grid").evaluate("(e)=>getComputedStyle(e).gridTemplateColumns.split(' ').length")==2
                            if label.endswith("-staging"):
                                assert "Testovací prostředí není nastavené" in page.locator("main").inner_text()
                            if label in ("github-development","github-tasks","admin","library","settings","github-staging"):
                                page.screenshot(path=str(output/f"{w}-{label}.png"))
                        except Exception as exc:
                            import traceback
                            errors.append(f"{w} {label}: {traceback.format_exc()}")
                            print(errors[-1],flush=True)
                            page.wait_for_load_state("networkidle")
                    # Confirm the disabled state is actionable, not a blank drawer.
                    page.goto(origin+f"/projects/{ids[0]}?view=development",wait_until="domcontentloaded")
                    page.locator("#fresh-widget-chat-launcher").click()
                    assert page.locator(".fw-chat-notice").is_visible()
                    assert "vypnutý" in page.locator(".fw-chat-notice").inner_text()
                    assert page.locator(".fw-chat-backdrop").is_visible()
                    panel=page.locator("#fresh-widget-chat-drawer")
                    if w==1440:
                        before=panel.bounding_box()["width"]
                        page.locator(".fw-chat-resize").press("ArrowLeft")
                        assert panel.bounding_box()["width"]>before,"Resize did not change panel width"
                        page.locator(".fw-chat-resize").press("Enter")
                    else:
                        assert panel.bounding_box()["width"]>=w-2,"Mobile chat is not full width"
                    page.locator("#fresh-widget-chat-close").click()
                    assert not page.locator("#fresh-widget-chat-drawer").is_visible()
                    page.locator(".fw-feedback-tab").click()
                    assert page.locator(".fw-feedback dialog").is_visible()
                    page.locator(".fw-feedback textarea").fill("Testovací podnět")
                    page.locator(".fw-feedback-head button").click()
                    assert not page.locator(".fw-feedback dialog").is_visible()
                    if w==375:
                        page.locator("#karel-menu-toggle").click()
                        assert page.locator("#karel-navigation").is_visible()
                        page.locator("#karel-menu-toggle").click()
                    context.close()
                browser.close()
            if errors:raise AssertionError("\n".join(errors))
            print("Browser acceptance passed: 32 routes × desktop/mobile, scroll and Chat disabled state")
        finally:
            server.should_exit=True
            thread.join(timeout=10)
if __name__=="__main__":
    main()
