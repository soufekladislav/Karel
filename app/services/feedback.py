"""Fresh Feedback: isolated service credentials, scoped reads and idempotent writes."""
import hmac
import os
import re
import uuid
from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from fastapi import HTTPException
from ..models import FreshFeedback

APPS = frozenset(('ai-engine','fresh-chat','karel','ema','linda','viki','boban','eda'))
CATEGORIES = ('bug','idea','other')
STATUSES = ('new','resolved')

def authorized(app_code, headers):
    if app_code not in APPS or app_code == 'karel':
        return False
    key = os.getenv('KAREL_FEEDBACK_KEY_' + app_code.upper().replace('-', '_'), '').strip()
    if len(key) < 32:
        return False
    # Reject accidental credential reuse across hosts.
    if any(other != app_code and hmac.compare_digest(key, os.getenv('KAREL_FEEDBACK_KEY_' + other.upper().replace('-', '_'), '').strip()) for other in APPS):
        return False
    return hmac.compare_digest(headers.get('Authorization','').encode('utf-8'), ('Bearer '+key).encode('utf-8'))

def serialize(row):
    return dict(id=row.id, app_code=row.app_code, source_id=row.source_id, user_id=row.user_id,
                display_name=row.display_name, category=row.category, message=row.message,
                status=row.status, created_at=row.created_at.isoformat()+'Z')

def put(db, app_code, data):
    if not isinstance(data, dict):
        raise HTTPException(400, 'invalid_feedback')
    source_id, user_id, category, message = (data.get(k) for k in ('source_id','user_id','category','message'))
    name = data.get('display_name','')
    if not isinstance(source_id,str) or not re.fullmatch(r'(?:[a-fA-F0-9-]{36}|legacy:[0-9]{1,20})',source_id) or not isinstance(user_id,str) or not 1<=len(user_id)<=120 or category not in CATEGORIES or not isinstance(message,str) or not 5<=len(message.strip())<=3000 or not isinstance(name,str) or len(name)>190:
        raise HTTPException(400,'invalid_feedback')
    legacy = source_id.startswith('legacy:')
    if not legacy:
        try:
            if str(uuid.UUID(source_id)) != source_id: raise ValueError()
        except ValueError:
            raise HTTPException(400,'invalid_source_id')
    created = datetime.now(timezone.utc).replace(tzinfo=None)
    status='new'
    if legacy:
        if app_code != 'fresh-chat' or data.get('status') not in STATUSES or not isinstance(data.get('created_at'),str):
            raise HTTPException(400,'invalid_legacy')
        try:
            dt=datetime.fromisoformat(data['created_at'].replace('Z','+00:00'))
            if dt.tzinfo is None: raise ValueError()
            created=dt.astimezone(timezone.utc).replace(tzinfo=None)
        except (ValueError,OverflowError):
            raise HTTPException(400,'invalid_date')
        status=data['status']
    elif 'created_at' in data or 'status' in data:
        raise HTTPException(400,'server_owned_fields')
    if not legacy: message=message.strip()
    def existing():
        return db.scalar(select(FreshFeedback).where(FreshFeedback.app_code==app_code,FreshFeedback.source_id==source_id))
    def match(row):
        if (row.user_id,row.category,row.message)!=(user_id,category,message) or (legacy and row.created_at!=created):
            raise HTTPException(409,'feedback_conflict')
        return row
    row=existing()
    if row: return match(row)
    row=FreshFeedback(app_code=app_code,source_id=source_id,user_id=user_id,display_name=name,category=category,message=message,status=status,created_at=created)
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        row=existing()
        if row: return match(row)
        raise
    db.refresh(row)
    return row

def page(db, app_code=None, user_id=None, after_id=0, limit=100):
    q=select(FreshFeedback).where(FreshFeedback.id>after_id)
    if app_code is not None: q=q.where(FreshFeedback.app_code==app_code)
    if user_id is not None: q=q.where(FreshFeedback.user_id==user_id)
    rows=db.scalars(q.order_by(FreshFeedback.id).limit(limit+1)).all()
    return dict(records=[serialize(r) for r in rows[:limit]],has_more=len(rows)>limit,
                next_after_id=rows[min(len(rows),limit)-1].id if rows else after_id)


def inbox(db, app_code=None, user_id=None, status=None, before_id=0, limit=100):
    q=select(FreshFeedback)
    if app_code is not None: q=q.where(FreshFeedback.app_code==app_code)
    if user_id is not None: q=q.where(FreshFeedback.user_id==user_id)
    if status in STATUSES: q=q.where(FreshFeedback.status==status)
    if before_id>0: q=q.where(FreshFeedback.id<before_id)
    rows=db.scalars(q.order_by(FreshFeedback.id.desc()).limit(limit+1)).all()
    return dict(records=[serialize(r) for r in rows[:limit]],has_more=len(rows)>limit,
                next_before_id=rows[min(len(rows),limit)-1].id if rows else 0)
