"""Run in Karel's virtualenv every 10 minutes; no application startup/import of main."""
import ast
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
    with SessionLocal() as db:
        report=self_audit.audit(db,version())
    self_audit.save(report)
    print("karel self-audit",report["state"],"findings="+str(len(report["findings"])))

if __name__=="__main__":
    main()
