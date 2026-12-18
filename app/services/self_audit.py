"""Private, bounded operational self-audit. No AI, writes to GitHub or deploys.

A feature implemented in source is distinct from a verified production connection.
Only machine-oriented codes are exported to Engine; no customer content or keys.
"""
import json
import os
import tempfile
import secrets
import httpx
from datetime import datetime, timezone, timedelta
from pathlib import Path
from sqlalchemy import select, inspect, text, func
from ..config import settings, BASE_DIR
from ..models import GitHubRepoLink, Project, User
from ..database import Base
from . import integration_health, fresh_chat_host
from .github_workspace import workspace

SCHEMA="fresh.karel.self_audit.v1"
CAPABILITIES={
    "project_dashboard":"implemented","project_documentation":"implemented",
    "github_issue_kanban":"implemented","github_issue_label_kanban":"implemented","github_issue_write":"implemented",
    "github_full_sync":"partial","github_delta_sync":"planned",
    "github_milestone_release_overview":"implemented","github_release_deployment":"planned",
    "fresh_chat_host":"implemented","fresh_chat_project_context":"implemented",
    "fresh_chat_work_write_api":"implemented","github_live_review":"implemented",
    "coding_deepseek":"partial","deployment_version_check":"implemented","legacy_chat_runtime":"retired",
    "legacy_chat_archive":"implemented","account_library":"implemented",
    "reusable_component_catalog":"implemented","external_component_auto_discovery":"planned",
    "fresh_core_read":"implemented","fresh_core_write":"planned",
    "fresh_key_binding":"implemented","project_file_management":"implemented",
    "self_audit":"implemented","automatic_issue_creation":"planned",
    "automatic_code_repair":"planned","exon_staging_deployment":"planned",
    "playwright_acceptance":"planned",
}
FINDINGS={
    "database_unavailable":"Ověř přístup k DB Karla.",
    "schema_incomplete":"Porovnej schéma s migracemi; nejdřív záloha.",
    "chat_not_verified":"Ověř Fresh Chat relaci v admin konzoli.",
    "github_read_not_verified":"Ověř GitHub READ na připojeném repozitáři.",
    "github_write_not_verified":"Ověř uložení Issue nebo pracovního štítku na GitHub.",
    "github_snapshot_incomplete":"Prošetři oprávnění repozitáře a stránkování Issues.",
    "github_snapshot_error":"Ověř příčinu poslední neúspěšné synchronizace.",
    "github_snapshot_stale":"Obnov zastaralé snímky GitHubu.",
    "github_snapshot_missing":"Pro připojené repozitáře načti první snímek.",
    "github_status_conflict":"Oprav více pracovních štítků na jednom Issue.",
    "github_legacy_status_pending":"Přenes historické lokální stavy podle ověřeného plánu.",
}

def now_utc():
    return datetime.now(timezone.utc)

def audit(db, version, now=None):
    now=now or now_utc()
    findings=set()
    counts={"linked":0,"incomplete":0,"errors":0,"stale":0,"missing":0}
    database="unavailable"
    schema="unverified"
    chat_schema_error=None
    try:
        db.execute(text("SELECT 1"))
        database="verified"
        actual=set(inspect(db.connection()).get_table_names())
        schema="verified" if set(Base.metadata.tables)<=actual else "failed"
        chat_schema_error=fresh_chat_host.session_schema_error(db)
        if schema=="failed":findings.add("schema_incomplete")
        for link in db.scalars(select(GitHubRepoLink).join(Project,Project.id==GitHubRepoLink.project_id)
                .where(Project.status!="archived")):
            counts["linked"]+=1
            board=workspace(link)
            if not board["available"]:
                counts["missing"]+=1
            elif board["partial"]:
                counts["incomplete"]+=1
            if board["error"]:counts["errors"]+=1
            if board["status_conflicts"]:findings.add("github_status_conflict")
            if board["legacy_pending"]:findings.add("github_legacy_status_pending")
            stamp=link.last_synced_at
            if stamp:
                stamp=stamp.replace(tzinfo=timezone.utc) if stamp.tzinfo is None else stamp.astimezone(timezone.utc)
                if now-stamp>timedelta(hours=24):counts["stale"]+=1
        for key,code in (("missing","github_snapshot_missing"),("incomplete","github_snapshot_incomplete"),
                         ("errors","github_snapshot_error"),("stale","github_snapshot_stale")):
            if counts[key]:findings.add(code)
    except Exception:
        db.rollback()
        database="unavailable"
        schema="unverified"
        findings.add("database_unavailable")
    integr={}
    for name,evidence in integration_health.summary().items():
        # Only known machine categories cross the diagnostic boundary.
        # Full operational detail remains in the local admin console.
        detail=evidence.get("detail","")
        error_code=None
        if evidence["state"]=="failed":
            if name=="chat":
                error_code=next((k for k,v in fresh_chat_host.PAIR_ERRORS.items() if detail==v),"chat_session_failed")
            elif "HTTP " in detail:
                error_code="github_http_rejected"
            elif "oprávnění" in detail or "přístup" in detail:
                error_code="github_permission"
            else:
                error_code="github_probe_failed"
        if name=="chat" and chat_schema_error:
            evidence=dict(evidence,state="failed",checked_at=now.isoformat())
            error_code=chat_schema_error
        integr[name]={"state":evidence["state"],"checked_at":evidence["checked_at"],"error_code":error_code}
        if evidence["state"]!="verified":findings.add(name+"_not_verified")
    # Database and integration observations are not end-to-end feature tests.
    return {"schema":SCHEMA,"app":"karel","version":version,"generated_at":now.isoformat(),
            "state":"attention" if findings else "ok","environment":"production" if settings.app_url=="https://ai-coder.freshcrackers.cz" and settings.environment=="production" else "development","database":database,"database_schema":schema,
            "capabilities":dict(CAPABILITIES),"integrations":integr,"github":counts,
            "findings":sorted(findings),"repair_policy":"proposal_only"}

