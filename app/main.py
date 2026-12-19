from pathlib import Path
from datetime import datetime, date
import mimetypes
import os
import json
import shutil
import platform
import hashlib
import hmac
import html
import re
import httpx
from urllib.parse import quote, urlsplit, urlencode
from itsdangerous import URLSafeTimedSerializer, BadSignature
from fastapi import FastAPI, Request, Form, UploadFile, File, Depends, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, FileResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import select, or_, func

from .config import settings
from .database import Base, engine, get_db, SessionLocal
from .models import User, Project, ProjectMember, ProjectInvitation, Chat, Message, Task, ProjectFile, ProjectMemory, ProjectEvent, LibraryItem, ProjectStage, GitHubRepoLink
from .auth import hash_password, verify_password, current_user
from .services.engine import health as engine_health
from .services.source_resolver import fetch_public_manifest
from .services.app_manifest import build_app_manifest
from .services.security_selfcheck import collect_security_checks
from .services.request_security import allow_browser_mutation, secure_production_configuration
from .services.project_presentation import brief, github_connection_state, project_next_step
from .services.project_journeys import (selected_project_type, project_mode, validate_site_url,
                                         journey_for_project)
from .services.fresh_core_project import (
    connection_state as fresh_core_state, connect_readonly, refresh_readonly, disconnect_readonly,
    connect_manifest, refresh_connected, connect_write_key,
)
from .services.fresh_core_reader import FreshCoreError
from .services.actions import execute_pending_action, dismiss_pending_action, parse_pending, pending_group, execute_pending_group, choose_pending_field
from .services.files import absolute_path, create_bundle, save_library_upload, absolute_library_path
from .services import fresh_key, fresh_chat_host, integration_health, library_catalog, self_audit, feedback as feedback_service
from .models import FreshFeedback
import secrets
from .services.github_connector import GitHubReader, GitHubSyncError, validate_repository
from .services.github_snapshot_store import upsert_snapshot
from .services.github_workspace import workspace as github_workspace, LANES as GITHUB_LANES
from .services import github_issue_search
from .services.github_snapshot_codec import decode_snapshot, GitHubSnapshotCodecError
from .services.github_bulk_import import discover_repositories, prepare_import_plan, apply_import_plan
from .services.workflow import get_stages, alerts as workflow_alerts, STATUSES as STAGE_STATUSES
from .services.project_timeline import load_project_timeline
from .services.project_schedule_replan import ReplanError, _chat_target
from .services.github_schedule_publisher import (sync_after_approved_action, latest_sync_status, latest_approved_row, publish_approved_schedule, record_schedule_sync, ScheduleSyncError)
from .bootstrap import initialize_app, bootstrap_state

app = FastAPI(title='Karel 2.0')
app.add_middleware(SessionMiddleware, secret_key=settings.secret, https_only=settings.https_only, same_site='lax')
BASE = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=[str(BASE / 'templates'), str(BASE / 'static')])
app.mount('/static', StaticFiles(directory=str(BASE / 'static')), name='static')


@app.middleware('http')
async def browser_mutation_security(request: Request, call_next):
    # Missing/weak session signing must never be silently accepted in production.
    if settings.environment == 'production' and not secure_production_configuration(
            settings.app_url, settings.secret, settings.https_only):
        return HTMLResponse('Karel není bezpečně nakonfigurován. Kontaktuj správce serveru.',
                            status_code=503)
    if request.method.upper() in {'POST', 'PUT', 'PATCH', 'DELETE'}:
        # Only authenticated chat callbacks may bypass browser origin checks,
        # and only with the distinct configured host bearer credential.
        if request.url.path in ("/v1/chat/context","/v1/chat/work") and request.method == "POST":
            if not fresh_chat_host.service_authorized(request.headers):
                return JSONResponse({"allowed": False}, status_code=403)
        elif request.url.path.startswith('/v1/feedback/') and request.method == 'POST':
            if not feedback_service.authorized(request.url.path.rsplit('/',1)[-1],request.headers):
                return JSONResponse({'ok':False},status_code=403)
        elif not allow_browser_mutation(request.headers, settings.app_url):
            return HTMLResponse('Požadavek byl odmítnut z bezpečnostních důvodů (původ formuláře).',
                                status_code=403)
    response = await call_next(request)
    if not request.url.path.startswith('/static/'):
        response.headers.setdefault('X-Karel-Version', APP_VERSION)
    # Never permit browser caching of private pages and responses.
    if request.url.path not in ('/static/app.css',) and not request.url.path.startswith('/static/'):
        response.headers.setdefault('Cache-Control', 'no-store')
        response.headers.setdefault('X-Content-Type-Options', 'nosniff')
        response.headers.setdefault('Referrer-Policy', 'same-origin')
        response.headers.setdefault('X-Frame-Options', 'DENY')
    return response

def render_message_text(value):
    text=str(value or '')
    escaped=html.escape(text)
    blocks=[]
    def code_repl(m):
        idx=len(blocks); blocks.append(m.group(1)); return f'@@CODE{idx}@@'
    escaped=re.sub(r'```(?:[a-zA-Z0-9_+-]+)?\n?(.*?)```', code_repl, escaped, flags=re.S)
    lines=escaped.splitlines()
    out=[]; in_list=False
    for line in lines:
        if line.startswith('### '):
            if in_list: out.append('</ul>'); in_list=False
            out.append(f'<h4>{line[4:]}</h4>')
        elif line.startswith('## '):
            if in_list: out.append('</ul>'); in_list=False
            out.append(f'<h3>{line[3:]}</h3>')
        elif line.startswith('# '):
            if in_list: out.append('</ul>'); in_list=False
            out.append(f'<h3>{line[2:]}</h3>')
        elif line.startswith('- '):
            if not in_list: out.append('<ul>'); in_list=True
            out.append(f'<li>{line[2:]}</li>')
        elif not line.strip():
            if in_list: out.append('</ul>'); in_list=False
        else:
            if in_list: out.append('</ul>'); in_list=False
            line=re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', line)
            line=re.sub(r'`([^`]+)`', r'<code>\1</code>', line)
            out.append(f'<p>{line}</p>')
    if in_list: out.append('</ul>')
    rendered=''.join(out)
    for i,code in enumerate(blocks):
        rendered=rendered.replace(f'@@CODE{i}@@', f'<pre><code>{code}</code></pre>')
    return rendered

templates.env.filters['message_md'] = render_message_text

STATUS_LABELS = {'todo':'Nezahájeno','working':'Ve vývoji','waiting_user':'Čeká na uživatele','testing':'V testování','done':'Dokončeno','failed':'Chyba','archived':'Archivováno'}
APP_VERSION = '2.0.61'


PROJECT_SPEC_KINDS = {
    'purpose': 'Účel projektu',
    'project_type': 'Typ projektu',
    'business_goal': 'Obchodní cíl',
    'functional_goal': 'Hlavní funkce / zadání',
    'project_scope': 'Rozsah projektu',
    'project_deadline': 'Cílový termín',
    'project_plan': 'Plán projektu',
}

def project_spec(db, project_id):
    rows=db.scalars(select(ProjectMemory).where(ProjectMemory.project_id==project_id, ProjectMemory.kind.in_(list(PROJECT_SPEC_KINDS.keys()))).order_by(ProjectMemory.id.desc())).all()
    data={}
    for row in rows:
        if row.kind not in data:
            data[row.kind]=row.content or ''
    return data

def save_project_spec_value(db, project_id, kind, value):
    if kind not in PROJECT_SPEC_KINDS:
        return
    row=db.scalar(select(ProjectMemory).where(ProjectMemory.project_id==project_id, ProjectMemory.kind==kind).order_by(ProjectMemory.id.desc()))
    value=(value or '').strip()
    if row:
        row.title=PROJECT_SPEC_KINDS[kind]; row.content=value; row.verified=True
    elif value:
        db.add(ProjectMemory(project_id=project_id,kind=kind,title=PROJECT_SPEC_KINDS[kind],content=value,verified=True))

def is_superadmin(user):
    return bool(user and (user.role == 'superadmin' or str(user.email or '').strip().lower() == settings.superadmin_email))

def is_confirmation_message(text: str) -> bool:
    value=(text or '').strip().lower()
    if not value:
        return False
    if any(x in value for x in ['nepotvrzuji','nepotvrzuju','neprováděj','neprovadej','nezapisuj','neukládej','neukladej','zamítám','zamitam']):
        return False
    compact=re.sub(r'[^a-zá-ž0-9 ]+',' ',value)
    compact=re.sub(r'\s+',' ',compact).strip()
    patterns=(
        r'^(ano|jo|souhlasím|souhlasim|potvrzuji|potvrzuju|potvrzeno)( .*)?$',
        r'^(zapiš|zapis|ulož|uloz|proveď|proved|udělej to|udelej to|můžeš uložit|muzes ulozit|můžeš zapsat|muzes zapsat)( .*)?$',
        r'^(ano|jo|souhlasím|souhlasim|potvrzuji|potvrzuju).*(zapiš|zapis|ulož|uloz|proveď|proved|udělej|udelej)',
    )
    return any(re.search(p,compact) for p in patterns)


def action_result_text(batch: dict) -> str:
    results=batch.get('results') or []
    errors=batch.get('errors') or []
    if results and not errors:
        if len(results)==1:
            r=results[0]; typ=r.get('type')
            # Only database-verified results may be described as executed.
            # Give the user a concrete address or record identifier.
            if typ=='approve_project_schedule':
                return ('✓ Uloženo a ověřeno z databáze: Pipeline verze '+
                        str(r.get('version') or '?')+', '+
                        str(r.get('milestones_saved') or '?')+
                        ' milníků. Zkontroluj /projects/'+
                        str(r.get('project_id') or '')+
                        '?view=development#project-timeline. '
                        'GitHub synchronizace se ověřuje samostatně.')
            if typ in ('create_task','update_task') and r.get('task_id'):
                return ('✓ Ověřený zápis: TASK-'+str(r['task_id'])+
                        ' v '+str(r.get('target_url') or 'přehledu Úkoly')+
                        '. Tento výsledek není důkazem dokončeného vývoje.')
            labels={
                'update_project':'Projekt byl upraven.',
                'update_project_map':'Projektová mapa byla aktualizována.',
                'approve_project_schedule':'Harmonogram byl schválen a ověřeně uložen do Pipeline. GitHub Issues nebyly změněny.',
                'create_task':'Úkol byl vytvořen.',
                'update_task':'Úkol byl upraven.',
                'archive_task':'Úkol byl archivován.',
                'delete_task':'Úkol byl smazán.',
                'save_decision':'Rozhodnutí bylo uloženo.',
                'save_note':'Poznámka byla uložena.',
                'save_library_item':'Položka byla uložena do Knihovny účtu.',
                'update_library_item':'Položka Knihovny účtu byla upravena.',
            }
            return '✓ '+labels.get(typ,'Změna byla provedena a ověřena.')
        return f'✓ Hotovo. Provedl jsem a ověřil {len(results)} navržených změn.'
    if results and errors:
        return f'Částečně hotovo: provedl jsem {len(results)} změn, {len(errors)} se nepodařilo dokončit. Zbytek jsem ponechal beze změny.'
    if errors:
        return 'Změnu se nepodařilo provést: '+str(errors[0].get('error') or 'neznámá chyba')
    return 'Nebylo co provést.'


# Passenger/WSGI does not reliably run ASGI lifespan events. Initialize once at import
# and repeat on native ASGI startup (idempotent). This makes a brand-new empty DB usable.
initialize_app()

@app.on_event('startup')
def startup():
    initialize_app()

@app.get('/healthz')
def healthz():
    # This endpoint is public: never expose DB/host exceptions or admin state.
    state = bootstrap_state()
    ok = bool(state.get('ok'))
    return JSONResponse({'ok': ok, 'status': 'ready' if ok else 'unavailable',
                         'service':'karel','version':APP_VERSION},
                        status_code=200 if ok else 503)

def ctx(request, user=None, **extra):
    # One project switcher is available in the same sidebar on every authenticated page.
    sidebar_projects = []
    nav_project = extra.get('project')
    nav_mode = extra.get('project_mode','general')
    # Session only remembers a UI selection; project ACL is re-evaluated from
    # the current user's accessible list, never trusted from the session.
    session = getattr(request,'scope',{}).get('session')
    if user is not None:
        with SessionLocal() as sidebar_db:
            sidebar_query = select(Project)
            if not is_superadmin(user):
                sidebar_query = sidebar_query.where(or_(
                    Project.owner_id == user.id,
                    Project.id.in_(select(ProjectMember.project_id).where(ProjectMember.user_id == user.id))
                ))
            sidebar_projects = sidebar_db.scalars(sidebar_query.order_by(Project.name)).all()
            if session is not None:
                if nav_project is not None:
                    session['navigation_project_id'] = nav_project.id
                elif request.url.path == '/':
                    session.pop('navigation_project_id',None)
                else:
                    selected = session.get('navigation_project_id')
                    nav_project = next((p for p in sidebar_projects if p.id==selected and p.status!='archived'),None)
                    if nav_project:
                        spec=project_spec(sidebar_db,nav_project.id)
                        linked=sidebar_db.scalar(select(GitHubRepoLink.id).where(GitHubRepoLink.project_id==nav_project.id))
                        nav_mode=project_mode(spec.get('project_type'),github_linked=bool(linked))
                    else:
                        session.pop('navigation_project_id',None)
    return {'request': request, 'user': user, 'app_name': settings.app_name,
            'status_labels': STATUS_LABELS, 'sidebar_projects': sidebar_projects,
            'navigation_project':nav_project,'navigation_project_mode':nav_mode,
            'fresh_chat_pilot': fresh_chat_host.enabled(user),
            'fresh_chat_activation_error': fresh_chat_host.activation_error(user),
            'fresh_chat_admin': bool(user and is_superadmin(user)),
            'fresh_chat_app_code': settings.fresh_chat_app_code, 'app_version':APP_VERSION,
            'feedback_csrf':session.setdefault('feedback_csrf',secrets.token_urlsafe(32)) if user and session is not None else '', **extra}


def require_user(request: Request, db: Session):
    u = current_user(request, db)
    if not u:
        raise HTTPException(401)
    return u

ROLE_LABELS = {"owner":"Vlastník", "manager":"Správce", "editor":"Editor", "viewer":"Čtenář"}
RELATIONSHIP_LABELS = {"member":"Člen týmu", "client":"Klient", "agency":"Agentura"}

def normalize_access_role(value):
    role = str(value or "").strip().lower()
    role = {"member":"editor", "client":"editor", "agency":"editor", "reader":"viewer", "visitor":"viewer"}.get(role, role)
    return role if role in ROLE_LABELS else "viewer"

def normalize_relationship(value):
    rel = str(value or "member").strip().lower()
    return rel if rel in RELATIONSHIP_LABELS else "member"

def project_role(db, user, project):
    if project.owner_id == user.id:
        return "owner"
    if is_superadmin(user):
        return "manager"
    row = db.scalar(select(ProjectMember).where(ProjectMember.project_id==project.id, ProjectMember.user_id==user.id))
    return normalize_access_role(row.role) if row else ""

def can_access(db, user, project):
    return bool(project_role(db, user, project))

def can_edit_project(db, user, project):
    return project_role(db, user, project) in {"owner", "manager", "editor"}

def can_manage_project(db, user, project):
    return project_role(db, user, project) in {"owner", "manager"}

def require_chat_in_project(db, project_id: int, chat_id: int) -> Chat:
    """Never allow one project's form ID to bind a chat from another project."""
    chat = db.get(Chat, chat_id)
    if not chat or chat.project_id != project_id:
        raise HTTPException(404)
    return chat


def get_project_or_404(db, user, project_id, *, write=False, manage=False):
    p = db.get(Project, project_id)
    if not p or not can_access(db,user,p):
        raise HTTPException(404)
    if manage and not can_manage_project(db,user,p):
        raise HTTPException(403, "Sdílení a Fresh Key může spravovat pouze Vlastník nebo Správce projektu.")
    if write and not can_edit_project(db,user,p):
        raise HTTPException(403, "Čtenář může projekt pouze prohlížet; nemůže upravovat ani schvalovat.")
    return p

def project_people(db, project):
    people=[]
    owner=db.get(User, project.owner_id)
    if owner:
        people.append({"kind":"owner","user_id":owner.id,"email":owner.email,"name":owner.name or owner.email,"role":"owner","role_label":"Vlastník","relationship":"member","relationship_label":"Člen týmu","status":"active"})
    members=db.scalars(select(ProjectMember).where(ProjectMember.project_id==project.id).order_by(ProjectMember.id)).all()
    for row in members:
        u=db.get(User,row.user_id)
        if not u or (owner and u.id==owner.id): continue
        role=normalize_access_role(row.role); rel=normalize_relationship(getattr(row,"relationship","member"))
        people.append({"kind":"member","user_id":u.id,"email":u.email,"name":u.name or u.email,"role":role,"role_label":ROLE_LABELS[role],"relationship":rel,"relationship_label":RELATIONSHIP_LABELS[rel],"status":"active"})
    invites=db.scalars(select(ProjectInvitation).where(ProjectInvitation.project_id==project.id, ProjectInvitation.status=="pending").order_by(ProjectInvitation.id)).all()
    known={str(x["email"]).lower() for x in people}
    for row in invites:
        if row.email.lower() in known: continue
        role=normalize_access_role(row.role); rel=normalize_relationship(row.relationship)
        people.append({"kind":"invitation","user_id":None,"email":row.email,"name":row.email,"role":role,"role_label":ROLE_LABELS[role],"relationship":rel,"relationship_label":RELATIONSHIP_LABELS[rel],"status":"pending"})
    return people

