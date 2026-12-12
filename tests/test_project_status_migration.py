"""Regression tests for the one-time migration, no live credentials."""
import runpy
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

M=runpy.run_path(str(Path(__file__).resolve().parents[1]/"scripts/migrate-project-status.py"))
scan=M["scan"]
apply=M["apply"]
prefix=M["PREFIX"]
Error=M["GitHubSyncError"]

def issue_item(board_id, status, number=7, kind="Issue"):
    return {"id":board_id,"isArchived":False,
            "content":{"__typename":kind,"number":number,"repository":{"nameWithOwner":"owner/repo"}},
            "status":{"name":status},"fieldValues":{"pageInfo":{"hasNextPage":False},"nodes":[]}}

class MigrationTests(unittest.TestCase):
    def plan(self, statuses, labels=None):
        boards=[{"id":str(i),"number":i,"title":str(i)} for i in range(1,len(statuses)+1)]
        def remote_pages(reader,query,variables,connection):
            if query==M["BOARDS"]:
                return iter(boards)
            i=int(variables["id"])
            return iter([issue_item(str(i),statuses[i-1])])
        with patch.dict(scan.__globals__,{"pages":remote_pages,
              "load":Mock(return_value={"state":"open","labels":labels or []})}):
            return scan(Mock(),"owner",list(range(1,len(statuses)+1)),"owner")

    def test_release_distinct_from_testing(self):
        plan=self.plan(["Ready for release"])
        self.assertEqual(plan["items"][0]["target"],prefix+"release")
        self.assertFalse(plan["blockers"])

    def test_conflicting_boards_block(self):
        plan=self.plan(["In Progress","Done"])
        self.assertEqual(len(plan["items"]),1)
        self.assertEqual(len(plan["blockers"]),1)

    def test_unknown_status_blocks(self):
        self.assertTrue(self.plan(["Unrecognized"])["blockers"])

    def test_existing_conflicting_label_blocks(self):
        self.assertTrue(self.plan(["In Progress"],[{"name":prefix+"done"}])["blockers"])

    def test_apply_adds_only_status_label_and_verifies(self):
        plan=self.plan(["In Progress"])
        reader=Mock()
        reader.pages.return_value=[{"name":"bug"},{"name":prefix+"working"}]
        with patch.dict(apply.__globals__,{"load":Mock(side_effect=[
            {"labels":[{"name":"bug"}]},
            {"labels":[{"name":"bug"},{"name":prefix+"working"}]}])}):
            self.assertEqual(apply(reader,plan,"owner"),1)
        reader._request.assert_called_once_with("POST","/repos/owner/repo/issues/7/labels",
                                              data={"labels":[prefix+"working"]})

    def test_matching_label_no_mutation(self):
        plan=self.plan(["Done"],[{"name":prefix+"done"}])
        reader=Mock()
        with patch.dict(apply.__globals__,{"load":Mock(return_value={"labels":[{"name":prefix+"done"}]})}):
            self.assertEqual(apply(reader,plan,"owner"),1)
        reader._request.assert_not_called()

    def test_conflicting_plan_has_no_writes(self):
        reader=Mock()
        with self.assertRaises(Error):
            apply(reader,self.plan(["In Progress","Done"]),"owner")
        reader._request.assert_not_called()

    def test_failed_readback_raises(self):
        reader=Mock()
        reader.pages.return_value=[{"name":prefix+"working"}]
        with patch.dict(apply.__globals__,{"load":Mock(return_value={"labels":[]})}):
            with self.assertRaises(Error):
                apply(reader,self.plan(["In Progress"]),"owner")

if __name__=="__main__":
    unittest.main()
