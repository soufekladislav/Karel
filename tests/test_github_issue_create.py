import unittest
from unittest.mock import Mock
from app.services import github_issue_editor as editor
from app.services.github_connector import GitHubSyncError

class IssueCreateTests(unittest.TestCase):
    def test_create_once_and_read_back(self):
        reader=Mock()
        row={"number":23,"title":"Úkol","body":"Popis","state":"open"}
        reader._request.side_effect=[row,row]
        self.assertEqual(editor.create(reader,"demo/repo","demo"," Úkol ","Popis"),row)
        self.assertEqual(reader._request.call_count,2)
        reader._request.assert_any_call("POST","/repos/demo/repo/issues",data={"title":"Úkol","body":"Popis"})
        reader._request.assert_any_call("GET","/repos/demo/repo/issues/23")

    def test_wrong_owner_and_invalid_title_never_write(self):
        reader=Mock()
        for repo,title in [("other/repo","Úkol"),("demo/repo","  ")]:
            with self.assertRaises(GitHubSyncError):
                editor.create(reader,repo,"demo",title,"")
        reader._request.assert_not_called()

    def test_uncertain_write_not_retried(self):
        reader=Mock()
        reader._request.side_effect=GitHubSyncError("timeout")
        with self.assertRaises(GitHubSyncError):
            editor.create(reader,"demo/repo","demo","Úkol","")
        self.assertEqual(reader._request.call_count,1)

    def test_unverified_readback_is_not_success(self):
        reader=Mock()
        reader._request.side_effect=[{"number":23},{"number":23,"title":"Jiné","body":"","state":"open"}]
        with self.assertRaises(GitHubSyncError):
            editor.create(reader,"demo/repo","demo","Úkol","")
        self.assertEqual(reader._request.call_count,2)

if __name__=="__main__":
    unittest.main()