def accept_local_invitations(db, user):
    email=str(user.email or "").strip().lower()
    if not email: return 0
    invitations=db.scalars(select(ProjectInvitation).where(func.lower(ProjectInvitation.email)==email, ProjectInvitation.status=="pending")).all()
    count=0
    for inv in invitations:
        row=db.scalar(select(ProjectMember).where(ProjectMember.project_id==inv.project_id, ProjectMember.user_id==user.id))
        if not row:
            db.add(ProjectMember(project_id=inv.project_id,user_id=user.id,role=normalize_access_role(inv.role),relationship=normalize_relationship(inv.relationship)))
        else:
            row.role=normalize_access_role(inv.role); row.relationship=normalize_relationship(inv.relationship)
        inv.status="accepted"; inv.updated_at=datetime.utcnow(); count+=1
    if count: db.commit()
    return count

def project_link_state(user, project, role):
    if not fresh_key.configured():
        return {"linked":False,"applications":[],"members":[],"manage_url":settings.engine_url.rstrip("/")+"/account/fresh-key" if settings.engine_url else "https://aiengine.freshcrackers.cz/account/fresh-key"}, "Fresh Key není nakonfigurován.", []
    try:
        summary=fresh_key.project_summary(user, project, role=role or "viewer")
        requests=[x for x in fresh_key.pending_link_requests(user) if str(x.get("target_external_project_id") or "") == str(project.id)]
        return summary, "", requests
    except Exception as exc:
        return {"linked":False,"applications":[],"members":[],"manage_url":fresh_key.manage_url()}, str(exc), []

def redirect_project(project_id, notice="", error=""):
    q=[]
    if notice: q.append("notice="+quote(notice))
    if error: q.append("error="+quote(error))
    return RedirectResponse(f"/projects/{project_id}" + (("?"+"&".join(q)) if q else ""), 303)

@app.exception_handler(401)
def auth_required(request, exc):
    return RedirectResponse('/login', status_code=303)

@app.get('/login', response_class=HTMLResponse)
def login_page(request: Request, db: Session=Depends(get_db)):
    if current_user(request, db): return RedirectResponse('/',303)
    return templates.TemplateResponse('login.html', ctx(request))

@app.post('/login')
def login(request: Request, email: str=Form(...), password: str=Form(...), db: Session=Depends(get_db)):
    u = db.scalar(select(User).where(User.email == email.strip().lower()))
    if not u or not verify_password(password, u.password_hash):
        return templates.TemplateResponse('login.html', ctx(request, error='E-mail nebo heslo nesedí.'), status_code=400)
    request.session['user_id'] = u.id
    accept_local_invitations(db, u)
    if fresh_key.configured():
        try: fresh_key.bootstrap_account(u)
        except Exception: pass
    return RedirectResponse('/',303)

@app.post('/logout')
def logout(request: Request):
    group = request.session.get("karel_fresh_chat_group")
    uid = request.session.get("user_id")
    if group and uid:
        try:
            with SessionLocal() as db:
                fresh_chat_host.revoke(db, uid, group)
        except Exception:
            # Do not claim successful revocation when DB is unavailable.
            request.session.clear()
            return HTMLResponse("Místní relace skončila, Fresh Chat revokaci nelze ověřit.", status_code=503)
    request.session.clear(); return RedirectResponse('/login',303)


def chat_failure(code, status=503, *, record=True):
    # Stable machine code + safe local explanation only. Never return raw upstream
    # bodies or credentials. Do not let an ordinary unauthorized project request
    # overwrite the application's global integration evidence.
    detail=fresh_chat_host.PAIR_ERRORS.get(code,"Fresh Chat relaci nepotvrdil.")
    if record:
        integration_health.record("chat","failed",detail)
        import logging
        logging.getLogger("karel.fresh_chat").warning("FreshChatSessionError code=%s",code)
    return JSONResponse({"error":detail,"code":code},status_code=status)


@app.post("/fresh-chat/bootstrap")
def fresh_chat_bootstrap(request: Request, body: dict, db: Session = Depends(get_db)):
    u = current_user(request, db)
    activation=fresh_chat_host.activation_error(u)
    if activation:
        return chat_failure(activation,403,record=activation in ("disabled","configuration"))
    try:
        context = body.get("context")
        if not isinstance(context, dict) or body.get("mode") != "drawer":
            raise ValueError()
        project = db.get(Project, fresh_chat_host.local_id(context.get("project_id")))
        role = project_role(db, u, project) if project else ""
        if not role or project.status == "archived":
            raise ValueError()
        group = request.session.setdefault("karel_fresh_chat_group", secrets.token_urlsafe(32))
        payload = fresh_chat_host.new_session(db, u, project, role, group,
            context.get("module"), body.get("nonce"))
    except fresh_chat_host.ChatHostError as exc:
        db.rollback()
        return chat_failure(exc.code)
    except (ValueError, TypeError):
        return chat_failure("context_invalid",403,record=False)
    except Exception:
        db.rollback()
        return chat_failure("session_prepare")
    try:
        result = fresh_chat_host.post_chat("/v1/embed/sessions", payload)
        grant = result.get("grant")
        if not isinstance(grant, str) or not grant or len(grant) > 512:
            raise ValueError()
        integration_health.record("chat","verified","Fresh Chat potvrdil projektovou relaci a callback. Odpověď modelu není součástí tohoto testu.")
        return JSONResponse({"grant": grant})
    except Exception as exc:
        code=exc.code if isinstance(exc,fresh_chat_host.ChatHostError) else "network" if isinstance(exc,httpx.RequestError) else "remote_rejected"
        try:
            fresh_chat_host.revoke(db, u.id, group)
        except Exception:
            db.rollback()
        return chat_failure(code)


@app.post("/v1/chat/context")
def fresh_chat_context(request: Request, body: dict, db: Session = Depends(get_db)):
    if not fresh_chat_host.service_authorized(request.headers):
        return JSONResponse({"allowed": False}, status_code=403)
    try:
        return JSONResponse(fresh_chat_host.authorize_context(db, body, project_role))
    except (ValueError, TypeError):
        return JSONResponse({"allowed": False}, status_code=403)
    except Exception as exc:
        db.rollback()
        # Exception class only, no free-text or traceback with customer data.
        import logging
        logging.getLogger("karel.fresh_chat").error("FreshChatContextError category=%s",type(exc).__name__)
        return JSONResponse({"allowed": False}, status_code=503)


@app.get('/', response_class=HTMLResponse)
def dashboard(request: Request, db: Session=Depends(get_db)):
    u = require_user(request, db)
    q = select(Project)
    if not is_superadmin(u):
        q = q.where(or_(Project.owner_id==u.id,
                        Project.id.in_(select(ProjectMember.project_id).where(ProjectMember.user_id==u.id))))
    q = q.order_by(Project.updated_at.desc(), Project.id.desc())
    all_projects = db.scalars(q).all()
    projects = [p for p in all_projects if (p.status or 'active') != 'archived']
    archived_projects = [p for p in all_projects if (p.status or 'active') == 'archived']
    dashboard_projects=[]
    deadline_alerts=[]
    github_links={link.project_id:link for link in db.scalars(
        select(GitHubRepoLink).where(GitHubRepoLink.project_id.in_([p.id for p in projects]))).all()} if projects else {}
    github_enabled=bool(settings.github_allowed_owners.strip())
    for p in projects:
        spec=project_spec(db,p.id)
        mode=project_mode(spec.get('project_type'), github_linked=bool(github_links.get(p.id)))
        alerts=workflow_alerts(get_stages(db,p.id)) if mode!='github' else []
        for warning in alerts:
            deadline_alerts.append({'project':p,'message':warning['text'],'days':warning['days']})
        counts={status: db.scalar(select(func.count(Task.id)).where(Task.project_id==p.id, Task.status==status)) or 0 for status in STATUS_LABELS}
        link=github_links.get(p.id)
        board=github_workspace(link) if mode=='github' else None
        if board:
            counts={key:0 for key in STATUS_LABELS}
            counts.update(todo=sum(len(lane['items']) for lane in board['lanes'] if lane['key'] in ('backlog','ready')), working=sum(len(lane['items']) for lane in board['lanes'] if lane['key']=='working'), testing=board['testing_count'])
        gh=github_connection_state(
            link, github_enabled or not is_superadmin(u) or bool(link and link.last_synced_at))
        fc_state=fresh_core_state(db,p.id) if mode=='wordpress' else {'kind':'unlinked'}
        next_step=project_next_step(spec,counts,gh,alerts,mode=mode,
                                   fresh_connected=fc_state['kind']=='synced')
        overview=brief(spec.get('business_goal') or spec.get('purpose') or p.description,175,
                       'Obchodní cíl projektu zatím není popsán.')
        dashboard_projects.append({
            'project':p,'spec':spec,'counts':counts,'can_edit':can_edit_project(db,u,p),
            'open':sum(counts.get(key,0) for key in ('todo','working','waiting_user','testing','failed')),
            'goal_preview':overview,'has_goal':bool(spec.get('business_goal') or spec.get('purpose') or p.description),
            'github_data_available': bool(board and board['available']), 'project_mode':mode,'fresh_core_status':fc_state,'github_status':gh,'github_link':link,
            'next_step':next_step,
        })
    # Give projects awaiting a decision or a fix priority over recent but idle ones.
    dashboard_projects.sort(key=lambda item: (
        0 if item['counts'].get('waiting_user', 0) or item['counts'].get('failed', 0) else 1,
        -item['counts'].get('waiting_user', 0),
        -item['counts'].get('failed', 0),
    ))
    deadline_alerts.sort(key=lambda x:x['days'])
    dashboard_totals={
        'open':sum(x['open'] for x in dashboard_projects),
        'testing':sum(x['counts'].get('testing',0) for x in dashboard_projects),
        'waiting_user':sum(x['counts'].get('waiting_user',0) for x in dashboard_projects),
        'failed':sum(x['counts'].get('failed',0) for x in dashboard_projects),
    }
    fresh_requests=[]; fresh_error=''
    if fresh_key.configured():
        try:
            fresh_key.bootstrap_account(u)
            fresh_requests=fresh_key.pending_link_requests(u)
        except Exception as exc:
            fresh_error=str(exc)
    archived_management={p.id:can_manage_project(db,u,p) for p in archived_projects}
    return templates.TemplateResponse('dashboard.html', ctx(request,u,projects=projects,archived_projects=archived_projects,archived_management=archived_management,dashboard_projects=dashboard_projects,dashboard_totals=dashboard_totals,deadline_alerts=deadline_alerts[:15],fresh_key_requests=fresh_requests,fresh_key_error=fresh_error,
        github_configured=github_enabled,can_import_portfolio=is_superadmin(u)))

@app.post('/projects')
def create_project(request: Request, name: str=Form(...), description: str=Form(''),
                   project_mode_choice: str=Form('general'), website_url: str=Form(''),
                   db: Session=Depends(get_db)):
    u=require_user(request,db)
    if project_mode_choice not in ('wordpress','github','general'):
        raise HTTPException(400, 'Neznámý typ projektu.')
    title=(name or '').strip()[:255]
    if not title:
        raise HTTPException(400, 'Doplň název projektu.')
    try:
        site=validate_site_url(website_url) if project_mode_choice=='wordpress' else ''
    except ValueError as exc:
        raise HTTPException(400, str(exc)[:250])
    p=Project(owner_id=u.id,name=title,description=description.strip() or None,updated_at=datetime.utcnow())
    db.add(p); db.flush()
    save_project_spec_value(db,p.id,'project_type',selected_project_type(project_mode_choice))
    if site:
        db.add(ProjectMemory(project_id=p.id,kind='wordpress_site_url',
                             title='Adresa webu (zadána uživatelem, neověřená)',
                             content=site, verified=False))
    db.add(ProjectEvent(project_id=p.id,user_id=u.id,event_type='project_created',
                                    detail='Projekt vytvořen ('+project_mode_choice+').'))
    db.commit()
    return RedirectResponse(f'/projects/{p.id}?view=development',303)

