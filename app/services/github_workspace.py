"""Read-only projection of the authorized GitHub cache; no duplicate local Issues."""
from collections import defaultdict
from urllib.parse import quote
import re
from .github_snapshot_codec import decode_snapshot

LANES = (("backlog","Backlog"),("ready","K realizaci"),("working","Ve vývoji"),("testing","K testování"),("done","Hotovo"))
STATUS = {"backlog":"backlog","todo":"ready","to do":"ready","ready":"ready","k realizaci":"ready","nezahájeno":"ready","in progress":"working","working":"working","ve vývoji":"working","realizace":"working","in review":"testing","testing":"testing","k testování":"testing","v testování":"testing","done":"done","hotovo":"done","completed":"done","in testing":"testing","review":"testing","ready for review":"testing","ready for testing":"testing","ready for release":"testing","in development":"working","to-do":"ready","plánováno":"backlog","plánované":"backlog","čeká":"ready","rozpracováno":"working","v realizaci":"working","dokončeno":"done"}
def workspace(link):
    snap = decode_snapshot(link.snapshot_json) if link else {}
    repo = link.repository_full_name if link else ""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",repo) or snap.get("repository","").casefold()!=repo.casefold():
        snap = {}
    base = "https://github.com/" + repo if repo and re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",repo) else ""
    statuses = defaultdict(set)
    memberships = defaultdict(set)
    for board in snap.get("projects_v2", []):
        for item in board.get("items", []):
            if str(item.get("repository") or "").casefold()!=repo.casefold():
                continue
            if board.get("id") and item.get("id"):
                memberships[item.get("number")].add((board["id"],item["id"]))
            fields = item.get("fields") or {}
            status = str(fields.get("Status") or fields.get("Stav") or "").strip().casefold()
            if status:
                statuses[item.get("number")].add(status)
    lanes = {key: [] for key,_ in LANES}
    issues = []
    for row in snap.get("issues", []):
        number = row.get("number")
        if not isinstance(number,int) or number <= 0 or row.get("state") not in ("open","closed"):
            continue
        choices = statuses[number]
        raw = next(iter(choices)) if len(choices)==1 else ""
        lane = STATUS.get(raw,"done" if row["state"]=="closed" else "backlog")
        issue = dict(row, url=base+"/issues/"+str(number), lane=lane,
                     board_status=raw if len(choices)==1 else ("Rozpor stavů" if choices else ""),
                     movable=len(memberships[number])==1,
                     milestone_key=str(row.get("milestone_number") or row.get("milestone") or ""))
        lanes[lane].append(issue)
        issues.append(issue)
    milestones=[]
    for m in snap.get("milestones", []):
        if not isinstance(m.get("number"),int):
            continue
        cards=[i for i in issues if i["milestone_key"]==str(m["number"]) or
               (not i.get("milestone_number") and i.get("milestone")==m.get("title"))]
        milestones.append(dict(m,issues=cards,url=base+"/milestone/"+str(m["number"])))
    milestones.sort(key=lambda m:(m.get("due_on") is None,m.get("due_on") or "",m["number"]))
    docs=[]
    sha=snap.get("source_commit_sha") or ""
    if re.fullmatch(r"[a-fA-F0-9]{40}",sha):
        for d in snap.get("documentation_excerpts", []):
            path=d.get("path")
            if isinstance(path,str) and path and not path.startswith("/") and ".." not in path.split("/"):
                docs.append(dict(d,url=base+"/blob/"+sha+"/"+quote(path,safe="/")))
    releases=[]
    for row in snap.get("releases", []):
        if isinstance(row.get("id"),int):
            releases.append(dict(row,url=base+"/releases/tag/"+quote(str(row.get("tag_name") or ""),safe="")))
    return dict(available=bool(snap),base=base,repo=repo,sha=sha,
        fetched_at=snap.get("fetched_at"),error=bool(link and link.last_error),partial=any((snap.get("partial") or {}).get(k) for k in ("issues","prs","projects","milestones","releases")),
        lanes=[dict(key=k,label=label,items=lanes[k]) for k,label in LANES],
        issues=issues,open_count=sum(i["state"]=="open" for i in issues),
        testing_count=len(lanes["testing"]),docs=docs,description=snap.get("description"),
        milestones=milestones,milestones_available=snap.get("milestones_available",False),
        releases=releases,releases_available=snap.get("releases_available",False),
        next_release=next((m for m in milestones if m.get("state")=="open"),None),
        unassigned=[i for i in issues if not i["milestone_key"] and i["state"]=="open"],
        failures=[w for w in snap.get("workflow_runs",[]) if w.get("conclusion")=="failure"][:5],
        open_prs=sum(p.get("state")=="open" for p in snap.get("pull_requests",[])),
        boards=snap.get("projects_v2",[]),projects_status=snap.get("projects_v2_status","unavailable"))
