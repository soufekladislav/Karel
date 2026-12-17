"""Canonical GitHub Issue workflow. Local snapshots are read caches only."""
PREFIX="karel:status:"
LANES=("backlog","ready","working","testing","release","done")
COLORS=dict(zip(LANES,("ededed","64748b","1d76db","fbca04","7057ff","0e8a16")))

def label_names(labels):
    return [v for x in (labels or []) if isinstance(v:=x.get("name") if isinstance(x,dict) else x,str)]

def managed(labels):
    return sorted(set(n for n in label_names(labels) if n.casefold().startswith(PREFIX)))

def projection(row):
    """Closed means done; no reserved label means backlog. Conflicts are visible."""
    names=managed(row.get("labels"))
    if row.get("state")=="closed":return "done",False
    if not names:return "backlog",False
    if len(names)==1 and names[0].casefold()==PREFIX+"in_progress":
        return "working",False
    if len(names)==1 and names[0].casefold()[len(PREFIX):] in LANES:
        return names[0].casefold()[len(PREFIX):],False
    return "backlog",True

def ensure_label(reader,repo,owners,lane):
    from urllib.parse import quote
    from .github_connector import validate_repository,GitHubSyncError
    if lane not in LANES:raise GitHubSyncError("Neplatný pracovní stav.")
    base="/repos/"+quote(validate_repository(repo,owners),safe="/")+"/labels"
    target=PREFIX+lane
    # GitHub requires repository label definitions. Fetch only the target.
    row=reader._request("GET",base+"/"+quote(target,safe=""),optional=True)
    if isinstance(row,dict) and str(row.get("name","")).casefold()==target:return target
    try:
        reader._request("POST",base,data={"name":target,"color":COLORS[lane],
            "description":"Karel workflow: "+lane})
    except GitHubSyncError:
        # A concurrent creator may already have created it.
        pass
    row=reader._request("GET",base+"/"+quote(target,safe=""))
    if not isinstance(row,dict) or str(row.get("name","")).casefold()!=target:
        raise GitHubSyncError("Nelze ověřit štítek pracovního stavu.")
    return target

def move(reader,repo,number,owners,expected,lane):
    """Preflight live source, mutate only reserved labels, then read back.
    GitHub REST offers no cross-client atomic CAS for label transitions.
    An ambiguous/multiple status is reported rather than silently resolved.
    """
    from urllib.parse import quote
    from .github_connector import GitHubSyncError
    from .github_issue_editor import load,endpoint
    if expected not in LANES or lane not in LANES:
        raise GitHubSyncError("Neplatný pracovní stav.")
    current=load(reader,repo,number,owners)
    old=managed(current.get("labels"))
    actual,conflict=projection(current)
    if current.get("state")!="open" or conflict or actual!=expected:
        raise GitHubSyncError("Stav Issue se na GitHubu změnil nebo má rozporné štítky. Obnov data.")
    target=PREFIX+lane
    if [x.casefold() for x in old]==[target]:return current
    ensure_label(reader,repo,owners,lane)
    # Verify the source again after provisioning, before changing labels.
    latest=load(reader,repo,number,owners)
    if latest.get("state")!="open" or managed(latest.get("labels"))!=old:
        raise GitHubSyncError("Stav Issue se mezitím změnil. Obnov data.")
    path=endpoint(repo,number,owners)+"/labels"
    # Add before removing the old label. Never replace the complete label array.
    reader._request("POST",path,data={"labels":[target]})
    interim=load(reader,repo,number,owners)
    allowed={x.casefold() for x in old}|{target}
    observed={x.casefold() for x in managed(interim.get("labels"))}
    if interim.get("state")!="open" or observed!=allowed:
        raise GitHubSyncError("Souběžná změna štítků na GitHubu. Ověř aktuální Issue; zápis neopakuj naslepo.")
    for name in old:
        if name.casefold()!=target:
            reader._request("DELETE",path+"/"+quote(name,safe=""))
    verified=load(reader,repo,number,owners)
    if verified.get("state")!="open" or [x.casefold() for x in managed(verified.get("labels"))]!=[target]:
        raise GitHubSyncError("Výsledek změny stavu se nepodařilo potvrdit. Obnov data z GitHubu.")
    return verified