@app.get('/projects/{project_id}', response_class=HTMLResponse)
def project_view(request: Request, project_id: int, chat_id: int|None=None, view: str='development', db: Session=Depends(get_db)):
    u=require_user(request,db); p=get_project_or_404(db,u,project_id)
    allowed_views={'chat','tasks','development','outputs','history','files','settings','docs','components','releases','testing','github','website','manage','staging'}
    if view not in allowed_views: view='development'
    if view == 'github':
        return RedirectResponse(f'/projects/{p.id}/github', 303)
    if view == 'staging':
        from .services.staging_preview import preview_url
        spec=project_spec(db,p.id)
        link=db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.project_id==p.id))
        mode=project_mode(spec.get('project_type'),github_linked=bool(link))
        row=db.scalar(select(ProjectMemory).where(ProjectMemory.project_id==p.id,
            ProjectMemory.kind=='staging_preview_url').order_by(ProjectMemory.id.desc()))
        url=preview_url(row.content if row else '')
        return templates.TemplateResponse('project.html',ctx(request,u,project=p,view=view,
            project_mode=mode,staging_url=url,can_manage_staging=is_superadmin(u) and can_manage_project(db,u,p) and p.status!='archived',
            notice=request.query_params.get('notice',''),error=request.query_params.get('error','')))
    # GitHub work surfaces do not create or load legacy chat threads, seven
    # workflow stages, or cross-app configuration on every navigation.
    if view in ('development','docs','tasks','testing','releases'):
        link=db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.project_id==p.id))
        spec=project_spec(db,p.id)
        mode=project_mode(spec.get('project_type'),github_linked=bool(link))
        if mode=='github':
            pending=bool(pending_group(db,p.id))
            board=github_workspace(link)
            issue_search=None
            q=""
            state="all"
            page=1
            if view=="tasks":
                try:
                    q=github_issue_search.clean_query(request.query_params.get("q",""))
                    state=request.query_params.get("state","all")
                    page=int(request.query_params.get("page","1"))
                    if state not in ("all","open","closed") or not 1<=page<=34:raise ValueError("Neplatný filtr.")
                except ValueError as exc:
                    raise HTTPException(400,str(exc))
                if q or state!="all":
                    if link:
                        private_mode=bool(is_superadmin(u) and settings.github_allowed_owners.strip())
                        repo=link.repository_full_name
                        try:
                            allowed=settings.github_allowed_owners if private_mode else repo.split("/",1)[0]
                            with GitHubReader(token=settings.github_read_token if private_mode else "") as reader:
                                issue_search=github_issue_search.live_search(reader,repo,allowed,q,state,page)
                        except GitHubSyncError as exc:
                            issue_search=github_issue_search.cached_result(board,q,state,page,str(exc)[:250])
                        except ValueError as exc:
                            raise HTTPException(400,str(exc))
                    else:
                        issue_search=github_issue_search.cached_result(board,q,state,page,"Projekt nemá připojený GitHub.")
            token=request.scope.get("session",{}).setdefault("issue_search_csrf",secrets.token_urlsafe(32)) if view=="tasks" else ""
            response=templates.TemplateResponse('project.html',ctx(request,u,
                project=p,view=view,project_mode=mode,project_spec=spec,
                gh_workspace=board,can_edit=can_edit_project(db,u,p),
                issue_search=issue_search,issue_query=q,issue_state=state,issue_page=page,issue_csrf=token,
                issue_previous="/projects/"+str(p.id)+"?"+urlencode({"view":"tasks","q":q,"state":state,"page":page-1}),
                issue_next="/projects/"+str(p.id)+"?"+urlencode({"view":"tasks","q":q,"state":state,"page":page+1}),
                github_can_move=github_board_write_allowed(u,p,link) and can_edit_project(db,u,p),
                github_can_edit_issues=github_board_write_allowed(u,p,link),
                github_can_edit_docs=github_document_write_allowed(u,p,link),
                github_can_refresh=can_manage_project(db,u,p) and p.status!='archived',
                has_legacy_pending=pending,pending_schedule=None,
                notice=request.query_params.get('notice',''),error=request.query_params.get('error',''),
                notice_url='',notice_label='Otevřít'))
            if view=='tasks':response.headers['Cache-Control']='private, no-store'
            return response
    selectable_query=select(Project)
    if not is_superadmin(u):
        selectable_query=selectable_query.where(or_(
            Project.owner_id==u.id,
            Project.id.in_(select(ProjectMember.project_id).where(ProjectMember.user_id==u.id))))
    selectable_projects=db.scalars(selectable_query.order_by(Project.name)).all()
    chats=db.scalars(select(Chat).where(Chat.project_id==p.id, Chat.is_archived==False).order_by(Chat.updated_at.desc(), Chat.id.desc())).all()
    archived_chats=db.scalars(select(Chat).where(Chat.project_id==p.id, Chat.is_archived==True).order_by(Chat.updated_at.desc(), Chat.id.desc())).all()
    history=chats+archived_chats
    active=next((c for c in history if c.id==chat_id), history[0] if history else None)
    messages=db.scalars(select(Message).where(Message.chat_id==active.id).order_by(Message.id.desc()).limit(250)).all()[::-1] if active and view=='chat' else []
    tasks=db.scalars(select(Task).where(Task.project_id==p.id).order_by(Task.status!='working',Task.priority.desc(),Task.id.desc()).limit(250)).all()
    files=db.scalars(select(ProjectFile).where(ProjectFile.project_id==p.id).order_by(ProjectFile.id.desc()).limit(250)).all()
    outputs=[f for f in files if f.kind=='output']
    current_files=[f for f in files if f.status=='current']
    file_map={}
    for f in files: file_map.setdefault(f.message_id,[]).append(f)
    memories=db.scalars(select(ProjectMemory).where(ProjectMemory.project_id==p.id).order_by(ProjectMemory.id.desc()).limit(100)).all()
    # Only the newest approval group for the active chat is actionable.
    proposals=pending_group(db,p.id,chat_id=active.id) if active else []
    pending_action_data={m.id:parse_pending(m) for m in proposals}
    latest_pending=proposals
    latest_pending_ids=[m.id for m in latest_pending]
    manifests=[m for m in memories if m.kind=='manifest']
    manifest_info=None
    if manifests:
        manifest_row=manifests[0]
        raw=(manifest_row.content or '').encode('utf-8')
        manifest_info={'url':manifest_row.title,'content':manifest_row.content or '','sha256':hashlib.sha256(raw).hexdigest(),'size_bytes':len(raw),'saved_at':manifest_row.created_at}
    events=db.scalars(select(ProjectEvent).where(ProjectEvent.project_id==p.id).order_by(ProjectEvent.id.desc()).limit(150)).all()
    library_count=db.scalar(select(func.count(LibraryItem.id)).where(LibraryItem.owner_id==u.id)) or 0
    role=project_role(db,u,p)
    fresh_link,fresh_error,fresh_requests=project_link_state(u,p,role)
    task_counts={status:sum(1 for t in tasks if t.status==status) for status in STATUS_LABELS}
    task_groups=[
        ('todo','Nezahájeno',[t for t in tasks if t.status=='todo']),
        ('working','Ve vývoji',[t for t in tasks if t.status=='working']),
        ('testing','V testování',[t for t in tasks if t.status=='testing']),
        ('waiting_user','Čeká na tebe',[t for t in tasks if t.status=='waiting_user']),
        ('failed','Chyby',[t for t in tasks if t.status=='failed']),
        ('done','Dokončeno',[t for t in tasks if t.status=='done']),
        ('archived','Archiv',[t for t in tasks if t.status=='archived']),
    ]
    spec=project_spec(db,p.id)
    stages=get_stages(db,p.id)
    stage_alerts=workflow_alerts(stages)
    github_link=db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.project_id == p.id))
    github_status=github_connection_state(
        github_link, bool(settings.github_allowed_owners.strip()) or
        not is_superadmin(u) or bool(github_link and github_link.last_synced_at))
    core_state=fresh_core_state(db,p.id)
    project_focus=project_next_step(spec,task_counts,github_status,stage_alerts,
        mode=project_mode(spec.get('project_type'),github_linked=bool(github_link)),
        fresh_connected=core_state['kind'] == 'synced')
    project_goal_preview=brief(spec.get('business_goal') or spec.get('purpose') or p.description,
                               220, 'Prober s Karlem, čeho chceš dosáhnout.')
    project_mode_name=project_mode(spec.get('project_type'), github_linked=bool(github_link))
    site_record=db.scalar(select(ProjectMemory).where(
        ProjectMemory.project_id == p.id, ProjectMemory.kind == 'wordpress_site_url'
    ).order_by(ProjectMemory.id.desc()))
    website_url=site_record.content if site_record else ''
    project_journey=journey_for_project(
        project_id=p.id, mode=project_mode_name, github=github_status,
        has_business_goal=bool(spec.get('business_goal') or spec.get('purpose')),
        has_site_url=bool(website_url),
        can_import=is_superadmin(u), fresh_connected=core_state['kind'] == 'synced',
    )
    project_timeline=load_project_timeline(
        db, p, is_admin=is_superadmin(u),
        linked_repo=github_link.repository_full_name if github_link else None,
    )
    timeline_sync=latest_sync_status(db, p.id)
    approved_version=0
    if project_timeline['approved']:
        approved_row=latest_approved_row(db,p.id)
        if approved_row:
            try: approved_version=int(json.loads(approved_row.content).get('version') or 0)
            except (ValueError,TypeError): approved_version=0
    if not project_timeline['approved']:
        timeline_sync={'state':'not_approved','version':None}
    elif timeline_sync.get('version') != approved_version:
        timeline_sync={'state':'not_attempted','version':approved_version,
                       'reason':'Schválený harmonogram ještě nebyl zveřejněn do GitHubu.'}
    # Make a pending timeline revision visible right on Pipeline even when
    # the proposal was created in a different chat of the same project.
    pending_schedule=None
    for pending_row in pending_group(db, p.id):
        pending_data=parse_pending(pending_row)
        if pending_data.get('type')!='approve_project_schedule':
            continue
        proposal_payload=pending_data.get('payload') or {}
        source_message=db.get(Message, pending_data.get('source_message_id')) if (
            pending_data.get('source_message_id')) else None
        source_chat=db.get(Chat, source_message.chat_id) if source_message else None
        if source_chat and source_chat.project_id==p.id:
            pending_items=proposal_payload.get('milestones') or []
            target=proposal_payload.get('target_test_date') or next((
                item.get('due_date') for item in pending_items
                if isinstance(item,dict) and item.get('id')=='M4'), '')
            valid_proposal = True
            if proposal_payload.get('source') == 'user_chat_replan':
                if (proposal_payload.get('scope') != 'limited_mvp' or
                        proposal_payload.get('risk_acknowledged') is not True):
                    valid_proposal=False
                try:
                    requested_date = _chat_target(
                        db, source_chat.id, source_message,
                        today=(source_message.created_at.date()
                               if source_message.created_at else date.today()),
                    )
                    valid_proposal = (valid_proposal and requested_date.isoformat() == target)
                except ReplanError:
                    valid_proposal = False
            pending_schedule={
                'chat_id': source_chat.id, 'target_date': target,
                'items': pending_items, 'kind': proposal_payload.get('source'),
                'valid': valid_proposal,
                'scope': proposal_payload.get('scope'),
                'feasibility': proposal_payload.get('feasibility') or {},
            }
        break
    project_scope_preview=brief(spec.get('project_scope'),155,'Rozsah zatím nebyl popsán.')
    document_memories=[m for m in memories if m.kind in ('specification','documentation','decision','architecture','standard','fact','note')]
    project_has_activity = bool(
        any(str(spec.get(key) or '').strip() for key in
            ('purpose', 'business_goal', 'functional_goal', 'project_scope', 'project_plan'))
        or any(t.status != 'archived' for t in tasks)
        or any(st.status != 'planned' for st in stages)
        or document_memories or outputs
    )
    capabilities=[
        {'name':'Projektový chat','status':'active','label':'Aktivní'},
        {'name':'Více chatů a archiv','status':'active','label':'Aktivní'},
        {'name':'Task management','status':'active','label':'Aktivní'},
        {'name':'Historie tasků','status':'planned','label':'V přípravě'},
        {'name':'Manifest projektu','status':'active','label':'Aktivní'},
        {'name':'Fresh Core – manifest a inventura','status':'active','label':'READ na vyžádání'},
        {'name':'Archiv výstupů','status':'testing','label':'V testování'},
        {'name':'Current / Testing release','status':'planned','label':'V přípravě'},
        {'name':'Workspace a build ZIP','status':'planned','label':'V přípravě'},
        {'name':'Knihovna účtu','status':'active','label':'Aktivní'},
        {'name':'Cross-project reuse','status':'planned','label':'V přípravě'},
    ]
    return templates.TemplateResponse('project.html', ctx(request,u,project=p,selectable_projects=selectable_projects,chats=chats,archived_chats=archived_chats,active_chat=active,messages=messages,tasks=tasks,task_counts=task_counts,files=files,current_files=current_files,outputs=outputs,file_map=file_map,memories=memories,manifests=manifests,events=events,library_count=library_count,capabilities=capabilities,view=view,
        project_role=role,project_role_label=ROLE_LABELS.get(role,role),can_edit=can_edit_project(db,u,p),can_manage=can_manage_project(db,u,p),
        github_status=github_status,github_link=github_link,project_focus=project_focus,
        project_goal_preview=project_goal_preview,project_scope_preview=project_scope_preview,project_has_activity=project_has_activity,
        project_mode=project_mode_name,project_journey=project_journey,
        gh_workspace=github_workspace(github_link),
        project_timeline=project_timeline,pending_schedule=pending_schedule,timeline_sync=timeline_sync,
        website_url=website_url,core_state=core_state,
        can_import_portfolio=is_superadmin(u),
        project_people=project_people(db,p),project_spec=spec,stages=stages,stage_alerts=stage_alerts,stage_statuses=STAGE_STATUSES,document_memories=document_memories,task_groups=task_groups,fresh_link=fresh_link,fresh_key_error=fresh_error,fresh_key_requests=fresh_requests,manifest_info=manifest_info,proposals=proposals,pending_action_data=pending_action_data,latest_pending_ids=latest_pending_ids,
        notice=request.query_params.get('notice',''),notice_url=request.query_params.get('notice_url',''),notice_label=request.query_params.get('notice_label','Otevřít'),error=request.query_params.get('error','')))

@app.post('/projects/{project_id}/staging/preview')
def set_staging_preview(request:Request,project_id:int,url:str=Form(''),db:Session=Depends(get_db)):
    from .services.staging_preview import preview_url
    u=require_user(request,db)
    p=get_project_or_404(db,u,project_id,manage=True)
    if not is_superadmin(u) or p.status=='archived':raise HTTPException(403)
    cleaned=preview_url(url)
    if url.strip() and not cleaned:
        return RedirectResponse(f'/projects/{p.id}?view=staging&error='+quote('Použij samostatnou HTTPS staging subdoménu Fresh Crackers, bez hesel, parametrů a cesty.'),303)
    row=db.scalar(select(ProjectMemory).where(ProjectMemory.project_id==p.id,ProjectMemory.kind=='staging_preview_url').order_by(ProjectMemory.id.desc()))
    if row:
        row.content=cleaned
        row.verified=False
    elif cleaned:
        db.add(ProjectMemory(project_id=p.id,kind='staging_preview_url',title='Staging URL',content=cleaned,verified=False))
    db.commit()
    return RedirectResponse(f'/projects/{p.id}?view=staging&notice='+quote('Adresa náhledu uložena. Nasazený build zatím není ověřený.'),303)

@app.post('/projects/{project_id}/mode')
def choose_existing_project_mode(request: Request, project_id: int,
                                 project_mode_choice: str=Form(...),
                                 db: Session=Depends(get_db)):
    """Assign an existing project a user-chosen journey; preserve all other data."""
    u=require_user(request, db)
    p=get_project_or_404(db, u, project_id, write=True)
    if project_mode_choice not in ('wordpress', 'github', 'general'):
        raise HTTPException(400, 'Neznámý typ projektu.')
    save_project_spec_value(db, p.id, 'project_type', selected_project_type(project_mode_choice))
    p.updated_at=datetime.utcnow()
    db.add(ProjectEvent(project_id=p.id, user_id=u.id, event_type='project_mode_selected',
                        detail='Uživatel zvolil zaměření projektu: ' + project_mode_choice))
    db.commit()
    return RedirectResponse(f'/projects/{p.id}?view=development', 303)


@app.post('/projects/{project_id}/website-url')
def save_declared_website_url(request: Request, project_id: int,
                              website_url: str=Form(...), db: Session=Depends(get_db)):
    """Store declared WordPress URL without contacting the given host."""
    u=require_user(request, db)
    p=get_project_or_404(db, u, project_id, manage=True)
    # Existing legacy and GitHub-linked projects may also connect WordPress.
    # Project ownership and the explicit form action authorize this operation.
    if fresh_core_state(db, p.id)['has_key']:
        return RedirectResponse(
            f'/projects/{p.id}?view=website&error=' +
            quote('Nejdříve odpoj stávající Fresh Core. Přístupový klíč zůstává vázán na ověřený web.'), 303
        )
    try:
        url=validate_site_url(website_url)
        if not url:
            raise ValueError('Zadej adresu WordPress webu.')
    except ValueError as exc:
        return RedirectResponse(f'/projects/{p.id}?view=website&error=' +
                                quote(str(exc)[:250]) + '#fresh-core-pripojeni', 303)
    existing=db.scalar(select(ProjectMemory).where(
        ProjectMemory.project_id == p.id, ProjectMemory.kind == 'wordpress_site_url'
    ).order_by(ProjectMemory.id.desc()))
    if existing:
        existing.content=url
        existing.verified=False
    else:
        db.add(ProjectMemory(project_id=p.id, kind='wordpress_site_url',
                             title='Adresa webu (zadána uživatelem, neověřená)',
                             content=url, verified=False))
    p.updated_at=datetime.utcnow()
    db.add(ProjectEvent(project_id=p.id,user_id=u.id,event_type='wordpress_url_declared',
                        detail='Uživatel uvedl adresu WordPress webu (neověřeno).'))
    db.commit()
    return RedirectResponse(f'/projects/{p.id}?view=website&notice=' +
                            quote('Adresa webu byla uložena. Teď můžeš připojit Fresh Core.') +
                            '#fresh-core-pripojeni', 303)


# Fresh Core: manifest reader and write-ping only; no write operation.
@app.post('/projects/{project_id}/fresh-core/manifest-connect')
def fresh_core_manifest_connect(request: Request, project_id: int,
                                manifest_url: str=Form(...),
                                db: Session=Depends(get_db)):
    user=require_user(request, db)
    project=get_project_or_404(db, user, project_id, manage=True)
    # Existing legacy and GitHub-linked projects may also connect WordPress.
    # Project ownership and the explicit form action authorize this operation.
    site=db.scalar(select(ProjectMemory).where(
        ProjectMemory.project_id == project.id,
        ProjectMemory.kind == 'wordpress_site_url'
    ).order_by(ProjectMemory.id.desc()))
    try:
        connect_manifest(db, project.id, user.id, manifest_url,
                         site.content if site and site.content else None)
    except FreshCoreError as exc:
        db.rollback()
        db.add(ProjectEvent(project_id=project.id, user_id=user.id,
                            event_type='fresh_core_manifest_failed',
                            detail='Manifest handshake failed; no credential stored.'))
        db.commit()
        return RedirectResponse(
            f'/projects/{project.id}?view=website&error=' +
            quote(str(exc)[:220]) + '#fresh-core-pripojeni', 303)
    return RedirectResponse(
        f'/projects/{project.id}?view=website&notice=' +
        quote('Manifest ověřen. Web a jeho inventura byly uloženy; klíč zůstává skrytý.') +
        '#fresh-core-pripojeni', 303)


@app.post('/projects/{project_id}/fresh-core/write-verify')
def fresh_core_write_verify(request: Request, project_id: int,
                            write_key: str=Form(...), db: Session=Depends(get_db)):
    user=require_user(request, db)
    project=get_project_or_404(db, user, project_id, manage=True)
    if project.status == 'archived':
        raise HTTPException(409, 'Archivovaný projekt nelze připojovat.')
    site=(fresh_core_state(db, project.id).get('snapshot') or {}).get('site_url')
    try:
        if not site:
            raise FreshCoreError('Nejdřív ověř manifest nebo REST čtení webu.')
        connect_write_key(db, project.id, user.id, site, write_key)
    except FreshCoreError as exc:
        db.rollback()
        db.add(ProjectEvent(project_id=project.id, user_id=user.id,
                            event_type='fresh_core_write_ping_failed',
                            detail='Write ping failed; no credential stored.'))
        db.commit()
        return RedirectResponse(
            f'/projects/{project.id}?view=website&error=' +
            quote(str(exc)[:220]) + '#fresh-core-pripojeni', 303)
    return RedirectResponse(
        f'/projects/{project.id}?view=website&notice=' +
        quote('Write Key ověřen. Karel zatím nic do WordPressu nezapisuje.') +
        '#fresh-core-pripojeni', 303)


# Fresh Core 0.7.8 – only authenticated READ; no WordPress writes.
@app.post('/projects/{project_id}/fresh-core/connect')
def fresh_core_connect(request: Request, project_id: int,
                       access_key: str=Form(...), db: Session=Depends(get_db)):
    user=require_user(request, db)
    project=get_project_or_404(db, user, project_id, manage=True)
    # Existing legacy and GitHub-linked projects may also connect WordPress.
    # Project ownership and the explicit form action authorize this operation.
    site=db.scalar(select(ProjectMemory).where(
        ProjectMemory.project_id == project.id,
        ProjectMemory.kind == 'wordpress_site_url'
    ).order_by(ProjectMemory.id.desc()))
    if not site or not site.content:
        return RedirectResponse(
            f'/projects/{project.id}?view=website&error=' +
            quote('Nejdříve ulož adresu svého WordPress webu.'), 303)
    try:
        snapshot=connect_readonly(db, project.id, user.id, site.content, access_key)
    except FreshCoreError as exc:
        db.rollback()
        db.add(ProjectEvent(project_id=project.id, user_id=user.id,
                            event_type='fresh_core_connect_failed', detail='READ handshake failed (no secrets).'))
        db.commit()
        return RedirectResponse(
            f'/projects/{project.id}?view=website&error=' + quote(str(exc)[:240]), 303)
    return RedirectResponse(
        f'/projects/{project.id}?view=website&notice=' +
        quote('Spojení se podařilo ověřit. Karel má nový čtecí snímek WordPressu (bez zápisu).'), 303)


@app.post('/projects/{project_id}/fresh-core/refresh')
def fresh_core_refresh(request: Request, project_id: int,
                       db: Session=Depends(get_db)):
    user=require_user(request, db)
    project=get_project_or_404(db, user, project_id, write=True)
    if project.status == 'archived':
        raise HTTPException(409, 'Archivovaný projekt nesynchronizujeme.')
    stored=fresh_core_state(db, project.id)
    # Always target the host that was previously authenticated, not an editable
    # user URL. This prevents sending a stored key to a changed destination.
    trusted_site=(stored['snapshot'] or {}).get('site_url', '')
    if not trusted_site:
        return RedirectResponse(
            f'/projects/{project.id}?view=website&error=' +
            quote('Nejdříve dokonči propojení Fresh Core.'), 303)
    try:
        refresh_connected(db, project.id, user.id, trusted_site)
    except FreshCoreError as exc:
        db.rollback()
        db.add(ProjectEvent(project_id=project.id, user_id=user.id,
                            event_type='fresh_core_refresh_failed', detail='READ refresh failed (no secrets).'))
        db.commit()
        return RedirectResponse(
            f'/projects/{project.id}?view=website&error=' +
            quote(str(exc)[:240]), 303)
    return RedirectResponse(
        f'/projects/{project.id}?view=website&notice=' +
        quote('Fresh Core data byla znovu ověřena a porovnána s předchozím stavem.') +
        '#fresh-core-pripojeni', 303)


