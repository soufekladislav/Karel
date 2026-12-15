"""Run in the actual Karel virtualenv; default dry-run, no mutation."""
import argparse
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.config import settings
from app.database import SessionLocal
from app.services.github_connector import GitHubReader
from app.services.github_legacy_status import plan,apply,digest

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo",action="append",default=[])
    parser.add_argument("--apply",action="store_true")
    parser.add_argument("--expect",default="")
    args=parser.parse_args()
    if not settings.github_read_token or not settings.github_allowed_owners:
        parser.error("Chybí GITHUB_READ_TOKEN / GITHUB_ALLOWED_OWNERS.")
    with SessionLocal() as db, GitHubReader(token=settings.github_read_token) as reader:
        rows=plan(db,reader,settings.github_allowed_owners,args.repo)
        signature=digest(rows)
        print(json.dumps({"plan_sha256":signature,"items":rows},ensure_ascii=False,indent=2),flush=True)
        if not args.apply:return
        if args.expect!=signature:parser.error("Plán se změnil; nejprve ověř aktuální náhled.")
        if not settings.github_projects_write_enabled or not settings.github_projects_write_token:
            parser.error("Chybí autorizovaný zápisový token Issues.")
        db.rollback()
        with GitHubReader(token=settings.github_projects_write_token) as writer:
            result=apply(db,writer,settings.github_allowed_owners,rows)
        print(json.dumps(result,ensure_ascii=False),flush=True)
        if result["failed"] or result["skipped"]:sys.exit(2)

if __name__=="__main__":main()
