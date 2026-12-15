"""Persistence for GitHub read-only snapshots. GitHub remains source of truth."""
from datetime import datetime
from .github_snapshot_codec import encode_snapshot,decode_snapshot,GitHubSnapshotCodecError
from .github_overview import overview

from sqlalchemy import select
from ..models import GitHubRepoLink, ProjectEvent


def upsert_snapshot(db, project_id: int, user_id: int, snapshot: dict) -> GitHubRepoLink:
    """Update one cache row by local project ID, without creating any Tasks."""
    repo = snapshot["repository"]
    if not repo:
        raise ValueError("Missing repository")
    link = db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.project_id == project_id)
                     .with_for_update().execution_options(populate_existing=True))
    if link is None:
        link = GitHubRepoLink(project_id=project_id, repository_full_name=repo)
        db.add(link)
    # Karel owns only these local workflow values; remote refresh cannot
    # overwrite them. Keep even cards omitted from a bounded source snapshot.
    snapshot=dict(snapshot)
    snapshot.pop("local_kanban",None)
    if link.repository_full_name.casefold()==repo.casefold():
        previous=decode_snapshot(link.snapshot_json)
        if (previous.get("repository","").casefold()==repo.casefold()
                and (not previous.get("repository_id") or not snapshot.get("repository_id")
                     or previous["repository_id"]==snapshot["repository_id"])):
            local=previous.get("local_kanban")
            if isinstance(local,dict):
                snapshot["local_kanban"]=dict(local)
    # Routine sync is always a lightweight index. Explicit source audits may
    # retain bounded metadata/excerpts if they fit; fall back rather than fail.
    if snapshot.get("overview_source") or snapshot.get("overview_only"):
        snapshot=overview(snapshot)
    try:
        encoded=encode_snapshot(snapshot)
    except GitHubSnapshotCodecError:
        snapshot=overview(snapshot)
        encoded=encode_snapshot(snapshot)
    link.repository_full_name = repo
    link.snapshot_json = encoded
    link.last_synced_at = datetime.utcnow()
    link.last_error = None
    link.updated_at = datetime.utcnow()
    db.add(ProjectEvent(project_id=project_id, user_id=user_id,
                        event_type="github_readonly_sync",
                        detail="Read-only GitHub snapshot: " + repo + " @ " + str(snapshot.get("fetched_at") or "")))
    db.commit()
    return link
