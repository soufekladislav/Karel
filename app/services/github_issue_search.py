"""Source-backed search adapter for the existing GitHub project ACL.
Read only; no snapshot writes and no provider credentials in returned data.
"""
import re
from datetime import datetime, timezone
from urllib.parse import quote, urlencode
from .github_connector import GitHubSyncError, validate_repository, _issue
from .library_catalog import matches

PAGE_SIZE=30
MAX_RESULTS=1000

def clean_query(query):
    if not isinstance(query,str) or len(query)>160 or any(ord(c)<32 or ord(c)==127 for c in query):
        raise ValueError("Neplatný hledaný výraz.")
    return query.strip()

def issue_number(query):
    return int(query.lstrip("#")) if re.fullmatch(r"#?[1-9][0-9]{0,9}",query) else None

def cached_matches(board,query,state="all"):
    number=issue_number(query)
    return [i for i in board["issues"] if (state=="all" or i["state"]==state) and
        (i["number"]==number if number else matches(query,i["title"],i.get("body_excerpt"),
            " ".join(i.get("labels") or [])," ".join(i.get("assignees") or []),i.get("milestone"),i.get("board_status")))]

def _safe_item(item,repo):
    if not isinstance(item,dict) or "pull_request" in item or type(item.get("number")) is not int or item["number"]<=0:
        return None
    if str(item.get("repository_url") or "").casefold()!=("https://api.github.com/repos/"+repo).casefold():
        return None
    if item.get("state") not in ("open","closed"):return None
    normalized=_issue(item)
    normalized["url"]="https://github.com/"+repo+"/issues/"+str(normalized["number"])
    return normalized

def live_search(reader,repo,allowed,query,state,page):
    repo=validate_repository(repo,allowed)
    query=clean_query(query)
    if state not in ("all","open","closed") or not 1<=page<=34:
        raise ValueError("Neplatný filtr.")
    # Quote literal terms; strip quote/backslash syntax so users cannot inject qualifiers.
    # Always independently validate returned repository and issue type.
    number=issue_number(query)
    if number:
        if page!=1: return dict(items=[],total=0,partial=False,more=False,source="github",error="",fetched_at=datetime.now(timezone.utc).isoformat())
        item=reader._request("GET","/repos/"+quote(repo,safe="/")+"/issues/"+str(number))
        row=_safe_item(item,repo)
        if row and (state=="all" or row["state"]==state):
            return dict(items=[row],total=1,partial=False,more=False,source="github",error="",fetched_at=datetime.now(timezone.utc).isoformat())
        return dict(items=[],total=0,partial=False,more=False,source="github",error="",fetched_at=datetime.now(timezone.utc).isoformat())
    words=query.replace('"',' ').replace(chr(92),' ').split()
    if query and not words: raise ValueError("Doplň hledaný text.")
    terms=" ".join('"'+word+'"' for word in words)
    provider_query="repo:"+repo+" is:issue"+(" is:"+state if state!="all" else "")+(" in:title,body "+terms if terms else "")
    # GitHub exposes at most the first 1000 search hits.
    if (page-1)*PAGE_SIZE>=MAX_RESULTS:
        raise ValueError("Zúž filtr, GitHub zpřístupňuje nejvýše 1000 shod.")
    raw=reader._request("GET","/search/issues",params={"q":provider_query,
        "sort":"updated","order":"desc","per_page":PAGE_SIZE,"page":page})
    if not isinstance(raw,dict) or type(raw.get("total_count")) is not int or raw["total_count"]<0 or not isinstance(raw.get("items"),list):
        raise GitHubSyncError("GitHub nevrátil platné výsledky.")
    rows=[row for item in raw["items"][:PAGE_SIZE] if (row:=_safe_item(item,repo))]
    rows=[row for row in rows if state=="all" or row["state"]==state]
    total=raw["total_count"]
    partial=bool(raw.get("incomplete_results") or total>MAX_RESULTS or len(rows)!=len(raw["items"][:PAGE_SIZE]))
    if len(rows)!=len(raw["items"][:PAGE_SIZE]):
        raise GitHubSyncError("GitHub vrátil položky mimo ověřený rozsah hledání.")
    return dict(items=rows,total=total,partial=partial,more=page*PAGE_SIZE<min(total,MAX_RESULTS),source="github",error="",fetched_at=datetime.now(timezone.utc).isoformat())

def cached_result(board,query,state,page,error):
    rows=cached_matches(board,query,state)
    return dict(items=rows[(page-1)*PAGE_SIZE:page*PAGE_SIZE],total=len(rows),partial=True,
        more=page*PAGE_SIZE<len(rows),source="cache",error=error,fetched_at=board.get("fetched_at"))

def suggestions(board,project_id,query,state):
    rows=cached_matches(board,query,state)
    return {"results":[{"title":"#"+str(i["number"])+" "+i["title"],
            "subtitle":(i.get("body_excerpt") or "")[:160],"meta":i["state"],
            "url":"/projects/"+str(project_id)+"?"+urlencode({"view":"tasks","q":"#"+str(i["number"]),"state":state})}
            for i in rows[:8]],"has_more":len(rows)>8}
