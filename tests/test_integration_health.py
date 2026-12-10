import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from types import SimpleNamespace
from app.services import integration_health as h

class IntegrationHealthTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        p=patch.multiple(h.settings,storage_dir=Path(self.temp.name),secret="test-secret",
            github_allowed_owners="demo",github_read_token="READ_SECRET",
            github_projects_write_token="WRITE_SECRET",github_projects_write_enabled=True)
        p.start(); self.addCleanup(p.stop)

    def test_configuration_not_equivalent_to_verification(self):
        self.assertEqual(h.status("github_read")["state"],"unverified")
        self.assertTrue(h.record("github_read","verified","Test passed"))
        self.assertEqual(h.status("github_read")["state"],"verified")
        self.assertNotIn("READ_SECRET",json.dumps(h.summary()))
        with patch.object(h.settings,"github_read_token","NEW_SECRET"):
            self.assertEqual(h.status("github_read")["state"],"unverified")

    def test_failure_retained_without_secret(self):
        self.assertTrue(h.record("github_write","failed","Permission denied"))
        self.assertEqual(h.status("github_write")["detail"],"Permission denied")
        self.assertNotIn("fingerprint",h.status("github_write"))

    def test_probe_verifies_read_but_not_write(self):
        link=SimpleNamespace(repository_full_name="demo/repo",snapshot_json=json.dumps(
            {"repository":"demo/repo","projects_v2":[{"id":"P1"}]}))
        with patch.object(h.httpx,"Client") as factory:
            client=factory.return_value.__enter__.return_value
            client.get.return_value=Mock(status_code=200,headers={"X-OAuth-Scopes":"repo, project"})
            client.get.return_value.json.return_value=[]
            client.post.return_value=Mock(status_code=200)
            client.post.return_value.json.return_value={"data":{"node":{"id":"P1"}}}
            self.assertEqual(h.github_probe("github_read",link)[0],"verified")
            self.assertEqual(h.github_probe("github_write",link)[0],"partial")
            self.assertIn("query(",client.post.call_args.kwargs["json"]["query"])
            client.get.return_value.status_code=401
            self.assertEqual(h.github_probe("github_read",link)[0],"failed")

if __name__=="__main__":
    unittest.main()