@app.post('/projects/{project_id}/fresh-core/disconnect')
def fresh_core_disconnect(request: Request, project_id: int,
                          confirmed: str=Form(''), db: Session=Depends(get_db)):
    user=require_user(request, db)
    project=get_project_or_404(db, user, project_id, manage=True)
    if confirmed != 'disconnect':
        raise HTTPException(400, 'Odpojení musíš výslovně potvrdit.')
    disconnect_readonly(db, project.id, user.id)
    return RedirectResponse(
        f'/projects/{project.id}?view=website&notice=' +
        quote('Fresh Core byl odpojen. Ve WordPressu obnov přístupové klíče nebo token manifestu.'),303)


@app.post('/projects/{project_id}/edit')
def edit_project(request:Request, project_id:int, name:str=Form(...), description:str=Form(''), db:Session=Depends(get_db)):
    u=require_user(request,db); p=get_project_or_404(db,u,project_id,write=True)
    new_name=(name or '').strip()
    new_description=(description or '').strip()
    if not new_name:
        return RedirectResponse(f'/projects/{p.id}?view=manage&error='+
                                quote('Název projektu nesmí být prázdný.'),303)
    if len(new_name)>255 or len(new_description)>2000:
        return RedirectResponse(f'/projects/{p.id}?view=manage&error='+
                                quote('Název nebo popis projektu překračuje povolenou délku.'),303)
    before=p.name
    p.name=new_name
    p.description=new_description or None
    p.updated_at=datetime.utcnow()
    db.add(ProjectEvent(project_id=p.id,user_id=u.id,event_type='project_updated',
                        detail='Údaje projektu byly upraveny; název změněn.' if before!=new_name
                               else 'Popis nebo základní údaje projektu byly upraveny.'))
    db.commit()
    return RedirectResponse(f'/projects/{p.id}?view=manage&notice='+
                            quote('Název a popis projektu byly uloženy.'),303)

@app.post('/projects/{project_id}/spec/field')
def edit_project_spec_field(request:Request,project_id:int,kind:str=Form(...),value:str=Form(''),previous:str=Form(''),db:Session=Depends(get_db)):
    u=require_user(request,db)
    p=get_project_or_404(db,u,project_id,write=True)
    if p.status=='archived' or kind not in PROJECT_SPEC_KINDS or kind=='project_type':raise HTTPException(403)
    if len(value)>10000:raise HTTPException(400,"Příliš dlouhý obsah.")
    if project_spec(db,p.id).get(kind,'')!=previous:
        raise HTTPException(409,"Projektové pole se mezitím změnilo. Zkopíruj rozepsaný obsah a načti novou verzi.")
    save_project_spec_value(db,p.id,kind,value)
    p.updated_at=datetime.utcnow()
    db.add(ProjectEvent(project_id=p.id,user_id=u.id,event_type='project_spec_updated',detail='Upraveno pole '+kind))
    db.commit()
    return RedirectResponse(f'/projects/{p.id}?view=docs&notice='+quote('Lokální projektový údaj uložen.'),303)

@app.post('/projects/{project_id}/spec')
def edit_project_spec(request:Request, project_id:int, purpose:str=Form(''), project_type:str=Form(''), business_goal:str=Form(''), functional_goal:str=Form(''), project_scope:str=Form(''), project_deadline:str=Form(''), project_plan:str=Form(''), db:Session=Depends(get_db)):
    u=require_user(request,db); p=get_project_or_404(db,u,project_id,write=True)
    values=locals().copy()
    for kind in PROJECT_SPEC_KINDS:
        save_project_spec_value(db,p.id,kind,values.get(kind,''))
    p.updated_at=datetime.utcnow()
    db.add(ProjectEvent(project_id=p.id,user_id=u.id,event_type='project_spec_updated',detail='Projektová mapa byla aktualizována.'))
    db.commit()
    return RedirectResponse(f'/projects/{p.id}?view=development&notice='+quote('Projektovou mapu jsem uložil.'),303)

@app.post('/projects/{project_id}/workflow/{stage_no}')
def update_project_stage(request:Request,project_id:int,stage_no:int,
    objective:str=Form(''),acceptance:str=Form(''),start_date:str=Form(''),
    due_date:str=Form(''),note:str=Form(''),status:str=Form('planned'),db:Session=Depends(get_db)):
    u=require_user(request,db); project=get_project_or_404(db,u,project_id,write=True)
    if stage_no not in range(1,8): raise HTTPException(404)
    stages=get_stages(db,project_id); st=stages[stage_no-1]
    if status not in STAGE_STATUSES: raise HTTPException(400,'Neplatný stav etapy')
    def parse_date(value):
        if not value: return None
        try: return datetime.strptime(value,'%Y-%m-%d')
        except ValueError: raise HTTPException(400,'Neplatné datum')
    start=parse_date(start_date); due=parse_date(due_date)
    if start and due and start>due: raise HTTPException(400,'Začátek nesmí být po termínu')
    # No skipping gates: preceding stages must be accepted before activating/completing later ones.
    if status in ('active','completed') and any(prev.status!='completed' for prev in stages[:stage_no-1]):
        raise HTTPException(409,'Nejdřív schval předchozí etapy. Plánovat termíny můžeš předem.')
    if status=='completed' and not (acceptance.strip() and objective.strip()):
        raise HTTPException(400,'Pro schválení vyplň výstup a kritéria převzetí')
    if status=='completed' and not st.completed_at: st.completed_at=datetime.utcnow()
    elif status!='completed': st.completed_at=None
    change={'before':{'status':st.status,'due':st.due_date.isoformat() if st.due_date else None},
            'after':{'status':status,'due':due.isoformat() if due else None},'stage':stage_no}
    st.objective=objective.strip()[:10000];st.acceptance=acceptance.strip()[:10000]
    st.note=note.strip()[:10000];st.start_date=start;st.due_date=due;st.status=status;st.updated_at=datetime.utcnow()
    project.updated_at=datetime.utcnow()
    db.add(ProjectEvent(project_id=project_id,user_id=u.id,event_type='workflow_stage_updated',detail=json.dumps(change,ensure_ascii=False)))
    db.commit()
    return RedirectResponse(f'/projects/{project_id}?view=development#workflow',303)

@app.post('/projects/{project_id}/chats/{chat_id}/rename')
def rename_chat(request:Request, project_id:int, chat_id:int, title:str=Form(...), db:Session=Depends(get_db)):
    u=require_user(request,db); p=get_project_or_404(db,u,project_id,write=True)
    c=db.get(Chat,chat_id)
    if not c or c.project_id!=p.id: raise HTTPException(404)
    c.title=title.strip() or c.title; c.updated_at=datetime.utcnow()
    db.commit()
    return RedirectResponse(f'/projects/{p.id}?view=chat&chat_id={c.id}',303)

@app.post('/projects/{project_id}/chats/{chat_id}/archive')
def archive_chat(request:Request, project_id:int, chat_id:int, archived:int=Form(1), db:Session=Depends(get_db)):
    u=require_user(request,db); p=get_project_or_404(db,u,project_id,write=True)
    c=db.get(Chat,chat_id)
    if not c or c.project_id!=p.id: raise HTTPException(404)
    c.is_archived=bool(archived); c.updated_at=datetime.utcnow()
    db.add(ProjectEvent(project_id=p.id,user_id=u.id,event_type='chat_archived' if c.is_archived else 'chat_restored',detail=c.title))
    db.commit()
    return RedirectResponse(f'/projects/{p.id}?view=chat',303)

@app.post('/projects/{project_id}/chats/{chat_id}/delete')
def delete_chat(request:Request, project_id:int, chat_id:int, db:Session=Depends(get_db)):
    u=require_user(request,db); p=get_project_or_404(db,u,project_id,write=True)
    c=db.get(Chat,chat_id)
    if not c or c.project_id!=p.id: raise HTTPException(404)
    if not c.is_archived:
        return redirect_project(p.id,error='Chat lze smazat až po archivaci.')
    # Zachováme projektová data, ale odpojíme je od mazaného chatu.
    for task in db.scalars(select(Task).where(Task.chat_id==c.id)).all(): task.chat_id=None
    for pf in db.scalars(select(ProjectFile).where(ProjectFile.chat_id==c.id)).all(): pf.chat_id=None
    for msg in db.scalars(select(Message).where(Message.chat_id==c.id)).all(): db.delete(msg)
    title=c.title
    db.delete(c)
    db.add(ProjectEvent(project_id=p.id,user_id=u.id,event_type='chat_deleted',detail=title))
    db.commit()
    return redirect_project(p.id,notice='Archivovaný chat byl smazán.')

@app.post('/projects/{project_id}/archive')
def archive_project(request:Request, project_id:int, archived:int=Form(1), db:Session=Depends(get_db)):
    u=require_user(request,db); p=get_project_or_404(db,u,project_id,manage=True)
    p.status='archived' if bool(archived) else 'active'; p.updated_at=datetime.utcnow()
    db.add(ProjectEvent(project_id=p.id,user_id=u.id,event_type='project_archived' if p.status=='archived' else 'project_restored',detail=p.name))
    db.commit()
    return RedirectResponse(
        f'/projects/{p.id}?view=manage&notice='+
        quote('Projekt byl přesunut do archivu.' if p.status=='archived' else 'Projekt byl obnoven z archivu.'),303)

@app.post('/projects/{project_id}/delete')
def delete_project(request:Request, project_id:int, confirmation_name:str=Form(''),
                   db:Session=Depends(get_db)):
    u=require_user(request,db); p=get_project_or_404(db,u,project_id,manage=True)
    if (p.status or 'active')!='archived':
        return redirect_project(p.id,error='Projekt lze smazat až po archivaci.')
    if confirmation_name.strip() != p.name:
        return redirect_project(p.id,error='Pro trvalé smazání opiš přesný název projektu.')
    # Every FK referencing projects.id must be deleted in a single DB
    # transaction, including stages and GitHub link introduced after v1.
    chats=db.scalars(select(Chat).where(Chat.project_id==p.id)).all()
    chat_ids=[c.id for c in chats]
    if chat_ids:
        for msg in db.scalars(select(Message).where(Message.chat_id.in_(chat_ids))).all():
            db.delete(msg)
    files=db.scalars(select(ProjectFile).where(ProjectFile.project_id==p.id)).all()
    file_names=[row.stored_name for row in files]
    for pf in files: pf.parent_file_id=None
    db.flush()
    for pf in files: db.delete(pf)
    db.flush()
    for model in (Task, ProjectMemory, ProjectEvent, ProjectMember, ProjectInvitation,
                  ProjectStage, GitHubRepoLink):
        for row in db.scalars(select(model).where(model.project_id==p.id)).all():
            db.delete(row)
    for c in chats: db.delete(c)
    db.delete(p)
    # Only after a successful commit may the physical files be removed.
    db.commit()
    for stored_name in file_names:
        try: absolute_path(stored_name).unlink(missing_ok=True)
        except (OSError, ValueError): pass
    try: shutil.rmtree(settings.uploads_dir / str(project_id), ignore_errors=True)
    except OSError: pass
    return RedirectResponse('/?notice='+quote('Projekt byl trvale smazán.'),303)

@app.post('/projects/{project_id}/chat/{chat_id}/actions/approve')
def approve_chat_actions(request:Request, project_id:int, chat_id:int, return_view:str=Form('chat'), db:Session=Depends(get_db)):
    u=require_user(request,db); p=get_project_or_404(db,u,project_id,write=True)
    c=db.get(Chat,chat_id)
    if not c or c.project_id!=p.id: raise HTTPException(404)
    rows=pending_group(db,p.id,chat_id=c.id)
    if not rows:
        where = (f'/projects/{p.id}?view=development'
                 if return_view == 'development'
                 else f'/projects/{p.id}?view=chat&chat_id={c.id}')
        return RedirectResponse(where+'&error='+quote(
            'Není žádný aktuální návrh ke schválení.'),303)
    batch=execute_pending_group(db,p,rows,u.id)
    db.add(ProjectEvent(project_id=p.id,user_id=u.id,event_type='karel_action_approved',detail=json.dumps(batch,ensure_ascii=False)[:1800]))
    notice='Schváleno a provedeno.' if batch.get('ok') else ('Schváleno, část změn se nepodařila provést.' if batch.get('partial') else 'Schválení se nepodařilo provést.')
    result=(batch.get('results') or [{}])[0] if batch.get('results') else {}
    target_url=result.get('target_url','') if batch.get('ok') else ''
    label='Otevřít výsledek'
    typ=result.get('type')
    if typ=='update_project_map': label='Otevřít zadání projektu'
    elif typ=='update_workflow_stage': label='Otevřít workflow projektu'
    elif typ in ('create_task','update_task','archive_task','delete_task'): label='Otevřít Úkoly'
    elif typ in ('save_library_item','update_library_item'): label='Otevřít Knihovnu'
    elif typ=='update_project': label='Otevřít projekt'
    db.add(Message(chat_id=c.id,user_id=None,role='assistant',content=action_result_text(batch)))
    db.commit()
    sync_state=sync_after_approved_action(db,p,u,batch.get('results',[]))
    if sync_state:
        sync_note=('GitHub dokument: ověřeně synchronizován.' if
                   sync_state['state']=='synced' else
                   'GitHub dokument čeká na synchronizaci: '+
                   str(sync_state.get('reason') or sync_state['state']))
        db.add(Message(chat_id=c.id,user_id=None,role='assistant',
                       content=sync_note))
        db.commit()
        if sync_state['state'] != 'synced':
            notice += ' GitHub dokument čeká: '+sync_state['state']+'.'
    if return_view == 'development':
        # A button embedded in Pipeline must return to the actual result,
        # not unexpectedly redirect back into the long chat history.
        if batch.get('ok') and typ == 'approve_project_schedule':
            return RedirectResponse(
                f'/projects/{p.id}?view=development&notice=' +
                quote(notice+' GitHub Issues/Projects nebyly změněny.') +
                '#project-timeline',303)
        first_error = (batch.get('errors') or [{}])[0].get('error') or notice
        return RedirectResponse(
            f'/projects/{p.id}?view=development&error=' +
            quote(str(first_error)) + '#project-timeline',303)
    url=f'/projects/{p.id}?view=chat&chat_id={c.id}&notice='+quote(notice)
    if target_url:
        url += '&notice_url='+quote(target_url,safe='')+'&notice_label='+quote(label)
    return RedirectResponse(url+'#bottom',303)

@app.post('/projects/{project_id}/chat/{chat_id}/actions/{action_id}/choose-field')
def choose_action_field(request:Request, project_id:int, chat_id:int, action_id:int, field:str=Form(...), db:Session=Depends(get_db)):
    u=require_user(request,db); p=get_project_or_404(db,u,project_id,write=True)
    c=db.get(Chat,chat_id)
    if not c or c.project_id!=p.id: raise HTTPException(404)
    row=db.get(ProjectMemory,action_id)
    if not row or row.project_id!=p.id or row.kind!='pending_action': raise HTTPException(404)
    try:
        data=choose_pending_field(row,field)
    except ValueError as exc:
        return RedirectResponse(f'/projects/{p.id}?view=chat&chat_id={c.id}&error='+quote(str(exc)),303)
    db.add(ProjectEvent(project_id=p.id,user_id=u.id,event_type='karel_action_target_selected',detail=row.title))
    db.commit()
    return RedirectResponse(f'/projects/{p.id}?view=chat&chat_id={c.id}#bottom',303)

@app.post('/projects/{project_id}/schedule/sync-github')
def retry_approved_schedule_sync(request:Request, project_id:int,
                                 db:Session=Depends(get_db)):
    u=require_user(request,db)
    p=get_project_or_404(db,u,project_id,write=True)
    if not is_superadmin(u):
        raise HTTPException(403, 'GitHub publikování smí provádět jen správce.')
    if not latest_approved_row(db,p.id):
        return redirect_project(p.id,error='Nejdříve schval datumovaný harmonogram.')
    # No new schedule approval or edit; retry projection of a PREVIOUSLY
    # approved, versioned local plan.
    result=sync_after_approved_action(db,p,u,[{'type':'approve_project_schedule'}])
    if result['state']=='synced':
        note='Schválený harmonogram je ověřeně publikovaný v GitHubu.'
        return RedirectResponse(
            f'/projects/{p.id}?view=development&notice='+quote(note)+
            '#project-timeline',303)
    return RedirectResponse(
        f'/projects/{p.id}?view=development&error='+quote(
            'GitHub publikování se nepodařilo: '+
            str(result.get('reason') or result['state']))+
        '#project-timeline',303)


@app.post('/projects/{project_id}/actions/confirm-latest')
def confirm_latest_actions(request:Request, project_id:int, db:Session=Depends(get_db)):
    u=require_user(request,db); p=get_project_or_404(db,u,project_id,write=True)
    rows=pending_group(db,p.id)
    if not rows:
        return redirect_project(p.id,error='Není žádný čekající návrh k potvrzení.')
    batch=execute_pending_group(db,p,rows,u.id)
    db.add(ProjectEvent(project_id=p.id,user_id=u.id,event_type='karel_action_batch_confirmed',detail=json.dumps(batch,ensure_ascii=False)[:1800]))
    db.commit()
    sync_state=sync_after_approved_action(db,p,u,batch.get('results',[]))
    note=('. GitHub dokument: '+str(sync_state['state']) if sync_state else '')
    return RedirectResponse(f'/projects/{p.id}?view=chat&notice='+
                            quote(action_result_text(batch)+note),303)

