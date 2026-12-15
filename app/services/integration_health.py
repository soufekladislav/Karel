"""Redacted integration evidence, not a claim that configured keys work.

Local evidence survives Passenger restarts. A changed configuration invalidates
old results. No credentials, grants or raw upstream response bodies are stored.
"""
import hashlib
import hmac
import json
import os
import tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path

import httpx
from . import fresh_chat_host
from .github_connector import validate_repository, GitHubSyncError
from ..config import settings

NAMES=("chat","github_read","github_write")
STATES=("verified","failed","partial","paired","unverified")
TTL=timedelta(hours=24)

def fingerprint(name):
    if name=="chat":
        values=[settings.app_url,settings.fresh_chat_app_code,settings.fresh_chat_enabled,
                settings.fresh_chat_secret,settings.engine_api_key,settings.fresh_chat_user_ids]
    else:
        values=["repository-issues-labels-v2",settings.github_allowed_owners,settings.github_read_token if name=="github_read" else settings.github_projects_write_token,
                settings.github_projects_write_enabled if name=="github_write" else True]
    return hmac.new(str(settings.secret).encode(),json.dumps(values).encode(),hashlib.sha256).hexdigest()

def config_ready(name):
    if name=="chat":
        return fresh_chat_host.configured()
    return bool(settings.github_allowed_owners and (settings.github_read_token if name=="github_read" else
            settings.github_projects_write_enabled and settings.github_projects_write_token))

def path_for(name):
    if name not in NAMES: raise ValueError("unknown integration")
    return Path(settings.storage_dir)/("integration-"+name+".json")

def record(name,state,detail):
    if name not in NAMES or state not in STATES: raise ValueError("invalid evidence")
    path=path_for(name)
    payload=dict(state=state,detail=str(detail)[:400],checked_at=datetime.now(timezone.utc).isoformat(),
                 fingerprint=fingerprint(name))
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,delete=False) as f:
            tmp=Path(f.name)
            json.dump(payload,f,ensure_ascii=False)
            f.flush()
        os.replace(tmp,path)
        return True
    except OSError:
        return False
    finally:
        if tmp:
            try: tmp.unlink(missing_ok=True)
            except OSError: pass

def status(name):
    ready=config_ready(name)
    out={"configured":ready,"state":"unverified" if ready else "not_configured",
         "detail":"Dosud neproběhlo ověření spojení." if ready else "Chybí nastavení nebo je integrace vypnutá.",
         "checked_at":None}
    try:
        path=path_for(name)
        if path.stat().st_size>4096:return out
        row=json.loads(path.read_text(encoding="utf-8"))
        if row.get("fingerprint")!=fingerprint(name) or row.get("state") not in STATES:return out
        stamp=datetime.fromisoformat(row["checked_at"])
        age=datetime.now(timezone.utc)-stamp
        if age<timedelta(0) or age>TTL:
            out["detail"]="Poslední ověření je starší než 24 hodin. Spusť novou kontrolu."
            return out
        if ready or row["state"] in ("failed","paired"):
            out.update({k:row[k] for k in ("state","detail","checked_at")})
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        pass
    return out

def summary():
    return {name:status(name) for name in NAMES}

def github_probe(name,link):
    """Check repository Issues access. Do not write to GitHub."""
    if not config_ready(name):
        return "unverified","Chybí token, povolený vlastník nebo aktivace zápisu."
    if not link:
        return "unverified","Nejprve připoj repozitář a načti jeho GitHub data."
    try:
        repo=validate_repository(link.repository_full_name,settings.github_allowed_owners)
    except GitHubSyncError:
        return "failed","Repozitář není v povoleném rozsahu."
    token=settings.github_read_token if name=="github_read" else settings.github_projects_write_token
    headers={"Authorization":"Bearer "+token,"Accept":"application/vnd.github+json",
             "X-GitHub-Api-Version":"2022-11-28","User-Agent":"Fresh-Karel-Diagnostics"}
    try:
        with httpx.Client(timeout=httpx.Timeout(8,connect=4),follow_redirects=False,trust_env=False) as client:
            response=client.get("https://api.github.com/repos/"+repo+"/issues",headers=headers,params={"per_page":1})
            if response.status_code!=200:
                return "failed","GitHub odmítl čtení Issues (HTTP "+str(response.status_code)+")."
            issues=response.json()
            if not isinstance(issues,list):
                return "failed","GitHub nevrátil platný seznam Issues."
            if name=="github_write":
                return "partial","Čtení Issues zápisovým tokenem ověřeno; zápis potvrdí až skutečné vytvoření, editace nebo změna pracovního štítku Issue."
            return "verified","Čtení Issues připojeného repozitáře ověřeno."
    except (httpx.RequestError,ValueError,TypeError,AttributeError):
        return "failed","GitHub API není dostupné nebo vrátilo neplatnou odpověď."
