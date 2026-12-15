"""Explicit, one-time migration of 2.0.49 local states to GitHub Issues.
GitHub wins on conflicts. No automatic replay, no Projects, no task copies.
"""
import hashlib
import json
from datetime import datetime
from urllib.parse import quote
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from ..models import GitHubRepoLink,Project,User,ProjectEvent
from ..config import settings
from .github_connector import GitHubSyncError,validate_repository,_issue
from .github_issue_editor import load
from .github_snapshot_codec import decode_snapshot,encode_snapshot,GitHubSnapshotCodecError
from .github_status import LANES,PREFIX,managed,move

def digest(plan):
    return hashlib.sha256(json.dumps(plan,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def plan(db,reader,owners,repositories=()):
    rows=[]
    links=db.execute(select(GitHubRepoLink,Project,User).join(Project,Project.id==GitHubRepoLink.project_id)
        .join(User,User.id==Project.owner_id).where(Project.status!="archived")
        .order_by(GitHubRepoLink.id)).all()
    for link,p,user in links:
        if not (user.role=="superadmin" or str(user.email or "").strip().lower()==settings.superadmin_email):continue
        repo=link.repository_full_name
        if repositories and repo.casefold() not in {v.casefold() for v in repositories}:continue
        snap=decode_snapshot(link.snapshot_json)
        legacy=snap.get("local_kanban")
        if not isinstance(legacy,dict) or not legacy:continue
        try:
            validate_repository(repo,owners)
            if str(snap.get("repository","")).casefold()!=repo.casefold():
                raise GitHubSyncError("Místní snímek patří jinému repozitáři.")
            info=reader._request("GET","/repos/"+quote(repo,safe="/"))
            if not isinstance(info,dict) or str(info.get("full_name","")).casefold()!=repo.casefold() or type(info.get("id")) is not int:
                raise GitHubSyncError("Identitu repozitáře nelze ověřit.")
            if snap.get("repository_id") and snap["repository_id"]!=info["id"]:
                raise GitHubSyncError("Identita repozitáře se změnila.")
        except GitHubSyncError:
            rows.append(dict(link=link.id,repo=repo,decision="repository_unverified"))
            continue
        for key,lane in sorted(legacy.items()):
            item=dict(link=link.id,repo=repo,repository_id=info["id"],key=key,lane=lane)
            if not isinstance(key,str) or not key.isdecimal() or int(key)<=0 or lane not in LANES:
                rows.append(dict(item,decision="invalid"));continue
            try:
                issue=load(reader,repo,int(key),owners)
                status=managed(issue.get("labels"))
                decision=("closed" if issue.get("state")=="closed" else
                          "already" if [x.casefold() for x in status]==[PREFIX+lane] else
                          "conflict" if status else "write" if issue.get("state")=="open" else "unverified")
                rows.append(dict(item,number=int(key),issue_id=issue.get("id"),status=status,decision=decision))
            except GitHubSyncError:
                rows.append(dict(item,decision="unverified"))
    return rows

def apply(db,reader,owners,rows):
    result={"written":0,"cleared":0,"skipped":0,"failed":0}
    for row in rows:
        decision=row["decision"]
        if decision not in ("write","already","closed"):
            result["skipped"]+=1;continue
        try:
            link=db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.id==row["link"])
                .with_for_update().execution_options(populate_existing=True))
            if not link or link.repository_full_name!=row["repo"]:raise GitHubSyncError("Vazba se změnila.")
            snap=decode_snapshot(link.snapshot_json)
            local=snap.get("local_kanban") or {}
            if not isinstance(local,dict) or local.get(row["key"])!=row["lane"] or str(snap.get("repository","")).casefold()!=row["repo"].casefold():
                raise GitHubSyncError("Místní migrační záznam se změnil.")
            p=db.get(Project,link.project_id)
            user=db.get(User,p.owner_id) if p else None
            if not p or p.status=="archived" or not user or not (user.role=="superadmin" or str(user.email or "").strip().lower()==settings.superadmin_email):
                raise GitHubSyncError("Přístup projektu se změnil.")
            validate_repository(row["repo"],owners)
            info=reader._request("GET","/repos/"+quote(row["repo"],safe="/"))
            if not isinstance(info,dict) or info.get("id")!=row["repository_id"] or str(info.get("full_name","")).casefold()!=row["repo"].casefold():
                raise GitHubSyncError("Identita repozitáře se změnila.")
            if snap.get("repository_id") and snap["repository_id"]!=row["repository_id"]:
                raise GitHubSyncError("Identita místního snímku se změnila.")
            issue=load(reader,row["repo"],row["number"],owners)
            if issue.get("id")!=row["issue_id"]:raise GitHubSyncError("Identita Issue se změnila.")
            status=managed(issue.get("labels"))
            if decision=="closed":
                if issue.get("state")!="closed":raise GitHubSyncError("Issue se mezitím otevřelo.")
            elif decision=="already":
                if issue.get("state")!="open" or [x.casefold() for x in status]!=[PREFIX+row["lane"]]:
                    raise GitHubSyncError("GitHub stav se mezitím změnil.")
            else:
                if issue.get("state")!="open" or status:raise GitHubSyncError("GitHub stav se mezitím změnil.")
                issue=move(reader,row["repo"],row["number"],owners,"backlog",row["lane"])
                result["written"]+=1
            for i,old in enumerate(snap.get("issues",[])):
                if old.get("number")==row["number"]:
                    snap["issues"][i]=_issue(issue)
                    if snap.get("overview_only"):snap["issues"][i].pop("body_excerpt",None)
                    if snap.get("overview_only") and old.get("state")!=issue.get("state"):
                        counts=snap.setdefault("counts",{})
                        delta=int(issue.get("state")=="open")-int(old.get("state")=="open")
                        counts["open_issues"]=max(0,counts.get("open_issues",0)+delta)
                    break
            local.pop(row["key"])
            if not local:snap.pop("local_kanban",None)
            link.snapshot_json=encode_snapshot(snap)
            link.last_synced_at=None
            link.updated_at=datetime.utcnow()
            db.add(ProjectEvent(project_id=p.id,user_id=user.id,event_type="github_legacy_status_migrated",
                detail="Issue #"+str(row["number"])+" verified on GitHub"))
            db.commit()
            result["cleared"]+=1
        except (GitHubSyncError,GitHubSnapshotCodecError,SQLAlchemyError,ValueError,TypeError,KeyError):
            db.rollback()
            result["failed"]+=1
    return result