@app.post('/projects/{project_id}/actions/{action_id}/confirm')
def confirm_action(request:Request, project_id:int, action_id:int, db:Session=Depends(get_db)):
    u=require_user(request,db); p=get_project_or_404(db,u,project_id,write=True)
    row=db.get(ProjectMemory,action_id)
    if not row or row.project_id!=p.id or row.kind!='pending_action': raise HTTPException(404)
    try:
        result=execute_pending_action(db,p,row,u.id)
        db.commit()
    except ValueError as exc:
        db.rollback(); return redirect_project(p.id,error=str(exc))
    # The approved DB state is durable before any external HTTP write.
    sync_state=sync_after_approved_action(db,p,u,[result])
    note=('. GitHub dokument: '+str(sync_state['state']) if sync_state else '')
    return RedirectResponse(f'/projects/{p.id}?view=chat&notice='+
                            quote('Změna byla uložena do Karla.'+note),303)

@app.post('/projects/{project_id}/actions/{action_id}/dismiss')
def dismiss_action(request:Request, project_id:int, action_id:int, db:Session=Depends(get_db)):
    u=require_user(request,db); p=get_project_or_404(db,u,project_id,write=True)
    row=db.get(ProjectMemory,action_id)
    if not row or row.project_id!=p.id or row.kind!='pending_action': raise HTTPException(404)
    dismiss_pending_action(row)
    db.add(ProjectEvent(project_id=p.id,user_id=u.id,event_type='karel_action_dismissed',detail=row.title))
    db.commit()
    return RedirectResponse(f'/projects/{p.id}?view=chat&notice='+quote('Návrh jsem zamítl.'),303)

@app.post('/projects/{project_id}/tasks')
def add_task(request:Request, project_id:int, chat_id:int|None=Form(None), title:str=Form(...), description:str=Form(''), db:Session=Depends(get_db)):
    u=require_user(request,db); p=get_project_or_404(db,u,project_id,write=True)
    if chat_id is not None: require_chat_in_project(db,p.id,chat_id)
    db.add(Task(project_id=p.id,chat_id=chat_id,title=title.strip(),description=description.strip() or None,status='todo')); db.commit()
    return RedirectResponse(f'/projects/{p.id}?view=tasks',303)

@app.post('/tasks/{task_id}/edit')
def task_edit(request:Request, task_id:int, title:str=Form(...), description:str=Form(''), db:Session=Depends(get_db)):
    u=require_user(request,db); t=db.get(Task,task_id)
    if not t: raise HTTPException(404)
    p=get_project_or_404(db,u,t.project_id,write=True)
    t.title=title.strip() or t.title; t.description=description.strip() or None; t.updated_at=datetime.utcnow()
    db.add(ProjectEvent(project_id=p.id,user_id=u.id,event_type='task_updated',detail=f'TASK-{t.id}: {t.title}'))
    db.commit(); return RedirectResponse(f'/projects/{p.id}?view=tasks',303)

@app.post('/tasks/{task_id}/status')
def task_status(request:Request, task_id:int, status:str=Form(...), db:Session=Depends(get_db)):
    u=require_user(request,db); t=db.get(Task,task_id)
    if not t: raise HTTPException(404)
    p=get_project_or_404(db,u,t.project_id,write=True)
    if status not in STATUS_LABELS: raise HTTPException(400)
    t.status=status; t.updated_at=datetime.utcnow();
    if status=='done': t.completed_at=datetime.utcnow()
    db.add(ProjectEvent(project_id=p.id,user_id=u.id,event_type='task_status_changed',detail=f'TASK-{t.id}: {STATUS_LABELS.get(status,status)}'))
    db.commit(); return RedirectResponse(f'/projects/{p.id}?view=tasks',303)


@app.post('/tasks/{task_id}/delete')
def task_delete(request:Request, task_id:int, db:Session=Depends(get_db)):
    u=require_user(request,db); t=db.get(Task,task_id)
    if not t: raise HTTPException(404)
    p=get_project_or_404(db,u,t.project_id,write=True)
    if t.status!='archived':
        return redirect_project(p.id,error='Úkol lze trvale smazat až po archivaci.')
    title=t.title
    for pf in db.scalars(select(ProjectFile).where(ProjectFile.task_id==t.id)).all(): pf.task_id=None
    db.flush()
    db.delete(t)
    db.add(ProjectEvent(project_id=p.id,user_id=u.id,event_type='task_deleted',detail=f'TASK-{task_id}: {title}'))
    db.commit()
    return RedirectResponse(f'/projects/{p.id}?view=tasks&notice='+quote('Archivovaný úkol byl smazán.'),303)

@app.post('/files/{file_id}/archive')
def archive_project_file(request:Request, file_id:int, archived:int=Form(1),
                         db:Session=Depends(get_db)):
    u=require_user(request,db)
    pf=db.get(ProjectFile,file_id)
    if not pf: raise HTTPException(404)
    project=get_project_or_404(db,u,pf.project_id,write=True)
    pf.status='archived' if archived else 'current'
    db.add(ProjectEvent(project_id=project.id,user_id=u.id,
                        event_type='file_archived' if archived else 'file_restored',
                        detail='FILE-'+str(pf.id)+': '+pf.name[:120]))
    db.commit()
    return RedirectResponse(f'/projects/{project.id}?view=files',303)


@app.post('/files/{file_id}/delete')
def delete_archived_project_file(request:Request, file_id:int,
                                 db:Session=Depends(get_db)):
    u=require_user(request,db)
    pf=db.get(ProjectFile,file_id)
    if not pf: raise HTTPException(404)
    project=get_project_or_404(db,u,pf.project_id,write=True)
    if pf.status != 'archived':
        raise HTTPException(409,'Soubor lze smazat až po archivaci.')
    for row in db.scalars(select(ProjectFile).where(
        ProjectFile.parent_file_id==pf.id)).all():
        row.parent_file_id=None
    stored_name=pf.stored_name
    filename=pf.name[:120]
    db.delete(pf)
    db.add(ProjectEvent(project_id=project.id,user_id=u.id,
                        event_type='file_deleted',detail=filename))
    db.commit()
    try: absolute_path(stored_name).unlink(missing_ok=True)
    except (OSError, ValueError): pass
    return RedirectResponse(f'/projects/{project.id}?view=files',303)


@app.get('/files/{file_id}')
def download_file(request:Request,file_id:int,db:Session=Depends(get_db)):
    u=require_user(request,db); f=db.get(ProjectFile,file_id)
    if not f: raise HTTPException(404)
    get_project_or_404(db,u,f.project_id)
    path=absolute_path(f.stored_name)
    if not path.exists(): raise HTTPException(404)
    return FileResponse(path, filename=f.name, media_type=f.mime_type or 'application/octet-stream')

@app.post('/projects/{project_id}/bundle')
def bundle_files(request:Request,project_id:int,chat_id:int|None=Form(None),db:Session=Depends(get_db)):
    u=require_user(request,db); p=get_project_or_404(db,u,project_id,write=True)
    if chat_id is not None: require_chat_in_project(db,p.id,chat_id)
    # Never include previously generated ZIP outputs in another exported bundle.
    src=db.scalars(select(ProjectFile).where(ProjectFile.project_id==p.id,
        ProjectFile.status=='current', ProjectFile.kind!='output').order_by(ProjectFile.id)).all()
    if not src: return RedirectResponse(f'/projects/{p.id}?view=outputs',303)
    target,size=create_bundle(p.id,src,f'{p.name.lower().replace(" ","-")}-files.zip')
    stored=f'{p.id}/{target.name}'
    pf=ProjectFile(project_id=p.id,chat_id=chat_id,name=f'{p.name}-files.zip',stored_name=stored,mime_type='application/zip',size_bytes=size,kind='output')
    db.add(pf); db.commit(); return RedirectResponse(f'/projects/{p.id}?view=outputs',303)

@app.post('/projects/{project_id}/linking/publish')
def linking_publish(request:Request, project_id:int, db:Session=Depends(get_db)):
    u=require_user(request,db); p=get_project_or_404(db,u,project_id,manage=True)
    try:
        link_id=fresh_key.publish_project(u,p,role=project_role(db,u,p))
        for person in project_people(db,p):
            if person['role']=='owner' or person['status']!='active': continue
            try: fresh_key.add_member(u,link_id,person['email'],person['role'],notify=False)
            except Exception: pass
        return redirect_project(p.id,notice='Projekt byl odeslán do Fresh Key.')
    except Exception as exc:
        return redirect_project(p.id,error=f'Odeslání do Fresh Key se nepodařilo: {exc}')

@app.post('/projects/{project_id}/linking/request/accept')
def linking_request_accept(request:Request, project_id:int, request_id:str=Form(...), db:Session=Depends(get_db)):
    u=require_user(request,db); p=get_project_or_404(db,u,project_id,manage=True)
    try:
        accepted=fresh_key.accept_link_request(u,request_id,p,role=project_role(db,u,p))
        link_id=str(accepted.get('fresh_key_id') or '')
        if link_id:
            for person in project_people(db,p):
                if person['role']=='owner' or person['status']!='active': continue
                try: fresh_key.add_member(u,link_id,person['email'],person['role'],notify=False)
                except Exception: pass
        return redirect_project(p.id,notice='Propojení bylo potvrzeno.')
    except Exception as exc:
        return redirect_project(p.id,error=f'Propojení se nepodařilo potvrdit: {exc}')

@app.post('/fresh-key/link-request/{request_id}/decline')
def linking_request_decline(request:Request, request_id:str, project_id:int=Form(0), db:Session=Depends(get_db)):
    u=require_user(request,db)
    if project_id:
        p=get_project_or_404(db,u,project_id,manage=True)
    try:
        fresh_key.decline_link_request(u,request_id)
        return redirect_project(project_id,notice='Návrh propojení byl odmítnut.') if project_id else RedirectResponse('/?notice='+quote('Návrh propojení byl odmítnut.'),303)
    except Exception as exc:
        return redirect_project(project_id,error=str(exc)) if project_id else RedirectResponse('/?error='+quote(str(exc)),303)

@app.post('/fresh-key/link-request/{request_id}/create')
def linking_request_create(request:Request, request_id:str, name:str=Form(''), description:str=Form(''), db:Session=Depends(get_db)):
    u=require_user(request,db)
    try:
        pending=fresh_key.pending_link_requests(u)
        req=next((x for x in pending if str(x.get('id') or '')==request_id),None)
        if not req or req.get('target_external_project_id'):
            raise RuntimeError('Návrh na vytvoření projektu už není aktivní.')
        project_name=(name or req.get('target_project_name') or req.get('link_name') or 'Projekt').strip()
        p=Project(owner_id=u.id,name=project_name,description=description.strip() or None,updated_at=datetime.utcnow())
        db.add(p); db.flush(); db.add(ProjectEvent(project_id=p.id,user_id=u.id,event_type='project_created',detail='Projekt vytvořen z návrhu Fresh Key.')); db.commit(); db.refresh(p)
        fresh_key.register_project(u,p,role='owner'); fresh_key.accept_link_request(u,request_id,p,role='owner')
        return redirect_project(p.id,notice='Nový projekt byl vytvořen v Karlovi a propojen po potvrzení.')
    except Exception as exc:
        db.rollback(); return RedirectResponse('/?error='+quote(str(exc)),303)

@app.post('/projects/{project_id}/members')
def project_member_add(request:Request, project_id:int, email:str=Form(...), role:str=Form('editor'), relationship:str=Form('member'), db:Session=Depends(get_db)):
    u=require_user(request,db); p=get_project_or_404(db,u,project_id,manage=True)
    email=email.strip().lower(); role=normalize_access_role(role); relationship=normalize_relationship(relationship)
    if role=='owner': role='manager'
    if not email: return redirect_project(p.id,error='Doplň e-mail.')
    if email==str((db.get(User,p.owner_id).email if db.get(User,p.owner_id) else '') or '').lower():
        return redirect_project(p.id,error='Vlastník už k projektu přístup má.')
    try:
        target=db.scalar(select(User).where(func.lower(User.email)==email))
        if target:
            row=db.scalar(select(ProjectMember).where(ProjectMember.project_id==p.id,ProjectMember.user_id==target.id))
            if not row: db.add(ProjectMember(project_id=p.id,user_id=target.id,role=role,relationship=relationship))
            else: row.role=role; row.relationship=relationship
            inv=db.scalar(select(ProjectInvitation).where(ProjectInvitation.project_id==p.id,func.lower(ProjectInvitation.email)==email))
            if inv: inv.status='accepted'; inv.updated_at=datetime.utcnow()
            message='Uživatel byl přidán do projektu.'
        else:
            inv=db.scalar(select(ProjectInvitation).where(ProjectInvitation.project_id==p.id,func.lower(ProjectInvitation.email)==email))
            if not inv:
                inv=ProjectInvitation(project_id=p.id,email=email,role=role,relationship=relationship,status='pending',invited_by=u.id); db.add(inv)
            else:
                inv.role=role; inv.relationship=relationship; inv.status='pending'; inv.invited_by=u.id; inv.updated_at=datetime.utcnow()
            message='Pozvánka k projektu byla uložena.'
        db.commit()
        action=settings.app_url.rstrip('/')+'/login'
        try: fresh_key.notify_project_share(u,email,p.name,role,action)
        except Exception: message += ' E-mail z Fresh Key se nepodařilo odeslat.'
        try:
            summary=fresh_key.project_summary(u,p,role=project_role(db,u,p))
            if summary.get('linked'): fresh_key.add_member(u,summary['fresh_key_id'],email,role,notify=False)
        except Exception: pass
        return redirect_project(p.id,notice=message)
    except Exception as exc:
        db.rollback(); return redirect_project(p.id,error=f'Sdílení se nepodařilo: {exc}')

@app.post('/projects/{project_id}/members/update')
def project_member_update(request:Request, project_id:int, email:str=Form(...), role:str=Form('editor'), relationship:str=Form('member'), db:Session=Depends(get_db)):
    u=require_user(request,db); p=get_project_or_404(db,u,project_id,manage=True)
    email=email.strip().lower(); role=normalize_access_role(role); relationship=normalize_relationship(relationship)
    if role=='owner': role='manager'
    try:
        target=db.scalar(select(User).where(func.lower(User.email)==email))
        if target:
            row=db.scalar(select(ProjectMember).where(ProjectMember.project_id==p.id,ProjectMember.user_id==target.id))
            if row: row.role=role; row.relationship=relationship
        inv=db.scalar(select(ProjectInvitation).where(ProjectInvitation.project_id==p.id,func.lower(ProjectInvitation.email)==email,ProjectInvitation.status=='pending'))
        if inv: inv.role=role; inv.relationship=relationship; inv.updated_at=datetime.utcnow()
        db.commit()
        try:
            summary=fresh_key.project_summary(u,p,role=project_role(db,u,p)); member=next((m for m in summary.get('members',[]) if str(m.get('email') or '').lower()==email),None)
            if summary.get('linked') and member: fresh_key.update_member(u,summary['fresh_key_id'],str(member.get('identity_id') or ''),role)
        except Exception: pass
        return redirect_project(p.id,notice='Role a vztah byly upraveny v Karlovi.')
    except Exception as exc:
        db.rollback(); return redirect_project(p.id,error=str(exc))

@app.post('/projects/{project_id}/members/remove')
def project_member_remove(request:Request, project_id:int, email:str=Form(...), db:Session=Depends(get_db)):
    u=require_user(request,db); p=get_project_or_404(db,u,project_id,manage=True); email=email.strip().lower()
    try:
        target=db.scalar(select(User).where(func.lower(User.email)==email))
        if target:
            row=db.scalar(select(ProjectMember).where(ProjectMember.project_id==p.id,ProjectMember.user_id==target.id))
            if row: db.delete(row)
        invites=db.scalars(select(ProjectInvitation).where(ProjectInvitation.project_id==p.id,func.lower(ProjectInvitation.email)==email,ProjectInvitation.status=='pending')).all()
        for inv in invites: db.delete(inv)
        db.commit()
        try:
            summary=fresh_key.project_summary(u,p,role=project_role(db,u,p)); member=next((m for m in summary.get('members',[]) if str(m.get('email') or '').lower()==email),None)
            if summary.get('linked') and member: fresh_key.remove_member(u,summary['fresh_key_id'],str(member.get('identity_id') or ''))
        except Exception: pass
        return redirect_project(p.id,notice='Uživatel nebo pozvánka byli z projektu odebráni.')
    except Exception as exc:
        db.rollback(); return redirect_project(p.id,error=str(exc))

@app.get('/account', response_class=HTMLResponse)
def account(request:Request,db:Session=Depends(get_db)):
    u=require_user(request,db)
    users=db.scalars(select(User).order_by(User.id)).all() if is_superadmin(u) else []
    return templates.TemplateResponse('account.html',ctx(request,u,users=users))

@app.get('/settings', response_class=HTMLResponse)
def account_settings(request: Request, db: Session=Depends(get_db)):
    u=require_user(request,db)
    # Account-wide collaborators are a read-only overview of existing project permissions.
    owned=db.scalars(select(Project).where(Project.owner_id==u.id).order_by(Project.name)).all()
    owned_ids=[p.id for p in owned]
    rows=[]
    if owned_ids:
        members=db.scalars(select(ProjectMember).where(ProjectMember.project_id.in_(owned_ids))).all()
        invitations=db.scalars(select(ProjectInvitation).where(ProjectInvitation.project_id.in_(owned_ids),ProjectInvitation.status=='pending')).all()
        project_by_id={p.id:p for p in owned}
        for m in members:
            person=db.get(User,m.user_id)
            if person:
                rows.append({'email':person.email,'name':person.name or person.email,'project':project_by_id[m.project_id], 'role':m.role,'state':'Aktivní'})
        for inv in invitations:
            rows.append({'email':inv.email,'name':inv.email,'project':project_by_id[inv.project_id], 'role':inv.role,'state':'Pozvánka'})
    return templates.TemplateResponse('settings.html',ctx(request,u,collaborators=rows,owned_projects=owned))

@app.post('/account/profile')
def update_profile(request:Request,name:str=Form(''),password:str=Form(''),db:Session=Depends(get_db)):
    u=require_user(request,db); u.name=name.strip() or None
    if password.strip():
        u.password_hash=hash_password(password.strip())
        fresh_chat_host.revoke_all(db,u.id)
    u.updated_at=datetime.utcnow(); db.commit(); return RedirectResponse('/account',303)

