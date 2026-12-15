"""Build the complete tracked Karel runtime overlay, never production data."""
import ast
import hashlib
import json
import re
import subprocess
import zipfile
from pathlib import Path, PurePosixPath

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"download"
ROOT_FILES={"startup.py","passenger_wsgi.py","requirements.txt","README.md"}
ALLOWED_SUFFIXES={".py",".html",".css",".js",".mjs",".mts",".json",".md",".txt",".svg",".png",".jpg",".jpeg",".webp",".ico",".woff",".woff2",".ttf",".sql",".webmanifest"}
DENIED_COMPONENTS={"storage","uploads","outputs","workspaces","logs","backup","backups","__pycache__",".git",".venv","venv","node_modules","tmp","download"}
def tracked(path):
    p=PurePosixPath(path)
    if p.is_absolute() or any(v.startswith(".") or v in DENIED_COMPONENTS or v==".." for v in p.parts):return False
    if p.name.lower() in {"secrets.json","credentials.json","auth_state.json","config.json"}:return False
    if path in ROOT_FILES:return True
    if p.parts[0] not in {"app","scripts","docs"} or p.suffix.lower() not in ALLOWED_SUFFIXES:return False
    return True
def git(*args):
    return subprocess.check_output(["git",*args],cwd=ROOT)
def version():
    tree=ast.parse((ROOT/"app/main.py").read_text(encoding="utf-8"))
    value=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="APP_VERSION" for t in n.targets))
    if not isinstance(value,str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+",value):raise ValueError("Invalid version")
    return value
def main():
    ver=version()
    commit=git("rev-parse","HEAD").decode().strip()
    if git("diff","--name-only","HEAD").strip():raise ValueError("Build from clean tracked source")
    paths=sorted(p for p in git("ls-files","-z").decode().split("\0") if p and tracked(p))
    mandatory={"app/main.py","app/templates/base.html","app/templates/_sidebar.html","app/static/workspace.css","app/static/karel-kanban.js","app/static/karel-fresh-chat.js","app/static/library/manifest.json","app/static/library/fresh-development/v1/prompt.txt","app/static/library/fresh-design/v1/tokens.css","app/static/library/fresh-dialog/v1/dialog.html","app/static/library/fresh-dialog/v1/dialog.js","app/static/library/fresh-dialog/v1/dialog.css","app/static/library/fresh-kanban/v1/kanban.html","app/static/library/fresh-kanban/v1/kanban.js","app/static/library/fresh-kanban/v1/kanban.css","startup.py","passenger_wsgi.py","requirements.txt"}
    # Include every declared package file, including the readable standard.
    lib="app/static/library/"
    registry=json.loads((ROOT/(lib+"manifest.json")).read_text(encoding="utf-8"))
    mandatory.update(lib+name for c in registry["components"] for name in c["files"])
    mandatory.update({"docs/PRODUCT_SPECIFICATION.md","docs/IMPLEMENTATION_PLAN.md","docs/ARCHITECTURE_AND_SYNCHRONIZATION.md",lib+"fresh-development/v1/README.md"})
    if not mandatory.issubset(paths):raise ValueError("Runtime is incomplete: "+", ".join(sorted(mandatory-set(paths))))
    OUT.mkdir(exist_ok=True)
    archive=OUT/"karel.zip"
    entries={}
    with zipfile.ZipFile(archive,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for path in paths:
            src=ROOT/path
            if src.is_symlink() or not src.is_file():raise ValueError("Unsafe tracked entry")
            data=src.read_bytes()
            entries[path]=hashlib.sha256(data).hexdigest()
            info=zipfile.ZipInfo(path,date_time=(1980,1,1,0,0,0))
            info.compress_type=zipfile.ZIP_DEFLATED
            z.writestr(info,data)
    digest=hashlib.sha256(archive.read_bytes()).hexdigest()
    manifest={"version":ver,"archive":"karel.zip","sha256":digest,"kind":"source-overlay","source_commit":commit,"files":paths,"file_sha256":entries}
    (OUT/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    (OUT/"karel.sha256").write_text(digest+"  karel.zip\n",encoding="utf-8")
    with zipfile.ZipFile(archive) as z:
        assert set(z.namelist())==set(paths)
        assert all(hashlib.sha256(z.read(p)).hexdigest()==h for p,h in entries.items())
    print("Karel release",ver,commit,"files",len(paths),"SHA256",digest)
if __name__=="__main__":main()
