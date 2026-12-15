"""Deterministic export of the canonical Fresh Library (no app data)."""
import hashlib
import json
import re
import subprocess
import zipfile
from pathlib import Path, PurePosixPath

ROOT=Path(__file__).resolve().parents[1]
LIB=ROOT/"app/static/library"
OUT=ROOT/"download"
def sha(data):return hashlib.sha256(data).hexdigest()
def validated_files(registry):
    assert registry["schema"]==1
    ids={c["id"] for c in registry["components"]}
    if len(ids)!=len(registry["components"]):raise ValueError("Duplicate component")
    files={"manifest.json"}
    for c in registry["components"]:
        base=PurePosixPath(c["directory"])
        if base.parts!=(c["id"],"v"+c["version"].split(".")[0]) or not re.fullmatch(r"v[1-9][0-9]*",base.parts[-1]) or not set(c["dependencies"])<=ids:raise ValueError("Bad package contract")
        for value in c["files"]:
            p=PurePosixPath(value)
            if p.is_absolute() or ".." in p.parts or p.parts[:2]!=base.parts or value in files:
                raise ValueError("Unsafe or duplicate package path: "+value)
            src=LIB/value
            if src.is_symlink() or not src.is_file():raise ValueError("Missing or unsafe file: "+value)
            files.add(value)
    return sorted(files)

def main():
    registry=json.loads((LIB/"manifest.json").read_text(encoding="utf-8"))
    files=validated_files(registry)
    commit=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    if subprocess.check_output(["git","diff","--name-only","HEAD","--","app/static/library"],cwd=ROOT).strip():
        raise ValueError("Build from clean canonical source")
    tracked=set(subprocess.check_output(["git","ls-files","-z","app/static/library"],cwd=ROOT).decode().split("\0"))
    if not all("app/static/library/"+p in tracked for p in files):raise ValueError("Untracked package file")
    OUT.mkdir(exist_ok=True)
    archive=OUT/"fresh-library.zip"
    payload={p:(LIB/p).read_bytes() for p in files}
    integrity={"schema":1,"version":registry["version"],"source_commit":commit,
        "file_sha256":{p:sha(data) for p,data in payload.items()}}
    payload["integrity.json"]=(json.dumps(integrity,ensure_ascii=False,indent=2)+"\n").encode()
    with zipfile.ZipFile(archive,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for path,data in sorted(payload.items()):
            info=zipfile.ZipInfo(path,date_time=(1980,1,1,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED
            z.writestr(info,data)
    with zipfile.ZipFile(archive) as z:
        assert set(z.namelist())==set(payload)
        assert all(z.read(p)==data for p,data in payload.items())
    digest=sha(archive.read_bytes())
    (OUT/"fresh-library-manifest.json").write_text(json.dumps(dict(integrity,archive=archive.name,sha256=digest),ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("Fresh Library",registry["version"],commit,len(files),"files SHA256",digest)

if __name__=="__main__":main()
