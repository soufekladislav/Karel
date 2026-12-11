"""Run in the Karel virtualenv via cron. No AI or GitHub mutations."""
import argparse
import fcntl
import json
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from app.config import settings
from app.database import SessionLocal
from app.services.github_sync_job import run

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--limit",type=int,default=10)
    parser.add_argument("--age-minutes",type=int,default=15)
    args=parser.parse_args()
    with (Path(settings.storage_dir)/"github-sync.lock").open("a") as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            print('{"state":"busy"}')
            return
        with SessionLocal() as db:
            print(json.dumps(run(db,limit=args.limit,age_minutes=max(5,args.age_minutes))))
if __name__=="__main__":main()
