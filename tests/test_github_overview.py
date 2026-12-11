import unittest
import random
import string
from app.services.github_overview import overview
from app.services.github_snapshot_codec import encode_snapshot,decode_snapshot,GitHubSnapshotCodecError

class OverviewTests(unittest.TestCase):
    def test_large_history_does_not_block_active_index(self):
        rng=random.Random(44)
        rows=[{"number":i,"title":"Úkol "+str(i),"state":"open" if i<=70 else "closed",
               "body_excerpt":"".join(rng.choices(string.ascii_letters,k=1400)),
               "labels":["P0"],"assignees":["demo"],"closed_at":f"2026-01-{i%28+1:02d}"} for i in range(1,151)]
        raw={"repository":"demo/Ema","issues":rows,"counts":{"open_issues":70,"issues_loaded":150},
             "projects_v2":[{"id":"P1","items":[{"id":"I"+str(i),"number":i,"repository":"demo/Ema","fields":{"Status":"In Progress","Other":"unused"}} for i in range(1,151)]}],
             "documentation_excerpts":[{"path":"README.md","sha":"a"*40,"excerpt":"x"*10000}]}
        with self.assertRaises(GitHubSnapshotCodecError):encode_snapshot(raw)
        snap=overview(raw)
        self.assertEqual(len([i for i in snap["issues"] if i["state"]=="open"]),70)
        self.assertEqual(snap["counts"]["open_issues"],70)
        self.assertEqual(len(snap["issues"]),80)
        self.assertTrue(all("body_excerpt" not in i for i in snap["issues"]))
        self.assertEqual(snap["projects_v2"][0]["items"][0]["fields"],{"Status":"In Progress"})
        self.assertEqual(snap["documentation_excerpts"][0]["excerpt"],"")
        self.assertFalse(snap["partial"].get("issues",False))
        self.assertEqual(decode_snapshot(encode_snapshot(snap)),snap)
    def test_partial_provider_flags_never_disappear(self):
        snap=overview({"repository":"demo/Ema","issues":[],"partial":{"issues":True,"projects":True}})
        self.assertTrue(snap["partial"]["issues"])
        self.assertTrue(snap["partial"]["projects"])
if __name__=="__main__":unittest.main()
