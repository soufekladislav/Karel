import unittest
from unittest.mock import patch,Mock
from datetime import datetime,timedelta
from sqlalchemy import create_engine,select
from sqlalchemy.orm import sessionmaker
from app.database import Base
from app.models import User,Project,GitHubRepoLink
from app.services import github_sync_job as job
from app.services.github_snapshot_codec import decode_snapshot,encode_snapshot
from app.services.github_connector import GitHubSyncError

class ScheduledSyncTests(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db=sessionmaker(bind=self.engine)()
        self.addCleanup(self.engine.dispose)
        self.addCleanup(self.db.close)
        self.now=datetime.utcnow()
        admin=User(email="admin@example.invalid",password_hash="x",role="superadmin")
        other=User(email="other@example.invalid",password_hash="x",role="user")
        self.db.add_all([admin,other]);self.db.flush()
        self.ids=[]
        for i,user in enumerate((admin,other)):
            p=Project(owner_id=user.id,name="Project "+str(i));self.db.add(p);self.db.flush()
            link=GitHubRepoLink(project_id=p.id,repository_full_name="demo/repo"+str(i),
                snapshot_json="{}",last_synced_at=None)
            self.db.add(link);self.db.flush();self.ids.append(link.id)
        self.db.commit()
        self.flags=patch.multiple(job.settings,github_read_token="test-read-token",
            github_allowed_owners="demo",superadmin_email="admin@example.invalid")
        self.flags.start();self.addCleanup(self.flags.stop)
    def test_only_admin_owned_repos_and_no_duplicate_refresh(self):
        with patch.object(job,"GitHubReader") as factory:
            reader=factory.return_value.__enter__.return_value
            reader.snapshot.return_value={"repository":"demo/repo0","partial":{}}
            result=job.run(self.db,now=self.now)
            self.assertEqual(result["refreshed"],1)
            self.assertEqual(result["skipped"],1)
            self.assertEqual(reader.snapshot.call_count,1)
            self.assertEqual(job.run(self.db,now=self.now+timedelta(minutes=1))["refreshed"],0)
            self.assertEqual(reader.snapshot.call_count,1)
    def test_preserve_existing_snapshot_on_failure(self):
        link=self.db.get(GitHubRepoLink,self.ids[0])
        link.snapshot_json=encode_snapshot({"repository":"demo/repo0","issues":[{"number":1}]})
        self.db.commit()
        with patch.object(job,"GitHubReader") as factory:
            factory.return_value.__enter__.return_value.snapshot.side_effect=GitHubSyncError("read failed")
            result=job.run(self.db,now=self.now)
            self.assertEqual(result["failed"],1)
            self.db.refresh(link)
            self.assertEqual(decode_snapshot(link.snapshot_json)["issues"],[{"number":1}])
            self.assertEqual(link.last_error,"read failed")
if __name__=="__main__":unittest.main()
