"""Run in Karel's virtualenv every 10 minutes; no application startup/import of main."""
import ast
import argparse
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from app.database import SessionLocal
from app.services import self_audit

def version():
    tree=ast.parse((ROOT/"app/main.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="APP_VERSION" for t in node.targets):
            return str(ast.literal_eval(node.value))
    return "unknown"

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--probe',action='store_true',help='Check live GitHub and Chat on Karel own project; no code or production changes')
    args=parser.parse_args()
    with SessionLocal() as db:
        if args.probe:
            try:
                outcome=self_audit.probe_own_project(db)
                print('integration probe',outcome['state'])
            except Exception:
                db.rollback()
                print('integration probe unavailable')
        report=self_audit.audit(db,version())
    self_audit.save(report)
    print("karel self-audit",report["state"],"findings="+str(len(report["findings"])))

if __name__=="__main__":
    main()
