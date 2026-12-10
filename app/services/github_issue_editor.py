"""Explicit Issue editor: use full source, revision check, write and read-back.
Never replace GitHub body with a cached excerpt. No automatic PR merge or deploy.
"""
import hashlib
import json
from urllib.parse import quote
from .github_connector import GitHubSyncError,validate_repository,_issue

def endpoint(repo,number,owners):
    repo=validate_repository(repo,owners)
    if type(number) is not int or number<=0:raise GitHubSyncError("Neplatné číslo Issue.")
    return "/repos/"+quote(repo,safe="/")+"/issues/"+str(number)

def load(reader,repo,number,owners):
    path=endpoint(repo,number,owners)
    row=reader._request("GET",path)
    if not isinstance(row,dict) or row.get("number")!=number or "pull_request" in row:
        raise GitHubSyncError("GitHub nevrátil požadované Issue.")
    if not isinstance(row.get("title"),str) or (row.get("body") is not None and not isinstance(row["body"],str)):
        raise GitHubSyncError("Obsah Issue nelze ověřit.")
    if len((row.get("body") or "").encode("utf-8"))>65536:
        raise GitHubSyncError("Issue je příliš rozsáhlé pro tento editor. Použij GitHub.")
    return row

def fields(row):
    return {"title":row["title"],"body":row.get("body") or "",
            "state":row.get("state"),"updated_at":row.get("updated_at"),
            "state_reason":row.get("state_reason")}

def revision(row):
    return hashlib.sha256(json.dumps(fields(row),sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def save(reader,repo,number,owners,expected,title,body,state):
    if not isinstance(expected,str) or len(expected)!=64 or not isinstance(title,str) or not title.strip() or len(title)>250 or not isinstance(body,str) or len(body.encode("utf-8"))>65536 or state not in ("open","closed"):
        raise GitHubSyncError("Zkontroluj název, obsah a stav Issue.")
    current=load(reader,repo,number,owners)
    if revision(current)!=expected:
        raise GitHubSyncError("Issue se mezitím změnilo. Otevři aktuální verzi a porovnej rozepsané změny.")
    wanted={"title":title.strip(),"body":body,"state":state}
    patch={k:v for k,v in wanted.items() if fields(current)[k]!=v}
    if not patch:return current
    if "state" in patch and state=="closed":patch["state_reason"]="completed"
    result=reader._request("PATCH",endpoint(repo,number,owners),data=patch)
    if not isinstance(result,dict) or result.get("number")!=number:
        raise GitHubSyncError("GitHub zápis nepotvrdil. Neopakuj jej naslepo; načti Issue.")
    verified=load(reader,repo,number,owners)
    if any(fields(verified)[k]!=v for k,v in wanted.items()):
        raise GitHubSyncError("Výsledek zápisu se nepodařilo potvrdit. Zkontroluj aktuální Issue na GitHubu.")
    return verified
