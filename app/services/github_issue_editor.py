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
            "state_reason":row.get("state_reason"),
            "labels":sorted({x["name"] for x in row.get("labels") or [] if isinstance(x,dict) and isinstance(x.get("name"),str)}),
            "assignees":sorted({x["login"] for x in row.get("assignees") or [] if isinstance(x,dict) and isinstance(x.get("login"),str)}),
            "milestone":(row.get("milestone") or {}).get("number")}

def choices(reader,repo,owners):
    path="/repos/"+quote(validate_repository(repo,owners),safe="/")
    # Explicitly bounded selectors; a missing selected value is still preserved.
    labels=reader.pages(path+"/labels",limit=500)
    assignees=reader.pages(path+"/assignees",limit=500)
    milestones=reader.pages(path+"/milestones",state="all",limit=500)
    return {"labels":sorted({x["name"] for x in labels if isinstance(x.get("name"),str)}),
            "assignees":sorted({x["login"] for x in assignees if isinstance(x.get("login"),str)}),
            "milestones":[{"number":x["number"],"title":x.get("title","")} for x in milestones if type(x.get("number")) is int]}

def metadata_values(labels,assignees,milestone):
    if not isinstance(labels,list) or not isinstance(assignees,list) or len(labels)>100 or len(assignees)>100:
        raise GitHubSyncError("Neplatné štítky nebo řešitelé.")
    if any(not isinstance(x,str) or not x or len(x)>255 for x in labels+assignees):
        raise GitHubSyncError("Neplatný štítek nebo řešitel.")
    if milestone is not None and (type(milestone) is not int or milestone<=0):
        raise GitHubSyncError("Neplatný milestone.")
    return {"labels":sorted(set(labels)),"assignees":sorted(set(assignees)),"milestone":milestone}

def revision(row):
    return hashlib.sha256(json.dumps(fields(row),sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def save(reader,repo,number,owners,expected,title,body,state,*,metadata=None):
    if not isinstance(expected,str) or len(expected)!=64 or not isinstance(title,str) or not title.strip() or len(title)>250 or not isinstance(body,str) or len(body.encode("utf-8"))>65536 or state not in ("open","closed"):
        raise GitHubSyncError("Zkontroluj název, obsah a stav Issue.")
    current=load(reader,repo,number,owners)
    if revision(current)!=expected:
        raise GitHubSyncError("Issue se mezitím změnilo. Otevři aktuální verzi a porovnej rozepsané změny.")
    wanted={"title":title.strip(),"body":body,"state":state}
    if metadata is not None:
        wanted.update(metadata_values(metadata.get("labels"),metadata.get("assignees"),metadata.get("milestone")))
    if metadata is not None:
        from .github_status import managed,LANES,PREFIX
        statuses=managed(wanted["labels"])
        if len(statuses)>1 or any(n.casefold()[len(PREFIX):] not in LANES for n in statuses):
            raise GitHubSyncError("Ponech nejvýše jeden platný pracovní štítek karel:status:*.")
    patch={k:v for k,v in wanted.items() if fields(current)[k]!=v}
    if metadata is not None and any(k in patch for k in ("labels","assignees","milestone")):
        options=choices(reader,repo,owners)
        for k in ("labels","assignees"):
            if k in patch and not set(wanted[k])<=set(options[k])|set(fields(current)[k]):
                raise GitHubSyncError("Vybraný štítek nebo řešitel není dostupný v repozitáři.")
        if "milestone" in patch and wanted["milestone"] is not None and wanted["milestone"] not in {m["number"] for m in options["milestones"]}:
            raise GitHubSyncError("Vybraný milestone není dostupný.")
    if not patch:return current
    if "state" in patch and state=="closed":patch["state_reason"]="completed"
    result=reader._request("PATCH",endpoint(repo,number,owners),data=patch)
    if not isinstance(result,dict) or result.get("number")!=number:
        raise GitHubSyncError("GitHub zápis nepotvrdil. Neopakuj jej naslepo; načti Issue.")
    verified=load(reader,repo,number,owners)
    if any(fields(verified)[k]!=v for k,v in wanted.items()):
        raise GitHubSyncError("Výsledek zápisu se nepodařilo potvrdit. Zkontroluj aktuální Issue na GitHubu.")
    return verified


def create(reader,repo,owners,title,body):
    """One explicit POST, followed by verification; never retry an uncertain create."""
    if not isinstance(title,str) or not title.strip() or len(title)>250 or not isinstance(body,str) or len(body.encode("utf-8"))>65536:
        raise GitHubSyncError("Zkontroluj název a popis Issue.")
    path="/repos/"+quote(validate_repository(repo,owners),safe="/")+"/issues"
    wanted={"title":title.strip(),"body":body}
    try:
        row=reader._request("POST",path,data=wanted)
    except GitHubSyncError as exc:
        raise GitHubSyncError("Vytvoření nebylo potvrzeno. Před novým pokusem zkontroluj GitHub. "+str(exc)) from exc
    number=row.get("number") if isinstance(row,dict) else None
    if type(number) is not int or number<=0:
        raise GitHubSyncError("GitHub nevrátil číslo nového Issue. Neopakuj zápis naslepo.")
    try:
        verified=load(reader,repo,number,owners)
    except GitHubSyncError as exc:
        raise GitHubSyncError(f"GitHub vrátil Issue #{number}, ale ověření selhalo. Otevři je na GitHubu.") from exc
    if any(fields(verified)[k]!=v for k,v in wanted.items()) or verified.get("state")!="open":
        raise GitHubSyncError(f"Issue #{number} vzniklo, ale jeho obsah se nepodařilo ověřit. Zkontroluj GitHub.")
    return verified