@app.post('/admin/fresh-chat/pair')
def admin_pair_fresh_chat(request:Request, pair_code:str=Form(...), db:Session=Depends(get_db)):
    u=require_user(request,db)
    if not is_superadmin(u): raise HTTPException(403)
    pair_code=pair_code.strip()
    if not fresh_chat_host.TOKEN.fullmatch(pair_code):
        integration_health.record('chat','failed',fresh_chat_host.PAIR_ERRORS['invalid'])
        return RedirectResponse('/admin?chat_pair=invalid',303)
    if not fresh_chat_host.configured(pairing=True):
        integration_health.record('chat','failed',fresh_chat_host.PAIR_ERRORS['configuration'])
        return RedirectResponse('/admin?chat_pair=configuration',303)
    try:
        fresh_chat_host.pair_application(db,pair_code)
        integration_health.record('chat','paired','Párování potvrzeno. Ověř projektovou relaci.')
        return RedirectResponse('/admin?chat_pair=ok#integration-chat',303)
    except fresh_chat_host.ChatHostError as exc:
        integration_health.record('chat','failed',fresh_chat_host.PAIR_ERRORS.get(exc.code,'Párování odmítnuto.'))
        return RedirectResponse('/admin?chat_pair='+exc.code,303)
    except httpx.RequestError:
        integration_health.record('chat','failed',fresh_chat_host.PAIR_ERRORS['network'])
        return RedirectResponse('/admin?chat_pair=network',303)
    except Exception:
        integration_health.record('chat','failed',fresh_chat_host.PAIR_ERRORS['remote_rejected'])
        return RedirectResponse('/admin?chat_pair=remote_rejected',303)

@app.post('/admin/integrations/check')
def admin_integration_check(request:Request, name:str=Form(...), project_id:int=Form(0), db:Session=Depends(get_db)):
    u=require_user(request,db)
    if not is_superadmin(u): raise HTTPException(403)
    if name not in integration_health.NAMES: raise HTTPException(400)
    if name=='chat':
        project=db.get(Project,project_id) if project_id else None
        role=project_role(db,u,project) if project else ''
        state,detail=fresh_chat_host.probe_session(db,u,project,role)
    else:
        project=db.get(Project,project_id) if project_id else None
        link=db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.project_id==project_id)) if project and project.status!='archived' else None
        state,detail=integration_health.github_probe(name,link)
    if not integration_health.record(name,state,detail):
        return RedirectResponse('/admin?integration_error=storage#integrations',303)
    return RedirectResponse('/admin?integration_checked='+name+'#integrations',303)

@app.post('/admin/users')
def create_user(request:Request,email:str=Form(...),name:str=Form(''),password:str=Form(...),role:str=Form('user'),db:Session=Depends(get_db)):
    u=require_user(request,db)
    if not is_superadmin(u): raise HTTPException(403)
    email=email.strip().lower()
    if db.scalar(select(User).where(User.email==email)): return RedirectResponse('/account?error=exists',303)
    db.add(User(email=email,name=name.strip() or None,password_hash=hash_password(password),role='superadmin' if role=='superadmin' else 'user')); db.commit(); return RedirectResponse('/account',303)

def _system_stats():
    disk = shutil.disk_usage(settings.storage_dir)
    mem_total = mem_available = None
    try:
        values = {}
        with open('/proc/meminfo','r',encoding='utf-8') as fh:
            for line in fh:
                key, value = line.split(':',1)
                values[key] = int(value.strip().split()[0]) * 1024
        mem_total = values.get('MemTotal')
        mem_available = values.get('MemAvailable')
    except Exception:
        pass
    try:
        load = os.getloadavg()
    except Exception:
        load = (None, None, None)
    return {
        'hostname': platform.node(),
        'python': platform.python_version(),
        'load1': load[0], 'load5': load[1], 'load15': load[2],
        'disk_total': disk.total, 'disk_used': disk.used, 'disk_free': disk.free,
        'memory_total': mem_total, 'memory_available': mem_available,
    }

@app.get('/admin', response_class=HTMLResponse)
def admin_console(request:Request, db:Session=Depends(get_db)):
    u=require_user(request,db)
    if not is_superadmin(u): raise HTTPException(403)
    users=db.scalars(select(User).order_by(User.created_at.desc(),User.id.desc())).all()
    stats={
        'users': db.scalar(select(func.count(User.id))) or 0,
        'projects': db.scalar(select(func.count(Project.id))) or 0,
        'chats': db.scalar(select(func.count(Chat.id))) or 0,
        'messages': db.scalar(select(func.count(Message.id))) or 0,
        'files': db.scalar(select(func.count(ProjectFile.id))) or 0,
        'library': db.scalar(select(func.count(LibraryItem.id))) or 0,
    }
    projects=db.scalars(select(Project).where(Project.status!='archived').order_by(Project.name)).all()
    links={l.project_id:l for l in db.scalars(select(GitHubRepoLink)).all()}
    return templates.TemplateResponse('admin.html',ctx(request,u,users=users,stats=stats,system=_system_stats(),version=APP_VERSION,db_driver=engine.url.drivername,manifest_url='/manifest.json',security_checks=collect_security_checks(settings, bootstrap_state()),chat_checks=fresh_chat_host.configuration_checks(),chat_schema_error=fresh_chat_host.session_schema_error(db),chat_pair_errors=fresh_chat_host.PAIR_ERRORS,integration_states=integration_health.summary(),self_audit_status=self_audit.chat_summary(),integration_projects=projects,integration_links=links,chat_origin=settings.app_url,chat_app_code=settings.fresh_chat_app_code,github_read_configured=bool(settings.github_read_token),github_write_configured=bool(settings.github_projects_write_token),github_write_enabled=settings.github_projects_write_enabled,github_owners_configured=bool(settings.github_allowed_owners)))

@app.post('/admin/users/{user_id}/role')
def admin_user_role(request:Request,user_id:int,role:str=Form(...),db:Session=Depends(get_db)):
    u=require_user(request,db)
    if not is_superadmin(u): raise HTTPException(403)
    target=db.get(User,user_id)
    if not target: raise HTTPException(404)
    # Hlavní supersprávce se nesmí omylem degradovat.
    if str(target.email or '').strip().lower()==settings.superadmin_email:
        target.role='superadmin'
    else:
        target.role='superadmin' if role=='superadmin' else 'user'
    target.updated_at=datetime.utcnow(); db.commit()
    return RedirectResponse('/admin',303)

@app.get('/manifest.json')
def app_manifest(request:Request,db:Session=Depends(get_db)):
    u=require_user(request,db)
    if not is_superadmin(u): raise HTTPException(403)
    return JSONResponse(build_app_manifest(db, APP_VERSION))

@app.get('/library', response_class=HTMLResponse)
def library_page(request:Request,q:str='',page:int=1,db:Session=Depends(get_db)):
    u=require_user(request,db)
    q=q.strip()[:160]
    owned=db.scalars(select(LibraryItem).where(LibraryItem.owner_id==u.id).order_by(LibraryItem.id.desc())).all()
    matches=library_catalog.search_items(owned,q)
    components=library_catalog.search_components(q)
    pages=max(1,(len(matches)+29)//30)
    page=min(max(1,page),pages)
    token=request.session.setdefault('library_search_csrf',secrets.token_urlsafe(32))
    return templates.TemplateResponse('library.html',ctx(request,u,
        items=matches[(page-1)*30:page*30],components=components,query=q,
        development_prompt=library_catalog.development_prompt(),development_standard=library_catalog.development_standard(),
        library_health=library_catalog.health(),
        result_count=len(matches)+len(components),own_count=len(matches),page=page,pages=pages,
        previous_url='/library?'+urlencode({'q':q,'page':page-1}),
        next_url='/library?'+urlencode({'q':q,'page':page+1}),
        discovery_sources=library_catalog.DISCOVERY_SOURCES,
        github_discovery_url=library_catalog.github_discovery_url(q),
        search_csrf=token,error=request.query_params.get('error','')))

@app.post('/library/search/suggest')
def library_suggest(request:Request,body:dict,db:Session=Depends(get_db)):
    u=require_user(request,db)
    expected=request.session.get('library_search_csrf','')
    supplied=request.headers.get('X-CSRF-Token','')
    if not expected or not hmac.compare_digest(expected.encode(),supplied.encode()):
        raise HTTPException(403)
    q=body.get('q')
    if not isinstance(q,str) or len(q.strip())<2:
        return JSONResponse({'results':[],'has_more':False})
    items=db.scalars(select(LibraryItem).where(LibraryItem.owner_id==u.id).order_by(LibraryItem.id.desc())).all()
    return JSONResponse(library_catalog.suggestions(items,q.strip()[:160]))

@app.post('/library')
async def library_add(request:Request,title:str=Form(...),category:str=Form('other'),description:str=Form(''),upload:UploadFile|None=File(default=None),db:Session=Depends(get_db)):
    u=require_user(request,db)
    stored=None
    if upload and upload.filename:
        try: stored,_=save_library_upload(upload,u.id)
        except ValueError as exc: return RedirectResponse('/library?error='+quote(str(exc)),303)
    item=LibraryItem(owner_id=u.id,title=title.strip(),category=(category.strip() or 'other')[:80],description=description.strip() or None,stored_name=stored,is_public=False)
    db.add(item); db.commit()
    return RedirectResponse('/library',303)

@app.post('/library/{item_id}/edit')
def library_edit(request:Request,item_id:int,title:str=Form(...),category:str=Form('other'),description:str=Form(''),db:Session=Depends(get_db)):
    u=require_user(request,db)
    item=db.get(LibraryItem,item_id)
    if not item or item.owner_id != u.id: raise HTTPException(404)
    item.title=title.strip() or item.title
    item.category=category.strip()[:80] or item.category
    item.description=description.strip() or None
    db.commit()
    return RedirectResponse('/library',303)

@app.get('/library/files/{item_id}')
def library_download(request:Request,item_id:int,db:Session=Depends(get_db)):
    u=require_user(request,db); item=db.get(LibraryItem,item_id)
    if not item or item.owner_id!=u.id or not item.stored_name: raise HTTPException(404)
    path=absolute_library_path(item.stored_name)
    if not path.exists(): raise HTTPException(404)
    return FileResponse(path,filename=Path(path).name,media_type='application/octet-stream')

@app.post('/library/{item_id}/delete')
def library_delete(request:Request,item_id:int,db:Session=Depends(get_db)):
    u=require_user(request,db); item=db.get(LibraryItem,item_id)
    if not item or item.owner_id!=u.id: raise HTTPException(404)
    stored_name=item.stored_name
    db.delete(item)
    db.commit()
    # Do not destroy the backing file before the DB deletion was committed.
    if stored_name:
        try: absolute_library_path(stored_name).unlink(missing_ok=True)
        except (OSError, ValueError): pass
    return RedirectResponse('/library',303)

@app.post('/projects/{project_id}/manifest')
def project_manifest_save(request:Request,project_id:int,url:str=Form(...),db:Session=Depends(get_db)):
    u=require_user(request,db); p=get_project_or_404(db,u,project_id,write=True)
    url=url.strip()
    # Older forms also accept Fresh Core manifests. They MUST use the
    # dedicated encrypted connector instead of generic source imports:
    # the token-bearing URL is a credential, not project documentation.
    if '/fresh-core-connector/' in urlsplit(url).path.lower():
        return fresh_core_manifest_connect(
            request, project_id, manifest_url=url, db=db
        )
    if not (url.startswith('https://') or url.startswith('http://')):
        return redirect_project(p.id,error='Manifest musí mít adresu začínající http:// nebo https://.')
    try:
        # Same HTTPS/allowlist/public-IP/redirect safeguards as chat source resolution.
        data=fetch_public_manifest(url)
        body=json.dumps(data,ensure_ascii=False,indent=2)
        row=db.scalar(select(ProjectMemory).where(ProjectMemory.project_id==p.id,ProjectMemory.kind=='manifest').order_by(ProjectMemory.id.desc()))
        if row:
            row.title=url; row.content=body; row.verified=True
        else:
            db.add(ProjectMemory(project_id=p.id,kind='manifest',title=url,content=body,verified=True))
        db.add(ProjectEvent(project_id=p.id,user_id=u.id,event_type='manifest_updated',detail=url))
        db.commit(); return redirect_project(p.id,notice='Manifest jsem načetl a uložil do kontextu projektu.')
    except Exception as exc:
        db.rollback(); return redirect_project(p.id,error=f'Manifest se nepodařilo načíst: {exc}')

@app.get('/engine/status')
async def engine_status(request:Request,db:Session=Depends(get_db)):
    require_user(request,db); ok,detail=await engine_health(); return JSONResponse({'ok':ok,'detail':detail})


@app.post('/projects/{project_id}/github/issues/suggest')
def github_issue_suggest(request:Request,project_id:int,body:dict,db:Session=Depends(get_db)):
    u=require_user(request,db)
    p=get_project_or_404(db,u,project_id)
    expected=request.session.get("issue_search_csrf","")
    supplied=request.headers.get("X-CSRF-Token","")
    if not expected or not hmac.compare_digest(expected.encode(),supplied.encode()):
        raise HTTPException(403)
    try:
        q=github_issue_search.clean_query(body.get("q",""))
    except ValueError as exc:
        raise HTTPException(400,str(exc))
    state=body.get("state","all")
    if state not in ("all","open","closed"):raise HTTPException(400)
    if len(q)<2:return JSONResponse({"results":[],"has_more":False},headers={"Cache-Control":"no-store"})
    link=db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.project_id==p.id))
    return JSONResponse(github_issue_search.suggestions(github_workspace(link),p.id,q,state),
                        headers={"Cache-Control":"no-store"})


# GitHub P1 – manual read-only repo snapshot, no writes to external GitHub.
@app.get('/projects/{project_id}/github', response_class=HTMLResponse)
def github_project_page(request: Request, project_id: int, chat_id: int | None = None, db: Session = Depends(get_db)):
    u = require_user(request, db)
    p = get_project_or_404(db, u, project_id)
    link = db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.project_id == p.id))
    try:
        snap = decode_snapshot(link.snapshot_json) if link and link.snapshot_json else {}
    except (TypeError, ValueError):
        snap = {}
    task_counts = {status: db.scalar(select(func.count(Task.id)).where(
        Task.project_id == p.id, Task.status == status)) or 0 for status in STATUS_LABELS}
    chats = db.scalars(select(Chat).where(Chat.project_id == p.id, Chat.is_archived == False)
                       .order_by(Chat.updated_at.desc(), Chat.id.desc())).all()
    active_chat = next((c for c in chats if c.id == chat_id), chats[0] if chats else None)
    recent_messages = (db.scalars(select(Message).where(Message.chat_id == active_chat.id)
                       .order_by(Message.id.desc()).limit(6)).all()[::-1] if active_chat else [])
    gh_status = github_connection_state(link, True)  # Every owner may read public GitHub repos.
    spec=project_spec(db,p.id)
    mode=project_mode(spec.get('project_type'),github_linked=bool(link))
    journey=journey_for_project(project_id=p.id,mode=mode,github=gh_status,
        has_business_goal=bool(spec.get('business_goal') or spec.get('purpose')),
        has_site_url=False,can_import=is_superadmin(u))
    return templates.TemplateResponse('github.html', ctx(
        request, u, project=p, view='github', link=link, snapshot=snap,
        github_status=gh_status,project_mode=mode,project_journey=journey,
        task_counts=type('TaskCounts', (), task_counts)(),
        active_chat=active_chat, recent_messages=recent_messages,
        can_edit=can_edit_project(db, u, p),
        can_manage=can_manage_project(db, u, p),
        github_allowed=True,
        can_import_portfolio=is_superadmin(u),
        notice=request.query_params.get('notice', '')[:300],
        error=request.query_params.get('error', '')[:300],
    ))


def github_board_write_allowed(user, project, link):
    # The server-wide PAT must never be delegated to unrelated tenants.
    if not (is_superadmin(user) and project.status!='archived' and link and
            settings.github_projects_write_enabled and settings.github_projects_write_token):
        return False
    try:
        validate_repository(link.repository_full_name, settings.github_allowed_owners)
        return True
    except GitHubSyncError:
        return False


def github_issue_editor_context(request,db,project_id,number):
    u=require_user(request,db)
    p=get_project_or_404(db,u,project_id,write=True)
    link=db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.project_id==p.id))
    if not github_board_write_allowed(u,p,link):raise HTTPException(403,"Zápis do GitHubu není povolen.")
    if type(number) is not int or number<=0:raise HTTPException(400)
    return u,p,link

@app.get('/projects/{project_id}/github/detail',response_class=HTMLResponse)
def github_live_detail(request:Request,project_id:int,number:int|None=None,path:str='',db:Session=Depends(get_db)):
    from .services import github_issue_editor as issue_editor,github_project_editor as doc_editor
    from .services.github_connector import _scrub_document
    u=require_user(request,db)
    p=get_project_or_404(db,u,project_id)
    link=db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.project_id==p.id))
    if not link:raise HTTPException(404)
    repo=link.repository_full_name
    private_mode=bool(is_superadmin(u) and settings.github_allowed_owners.strip())
    allowed=settings.github_allowed_owners if private_mode else repo.split("/",1)[0]
    try:
        with GitHubReader(token=settings.github_read_token if private_mode else "") as reader:
            if number is not None and not path:
                row=issue_editor.load(reader,repo,number,allowed)
                title="#"+str(number)+" "+row["title"]
                content=_scrub_document(row.get("body") or "")
                source_url="https://github.com/"+repo+"/issues/"+str(number)
                view="tasks"
            elif path and number is None and path in {d["path"] for d in github_workspace(link)["docs"]}:
                row=doc_editor.load(reader,repo,allowed,path)
                title=path
                content=row["body"]
                source_url="https://github.com/"+repo+"/blob/"+quote(row["head"],safe="")+"/"+quote(path,safe="/")
                view="docs"
            else:raise HTTPException(404)
    except GitHubSyncError as exc:
        return RedirectResponse(f'/projects/{p.id}?view='+('docs' if path else 'tasks')+'&error='+quote(str(exc)[:300]),303)
    response=templates.TemplateResponse('github_live_detail.html',ctx(request,u,project=p,view=view,project_mode='github',title=title,content=content,source_url=source_url))
    response.headers["Cache-Control"]="private, no-store"
    return response

