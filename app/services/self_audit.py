"""Private, bounded operational self-audit. No AI, writes to GitHub or deploys.

A feature implemented in source is distinct from a verified production connection.
Only machine-oriented codes are exported to Engine; no customer content or keys.
"""
import json
import os
import tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path
from sqlalchemy import select, inspect, text
from ..config import settings
from ..database import engine
from ..models import GitHubRepoLink, Project
from ..database import Base
from . import integration_health
from .github_workspace import workspace

SCHEMA="fresh.karel.self_audit.v1"
CAPABILITIES={
    "project_dashboard":"implemented","project_documentation":"implemented",
    "github_issue_kanban":"implemented","github_board_status_write":"implemented",
    "github_full_sync":"partial","github_delta_sync":"planned",
    "github_milestone_release_overview":"implemented","github_release_deployment":"planned",
    "fresh_chat_host":"implemented","fresh_chat_project_context":"implemented",
    "fresh_chat_work_write_api":"planned","legacy_chat_runtime":"retired",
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
    "github_read_not_verified":"Ověř GitHub READ na skutečném Projectu.",
    "github_write_not_verified":"Ověř zápis přetažením konkrétní karty.",
    "github_snapshot_incomplete":"Prošetři GitHub Projects v2 oprávnění a stránkování.",
    "github_snapshot_error":"Ověř příčinu poslední neúspěšné synchronizace.",
    "github_snapshot_stale":"Obnov zastaralé snímky GitHubu.",
    "github_snapshot_missing":"Pro připojené repozitáře načti první snímek.",
}

def now_utc():
    return datetime.now(timezone.utc)

def audit(db, version, now=None):
    now=now or now_utc()
    findings=set()
    counts={"linked":0,"incomplete":0,"errors":0,"stale":0,"missing":0}
    database="unavailable"
    schema="unverified"
    try:
        db.execute(text("SELECT 1"))
        database="verified"
        actual=set(inspect(db.connection()).get_table_names())
        schema="verified" if set(Base.metadata.tables)<=actual else "failed"
        if schema=="failed":findings.add("schema_incomplete")
        for link in db.scalars(select(GitHubRepoLink).join(Project,Project.id==GitHubRepoLink.project_id)
                .where(Project.status!="archived")):
            counts["linked"]+=1
            board=workspace(link)
            if not board["available"]:
                counts["missing"]+=1
            elif board["partial"] or board["projects_status"]!="ok":
                counts["incomplete"]+=1
            if board["error"]:counts["errors"]+=1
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
        integr[name]={"state":evidence["state"],"checked_at":evidence["checked_at"]}
        if evidence["state"]!="verified":findings.add(name+"_not_verified")
    # Database and integration observations are not end-to-end feature tests.
    return {"schema":SCHEMA,"app":"karel","version":version,"generated_at":now.isoformat(),
            "state":"attention" if findings else "ok","database":database,"database_schema":schema,
            "capabilities":dict(CAPABILITIES),"integrations":integr,"github":counts,
            "findings":sorted(findings),"repair_policy":"proposal_only"}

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

def chat_summary():
    row=latest()
    return {"state":row.get("state"),"generated_at":row.get("generated_at"),
            "findings":[{"code":c,"next_step":FINDINGS[c]} for c in row.get("findings",[]) if c in FINDINGS],
            "integrations":row.get("integrations",{}),"github":row.get("github",{}),
            "repair_policy":"proposal_only; no autonomous production changes"}
