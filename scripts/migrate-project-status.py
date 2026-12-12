"""One-time, explicit Projects v2 -> Issue status label migration.
Default: read-only report. No board, issue, or unrelated label is deleted.
Remove this tool and legacy Projects integration after verified cutover.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.config import settings
from app.services.github_connector import GitHubReader, GitHubSyncError, validate_repository
from app.services.github_board_write import graphql
from app.services.github_workspace import STATUS
from app.services.github_issue_editor import load

PREFIX = "karel:status:"
COLORS = {"backlog":"ededed","ready":"64748b","working":"1d76db",
          "testing":"fbca04","release":"7057ff","done":"0e8a16"}
ALIASES = dict(STATUS, **{"ready for release":"release","k nasazení":"release",
                         "ready for deployment":"release","to deploy":"release"})
BOARDS = """query($owner:String!,$cursor:String) {
 user(login:$owner) { projectsV2(first:50,after:$cursor) {
 pageInfo { hasNextPage endCursor }
 nodes { id number title url closed }
 } } }"""
ITEMS = """query($id:ID!,$cursor:String) {
 node(id:$id) { ... on ProjectV2 { id items(first:50,after:$cursor) {
 pageInfo { hasNextPage endCursor }
 nodes { id isArchived
 content { __typename ... on Issue { number repository { nameWithOwner } }
 ... on PullRequest { number repository { nameWithOwner } } }
 status:fieldValueByName(name:"Status") { ... on ProjectV2ItemFieldSingleSelectValue { name } }
 stav:fieldValueByName(name:"Stav") { ... on ProjectV2ItemFieldSingleSelectValue { name } }
 fieldValues(first:100) { pageInfo { hasNextPage } nodes {
 __typename
 ... on ProjectV2ItemFieldSingleSelectValue { field { ... on ProjectV2FieldCommon { name } } }
 ... on ProjectV2ItemFieldTextValue { field { ... on ProjectV2FieldCommon { name } } }
 ... on ProjectV2ItemFieldNumberValue { field { ... on ProjectV2FieldCommon { name } } }
 ... on ProjectV2ItemFieldDateValue { field { ... on ProjectV2FieldCommon { name } } }
 ... on ProjectV2ItemFieldIterationValue { field { ... on ProjectV2FieldCommon { name } } }
 } }
 } } } } }"""

def pages(reader, query, variables, connection):
    cursor=None
    for _ in range(100):
        data=graphql(reader,query,dict(variables,cursor=cursor))
        conn=connection(data)
        if not isinstance(conn,dict) or not isinstance(conn.get("nodes"),list):
            raise GitHubSyncError("Neúplný seznam Projects.")
        yield from conn["nodes"]
        info=conn.get("pageInfo") or {}
        if info.get("hasNextPage") is False:
            return
        nxt=info.get("endCursor")
        if not nxt or nxt==cursor:
            raise GitHubSyncError("Neplatné stránkování Projects.")
        cursor=nxt
    raise GitHubSyncError("Limit inventury Projects; rozdělit rozsah.")

def raw_status(item):
    values=sorted({str((item.get(key) or {}).get("name") or "").strip()
                   for key in ("status","stav")} - {""})
    lanes={ALIASES.get(v.casefold()) for v in values}
    return values, next(iter(lanes)) if len(lanes)==1 and None not in lanes else None

def managed(labels):
    return sorted({x["name"].casefold() for x in labels
                   if isinstance(x,dict) and str(x.get("name") or "").casefold().startswith(PREFIX)})

def scan(reader, owner, numbers, allowed):
    boards=list(pages(reader,BOARDS,{"owner":owner},lambda d:(d.get("user") or {}).get("projectsV2")))
    selected=[b for b in boards if b and b.get("number") in numbers]
    if set(numbers)!={b["number"] for b in selected}:
        raise GitHubSyncError("Vybraný board není dostupný.")
    report={"boards":boards,"selected":sorted(numbers),"items":[],"review":[],"blockers":[]}
    grouped={}
    for board in selected:
        for item in pages(reader,ITEMS,{"id":board["id"]},lambda d:(d.get("node") or {}).get("items")):
            if not isinstance(item,dict) or not item.get("id"):
                raise GitHubSyncError("Neúplná položka boardu.")
            content=item.get("content") or {}
            key={"board":board["number"],"item":item["id"],"type":content.get("__typename") or "unavailable",
                 "archived":bool(item.get("isArchived"))}
            field_values=item.get("fieldValues") or {}
            extra=sorted({str((v.get("field") or {}).get("name") or v.get("__typename") or "unknown")
                          for v in field_values.get("nodes",[]) if v and
                          str((v.get("field") or {}).get("name") or "").casefold() not in ("status","stav")})
            if extra or (field_values.get("pageInfo") or {}).get("hasNextPage") is not False:
                report["review"].append(dict(key,reason="other_or_incomplete_project_fields",fields=extra))
            if content.get("__typename")!="Issue":
                report["review"].append(dict(key,reason="non_issue_item"))
                continue
            repo=validate_repository((content.get("repository") or {}).get("nameWithOwner",""),allowed)
            number=content.get("number")
            if type(number) is not int or number<=0:
                raise GitHubSyncError("Neplatné číslo Issue.")
            raw,lane=raw_status(item)
            source=dict(key,repo=repo,number=number,raw=raw,lane=lane)
            grouped.setdefault((repo,number),[]).append(source)
    for (repo,number),sources in sorted(grouped.items()):
        issue=load(reader,repo,number,allowed)
        lanes={s["lane"] for s in sources}
        existing=managed(issue.get("labels") or [])
        target=PREFIX+next(iter(lanes)) if len(lanes)==1 and None not in lanes else None
        row={"repo":repo,"number":number,"state":issue.get("state"),"sources":sources,
             "existing":existing,"target":target}
        report["items"].append(row)
        if not target or (existing and existing!=[target]):
            report["blockers"].append(row)
    report["items"].sort(key=lambda r:(r["repo"],r["number"]))
    # Digest ties approval to the actual selected board memberships and statuses.
    # Inventory order is retained; any changed plan requires another approval.
    return report

def digest(report):
    return hashlib.sha256(json.dumps(report,ensure_ascii=False,sort_keys=True).encode()).hexdigest()

def apply(reader, report, allowed):
    if report["blockers"]:
        raise GitHubSyncError("Plán obsahuje nerozhodnuté stavy nebo konfliktní štítky.")
    definitions={}
    for row in report["items"]:
        repo=validate_repository(row["repo"],allowed)
        target=row["target"]
        base="/repos/"+quote(repo,safe="/")
        # Never replace the issue's entire label array.
        current=load(reader,repo,row["number"],allowed)
        existing=managed(current.get("labels") or [])
        if existing and existing!=[target]:
            raise GitHubSyncError("Stav Issue se mezitím změnil.")
        if existing==[target]:
            continue
        if repo not in definitions:
            definitions[repo]={str(x.get("name") or "").casefold()
                               for x in reader.pages(base+"/labels",limit=500)}
        if target not in definitions[repo]:
            reader._request("POST",base+"/labels",data={"name":target,
                "color":COLORS[target[len(PREFIX):]],"description":"Karel workflow status"})
            definitions[repo].add(target)
        reader._request("POST",base+"/issues/"+str(row["number"])+"/labels",data={"labels":[target]})
        verified=load(reader,repo,row["number"],allowed)
        if managed(verified.get("labels") or [])!=[target]:
            raise GitHubSyncError("Stav se po zápisu nepodařilo ověřit.")
    return len(report["items"])

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner",required=True)
    parser.add_argument("--board",type=int,action="append",default=[])
    parser.add_argument("--apply",action="store_true")
    parser.add_argument("--expect",default="")
    args=parser.parse_args()
    allowed=settings.github_allowed_owners
    validate_repository(args.owner+"/migration-check",allowed)
    if not settings.github_read_token or not allowed:
        parser.error("Chybí GITHUB_READ_TOKEN / GITHUB_ALLOWED_OWNERS.")
    with GitHubReader(token=settings.github_read_token) as reader:
        report=scan(reader,args.owner,args.board,allowed)
    report_hash=digest(report)
    print(json.dumps({"plan_sha256":report_hash,**report},ensure_ascii=False,indent=2),flush=True)
    if not args.apply:
        return
    if not args.board or args.expect!=report_hash or report["blockers"]:
        parser.error("Zápis vyžaduje vybrané boardy, aktuální hash plánu a nulové konflikty.")
    if not settings.github_projects_write_enabled or not settings.github_projects_write_token:
        parser.error("Chybí autorizovaný zápisový token pro Issues.")
    # Keep boards unchanged while this one-time command runs. On interruption,
    # regenerate the plan; already verified identical labels are idempotent.
    with GitHubReader(token=settings.github_projects_write_token) as writer:
        count=apply(writer,report,allowed)
    with GitHubReader(token=settings.github_read_token) as reader:
        after=scan(reader,args.owner,args.board,allowed)
    if after["blockers"] or any(r["existing"]!=[r["target"]] for r in after["items"]):
        raise GitHubSyncError("Závěrečná kontrola migrace neprošla; boardy ponechat.")
    before_sources=[(r["repo"],r["number"],r["sources"]) for r in report["items"]]
    after_sources=[(r["repo"],r["number"],r["sources"]) for r in after["items"]]
    if before_sources!=after_sources:
        raise GitHubSyncError("Zdrojové boardy se během migrace změnily; boardy ponechat.")
    print(json.dumps({"verified":count,"board_delete_authorized":False,
                      "review":after["review"]},ensure_ascii=False))

if __name__=="__main__":
    try:
        main()
    except GitHubSyncError as exc:
        sys.exit(str(exc))
