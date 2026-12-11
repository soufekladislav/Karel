import hashlib
import json
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class FreshWidgetsDistributionTest(unittest.TestCase):
    def test_pinned_package(self):
        roots=[ROOT/"app/static/library/fresh-widgets/v1",ROOT/"static/library/fresh-widgets/v1"]
        folder=next(p for p in roots if p.is_dir())
        spec=json.loads((folder/"manifest.json").read_text())
        self.assertEqual(spec["version"],"1.0.0")
        for name,expected in spec["git_blob_sha"].items():
            data=(folder/name).read_bytes()
            self.assertEqual(hashlib.sha1(b"blob "+str(len(data)).encode()+bytes([0])+data).hexdigest(),expected,name)
if __name__=="__main__":unittest.main()
