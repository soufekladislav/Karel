"""Exercise pinned consumer installation and drift detection with an actual archive."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=ROOT/"scripts/sync-fresh-library.py"
LIB=ROOT/"app/static/library"
class LibraryDistributionTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.archive=self.root/"fresh-library.zip"
        self.host=self.root/"host"
        self.registry=json.loads((LIB/"manifest.json").read_text(encoding="utf-8"))
        self.files={"manifest.json":(LIB/"manifest.json").read_bytes()}
        for c in self.registry["components"]:
            for name in c["files"]:self.files[name]=(LIB/name).read_bytes()
        integrity={"schema":1,"version":self.registry["version"],"source_commit":"a"*40,
                   "file_sha256":{n:hashlib.sha256(b).hexdigest() for n,b in self.files.items()}}
        with zipfile.ZipFile(self.archive,"w") as z:
            for n,b in self.files.items():z.writestr(n,b)
            z.writestr("integrity.json",json.dumps(integrity))
        self.sha=hashlib.sha256(self.archive.read_bytes()).hexdigest()
    def call(self,*args,component="fresh-kanban",sha=None):
        return subprocess.run([sys.executable,str(SCRIPT),str(self.archive),"--sha256",sha or self.sha,
            "--target",str(self.host),"--component",component,*args],capture_output=True,text=True)
    def test_apply_and_detect_drift_without_touching_host(self):
        self.host.mkdir()
        (self.host/"host-only.txt").write_text("keep")
        self.assertEqual(self.call().returncode,1)
        self.assertFalse((self.host/"fresh-kanban").exists())
        result=self.call("--apply")
        self.assertEqual(result.returncode,0,result.stderr)
        for c in self.registry["components"]:
            if c["id"] in {"fresh-design","fresh-dialog","fresh-kanban"}:
                for n in c["files"]:self.assertEqual((self.host/n).read_bytes(),self.files[n])
        self.assertEqual((self.host/"host-only.txt").read_text(),"keep")
        self.assertFalse((self.host/"fresh-feedback").exists())
        self.assertEqual(self.call().returncode,0)
        (self.host/"fresh-kanban/v1/kanban.js").write_text("drift")
        self.assertEqual(self.call().returncode,1)
    def test_voice_v3_distribution_preserves_v1_and_v2(self):
        legacy=self.host/"fresh-voice/v1/voice.mjs"
        legacy.parent.mkdir(parents=True);legacy.write_text("keep old host")
        previous=self.host/"fresh-voice/v2/voice.mjs"
        previous.parent.mkdir(parents=True);previous.write_text("keep v2 host")
        result=self.call("--apply",component="fresh-voice")
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(legacy.read_text(),"keep old host")
        self.assertEqual(previous.read_text(),"keep v2 host")
        voice=next(c for c in self.registry["components"] if c["id"]=="fresh-voice")
        self.assertEqual(voice["version"],"3.0.0")
        for n in voice["files"]:self.assertEqual((self.host/n).read_bytes(),self.files[n])
    def test_wrong_hash_and_reference_are_rejected(self):
        self.assertNotEqual(self.call("--apply",sha="0"*64).returncode,0)
        self.assertNotEqual(self.call("--apply",component="fresh-feedback").returncode,0)
        self.assertFalse(self.host.exists())
if __name__=="__main__":unittest.main()