def github_document_write_allowed(user,project,link):
    if not (is_superadmin(user) and project.status!='archived' and link and
            settings.github_content_write_enabled and settings.github_content_write_token):
        return False
    try:
        validate_repository(link.repository_full_name,settings.github_allowed_owners)
        return True
    except GitHubSyncError:return False

def github_doc_context(request,db,project_id,path):
    u=require_user(request,db)
    p=get_project_or_404(db,u,project_id,write=True)
    link=db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.project_id==p.id))
    if not github_document_write_allowed(u,p,link):raise HTTPException(403,"Editace dokumentace GitHubu není povolena.")
    if path not in {d["path"] for d in github_workspace(link)["docs"]}:raise HTTPException(404)
    return u,p,link

@app.get('/projects/{project_id}/github/document/edit',response_class=HTMLResponse)
def github_document_edit(request:Request,project_id:int,path:str,db:Session=Depends(get_db)):
    from .services import github_project_editor as editor
    u,p,link=github_doc_context(request,db,project_id,path)
    try:
        with GitHubReader(token=settings.github_content_write_token) as reader:
            doc=editor.load(reader,link.repository_full_name,settings.github_allowed_owners,path)
    except GitHubSyncError as exc:
        return RedirectResponse(f'/projects/{p.id}?view=docs&error='+quote(str(exc)[:300]),303)
    return templates.TemplateResponse('github_document_edit.html',ctx(request,u,project=p,view='docs',
        project_mode='github',doc=doc,editor_error=''))

@app.post('/projects/{project_id}/github/document/edit')
def github_document_save(request:Request,project_id:int,path:str=Form(...),body:str=Form(''),
        sha:str=Form(...),head:str=Form(...),db:Session=Depends(get_db)):
    from .services import github_project_editor as editor
    u,p,link=github_doc_context(request,db,project_id,path)
    try:
        with GitHubReader(token=settings.github_content_write_token) as reader:
            result=editor.propose(reader,link.repository_full_name,settings.github_allowed_owners,path,sha,head,body)
    except GitHubSyncError as exc:
        return templates.TemplateResponse('github_document_edit.html',ctx(request,u,project=p,view='docs',
            project_mode='github',doc={'path':path,'body':body[:49152],'sha':sha,'head':head},editor_error=str(exc)[:400]),status_code=409)
    notice='Dokument je beze změny.'
    if result["changed"]:
        notice='Návrh změny uložen na GitHub jako PR #'+str(result["number"])+'. Čeká na schválení.'
        try:
            link.last_synced_at=None
            link.updated_at=datetime.utcnow()
            db.add(ProjectEvent(project_id=p.id,user_id=u.id,event_type='github_document_proposed',detail='GitHub PR #'+str(result["number"])))
            db.commit()
        except Exception:db.rollback()
    return RedirectResponse(f'/projects/{p.id}?view=docs&notice='+quote(notice),303)


@app.get('/projects/{project_id}/github/issues/new',response_class=HTMLResponse)
def github_issue_create_page(request:Request,project_id:int,db:Session=Depends(get_db)):
    u,p,link=github_issue_editor_context(request,db,project_id,1)
    token=URLSafeTimedSerializer(settings.secret,salt="karel-new-issue-v1").dumps({
        "user":u.id,"project":p.id,"repo":link.repository_full_name,"nonce":secrets.token_urlsafe(24)})
    return templates.TemplateResponse('github_issue_create.html',ctx(request,u,project=p,view='tasks',
        project_mode='github',token=token,repo=link.repository_full_name,title='',body='',editor_error=''))

@app.post('/projects/{project_id}/github/issues/new')
def github_issue_create_save(request:Request,project_id:int,token:str=Form(...),title:str=Form(...),
        body:str=Form(''),db:Session=Depends(get_db)):
    from .services import github_issue_editor as editor
    from .services.github_snapshot_codec import encode_snapshot
    u,p,link=github_issue_editor_context(request,db,project_id,1)
    try:
        payload=URLSafeTimedSerializer(settings.secret,salt="karel-new-issue-v1").loads(token,max_age=3600)
    except BadSignature:
        raise HTTPException(403,"Formulář vypršel; otevři nový.")
    repo=link.repository_full_name
    if payload.get("user")!=u.id or payload.get("project")!=p.id or payload.get("repo")!=repo:
        raise HTTPException(409,"Projekt nebo repozitář se změnil.")
    if not title.strip() or len(title)>250 or len(body.encode("utf-8"))>65536:
        return templates.TemplateResponse('github_issue_create.html',ctx(request,u,project=p,view='tasks',
            project_mode='github',token=token,repo=repo,title=title[:250],body=body[:65536],
            editor_error='Zkontroluj název a rozsah popisu.'),status_code=400)
    # Reserve the one-time intent in the existing event log before remote POST.
    link=db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.id==link.id)
        .with_for_update().execution_options(populate_existing=True))
    if not link or link.repository_full_name!=repo:raise HTTPException(409,"Repozitář se změnil.")
    detail="create:"+payload["nonce"]
    used=db.scalar(select(ProjectEvent.id).where(ProjectEvent.project_id==p.id,
        ProjectEvent.event_type=="github_issue_create_intent",ProjectEvent.detail==detail).limit(1).with_for_update())
    if used:raise HTTPException(409,"Tento formulář byl již odeslán. Zkontroluj Issues na GitHubu.")
    link_id=link.id
    db.add(ProjectEvent(project_id=p.id,user_id=u.id,event_type="github_issue_create_intent",detail=detail))
    db.commit()
    try:
        with GitHubReader(token=settings.github_projects_write_token) as reader:
            result=editor.create(reader,repo,settings.github_allowed_owners,title,body)
    except GitHubSyncError as exc:
        return templates.TemplateResponse('github_issue_create.html',ctx(request,u,project=p,view='tasks',
            project_mode='github',token='',repo=repo,title=title,body=body,editor_error=str(exc)[:400]),status_code=409)
    number=result["number"]
    notice="GitHub potvrdil vytvoření Issue #"+str(number)+"."
    try:
        link=db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.id==link_id)
            .with_for_update().execution_options(populate_existing=True))
        if not link or link.repository_full_name!=repo:raise ValueError("Repozitář se změnil.")
        snap=decode_snapshot(link.snapshot_json)
        if str(snap.get("repository","")).casefold()==repo.casefold():
            rows=snap.setdefault("issues",[])
            if not any(row.get("number")==number for row in rows):
                row=editor._issue(result)
                if snap.get("overview_only"):row.pop("body_excerpt",None)
                rows.insert(0,row)
                counts=snap.setdefault("counts",{})
                counts["open_issues"]=counts.get("open_issues",sum(i.get("state")=="open" for i in rows[1:]))+1
                counts["issues_loaded"]=counts.get("issues_loaded",len(rows)-1)+1
                link.snapshot_json=encode_snapshot(snap)
        link.last_synced_at=None
        link.updated_at=datetime.utcnow()
        db.add(ProjectEvent(project_id=p.id,user_id=u.id,event_type="github_issue_created",detail="GitHub Issue #"+str(number)+" verified"))
        db.commit()
    except Exception:
        db.rollback()
        notice+=" Místní přehled obnov z GitHubu."
    integration_health.record("github_write","verified","Vytvoření a čtení Issue potvrzeno.")
    return RedirectResponse(f'/projects/{p.id}?view=tasks&notice='+quote(notice),303)

def github_dialog_payload(row,repo,can_edit):
    from .services import github_issue_editor as editor, github_status
    from .services.github_connector import _scrub_document
    lane,conflict=github_status.projection(row)
    data=editor.fields(row)
    if not can_edit:data["body"]=_scrub_document(data["body"])
    return dict(data,body_html=render_message_text(data["body"]),number=row["number"],lane=lane,status_conflict=conflict,
                lane_label=dict(GITHUB_LANES)[lane],repository=repo,
                can_edit=can_edit,can_move=can_edit and row.get("state")=="open" and not conflict,
                revision=editor.revision(row) if can_edit else "",
                milestone_title=(row.get("milestone") or {}).get("title") or "",
                url="https://github.com/"+repo+"/issues/"+str(row["number"]))

@app.get('/projects/{project_id}/github/board/issue/{number}')
def github_board_issue(request:Request,project_id:int,number:int,repository:str,db:Session=Depends(get_db)):
    """Transient live Issue detail; never write a body or comments to the board cache."""
    from .services import github_issue_editor as editor
    from .services.github_connector import _scrub_document
    headers={"Cache-Control":"private, no-store"}
    u=require_user(request,db)
    p=get_project_or_404(db,u,project_id)
    link=db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.project_id==p.id))
    if not link or link.repository_full_name.casefold()!=repository.casefold():
        return JSONResponse({"ok":False,"error":"Repozitář se změnil. Obnov nástěnku."},status_code=409,headers=headers)
    repo=link.repository_full_name
    can_edit=github_board_write_allowed(u,p,link) and can_edit_project(db,u,p)
    private_mode=bool(is_superadmin(u) and settings.github_allowed_owners.strip())
    allowed=settings.github_allowed_owners if private_mode else repo.split("/",1)[0]
    try:
        # Use the same authorization as live detail / existing Issue editor.
        token=settings.github_projects_write_token if can_edit else settings.github_read_token if private_mode else ""
        with GitHubReader(token=token) as reader:
            row=editor.load(reader,repo,number,allowed)
            data=github_dialog_payload(row,repo,can_edit)
            # One bounded request; failure does not hide the verified Issue.
            comments=None
            if row.get("comments"):
                raw=reader._request("GET",editor.endpoint(repo,number,allowed)+"/comments",
                    params={"per_page":20},optional=True)
                if isinstance(raw,list):
                    comments=[{"author":str((c.get("user") or {}).get("login") or ""),
                               "created_at":str(c.get("created_at") or ""),
                               "body":_scrub_document(str(c.get("body") or ""))}
                              for c in raw[:20] if isinstance(c,dict)]
            elif row.get("comments")==0:comments=[]
            data.update(comments=comments,comment_count=row.get("comments"))
        return JSONResponse({"ok":True,"issue":data},headers=headers)
    except GitHubSyncError as exc:
        return JSONResponse({"ok":False,"error":str(exc)[:300]},status_code=409,headers=headers)

@app.get('/projects/{project_id}/github/issues/{number}/edit',response_class=HTMLResponse)
def github_issue_edit_page(request:Request,project_id:int,number:int,db:Session=Depends(get_db)):
    from .services import github_issue_editor as editor
    u,p,link=github_issue_editor_context(request,db,project_id,number)
    try:
        with GitHubReader(token=settings.github_projects_write_token) as reader:
            issue=editor.load(reader,link.repository_full_name,number,settings.github_allowed_owners)
            try: options=editor.choices(reader,link.repository_full_name,settings.github_allowed_owners)
            except GitHubSyncError: options=None
    except GitHubSyncError as exc:
        return RedirectResponse(f'/projects/{p.id}?view=tasks&error='+quote(str(exc)[:300]),303)
    return templates.TemplateResponse('github_issue_edit.html',ctx(request,u,project=p,view='tasks',
        project_mode='github',issue=editor.fields(issue),number=number,revision=editor.revision(issue),options=options,
        source_url='https://github.com/'+link.repository_full_name+'/issues/'+str(number),editor_error=''))

@app.post('/projects/{project_id}/github/issues/{number}/edit')
def github_issue_edit_save(request:Request,project_id:int,number:int,title:str=Form(...),
        body:str=Form(''),state:str=Form(...),revision:str=Form(...),
        edit_metadata:str=Form(''),labels:list[str]=Form([]),assignees:list[str]=Form([]),milestone:str=Form(''),db:Session=Depends(get_db)):
    from .services import github_issue_editor as editor
    from .services.github_snapshot_codec import encode_snapshot
    u,p,link=github_issue_editor_context(request,db,project_id,number)
    repo=link.repository_full_name
    link_id=link.id
    modal=bool(request and request.headers.get('accept')=='application/json')
    headers={'Cache-Control':'private, no-store'}
    if modal and request.headers.get('x-karel-repository','').casefold()!=repo.casefold():
        return JSONResponse({'ok':False,'error':'Repozitář se změnil. Obnov nástěnku.'},status_code=409,headers=headers)
    meta=None
    options=None
    try:
        if edit_metadata=='1':
            if milestone and not milestone.isdecimal():raise GitHubSyncError('Neplatný milestone.')
            meta=editor.metadata_values(labels,assignees,int(milestone) if milestone else None)
        with GitHubReader(token=settings.github_projects_write_token) as reader:
            if meta is not None:options=editor.choices(reader,repo,settings.github_allowed_owners)
            result=editor.save(reader,repo,number,settings.github_allowed_owners,revision,title,body,state,metadata=meta)
    except GitHubSyncError as exc:
        if modal:return JSONResponse({'ok':False,'error':str(exc)[:300]},status_code=409,headers=headers)
        return templates.TemplateResponse('github_issue_edit.html',ctx(request,u,project=p,view='tasks',project_mode='github',
            issue={'title':title[:250],'body':body[:65536],'state':state,**(meta or {})},number=number,revision=revision,options=options,
            source_url='https://github.com/'+repo+'/issues/'+str(number),editor_error=str(exc)[:300]),status_code=409)
    # GitHub is authoritative; cache update is best effort, not a second Issue.
    notice='GitHub potvrdil uložení Issue #'+str(number)+'.'
    if editor.revision(result)!=revision:
        integration_health.record('github_write','verified','Uložení a čtení Issue potvrzeno.')
    try:
        link=db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.id==link_id)
                       .with_for_update().execution_options(populate_existing=True))
        if not link or link.repository_full_name!=repo:
            raise ValueError("Repozitář byl odpojen nebo změněn.")
        snapshot=decode_snapshot(link.snapshot_json)
        cache_updated=False
        if str(snapshot.get('repository','')).casefold()==link.repository_full_name.casefold():
            for idx,row in enumerate(snapshot.get('issues',[])):
                if row.get('number')==number:
                    snapshot['issues'][idx]=editor._issue(result)
                    cache_updated=True
                    if snapshot.get("overview_only"):
                        snapshot["issues"][idx].pop("body_excerpt",None)
                        delta=int(result.get("state")=="open")-int(row.get("state")=="open")
                        counts=snapshot.setdefault("counts",{})
                        counts["open_issues"]=max(0,counts.get("open_issues",0)+delta)
                    break
            link.snapshot_json=encode_snapshot(snapshot)
        # Keep the last full sync time if the modal has just refreshed its verified row.
        if not modal or not cache_updated:link.last_synced_at=None
        link.updated_at=datetime.utcnow()
        db.add(ProjectEvent(project_id=p.id,user_id=u.id,event_type='github_issue_updated',detail='GitHub Issue #'+str(number)+' verified'))
        db.commit()
    except Exception:
        db.rollback()
        notice+=' Místní snímek nelze aktualizovat; obnov data.'
    if modal:return JSONResponse({'ok':True,'issue':github_dialog_payload(result,repo,True),'message':notice},headers=headers)
    return RedirectResponse(f'/projects/{p.id}?view=tasks&notice='+quote(notice),303)

@app.post('/projects/{project_id}/github/board/move')
def github_board_move(request:Request, project_id:int, body:dict, db:Session=Depends(get_db)):
    """GitHub is authoritative; never accept a local-only transition."""
    from .services import github_status, github_issue_editor as editor, issue_commands
    from .services.github_snapshot_codec import encode_snapshot
    u=require_user(request,db)
    p=get_project_or_404(db,u,project_id,write=True)
    number=body.get("number")
    lane=body.get("lane")
    expected=body.get("expected")
    repo=body.get("repository")
    if type(number) is not int or number<=0 or not isinstance(lane,str) or lane not in dict(GITHUB_LANES) or not isinstance(expected,str) or expected not in dict(GITHUB_LANES) or not isinstance(repo,str):
        return JSONResponse({"ok":False,"error":"Neplatné Issue nebo stav. Obnov stránku."},status_code=400)
    link=db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.project_id==p.id)
                   .with_for_update().execution_options(populate_existing=True))
    if not link or repo.casefold()!=link.repository_full_name.casefold():
        return JSONResponse({"ok":False,"error":"Repozitář se změnil. Obnov stránku."},status_code=409)
    if not github_board_write_allowed(u,p,link):
        return JSONResponse({"ok":False,"error":"Zápis Issues na GitHub není povolen."},status_code=403)
    snap=decode_snapshot(link.snapshot_json)
    if str(snap.get("repository") or "").casefold()!=repo.casefold():
        return JSONResponse({"ok":False,"error":"Repozitář není načten. Obnov data."},status_code=409)
    row=next((i for i in snap.get("issues",[]) if i.get("number")==number and i.get("state")=="open"),None)
    if row is None or github_status.projection(row)!=(expected,False):
        return JSONResponse({"ok":False,"error":"Snímek se změnil. Obnov data."},status_code=409)
    dispatch_message=None
    try:
        with GitHubReader(token=settings.github_projects_write_token) as reader:
            verified=github_status.move(reader,link.repository_full_name,number,settings.github_allowed_owners,expected,lane)
            if lane=="ready" and expected!=lane and repo.lower()=="soufekladislav/karel":
                dispatch_message,_=issue_commands.dispatch_ready(reader,link.repository_full_name,verified)
    except GitHubSyncError as exc:
        # A remote request may have partially succeeded; invalidate cache and
        # let the next live refresh show the actual authoritative source.
        link.last_synced_at=None
        link.last_error=str(exc)[:350]
        link.updated_at=datetime.utcnow()
        db.commit()
        return JSONResponse({"ok":False,"error":str(exc)[:350]},status_code=409)
    try:
        for idx,item in enumerate(snap["issues"]):
            if item.get("number")==number:
                snap["issues"][idx]=editor._issue(verified)
                if snap.get("overview_only"):snap["issues"][idx].pop("body_excerpt",None)
                break
        # This explicit confirmed change supersedes any previous local intent.
        local=snap.get("local_kanban")
        if isinstance(local,dict):
            local.pop(str(number),None)
            if not local:snap.pop("local_kanban",None)
        link.snapshot_json=encode_snapshot(snap)
        # The verified row is current. Do not trigger an immediate full-page
        # refresh just because one card moved; keep the last full sync time.
        link.last_error=None
        link.updated_at=datetime.utcnow()
        db.add(ProjectEvent(project_id=p.id,user_id=u.id,event_type="github_issue_status_changed",
                            detail=f"Issue #{number}: {expected} -> {lane}, verified on GitHub"))
        db.commit()
    except Exception:
        db.rollback()
        return JSONResponse({"ok":True,"refresh_required":True,"message":"GitHub potvrdil změnu; místní přehled obnov."})
    if expected!=lane:
        integration_health.record("github_write","verified","Pracovní stav Issue potvrzen na GitHubu.")
    return JSONResponse({"ok":True,"status":dict(GITHUB_LANES)[lane],"labels":editor._issue(verified)["labels"],"message":dispatch_message or "Pracovní stav potvrzen."})


