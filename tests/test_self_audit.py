import json
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timezone, timedelta
from unittest.mock import patch
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.database import Base
from app.models import User, Project, GitHubRepoLink
from app.services import self_audit as audit

class SelfAuditTests(unittest.TestCase):
    def test_audit_exports_only_codes_and_distinguishes_partial_snapshot(self):
        engine=create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine)
        try:
            with sessionmaker(bind=engine)() as db:
                user=User(email="secret@example.invalid",password_hash="SECRET")
                db.add(user);db.flush()
                p=Project(owner_id=user.id,name="PRIVATE_PROJECT")
                db.add(p);db.flush()
                db.add(GitHubRepoLink(project_id=p.id,repository_full_name="demo/private",
                    snapshot_json=json.dumps({"repository":"demo/private","issues":[],"partial":{"issues":True,"projects":True}})))
                db.commit()
                states={k:{"state":"unverified","checked_at":None,"detail":"PRIVATE_DETAIL"} for k in ("chat","github_read","github_write")}
                with patch.object(audit.integration_health,"summary",return_value=states):
                    row=audit.audit(db,"2.0.0-test")
                self.assertEqual(row["database"],"verified")
                link=db.scalar(__import__("sqlalchemy").select(GitHubRepoLink))
                link.snapshot_json=json.dumps({"repository":"demo/private","issues":[],"partial":{"projects":True}})
                db.commit()
                with patch.object(audit.integration_health,"summary",return_value=states):
                    legacy=audit.audit(db,"2.0.0-test")
                self.assertEqual(legacy["database"],"verified")
                self.assertEqual(legacy["github"]["incomplete"],0)
                self.assertEqual(row["github"]["incomplete"],1)
                self.assertIn("github_snapshot_incomplete",row["findings"])
                self.assertIn("chat_not_verified",row["findings"])
                self.assertEqual(row["capabilities"]["legacy_chat_runtime"],"retired")
                for private in ("PRIVATE_PROJECT","PRIVATE_DETAIL","secret@example","demo/private"):
                    self.assertNotIn(private,json.dumps(row))
        finally:
            engine.dispose()

    def test_atomic_export_and_staleness(self):
        now=datetime.now(timezone.utc)
        with tempfile.TemporaryDirectory() as root, patch.object(audit.settings,"storage_dir",Path(root)):
            self.assertEqual(audit.latest()["state"],"not_collected")
            audit.save({"schema":audit.SCHEMA,"app":"karel","state":"attention","generated_at":now.isoformat(),
                        "findings":["chat_not_verified"]})
            self.assertEqual(audit.latest(now)["state"],"attention")
            self.assertEqual(audit.chat_summary()["findings"][0]["code"],"chat_not_verified")
            self.assertEqual(audit.latest(now+timedelta(minutes=31))["state"],"stale")

if __name__=="__main__":
    unittest.main()
