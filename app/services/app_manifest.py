from __future__ import annotations

import hashlib
import json
import platform
from datetime import datetime

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from ..bootstrap import bootstrap_state
from ..config import settings
from ..database import engine
from ..models import User, Project, Chat, Message, Task, ProjectFile, LibraryItem, ProjectMemory, ProjectEvent
from . import fresh_key, integration_health, self_audit


def build_app_manifest(db: Session, version: str) -> dict:
    counts = {
        'users': db.scalar(select(func.count(User.id))) or 0,
        'projects': db.scalar(select(func.count(Project.id))) or 0,
        'active_projects': db.scalar(select(func.count(Project.id)).where(Project.status != 'archived')) or 0,
        'archived_projects': db.scalar(select(func.count(Project.id)).where(Project.status == 'archived')) or 0,
        'chats': db.scalar(select(func.count(Chat.id))) or 0,
        'archived_chats': db.scalar(select(func.count(Chat.id)).where(Chat.is_archived == True)) or 0,
        'messages': db.scalar(select(func.count(Message.id))) or 0,
        'tasks': db.scalar(select(func.count(Task.id))) or 0,
        'open_tasks': db.scalar(select(func.count(Task.id)).where(Task.status.in_(['todo','working','waiting_user','testing','failed']))) or 0,
        'files': db.scalar(select(func.count(ProjectFile.id))) or 0,
        'library_items': db.scalar(select(func.count(LibraryItem.id))) or 0,
        'memories': db.scalar(select(func.count(ProjectMemory.id))) or 0,
    }
    file_bytes = db.scalar(select(func.coalesce(func.sum(ProjectFile.size_bytes), 0))) or 0
    recent = db.scalars(select(ProjectEvent).order_by(ProjectEvent.id.desc()).limit(50)).all()
    recent_ops = [
        {
            'time': e.created_at.isoformat() if e.created_at else None,
            'project_id': e.project_id,
            'type': e.event_type,
            'detail': e.detail,
        }
        for e in recent
    ]
    errors = [x for x in recent_ops if any(k in str(x['type']).lower() for k in ['error','failed','failure'])][:15]
    state = bootstrap_state()
    integrations=integration_health.summary()
    payload = {
        'schema': 'karel.manifest.v2',
        'app': {'name': 'Karel', 'version': version, 'role': 'virtual_project_specialist', 'status': 'alpha'},
        'purpose': 'Řízení projektového kontextu, komunikace, úkolů, výstupů a postupně automatizovaného vývoje.',
        'capabilities': dict(self_audit.CAPABILITIES),
        'capability_semantics': 'Source inventory; implemented does not mean production verified.',
        'self_audit': self_audit.chat_summary(),
        'project_management': {
            'project_map_fields': {
                'purpose': 'Účel projektu',
                'business_goal': 'Obchodní cíl',
                'functional_goal': 'Hlavní funkce / zadání',
                'project_scope': 'Rozsah projektu',
                'project_plan': 'Plán projektu',
                'project_type': 'Typ projektu',
                'project_deadline': 'Cílový termín',
            },
            'sidebar_description_policy': 'short_only',
            'ambiguous_write_policy': 'offer_field_choices',
        },
        'tools': {
            'fresh_chat_context': 'read_only',
            'typed_work_api_read': [],
            'typed_work_api_write': [],
            'direct_sql_for_ai': False,
            'legacy_pending_actions': 'manual_approval_only',
        },
        'action_engine': {'enabled': False, 'legacy_pending_actions': 'manual_approval_only'},
        'runtime': {
            'database_driver': engine.url.drivername,
            'database_ok': bool(state.get('database')),
            'schema_ok': bool(state.get('schema')),
            'ai_engine_configured': bool(settings.engine_url),
            'fresh_key_configured': bool(fresh_key.configured()),
            'python': platform.python_version(),
        },
        'data': {**counts, 'project_file_bytes': int(file_bytes)},
        'integrations': integrations,
        'operations': {'recent': recent_ops, 'recent_errors': errors, 'integration_errors': {k:v for k,v in integrations.items() if v['state']=='failed'}},
        'storage_policy': {
            'project_files': 'metadata + referenced files',
            'source_code': 'external repository/workspace planned',
            'temporary_artifacts': 'retention planned',
            'deduplication': 'planned',
        },
        'limitations': ['fresh_core_auto_refresh_not_active','fresh_core_write_not_active','github_private_user_oauth_not_active','release_workspace_not_active','autonomous_build_not_active'],
        'superadmin_console': {'restricted': True, 'superadmin': settings.superadmin_email},
    }
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    payload['integrity'] = {'algorithm': 'sha256', 'hash': hashlib.sha256(canonical).hexdigest()}
    payload['generated_at'] = datetime.utcnow().isoformat() + 'Z'
    return payload
