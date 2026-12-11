"""Bounded periodic refresh of operator-owned, explicitly allowlisted repositories.
No shared private token for ordinary tenants. No writes to GitHub.
"""
from datetime import datetime,timedelta
from sqlalchemy import select
from ..config import settings
from ..models import GitHubRepoLink,Project,User
from .github_connector import GitHubReader,validate_repository,GitHubSyncError
from .github_snapshot_codec import decode_snapshot,GitHubSnapshotCodecError
from .github_snapshot_store import upsert_snapshot

def run(db,*,limit=10,age_minutes=15,now=None):
    now=now or datetime.utcnow()
    result={"checked":0,"refreshed":0,"partial":0,"failed":0,"skipped":0}
    if not settings.github_read_token or not settings.github_allowed_owners:
        return dict(result,state="not_configured")
    candidates=db.execute(select(GitHubRepoLink,Project,User).join(Project,Project.id==GitHubRepoLink.project_id)
        .join(User,User.id==Project.owner_id).where(Project.status!="archived")
        .order_by(GitHubRepoLink.last_synced_at,GitHubRepoLink.id)).all()
    for link,project,user in candidates:
        if result["checked"]>=max(1,min(limit,30)):break
        if not (user.role=="superadmin" or str(user.email or "").strip().lower()==settings.superadmin_email):
            result["skipped"]+=1
            continue
        if link.last_synced_at and now-link.last_synced_at<timedelta(minutes=age_minutes) and decode_snapshot(link.snapshot_json):
            continue
        # Avoid endlessly retrying a broken repository on every cron invocation.
        if link.last_error and link.updated_at and now-link.updated_at<timedelta(minutes=age_minutes):
            continue
        result["checked"]+=1
        project_id,user_id,link_id=project.id,user.id,link.id
        repo=link.repository_full_name
        previous_updated=link.updated_at
        try:
            validate_repository(repo,settings.github_allowed_owners)
            with GitHubReader(token=settings.github_read_token) as reader:
                snap=reader.snapshot(repo,settings.github_allowed_owners,overview_mode=True)
            db.rollback()
            current=db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.id==link_id).with_for_update())
            if not current or current.repository_full_name!=repo or current.updated_at!=previous_updated:
                db.rollback()
                result["skipped"]+=1
                continue
            saved=upsert_snapshot(db,project_id,user_id,snap)
            result["refreshed"]+=1
            if any(decode_snapshot(saved.snapshot_json).get("partial",{}).values()):result["partial"]+=1
        except (GitHubSyncError,GitHubSnapshotCodecError) as exc:
            db.rollback()
            current=db.get(GitHubRepoLink,link_id)
            if current and current.repository_full_name==repo and current.updated_at==previous_updated:
                current.last_error=str(exc)[:350]
                current.updated_at=datetime.utcnow()
                db.commit()
            result["failed"]+=1
    return dict(result,state="attention" if result["failed"] or result["partial"] else "ok")
