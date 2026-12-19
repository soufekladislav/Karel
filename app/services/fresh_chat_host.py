"""Opt-in, read-only host pilot for the central Fresh Chat connector.

The browser never sees service credentials. Short-lived host sessions are
stored as hashes and checked against live local project ACL on every callback.
No tool writes or model routing are implemented here.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
from datetime import datetime, timedelta
from urllib.parse import urlsplit

import httpx
from sqlalchemy import delete, func, select, inspect

from ..config import settings
from ..models import FreshChatHostSession, GitHubRepoLink, Project, Task, User
from .assistant_work_context import SCREENS

CHAT_ORIGIN = "https://chat.freshcrackers.cz"
TOKEN = re.compile(r"[A-Za-z0-9_-]{40,128}")
NONCE = re.compile(r"[A-Za-z0-9_-]{16,190}")


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def configuration_checks() -> dict:
    try:
        p = urlsplit(settings.app_url)
        origin_ok = bool(p.scheme == "https" and p.hostname
            and p.hostname.endswith(".freshcrackers.cz") and not p.username
            and not p.password and p.port in (None, 443)
            and settings.app_url == "https://" + p.netloc)
    except (ValueError, TypeError):
        origin_ok = False
    return {
        "enabled": bool(settings.fresh_chat_enabled),
        "app_code": settings.fresh_chat_app_code in ("karel", "karel-stage"),
        "origin": origin_ok,
        "host_secret": bool(TOKEN.fullmatch(settings.fresh_chat_secret)),
        "engine_key": 20 <= len(settings.engine_api_key) <= 512
                      and not any(ch.isspace() for ch in settings.engine_api_key),
    }


def configured(*, pairing=False) -> bool:
    checks = configuration_checks()
    if pairing:
        checks.pop("enabled")
    return all(checks.values())


class ChatHostError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


PAIR_ERRORS = {
    "invalid": "Neplatný párovací kód (40–128 URL-safe znaků).",
    "configuration": "Chybí nebo je neplatná serverová konfigurace. Zkontroluj jednotlivé položky níže.",
    "expired": "Fresh Chat odmítl kód nebo origin. Vytvoř nový kód pro přesný APP_URL; platí 30 minut.",
    "connector": "AI Engine neověřil samostatný provozní API klíč Karla. Nepoužívej klíč Fresh Chatu ani MCP.",
    "credits": "AI Engine odmítl provozní konektor kvůli kreditům.",
    "remote_unavailable": "Fresh Chat nebo AI Engine není dostupný pro ověření.",
    "remote_rejected": "Fresh Chat párování odmítl. Zkontroluj verzi a registraci aplikace.",
    "network": "Nepodařilo se spojit s Fresh Chatem.",
    "disabled": "Fresh Chat je vypnutý v serverové konfiguraci.",
    "user_not_enabled": "Tento účet není v seznamu povolených uživatelů Fresh Chatu.",
    "host_auth": "Fresh Chat odmítl registraci aplikace nebo její servisní klíč.",
    "origin_mismatch": "Registrovaný origin Fresh Chatu neodpovídá APP_URL Karla.",
    "callback_denied": "Fresh Chat nedostal potvrzení oprávnění z /v1/chat/context.",
    "callback_unavailable": "Fresh Chat se nedostal k pracovnímu kontextu Karla. Zkontroluj callback, databázi a dostupnost serveru.",
    "billing_changed": "Provozní klíč aplikace se změnil. Obnov párování s aktuálním klíčem AI Engine.",
    "context_size": "Pracovní kontext překročil povolenou velikost.",
    "context_invalid": "Vybraný projekt nebo pracovní kontext není pro tento účet dostupný.",
    "session_schema_missing": "Chybí tabulka nebo sloupce fresh_chat_host_sessions. Po záloze proveď scripts/schema_migration.py.",
    "session_database_unavailable": "Nelze ověřit databázové schéma relací Fresh Chatu.",
    "engine_key_rejected": "AI Engine odmítl provozní API konektor Karla.",
    "engine_unavailable": "AI Engine není dostupný pro ověření provozního konektoru.",
    "session_prepare": "Karel nedokázal vytvořit lokální relaci. Zkontroluj databázové schéma a serverové logy.",
    "identity_failed": "Fresh Chat nedokázal vytvořit nebo ověřit pracovní identitu.",
}


def activation_error(user):
    if not settings.fresh_chat_enabled:return "disabled"
    if not configured():return "configuration"
    ids={x.strip() for x in settings.fresh_chat_user_ids.split(",") if x.strip()}
    if not user or (ids and str(user.id) not in ids):return "user_not_enabled"
    return None

def enabled(user) -> bool:
    return activation_error(user) is None

# Only exact, known messages from the fixed central origin are mapped.
# Raw upstream bodies, secrets and exception messages are never relayed.
SESSION_ERRORS={
    "Aplikace není autorizována.":"host_auth",
    "Nepovolený origin.":"origin_mismatch",
    "Přístup k pracovnímu kontextu byl odepřen.":"callback_denied",
    "Pracovní kontext není dostupný.":"callback_unavailable",
    "Provozní API klíč aplikace se změnil nebo není ověřený.":"billing_changed",
    "Aplikaci je nutné spárovat s provozním API klíčem.":"host_auth",
    "Pracovní data překročila limit.":"context_size",
    "Pracovní kontext překročil limit.":"context_size",
    "Aplikace neposkytla revizi oprávnění.":"context_invalid",
    "Aplikace nepotvrdila rozsah pracovních dat.":"context_invalid",
    "Identita již není propojena.":"identity_failed",
    "Účet je deaktivován.":"identity_failed",
    "Neplatná embed relace.":"context_invalid",
    "Neplatná reference kontextu.":"context_invalid",
}
def remote_error(path,status,message):
    if path=="/v1/embed/sessions":
        if isinstance(message,str) and message in SESSION_ERRORS:return SESSION_ERRORS[message]
        if status==401:return "host_auth"
        if status==403:return "callback_denied"
    return ("credits" if status==402 else "remote_unavailable" if status>=500 else
        "expired" if message in ("Invalid or expired pairing","Invalid pairing") else
        "connector" if message in ("Chybí samostatný provozní API klíč aplikace.","Provozní API klíč aplikace není ověřený nebo nemá kredity.") else "remote_rejected")


def service_authorized(headers) -> bool:
    return configured() and hmac.compare_digest(
        headers.get("Authorization", "").encode("utf-8"),
        ("Bearer " + settings.fresh_chat_secret).encode("utf-8"))


def local_id(value) -> int:
    if isinstance(value, bool) or not re.fullmatch(r"[1-9][0-9]{0,9}", str(value)):
        raise ValueError("Invalid local ID")
    return int(value)


def role_revision(user, project, role) -> str:
    return digest(json.dumps([user.id, project.id, role], separators=(",", ":")))


def revoke(db, user_id: int, group: str) -> None:
    db.execute(delete(FreshChatHostSession).where(
        FreshChatHostSession.user_id == user_id,
        FreshChatHostSession.group_hash == digest(group)))
    db.commit()


def revoke_all(db, user_id: int) -> None:
    db.execute(delete(FreshChatHostSession).where(FreshChatHostSession.user_id == user_id))


def session_schema_error(db):
    """Check the deployed database without mutating schema or leaking driver errors."""
    try:
        table=FreshChatHostSession.__table__
        inspector=inspect(db.connection())
        if not inspector.has_table(table.name):
            return "session_schema_missing"
        columns={column["name"] for column in inspector.get_columns(table.name)}
        return None if set(table.columns.keys())<=columns else "session_schema_missing"
    except Exception:
        return "session_database_unavailable"

def verify_engine_connector():
    """Same non-model verification endpoint as Ema, before consuming a pairing code."""
    if settings.engine_url.rstrip("/")!="https://aiengine.freshcrackers.cz":
        raise ChatHostError("configuration")
    try:
        with httpx.Client(timeout=httpx.Timeout(12.0,connect=4.0),follow_redirects=False,trust_env=False) as client:
            response=client.get("https://aiengine.freshcrackers.cz/v1/media/capabilities",
                headers={"Authorization":"Bearer "+settings.engine_api_key,"Accept":"application/json"})
        if response.status_code in (401,403):raise ChatHostError("engine_key_rejected")
        if response.status_code==402:raise ChatHostError("credits")
        if response.status_code!=200:raise ChatHostError("engine_unavailable")
    except httpx.RequestError:
        raise ChatHostError("engine_unavailable") from None

def pair_application(db,code):
    if not isinstance(code,str) or not TOKEN.fullmatch(code):raise ChatHostError("invalid")
    if not configured(pairing=True):raise ChatHostError("configuration")
    error=session_schema_error(db)
    if error:raise ChatHostError(error)
    verify_engine_connector()
    return post_chat("/v1/embed/pair",dict(app_code=settings.fresh_chat_app_code,
        origin=settings.app_url,pair_code=code))

def probe_session(db,user,project,role):
    """Single read-only diagnostic flow for superadmin and scheduled audit."""
    if activation_error(user):
        return "unverified",PAIR_ERRORS[activation_error(user)]
    if not project or not role or project.status=="archived":
        return "unverified","Vyber aktivní projekt pro ověření pracovní relace."
    error=session_schema_error(db)
    if error:return "failed",PAIR_ERRORS[error]
    group=secrets.token_urlsafe(32)
    try:
        payload=new_session(db,user,project,role,group,"development",secrets.token_urlsafe(32))
        result=post_chat("/v1/embed/sessions",payload)
        if not isinstance(result.get("grant"),str) or not result["grant"] or len(result["grant"])>512:
            raise ChatHostError("remote_rejected")
        return "verified","Fresh Chat potvrdil projektovou relaci a callback. Bez volání AI modelu."
    except ChatHostError as exc:
        db.rollback()
        return "failed",PAIR_ERRORS.get(exc.code,PAIR_ERRORS["remote_rejected"])
    except httpx.RequestError:
        return "failed",PAIR_ERRORS["network"]
    except Exception:
        db.rollback()
        return "failed",PAIR_ERRORS["session_prepare"]
    finally:
        try:revoke(db,user.id,group)
        except Exception:db.rollback()

def new_session(db, user, project, role, group, module, nonce) -> dict:
    if (not enabled(user) or not role or project.status == "archived"
            or module not in SCREENS or not isinstance(nonce, str)
            or not NONCE.fullmatch(nonce)):
        raise ValueError("Unauthorized context")
    error=session_schema_error(db)
    if error:raise ChatHostError(error)
    now = datetime.utcnow()
    db.execute(delete(FreshChatHostSession).where(
        FreshChatHostSession.expires_at <= now))
    db.execute(delete(FreshChatHostSession).where(
        FreshChatHostSession.user_id == user.id,
        FreshChatHostSession.group_hash == digest(group)))
    raw = secrets.token_urlsafe(48)
    db.add(FreshChatHostSession(ref_hash=digest(raw), group_hash=digest(group),
        user_id=user.id, project_id=project.id, module=module,
        revision=role_revision(user, project, role),
        expires_at=now + timedelta(minutes=16)))
    db.commit()
    return dict(app_code=settings.fresh_chat_app_code, origin=settings.app_url,
        external_user_id=str(user.id), host_session_ref=raw, organization_id=None,
        project_id=str(project.id), module=module, resource_id=None,
        nonce=nonce, mode="drawer")


def post_chat(path: str, payload: dict) -> dict:
    if path not in ("/v1/embed/sessions", "/v1/embed/pair") or not configured(pairing=path=="/v1/embed/pair"):
        raise ChatHostError("configuration")
    headers = {"Authorization": "Bearer " + settings.fresh_chat_secret,
               "Accept": "application/json"}
    if path == "/v1/embed/pair":
        headers["X-Fresh-Engine-Key"] = settings.engine_api_key
    with httpx.Client(timeout=httpx.Timeout(12.0, connect=4.0),
                      follow_redirects=False, trust_env=False) as client:
        with client.stream("POST", CHAT_ORIGIN + path, json=payload, headers=headers) as res:
            data = bytearray()
            for chunk in res.iter_bytes():
                data.extend(chunk)
                if len(data) > 16000:
                    raise ChatHostError("remote_rejected")
    try:
        result = json.loads(data)
    except (ValueError, UnicodeError):
        raise ChatHostError("remote_rejected") from None
    if res.status_code not in (200, 201) or not isinstance(result, dict) or result.get("ok") is not True:
        message = result.get("error", "") if isinstance(result, dict) else ""
        raise ChatHostError(remote_error(path,res.status_code,message))
    return result


def authorize_context(db, body: dict, get_role) -> dict:
    if (body.get("app_code") != settings.fresh_chat_app_code
            or body.get("organization_id") is not None
            or body.get("resource_id") is not None):
        raise ValueError("Wrong scope")
    raw = body.get("host_session_ref")
    if not isinstance(raw, str) or not TOKEN.fullmatch(raw):
        raise ValueError("Invalid session")
    row = db.get(FreshChatHostSession, digest(raw))
    if (not row or row.expires_at <= datetime.utcnow()
            or local_id(body.get("external_user_id")) != row.user_id
            or local_id(body.get("project_id")) != row.project_id
            or body.get("module") != row.module):
        raise ValueError("Session expired or mismatched")
    user, project = db.get(User, row.user_id), db.get(Project, row.project_id)
    if not enabled(user) or not project or project.status == "archived":
        raise ValueError("Access revoked")
    role = get_role(db, user, project)
    if not role or role_revision(user, project, role) != row.revision:
        raise ValueError("ACL changed")
    predicate = (Task.project_id == project.id, Task.status != "done")
    count = db.scalar(select(func.count(Task.id)).where(*predicate)) or 0
    tasks = db.scalars(select(Task).where(*predicate)
        .order_by(Task.priority.desc(), Task.id).limit(25)).all()
    link = db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.project_id == project.id))
    from .github_workspace import workspace
    from .project_journeys import project_mode
    from ..models import ProjectMemory
    board=workspace(link)
    spec_rows=db.scalars(select(ProjectMemory).where(ProjectMemory.project_id==project.id, ProjectMemory.kind.in_(("business_goal","project_type","purpose")), ProjectMemory.verified==True).order_by(ProjectMemory.id.desc())).all()
    spec={}
    for value in spec_rows:
        spec.setdefault(value.kind,value.content)
    github_mode=project_mode(spec.get("project_type"), github_linked=bool(link))=="github"
    if github_mode:
        count=board["open_count"] if board["available"] else None
        tasks=[]
    from .library_catalog import context_catalog, development_prompt
    from ..models import LibraryItem
    own_library=db.scalars(select(LibraryItem).where(LibraryItem.owner_id==user.id).order_by(LibraryItem.id.desc()).limit(12)).all()
    snapshot = {
        "source": "Karel local database; GitHub metadata is cached, not a live audit",
        "project": {"id": project.id, "name": project.name[:120], "role": role,
                    "business_goal":str(spec.get("business_goal") or spec.get("purpose") or "")[:900]},
        "open_tasks_count": count,
        "open_tasks": [{"id": t.id, "title": t.title[:160], "status": t.status,
                        "href": "/projects/" + str(project.id) + "?view=tasks"} for t in tasks],
        "tasks_truncated": bool(count is not None and count > len(tasks)) if not github_mode else board["partial"],
        "github": {"repository": link.repository_full_name,
                   "last_synced_at": link.last_synced_at.isoformat() if link.last_synced_at else None,
                   "has_error": bool(link.last_error)} if link else None,
        "github_issues": [{"number": i.get("number"), "title": str(i.get("title") or "")[:160],
                           "state": i.get("state"), "lane":i.get("lane"), "milestone": i.get("milestone")} for i in board["issues"][:40]],
        "milestones":[{"number":m["number"],"title":m.get("title"),"due_on":m.get("due_on"),"state":m.get("state")} for m in board["milestones"][:15]],
        "task_source":"GitHub cached Issues" if github_mode else "Karel local tasks",
        "github_snapshot_available":board["available"],"github_snapshot_partial":board["partial"],
        "github_snapshot_time":board["fetched_at"],
        "reusable_components": context_catalog(),
        "development_standard": development_prompt(),
        "account_library": [{"title":str(i.title or "")[:120],"category":str(i.category or "")[:80]} for i in own_library],
        "library_url": "/library",
        "work_api": "read-only; no writes or deployment"
    }
    from .github_chat_audit import _superadmin
    if github_mode and _superadmin(user) and link:
        snapshot["issue_commands"]="v1"
        snapshot["work_api"]="Host commands: revize projektu, kontrola realizace #N, kontrola nasazení, změna stavu a vývoj přes DeepSeek po potvrzení. Model sám nic nezapisuje."
    # Operational diagnostics are an admin-only view for Karel's own repository.
    if user.role=="superadmin" and link and link.repository_full_name.casefold()=="soufekladislav/karel":
        from .self_audit import chat_summary
        snapshot["self_audit"]=chat_summary()
    while len(json.dumps(snapshot, ensure_ascii=False).encode()) > 15000 and snapshot["open_tasks"]:
        snapshot["open_tasks"].pop()
        snapshot["tasks_truncated"] = True
    while len(json.dumps(snapshot, ensure_ascii=False).encode()) > 15000 and snapshot["github_issues"]:
        snapshot["github_issues"].pop()
    while len(json.dumps(snapshot, ensure_ascii=False).encode()) > 15000 and snapshot["account_library"]:
        snapshot["account_library"].pop()
    if len(json.dumps(snapshot, ensure_ascii=False).encode()) > 15000:
        snapshot.pop("self_audit",None)
    return dict(allowed=True, authorization_revision=row.revision,
        billing_key_hash=digest(settings.engine_api_key),
        organization_label="", project_label=project.name[:120],
        module_label=SCREENS[row.module], scope_snapshot=snapshot,
        snapshot_scope_wide=True)
