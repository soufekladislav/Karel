from pathlib import Path
import os
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')

class Settings:
    app_name = os.getenv('APP_NAME', 'Karel 2.0')
    app_url = os.getenv('APP_URL', 'http://localhost:8000').rstrip('/')
    secret = os.getenv('APP_SECRET', 'change-me')
    environment = os.getenv('KAREL_ENV', 'production' if app_url.startswith('https://') else 'development').strip().lower()
    database_url = os.getenv('DATABASE_URL', f"sqlite:///{BASE_DIR / 'storage/karel2.db'}")
    admin_email = os.getenv('ADMIN_EMAIL', '')
    admin_password = os.getenv('ADMIN_PASSWORD', '')
    admin_name = os.getenv('ADMIN_NAME', 'Administrátor')
    superadmin_email = os.getenv('SUPERADMIN_EMAIL', 'soufek@freshcrackers.cz').strip().lower()
    # Central Fresh Chat host: explicit allowlisted internal pilot only.
    fresh_chat_enabled = os.getenv("KAREL_FRESH_CHAT_ENABLED", "false").lower() in ("1", "true", "yes", "on")
    fresh_chat_secret = os.getenv("KAREL_FRESH_CHAT_SECRET", "")
    fresh_chat_user_ids = os.getenv("KAREL_FRESH_CHAT_USER_IDS", "")
    fresh_chat_app_code = os.getenv("KAREL_FRESH_CHAT_APP_CODE", "karel")
    engine_url = os.getenv('FRESH_AI_ENGINE_URL', '').rstrip('/')
    engine_chat_path = os.getenv('FRESH_AI_ENGINE_CHAT_PATH', '/v1/engine/run')
    engine_health_path = os.getenv('FRESH_AI_ENGINE_HEALTH_PATH', '/v1/health')
    engine_api_key = os.getenv('FRESH_AI_ENGINE_API_KEY', '')
    engine_model = os.getenv('FRESH_AI_ENGINE_MODEL', 'karel')
    engine_mode = os.getenv('FRESH_AI_ENGINE_MODE', 'fresh').lower()
    engine_timeout = int(os.getenv('FRESH_AI_ENGINE_TIMEOUT', '180'))
    engine_retries = int(os.getenv('FRESH_AI_ENGINE_RETRIES', '3'))
    # Single-admin P1: read-only GitHub credential, never in DB or UI.
    github_read_token = os.getenv('GITHUB_READ_TOKEN', '')
    github_allowed_owners = os.getenv('GITHUB_ALLOWED_OWNERS', '')
    github_content_write_token = os.getenv('GITHUB_CONTENT_WRITE_TOKEN', '')
    github_content_write_enabled = os.getenv('GITHUB_CONTENT_WRITE_ENABLED','false').lower() in ('1','true','yes','on')
    github_projects_write_token = os.getenv('GITHUB_PROJECTS_WRITE_TOKEN', '')
    github_projects_write_enabled = os.getenv('GITHUB_PROJECTS_WRITE_ENABLED','false').lower() in ('1','true','yes','on')
    # Separate Contents:write credential. Never reuse a read-only token for
    # mutation or expose its value in UI, logs, diagnostics or databases.
    github_schedule_write_token = os.getenv('GITHUB_SCHEDULE_WRITE_TOKEN', '')
    github_schedule_write_enabled = os.getenv(
        'GITHUB_SCHEDULE_WRITE_ENABLED', 'false'
    ).lower() in ('1', 'true', 'yes', 'on')
    fresh_core_vault_key = os.getenv('FRESH_CORE_VAULT_KEY', '')
    fresh_core_allowed_hosts = os.getenv('FRESH_CORE_ALLOWED_HOSTS', '')
    manifest_allowed_hosts = os.getenv('MANIFEST_ALLOWED_HOSTS', '').strip()
    source_allowed_hosts = os.getenv('SOURCE_ALLOWED_HOSTS', '').strip()
    max_upload_mb = int(os.getenv('MAX_UPLOAD_MB', '100'))
    https_only = os.getenv('SESSION_HTTPS_ONLY', 'true').lower() in ('1','true','yes','on')
    storage_dir = BASE_DIR / 'storage'
    uploads_dir = storage_dir / 'uploads'
    workspaces_dir = storage_dir / 'workspaces'
    outputs_dir = storage_dir / 'outputs'

settings = Settings()
for p in (settings.storage_dir, settings.uploads_dir, settings.workspaces_dir, settings.outputs_dir):
    p.mkdir(parents=True, exist_ok=True)