def probe_own_project(db):
    """Opt-in scheduled live check of Karel's own repository only.
    No model call, no Issue mutation, no release. A short-lived Chat grant
    uses the configured primary administrator and is revoked immediately.
    """
    links=db.scalars(select(GitHubRepoLink).join(Project,Project.id==GitHubRepoLink.project_id)
        .where(Project.status!="archived",func.lower(GitHubRepoLink.repository_full_name)=="soufekladislav/karel")).all()
    if len(links)!=1:return {"state":"unverified","reason":"own_project_not_unique"}
    link=links[0]
    user=db.scalar(select(User).where(User.email==settings.superadmin_email))
    project=db.get(Project,link.project_id)
    if not user or not project:return {"state":"unverified","reason":"admin_or_project_missing"}
    for name in ("github_read","github_write"):
        state,detail=integration_health.github_probe(name,link)
        # A non-mutating check must not replace a still-current successful
        # write with a weaker read-only result. A failure invalidates it.
        if not (name=="github_write" and state=="partial" and
                integration_health.status(name)["state"]=="verified"):
            integration_health.record(name,state,detail)
    role="owner" if project.owner_id==user.id else "manager"
    state,detail=fresh_chat_host.probe_session(db,user,project,role)
    integration_health.record("chat",state,detail)
    return {"state":"checked"}


def export_path():
    return Path(settings.storage_dir)/"self-audit.json"

def save(report):
    path=export_path()
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,delete=False) as f:
            tmp=Path(f.name)
            json.dump(report,f,ensure_ascii=False,sort_keys=True)
        os.replace(tmp,path)
    finally:
        if tmp:tmp.unlink(missing_ok=True)

def latest(now=None):
    now=now or now_utc()
    try:
        path=export_path()
        if path.is_symlink() or path.stat().st_size>32768:return {"state":"unavailable"}
        row=json.loads(path.read_text(encoding="utf-8"))
        stamp=datetime.fromisoformat(row["generated_at"])
        if row.get("schema")!=SCHEMA or row.get("app")!="karel":return {"state":"unavailable"}
        age=(now-stamp).total_seconds()
        if age<0 or age>1800:return {"state":"stale","generated_at":stamp.isoformat()}
        return row
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        return {"state":"not_collected"}

def engine_feedback(now=None):
    """Fixed sibling path on the production Exon account, no network keys.
    Staging and tenants cannot use this as a cross-environment data source.
    """
    now=now or now_utc()
    if settings.app_url!="https://ai-coder.freshcrackers.cz":
        return {"state":"not_applicable"}
    directory=BASE_DIR.parent/"aiengine.freshcrackers.cz"/".fresh-ops"
    path=directory/"health-summary.json"
    codes={"ai-engine","ema","linda","boban","eda","karel","viki","fresh-chat"}
    states={"ok","partial","stale","expired","not_collected","unavailable","disabled","root_missing","configuration_error","unknown","not_found","not_available"}
    try:
        if directory.is_symlink() or path.is_symlink() or path.stat().st_size>32768:
            return {"state":"unavailable"}
        data=json.loads(path.read_text(encoding="utf-8"))
        stamp=datetime.fromisoformat(data["generated_at"])
        if data.get("schema")!="fresh.internal.health.v1" or not stamp.tzinfo:
            return {"state":"unavailable"}
        age=(now-stamp).total_seconds()
        if age<0 or age>1800:return {"state":"stale","generated_at":stamp.isoformat()}
        rows=[]
        for item in data.get("apps",[])[:8]:
            if not isinstance(item,dict) or item.get("app") not in codes:continue
            row={"app":item["app"]}
            for key in ("state","database_state","log_state"):
                v=item.get(key)
                row[key]=v if isinstance(v,str) and v in states else "unknown"
            for key in ("database_error_count_sample","error_count_sample","undated_error_count_sample"):
                v=item.get(key)
                row[key]=v if type(v) is int and 0<=v<=1000000 else None
            try:
                checked=datetime.fromisoformat(item["last_collected_at"])
                row["last_collected_at"]=checked.isoformat() if checked.tzinfo else None
                if not checked.tzinfo or not 0<=(now-checked).total_seconds()<=900:
                    row["state"]="stale"
            except (TypeError,KeyError,ValueError):row["last_collected_at"]=None
            rows.append(row)
        return {"state":"available","generated_at":stamp.isoformat(),"apps":rows,
                "coverage":"bounded collector samples, not live end-to-end feature tests"}
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        return {"state":"not_collected"}


def chat_summary():
    row=latest()
    return {"state":row.get("state"),"generated_at":row.get("generated_at"),
            "findings":[{"code":c,"next_step":FINDINGS[c]} for c in row.get("findings",[]) if c in FINDINGS],
            "integrations":row.get("integrations",{}),"github":row.get("github",{}),
            "engine_feedback":engine_feedback(),
            "repair_policy":"proposal_only; no autonomous production changes"}
