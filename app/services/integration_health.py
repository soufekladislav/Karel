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
from .github_connector import validate_repository, GitHubSyncError, graphql_error_code
from .github_snapshot_codec import decode_snapshot
from ..config import settings

NAMES=("chat","github_read","github_write")
STATES=("verified","failed","partial","paired","unverified")
TTL=timedelta(hours=24)

def fingerprint(name):
    if name=="chat":
        values=[settings.app_url,settings.fresh_chat_app_code,settings.fresh_chat_enabled,
                settings.fresh_chat_secret,settings.engine_api_key,settings.fresh_chat_user_ids]
    else:
        values=[settings.github_allowed_owners,settings.github_read_token if name=="github_read" else settings.github_projects_write_token,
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
    """Check repository and real Project access. Do not write to GitHub."""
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
            scopes={s.strip() for s in response.headers.get("X-OAuth-Scopes","").split(",") if s.strip()}
            snap=decode_snapshot(link.snapshot_json)
            board=next((b for b in snap.get("projects_v2",[]) if b.get("id")),None) if str(snap.get("repository","")).casefold()==repo.casefold() else None
            if not board:
                if scopes and not ({"project","read:project"} & scopes):
                    return "failed","Classic token nemá read:project / project. Čtení Issues nestačí."
                owner,repo_name=repo.split("/",1)
                query="query($owner:String!,$name:String!){repository(owner:$owner,name:$name){projectsV2(first:1){nodes{id}}}}"
                gql=client.post("https://api.github.com/graphql",headers=headers,json={"query":query,"variables":{"owner":owner,"name":repo_name}})
                if gql.status_code!=200:
                    return "failed","GitHub Projects GraphQL: HTTP "+str(gql.status_code)+"."
                data=gql.json()
                if not isinstance(data,dict) or data.get("errors"):
                    return "failed","GitHub Projects GraphQL: "+graphql_error_code(data)+"."
                nodes=((((data.get("data") or {}).get("repository") or {}).get("projectsV2") or {}).get("nodes") or [])
                if not nodes:
                    sample=next((i for i in issues if isinstance(i,dict) and i.get("node_id") and "pull_request" not in i),None)
                    if sample:
                        q="query($id:ID!){node(id:$id){... on Issue{projectItems(first:1,includeArchived:false){nodes{project{id}}}}}}"
                        m=client.post("https://api.github.com/graphql",headers=headers,json={"query":q,"variables":{"id":sample["node_id"]}})
                        if m.status_code!=200:return "failed","GitHub Issue membership: HTTP "+str(m.status_code)+"."
                        data=m.json()
                        if not isinstance(data,dict) or data.get("errors"):return "failed","GitHub Issue membership: "+graphql_error_code(data)+"."
                        items=((((data.get("data") or {}).get("node") or {}).get("projectItems") or {}).get("nodes") or [])
                        nodes=[i["project"] for i in items if isinstance(i,dict) and i.get("project")]
                board=next((n for n in nodes if isinstance(n,dict) and n.get("id")),None)
                if not board:
                    return "partial","Issues a dotaz Projects dostupné; žádný board v ověřeném vzorku. Ověř vazbu repozitáře a Issues na GitHub Project."
            q="query($id:ID!){node(id:$id){... on ProjectV2{id title}}}"
            gql=client.post("https://api.github.com/graphql",headers=headers,json={"query":q,"variables":{"id":board["id"]}})
            if gql.status_code!=200:
                return "failed","GitHub Projects odmítl dotaz (HTTP "+str(gql.status_code)+")."
            body=gql.json()
            if body.get("errors") or ((body.get("data") or {}).get("node") or {}).get("id")!=board["id"]:
                return "failed","Token nemá ověřený přístup ke konkrétnímu GitHub Projectu."
            if name=="github_write":
                if scopes and "project" not in scopes:
                    return "failed","Classic token nemá oprávnění project (zápis)."
                return "partial", (("Čtení boardu a scope project potvrzeny. " if "project" in scopes else
                                  "Čtení boardu potvrzeno; zápisový scope nelze z hlavičky ověřit. ")
                                  + "Skutečný zápis ověří až přesun karty.")
            return "verified","Čtení Issues a konkrétního GitHub Projectu ověřeno."
    except (httpx.RequestError,ValueError,TypeError,AttributeError):
        return "failed","GitHub API není dostupné nebo vrátilo neplatnou odpověď."
