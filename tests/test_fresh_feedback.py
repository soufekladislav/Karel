import os
import unittest
from unittest.mock import patch
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi import HTTPException
from app.database import Base
from app.services import feedback, library_catalog

class FeedbackTests(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite+pysqlite:///:memory:')
        Base.metadata.create_all(self.engine)
        self.db=sessionmaker(bind=self.engine)()
        self.data=dict(source_id='84bf707d-1316-4d7f-999f-e52848242cc5',user_id='1',display_name='Tester',category='bug',message='Testovací chyba')
    def tearDown(self):
        self.db.close();self.engine.dispose()
    def test_scoped_replay_and_conflict(self):
        a=feedback.put(self.db,'fresh-chat',self.data)
        a.status='resolved';self.db.commit()
        self.assertEqual(feedback.put(self.db,'fresh-chat',self.data).id,a.id)
        self.assertEqual(a.status,'resolved')
        feedback.put(self.db,'ema',self.data)
        self.assertEqual(len(feedback.page(self.db,'fresh-chat')['records']),1)
        self.assertEqual(feedback.page(self.db,'fresh-chat','999')['records'],[])
        with self.assertRaises(HTTPException) as e:
            feedback.put(self.db,'fresh-chat',dict(self.data,message='Jiná zpráva'))
        self.assertEqual(e.exception.status_code,409)
    def test_legacy_preserves_original_data(self):
        data=dict(self.data,source_id='legacy:2',created_at='2026-12-05T12:00:00Z',status='resolved')
        row=feedback.put(self.db,'fresh-chat',data)
        self.assertEqual(feedback.serialize(row)['created_at'],data['created_at'])
        self.assertEqual(row.status,'resolved')
        with self.assertRaises(HTTPException):
            feedback.put(self.db,'ema',data)
    def test_service_key_isolated(self):
        with patch.dict(os.environ,{'KAREL_FEEDBACK_KEY_FRESH_CHAT':'a'*40,'KAREL_FEEDBACK_KEY_EMA':'b'*40},clear=True):
            self.assertTrue(feedback.authorized('fresh-chat',{'Authorization':'Bearer '+'a'*40}))
            self.assertFalse(feedback.authorized('ema',{'Authorization':'Bearer '+'a'*40}))
            self.assertFalse(feedback.authorized('unknown',{'Authorization':'Bearer '+'a'*40}))
            self.assertFalse(feedback.authorized('fresh-chat',{}))
    def test_catalogue_contains_required_standards_with_assets(self):
        items=library_catalog.search_components('')
        ids=[item['id'] for item in items]
        required={'fresh-search-filter','fresh-operational-manifest','fresh-automation',
                  'fresh-widgets','fresh-chat-host','fresh-typography','fresh-form','fresh-feedback'}
        self.assertTrue(required.issubset(ids), f"Missing standards: {required-set(ids)}")
        self.assertEqual(len(ids),len(set(ids)), "Duplicate catalogue IDs")
        root=Path(__file__).resolve().parents[1]/'app'
        for item in items:
            self.assertTrue((root/item['spec'].lstrip('/')).is_file())
            for asset in item['assets']:
                self.assertTrue((root/asset['url'].lstrip('/')).is_file())
