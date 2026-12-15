"""Install/check an explicitly SHA-256 pinned Fresh Library archive; no network or code execution."""
import argparse
import hashlib
import json
import os
import re
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
def digest(data):return hashlib.sha256(data).hexdigest()
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive",type=Path);parser.add_argument("--sha256",required=True)
    parser.add_argument("--target",type=Path,required=True,help="Host static/library directory")
    parser.add_argument("--component",action="append",required=True)
    parser.add_argument("--apply",action="store_true",help="Without this flag, check only")
    args=parser.parse_args()
    if not re.fullmatch(r"[a-fA-F0-9]{64}",args.sha256) or digest(args.archive.read_bytes())!=args.sha256.lower():
        parser.error("Archive SHA-256 mismatch")
    with zipfile.ZipFile(args.archive) as z:
        names=z.namelist()
        if len(set(names))!=len(names) or len(names)>1000 or sum(x.file_size for x in z.infolist())>30_000_000:
            parser.error("Invalid or oversized archive")
        for name in names:
            p=PurePosixPath(name)
            if p.is_absolute() or ".." in p.parts or "\\" in name or p.as_posix()!=name:parser.error("Unsafe archive path")
        integrity=json.loads(z.read("integrity.json"))
        hashes=integrity["file_sha256"]
        if set(hashes)|{"integrity.json"}!=set(names):parser.error("Incomplete integrity manifest")
        if any(digest(z.read(p))!=h for p,h in hashes.items()):parser.error("File integrity mismatch")
        registry=json.loads(z.read("manifest.json"))
        by_id={c["id"]:c for c in registry["components"]}
        selected=set()
        def visit(ident):
            if ident in selected:return
            c=by_id.get(ident)
            if not c or c["kind"] not in ("component","standard"):parser.error("Not a distributable package: "+ident)
            selected.add(ident)
            for dep in c["dependencies"]:visit(dep)
        for ident in args.component:visit(ident)
        paths={}
        for ident in sorted(selected):
            c=by_id[ident]
            for name in c["files"]:
                p=PurePosixPath(name)
                base=(ident,"v"+c["version"].split(".")[0])
                if tuple(PurePosixPath(c["directory"]).parts)!=base or not re.fullmatch(r"v[1-9][0-9]*",base[1]) or p.parts[:2]!=base or name not in hashes:parser.error("Invalid package path")
                paths[name]=z.read(name)
        target=args.target.absolute()
        def safe_path(name):
            path=target.joinpath(*PurePosixPath(name).parts)
            if any(p.is_symlink() for p in (path,*path.parents)):parser.error("Symlink in target path")
            if path.exists() and not path.is_file():parser.error("Not a file: "+str(path))
            return path
        changes=[name for name,data in paths.items() if not safe_path(name).exists() or safe_path(name).read_bytes()!=data]
        print(json.dumps({"components":sorted(selected),"changed_files":changes,"source_commit":integrity["source_commit"]},ensure_ascii=False,indent=2))
        if not args.apply:return 1 if changes else 0
        # Explicit package-only replacement; do not touch unrelated host files or execute scripts.
        for name in changes:
            path=safe_path(name);path.parent.mkdir(parents=True,exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
                tmp.write(paths[name]);tmp_path=Path(tmp.name)
            try:
                tmp_path.chmod(0o644);os.replace(tmp_path,path)
            finally:tmp_path.unlink(missing_ok=True)
        if any(safe_path(p).read_bytes()!=data for p,data in paths.items()):raise ValueError("Post-install verification failed")
        print("Verified package files")
        return 0
if __name__=="__main__":raise SystemExit(main())
