"""Small working index, not an archive of GitHub. All details remain remote."""
from .github_snapshot_codec import encode_snapshot,GitHubSnapshotCodecError

def overview(snapshot):
    s=dict(snapshot)
    # Preserve exact provider counts and existing partial flags.
    s["counts"]=dict(s.get("counts") or {})
    s["partial"]=dict(s.get("partial") or {})
    issues=s.get("issues",[])
    active=[i for i in issues if i.get("state")=="open"]
    closed=sorted([i for i in issues if i.get("state")=="closed"],key=lambda i:i.get("closed_at") or i.get("updated_at") or "",reverse=True)
    s["counts"].setdefault("open_issues",len(active))
    s["counts"].setdefault("issues_loaded",len(issues))
    pulls=s.get("pull_requests",[])
    open_pr=[i for i in pulls if i.get("state")=="open"]
    s["counts"].setdefault("open_prs",len(open_pr))
    s["counts"].setdefault("prs_loaded",len(pulls))
    # Status, assignment and identifiers are necessary; long body/history/code are not.
    keys={"number","title","state","state_reason","updated_at","closed_at","labels","assignees","milestone","milestone_number","node_id"}
    prkeys={"number","title","state","draft","head","base","updated_at","merged_at"}
    def build(active_limit,closed_limit,pr_limit):
        v=dict(s,partial=dict(s["partial"]))
        rows=active[:active_limit]+closed[:closed_limit]
        v["issues"]=[{k:i[k] for k in keys if k in i} for i in rows]
        numbers={i.get("number") for i in rows}
        v["pull_requests"]=[{k:i[k] for k in prkeys if k in i} for i in open_pr[:pr_limit]]
        repo=s.get("repository","").casefold()
        v["projects_v2"]=[{**{k:b[k] for k in ("id","number","title","url","partial") if k in b},
            "items":[{"id":i.get("id"),"number":i.get("number"),"repository":i.get("repository"),
                "fields":{k:x for k,x in (i.get("fields") or {}).items() if str(k).casefold() in ("status","stav")}}
                for i in b.get("items",[]) if i.get("number") in numbers and str(i.get("repository") or "").casefold()==repo]}
            for b in s.get("projects_v2",[])]
        v["documentation_excerpts"]=[{k:d[k] for k in ("path","sha","url") if k in d}|{"excerpt":"","excerpt_truncated":True}
            for d in s.get("documentation_excerpts",[])]
        v["source_tree"]=[]
        v["documentation_paths"]=s.get("documentation_paths",[])[:100]
        v["commits"]=s.get("commits",[])[:5]
        v["workflow_runs"]=s.get("workflow_runs",[])[:30]
        v["overview_only"]=True
        v["history_on_demand"]=True
        v["documentation_scope"]="references_only"
        if len(active)>active_limit:v["partial"]["issues"]=True
        if len(open_pr)>pr_limit:v["partial"]["prs"]=True
        v["overview_counts"]={"open_indexed":min(len(active),active_limit),"recent_closed_indexed":min(len(closed),closed_limit),"open_pr_indexed":min(len(open_pr),pr_limit)}
        return v
    # Keep every open issue in normal operation. Under extreme size pressure
    # reduce the index visibly, never claim a complete board.
    for a,h,p in [(len(active),10,len(open_pr)),(len(active),0,len(open_pr)),(min(len(active),200),0,min(len(open_pr),100)),(min(len(active),50),0,min(len(open_pr),20))]:
        candidate=build(a,h,p)
        try:
            encode_snapshot(candidate)
            return candidate
        except GitHubSnapshotCodecError:continue
    raise GitHubSnapshotCodecError("Ani stručný pracovní index se nevejde. Původní přehled zůstává; použij živé hledání.")
