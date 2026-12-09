"""Offline preflight acceptance; no real Exon credentials or network."""
import json
import tempfile
import unittest
from pathlib import Path

from scripts.exon_staging_preflight import preflight


class StagingPreflightTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.prod, self.stage = base / "prod", base / "stage"
        for root, name in ((self.prod, "prod"), (self.stage, "stage")):
            root.mkdir()
            (root / "storage").mkdir()
            (root / ".env").write_text(
                f"APP_URL=https://{name}.example.invalid\n"
                f"DATABASE_URL=mysql+pymysql://user:DO_NOT_LEAK@localhost/{name}\n"
                f"APP_SECRET={name * 16}\nKAREL_ENV=production\nSESSION_HTTPS_ONLY=true\n",
                encoding="utf-8")

    def test_isolated_config_without_runtime_claim(self):
        result = preflight(self.prod, self.stage)
        self.assertTrue(result["configuration_checks_passed"])
        self.assertFalse(result["runtime_verified"])
        self.assertNotIn("DO_NOT_LEAK", json.dumps(result))
        self.assertNotIn(str(self.prod), json.dumps(result))

    def test_same_root_is_blocked(self):
        self.assertFalse(preflight(self.prod, self.prod)["configuration_checks_passed"])

    def test_missing_stage_is_blocked(self):
        self.assertFalse(preflight(self.prod, self.stage / "missing")["configuration_checks_passed"])

    def test_same_database_even_with_different_host_or_credentials_is_blocked(self):
        env = self.stage / ".env"
        env.write_text(env.read_text().replace("@localhost/stage", "@127.0.0.1/prod"))
        result = preflight(self.prod, self.stage)
        self.assertFalse(result["checks"]["separate_database_configuration"])
        self.assertFalse(result["configuration_checks_passed"])

    def test_same_session_secret_is_blocked(self):
        env = self.stage / ".env"
        env.write_text(env.read_text().replace("stage" * 16, "prod" * 16))
        self.assertFalse(preflight(self.prod, self.stage)["checks"]["separate_session_secrets"])

    def test_storage_symlink_is_blocked(self):
        (self.stage / "storage").rmdir()
        (self.stage / "storage").symlink_to(self.prod / "storage", target_is_directory=True)
        self.assertFalse(preflight(self.prod, self.stage)["checks"]["separate_storage_paths"])

    def test_shared_sqlite_path_is_blocked(self):
        for root, name in ((self.prod, "prod"), (self.stage, "stage")):
            env = root / ".env"
            env.write_text(env.read_text().replace(
                f"mysql+pymysql://user:DO_NOT_LEAK@localhost/{name}", "sqlite:///../shared.db"))
        self.assertFalse(preflight(self.prod, self.stage)["checks"]["separate_database_configuration"])


if __name__ == "__main__":
    unittest.main()