@app.post('/projects/{project_id}/github/board/refresh')
def github_board_refresh(request:Request, project_id:int, body:dict, db:Session=Depends(get_db)):
    u=require_user(request,db)
    p=get_project_or_404(db,u,project_id,manage=True)
    link=db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.project_id==p.id))
    if not link or p.status=='archived':
        return JSONResponse({"ok":False,"error":"Projekt není připojen nebo je archivovaný."},status_code=409)
    now=datetime.utcnow()
    # Protect API quota; visible board polling is at most once per 5 minutes.
    if decode_snapshot(link.snapshot_json) and link.last_synced_at and (now-link.last_synced_at).total_seconds()<300 and body.get("force") is not True:
        return JSONResponse({"ok":True,"refreshed":False})
    if body.get("force") is True and link.last_synced_at and (now-link.last_synced_at).total_seconds()<15:
        return JSONResponse({"ok":True,"refreshed":False,"message":"Počkej na dokončení předchozí aktualizace."})
    private_mode=bool(is_superadmin(u) and settings.github_allowed_owners.strip())
    repo=link.repository_full_name
    link_id=link.id
    previous_updated=link.updated_at
    try:
        allowed=settings.github_allowed_owners if private_mode else repo.split("/",1)[0]
        with GitHubReader(token=settings.github_read_token if private_mode else "") as reader:
            snap=reader.snapshot(repo,allowed,overview_mode=True)
        if snap.get("private") and not private_mode:
            raise GitHubSyncError("Soukromý repozitář vyžaduje autorizovaný konektor.")
        db.rollback()
        current=db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.id==link_id)
            .with_for_update().execution_options(populate_existing=True))
        if not current or current.repository_full_name!=repo or current.updated_at!=previous_updated:
            db.rollback()
            return JSONResponse({"ok":True,"refreshed":False,"message":"Projekt se mezitím změnil. Obnov stránku."})
        saved=upsert_snapshot(db,p.id,u.id,snap)
        return JSONResponse({"ok":True,"refreshed":True,"partial":github_workspace(saved)["partial"]})
    except (GitHubSyncError,GitHubSnapshotCodecError) as exc:
        db.rollback()
        current=db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.id==link_id)
            .with_for_update().execution_options(populate_existing=True))
        if current and current.repository_full_name==repo and current.updated_at==previous_updated:
            current.last_error=str(exc)[:350]
            current.updated_at=datetime.utcnow()
            db.commit()
        else:db.rollback()
        return JSONResponse({"ok":False,"error":str(exc)[:300]},status_code=409)


@app.post('/projects/{project_id}/github/sync')
def github_project_sync(request: Request, project_id: int,
                        repository: str = Form(...), db: Session = Depends(get_db)):
    u = require_user(request, db)
    p = get_project_or_404(db, u, project_id, manage=True)
    if p.status == 'archived':
        raise HTTPException(409, 'Archivovaný projekt nesynchronizujeme.')
    link = db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.project_id == p.id))
    admin_private_mode = bool(is_superadmin(u) and settings.github_allowed_owners.strip())
    try:
        # Public projects of ordinary users use ANONYMOUS GitHub API requests;
        # never authorize with the shared administrative private-repo token.
        owner = (repository or '').strip().split('/', 1)[0]
        allowed = settings.github_allowed_owners if admin_private_mode else owner
        repo = validate_repository(repository, allowed)
        occupied = db.scalar(select(GitHubRepoLink).join(
            Project, Project.id == GitHubRepoLink.project_id
        ).where(
            Project.owner_id == p.owner_id,
            func.lower(GitHubRepoLink.repository_full_name) == repo.lower(),
            GitHubRepoLink.project_id != p.id))
        if occupied:
            raise GitHubSyncError('Tento repozitář již používáš v jiném vlastním projektu.')
        if not admin_private_mode and link and link.last_synced_at and (
            link.repository_full_name.lower() == repo.lower()
        ) and (datetime.utcnow()-link.last_synced_at).total_seconds() < 300:
            raise GitHubSyncError('GitHub byl načten před chvílí. Další obnovu můžeš spustit po pěti minutách.')
        with GitHubReader(token=settings.github_read_token if admin_private_mode else '') as reader:
            snapshot = reader.snapshot(repo, allowed,overview_mode=True)
        if not admin_private_mode and snapshot.get('private'):
            raise GitHubSyncError(
                'Soukromé repozitáře vyžadují samostatné autorizované připojení GitHub účtu.'
            )
    except GitHubSyncError as exc:
        if link:
            link.last_error = str(exc)[:350]
            db.commit()
        return RedirectResponse(
            '/projects/' + str(p.id) + '/github?error=' + quote(str(exc)[:300]), 303
        )
    try:
        upsert_snapshot(db, project_id=p.id, user_id=u.id, snapshot=snapshot)
    except GitHubSnapshotCodecError as exc:
        db.rollback()
        return RedirectResponse('/projects/' + str(p.id) +
                                '/github?error=' + quote(str(exc)[:250]), 303)
    return RedirectResponse('/projects/' + str(p.id) +
                            '/github?notice=' + quote('GitHub snímek byl načten; zdrojová Issues se nezměnila.'), 303)


@app.post('/projects/{project_id}/github/disconnect')
def github_project_disconnect(request: Request, project_id: int,
                              confirmed: str=Form(''), db: Session=Depends(get_db)):
    user=require_user(request,db)
    project=get_project_or_404(db,user,project_id,manage=True)
    if confirmed != 'disconnect':
        raise HTTPException(400, 'Odpojení GitHubu musíš výslovně potvrdit.')
    link=db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.project_id==project.id))
    if link:
        repository=link.repository_full_name
        db.delete(link)
        db.add(ProjectEvent(project_id=project.id,user_id=user.id,
                            event_type='github_disconnected',detail='Read-only cache disconnected: '+repository))
        db.commit()
    return RedirectResponse(
        f'/projects/{project.id}/github?notice='+
        quote('GitHub vazba a uložená čtecí data byly odstraněny z Karla. Repozitář na GitHubu zůstává beze změny.'),303)


# GitHub project onboarding is user-facing; until per-user GitHub OAuth is
# implemented, the shared-server-token import must remain superadmin-only.
# Legacy /admin links are retained for safe backwards compatibility.
@app.get('/github/import', response_class=HTMLResponse)
@app.get('/admin/github-import', response_class=HTMLResponse)
def github_import_preview(request: Request, db: Session = Depends(get_db)):
    u = require_user(request, db)
    if not is_superadmin(u):
        raise HTTPException(403)
    repositories = None
    plan = []
    truncated = False
    error = ''
    if request.query_params.get('discover') == '1' and settings.github_allowed_owners:
        try:
            with GitHubReader(token=settings.github_read_token) as reader:
                repositories, truncated = discover_repositories(reader, settings.github_allowed_owners)
            plan = prepare_import_plan(db, u.id, repositories)
        except GitHubSyncError as exc:
            error = str(exc)[:350]
    csrf_token = URLSafeTimedSerializer(settings.secret, salt='karel-github-import-v1').dumps({'user_id': u.id})
    projects = db.scalars(select(Project).where(Project.owner_id == u.id).order_by(Project.name)).all()
    linked_project_ids = {item.project_id for item in db.scalars(select(GitHubRepoLink)).all()}
    available_projects = [p for p in projects if p.id not in linked_project_ids]
    return templates.TemplateResponse('github_import.html', ctx(
        request, u, repositories=repositories, plan=plan, truncated=truncated,
        error=error, csrf_token=csrf_token, has_token=bool(settings.github_read_token),
        allowed_owners=settings.github_allowed_owners, available_projects=available_projects,
        notice=request.query_params.get('notice', '')[:300],
    ))


@app.post('/github/import')
@app.post('/admin/github-import')
async def github_import_apply(request: Request, db: Session = Depends(get_db)):
    u = require_user(request, db)
    if not is_superadmin(u):
        raise HTTPException(403)
    form = await request.form()
    signed = str(form.get('csrf_token') or '')
    try:
        payload = URLSafeTimedSerializer(settings.secret, salt='karel-github-import-v1').loads(
            signed, max_age=600)
    except BadSignature:
        raise HTTPException(403, 'Formulář vypršel; načti aktuální náhled GitHubu.')
    if payload.get('user_id') != u.id:
        raise HTTPException(403)
    if str(form.get('confirm') or '') != 'yes':
        raise HTTPException(400, 'Import nebyl výslovně potvrzen.')
    selected = [str(v) for v in form.getlist('repositories')]
    if not selected:
        return RedirectResponse('/github/import?notice=' + quote('Nic nebylo vybráno.'), 303)
    if len(selected) > 75:
        raise HTTPException(400, 'Zpracuj nejvýše 75 repozitářů v jedné dávce.')
    try:
        with GitHubReader(token=settings.github_read_token) as reader:
            repositories, _ = discover_repositories(reader, settings.github_allowed_owners)
        plan = prepare_import_plan(db, u.id, repositories)
        mapping = {}
        for repo in selected:
            mapped = str(form.get('map_' + repo) or '').strip()
            if mapped:
                if not mapped.isdecimal():
                    raise ValueError('Ruční mapování musí obsahovat platné ID projektu.')
                mapping[repo] = int(mapped)
        result = apply_import_plan(db, u.id, plan, selected, mapping=mapping)
    except (GitHubSyncError, ValueError) as exc:
        db.rollback()
        raise HTTPException(400, str(exc)[:350])
    message = (f'Vytvořeno {result["created"]}, propojeno {result["attached"]}, '
               f'již propojeno {result["linked"]}, vyžaduje kontrolu {result["skipped"]}. '
               'Pro načtení Issues a PR spusť synchronizaci u jednotlivých projektů.')
    return RedirectResponse('/github/import?notice=' + quote(message), 303)

@app.post('/v1/feedback/{app_code}')
def feedback_ingest(app_code:str, request:Request, body:dict, db:Session=Depends(get_db)):
    if not feedback_service.authorized(app_code,request.headers): raise HTTPException(403)
    return {'ok':True,'record':feedback_service.serialize(feedback_service.put(db,app_code,body))}

@app.get('/v1/feedback/{app_code}')
def feedback_read(app_code:str,request:Request,after_id:int=0,limit:int=100,user_id:str|None=None,db:Session=Depends(get_db)):
    if not feedback_service.authorized(app_code,request.headers): raise HTTPException(403)
    return feedback_service.page(db,app_code,user_id,max(after_id,0),max(1,min(limit,100)))

@app.get('/feedback',response_class=HTMLResponse)
def feedback_page(request:Request,before_id:int=0,app_code:str='',status:str='',db:Session=Depends(get_db)):
    u=require_user(request,db); admin=is_superadmin(u)
    if app_code and app_code not in feedback_service.APPS: raise HTTPException(400)
    if status and status not in feedback_service.STATUSES: raise HTTPException(400)
    result=feedback_service.inbox(db,(app_code or None) if admin else 'karel',None if admin else str(u.id),status,max(0,before_id))
    return templates.TemplateResponse('feedback.html',ctx(request,u,admin=admin,rows=result['records'],has_more=result['has_more'],next_url='/feedback?'+urlencode({'before_id':result['next_before_id'],'app_code':app_code,'status':status}),apps=sorted(feedback_service.APPS),selected_app=app_code,selected_status=status,feedback_csrf=request.session.setdefault('feedback_csrf',secrets.token_urlsafe(32))))

@app.post('/feedback/submit')
def feedback_submit(request:Request,body:dict,db:Session=Depends(get_db)):
    u=require_user(request,db); expected=request.session.get('feedback_csrf','')
    if not expected or not hmac.compare_digest(expected,request.headers.get('X-CSRF-Token','')): raise HTTPException(403)
    data={k:body.get(k) for k in ('category','message','source_id')}
    if not isinstance(data['source_id'],str) or data['source_id'].startswith('legacy:'): raise HTTPException(400)
    data.update(user_id=str(u.id),display_name=u.name or '')
    return {'ok':True,'record':feedback_service.serialize(feedback_service.put(db,'karel',data))}

@app.post('/feedback/{feedback_id}/status')
def feedback_set_status(feedback_id:int,request:Request,status:str=Form(...),csrf:str=Form(...),db:Session=Depends(get_db)):
    u=require_user(request,db); expected=request.session.get('feedback_csrf','')
    if not is_superadmin(u) or not expected or not hmac.compare_digest(expected,csrf): raise HTTPException(403)
    if status not in feedback_service.STATUSES: raise HTTPException(400)
    row=db.get(FreshFeedback,feedback_id)
    if not row: raise HTTPException(404)
    row.status=status; row.updated_at=datetime.utcnow();db.commit()
    return RedirectResponse('/feedback',303)


@app.post("/v1/chat/work")
def fresh_chat_work(request: Request, body: dict, db: Session = Depends(get_db)):
    from .services import issue_commands
    if not fresh_chat_host.service_authorized(request.headers):
        raise HTTPException(403)
    try:
        authorized = fresh_chat_host.authorize_context(db, body, project_role)
        if authorized['scope_snapshot'].get('issue_commands') != 'v1':
            raise HTTPException(403)
        user = db.get(User, fresh_chat_host.local_id(body['external_user_id']))
        project = db.get(Project, fresh_chat_host.local_id(body['project_id']))
        link = db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.project_id == project.id))
        review=issue_commands.audit_request(body)
        if review is not None:
            return issue_commands.run_review(link,*review)
        if not github_board_write_allowed(user, project, link):
            if issue_commands.recognized(body):
                return {"output":"Zápis na GitHub není povolen. Zkontroluj oprávnění a konfiguraci projektu."}
            return {"handled":False}
        return issue_commands.handle(db, user, link, body, authorized['authorization_revision'])
    except GitHubSyncError as exc:
        db.rollback()
        return {"output":str(exc)[:500]}
    except (ValueError, KeyError, TypeError, BadSignature):
        db.rollback()
        return {"output":"Neplatné nebo prošlé zadání. Zadej pokyn znovu a ověř aktuální stav."}


@app.post('/projects/{project_id}/github/board/work')
def github_board_work(request:Request,project_id:int,body:dict,db:Session=Depends(get_db)):
    """Host adapter. Bind signed approvals to user, project, repository and card."""
    from uuid import uuid4, uuid5, NAMESPACE_URL
    from .services import issue_commands
    user=require_user(request,db)
    project=get_project_or_404(db,user,project_id)
    link=db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.project_id==project_id))
    if not is_superadmin(user) or not link or project.status=='archived':
        raise HTTPException(403,'Projekt není dostupný pro revizi.')
    if body.get('repository')!=link.repository_full_name:
        raise HTTPException(409,'Propojení projektu se změnilo. Obnov stránku.')
    op=body.get('op')
    n=body.get('number')
    try:
        if op in ('review','deployment') and n is None:
            return dict(ok=True,**issue_commands.run_review(link,deploy_only=op=='deployment'))
        if type(n) is not int or not 0<n<10**9:
            raise HTTPException(422,'Neplatné číslo úkolu.')
        if op=='inspect':
            return dict(ok=True,**issue_commands.run_review(link,n))
        if not github_board_write_allowed(user,project,link) or not can_edit_project(db,user,project):
            raise HTTPException(403,'Ověř oprávnění pro zápis na GitHub.')
        commands={'run':'Začni programovat','stop':'Zastav programování',
                  'runs':'Stav programování','testing':'Přesuň do testování'}
        payload={'conversation_id':str(uuid5(NAMESPACE_URL,f'karel-board/{project_id}/{n}')),
                 'expected_number':n}
        if op=='confirm':
            if body.get('confirmed') is not True or not isinstance(body.get('token'),str):
                raise HTTPException(400,'Chybí potvrzení.')
            payload.update(request_id=body.get('id'),approval_token=body['token'])
        elif op in commands:
            payload.update(request_id=str(uuid4()),message=f'{commands[op]} #{n}',expected_revision=body.get('revision'))
        else:
            raise HTTPException(400,'Neznámá akce.')
        result=issue_commands.handle(db,user,link,payload,'board-v1')
        return dict(ok=True,**result)
    except GitHubSyncError as exc:
        db.rollback()
        raise HTTPException(409,str(exc)[:500])
    except (ValueError,TypeError,KeyError,BadSignature):
        db.rollback()
        raise HTTPException(409,'Návrh vypršel nebo nelze ověřit odpověď. Obnov detail úkolu.')
