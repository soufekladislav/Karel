"""Regression coverage for actual GitHub status writes; no live credentials."""
import json
import unittest
from unittest.mock import Mock
from app.services.github_board_write import move_issue, ITEM_QUERY, BOARD_QUERY, UPDATE_QUERY
from app.services.github_connector import GitHubSyncError
from app.services import fresh_chat_host as host
from unittest.mock import patch


class BoardWriteTests(unittest.TestCase):
    def setUp(self):
        self.snap={"projects_v2":[{"id":"P1","items":[{"id":"I1","number":7,"repository":"owner/repo"}]}]}
        self.reader=Mock()
        self.item={"id":"I1","project":{"id":"P1"},"content":{"__typename":"Issue","number":7,"repository":{"nameWithOwner":"owner/repo"}}}
        self.field={"id":"F1","name":"Status","options":[{"id":"O1","name":"In Progress"},{"id":"O2","name":"Done"}]}
        self.board={"id":"P1","fields":{"nodes":[self.field]}}
        self.verified=dict(self.item,fieldValues={"nodes":[{"optionId":"O1","field":{"id":"F1"}}]})
        self.calls=[]
        def execute(method,endpoint,*,data):
            q=data["query"];self.calls.append((q,data["variables"]))
            if q==ITEM_QUERY:return {"data":{"node":self.verified if len(self.calls)>3 else self.item}}
            if q==BOARD_QUERY:return {"data":{"node":self.board}}
            if q==UPDATE_QUERY:return {"data":{"updateProjectV2ItemFieldValue":{"projectV2Item":{"id":"I1"}}}}
            raise AssertionError("Unexpected call")
        self.reader._request.side_effect=execute

    def test_move_writes_real_option_and_verifies(self):
        out=move_issue(self.reader,self.snap,"owner/repo",7,"working")
        self.assertEqual(out["status"],"In Progress")
        self.assertEqual([x[0] for x in self.calls],[ITEM_QUERY,BOARD_QUERY,UPDATE_QUERY,ITEM_QUERY])
        self.assertEqual(self.calls[2][1],{"project":"P1","item":"I1","field":"F1","option":"O1"})

    def test_changed_source_status_never_overwrites(self):
        self.snap["projects_v2"][0]["items"][0]["fields"]={"Status":"In Progress"}
        self.item["fieldValues"]={"nodes":[{"optionId":"O2","field":{"id":"F1"}}]}
        with self.assertRaisesRegex(GitHubSyncError,"mezitím změnil"):
            move_issue(self.reader,self.snap,"owner/repo",7,"working")
        self.assertEqual([x[0] for x in self.calls],[ITEM_QUERY,BOARD_QUERY])

    def test_new_source_status_never_overwrites_unassigned_cache(self):
        self.item["fieldValues"]={"nodes":[{"optionId":"O2","field":{"id":"F1"}}]}
        with self.assertRaisesRegex(GitHubSyncError,"mezitím změnil"):
            move_issue(self.reader,self.snap,"owner/repo",7,"working")
        self.assertEqual(len(self.calls),2)

    def test_already_selected_status_is_verified_without_mutation(self):
        self.snap["projects_v2"][0]["items"][0]["fields"]={"status":"in progress"}
        self.item["fieldValues"]={"nodes":[{"optionId":"O1","field":{"id":"F1"}}]}
        out=move_issue(self.reader,self.snap,"owner/repo",7,"working")
        self.assertEqual(out["status"],"In Progress")
        self.assertEqual([x[0] for x in self.calls],[ITEM_QUERY,BOARD_QUERY])

    def test_foreign_membership_never_writes(self):
        self.item["content"]["repository"]["nameWithOwner"]="other/repo"
        with self.assertRaises(GitHubSyncError):
            move_issue(self.reader,self.snap,"owner/repo",7,"working")
        self.assertEqual(len(self.calls),1)

    def test_missing_status_never_writes(self):
        with self.assertRaises(GitHubSyncError):
            move_issue(self.reader,self.snap,"owner/repo",7,"testing")
        self.assertEqual(len(self.calls),2)

    def test_ambiguous_board_never_writes(self):
        self.snap["projects_v2"].append({"id":"P2","items":[{"id":"I2","number":7,"repository":"owner/repo"}]})
        with self.assertRaises(GitHubSyncError):
            move_issue(self.reader,self.snap,"owner/repo",7,"working")
        self.assertEqual(self.calls,[])

    def test_failed_readback_not_reported_success(self):
        self.verified["fieldValues"]["nodes"][0]["optionId"]="O2"
        with self.assertRaises(GitHubSyncError):
            move_issue(self.reader,self.snap,"owner/repo",7,"working")

class PairingDiagnosticsTests(unittest.TestCase):
    def test_disabled_runtime_does_not_block_pair_and_errors_are_safe(self):
        with patch.multiple(host.settings,fresh_chat_enabled=False,fresh_chat_app_code="karel",
                fresh_chat_secret="s"*48,engine_api_key="k"*48,app_url="https://ai-coder.freshcrackers.cz"):
            self.assertFalse(host.configured())
            self.assertTrue(host.configured(pairing=True))
            self.assertFalse(host.configuration_checks()["enabled"])
            with patch.object(host.httpx,"Client") as client:
                response=client.return_value.__enter__.return_value.stream.return_value.__enter__.return_value
                response.status_code=403
                response.iter_bytes.return_value=[b'{"ok":false,"error":"Invalid or expired pairing"}']
                with self.assertRaises(host.ChatHostError) as cm:
                    host.post_chat("/v1/embed/pair",{"pair_code":"p"*43})
                self.assertEqual(cm.exception.code,"expired")
                response.iter_bytes.return_value=[b'{"ok":false,"error":"credential deliberately not echoed"}']
                with self.assertRaises(host.ChatHostError) as cm:
                    host.post_chat("/v1/embed/pair",{"pair_code":"p"*43})
                self.assertEqual(cm.exception.code,"remote_rejected")
                self.assertNotIn("credential",str(cm.exception))

if __name__=="__main__":
    unittest.main()
