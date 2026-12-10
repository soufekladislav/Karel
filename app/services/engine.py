import json
import asyncio
import httpx
from ..config import settings

class EngineError(RuntimeError):
    pass

async def _request_with_retry(method: str, url: str, *, headers: dict, json_body=None, timeout=30):
    retry_statuses = {429, 502, 503, 504}
    last_response = None
    last_error = None
    attempts = max(1, int(getattr(settings, 'engine_retries', 3)))
    for attempt in range(attempts):
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                if method == 'GET':
                    response = await client.get(url, headers=headers)
                else:
                    response = await client.post(url, headers=headers, json=json_body)
            last_response = response
            if response.status_code not in retry_statuses or attempt == attempts - 1:
                return response
        except Exception as exc:
            last_error = exc
            if attempt == attempts - 1:
                raise
        await asyncio.sleep(min(0.8 * (2 ** attempt), 3.0))
    if last_response is not None:
        return last_response
    raise last_error or RuntimeError('Fresh AI Engine není dostupný.')

def _safe_http_detail(response: httpx.Response) -> str:
    content_type = (response.headers.get('content-type') or '').lower()
    if 'text/html' in content_type or '<html' in (response.text or '')[:300].lower():
        return f'HTTP {response.status_code} – služba je dočasně nedostupná.'
    try:
        data = response.json()
        if isinstance(data, dict):
            msg = data.get('detail') or data.get('message') or data.get('error')
            if isinstance(msg, str) and msg.strip():
                return f'HTTP {response.status_code}: {msg[:300]}'
    except Exception:
        pass
    text = (response.text or '').strip().replace('\n', ' ')
    return f'HTTP {response.status_code}' + (f': {text[:300]}' if text else '')

async def health() -> tuple[bool, str]:
    if not settings.engine_url:
        return False, 'Fresh AI Engine není nakonfigurovaný.'
    url = settings.engine_url + settings.engine_health_path
    headers = {'Authorization': f'Bearer {settings.engine_api_key}'} if settings.engine_api_key else {}
    try:
        r = await _request_with_retry('GET', url, headers=headers, timeout=15)
        return r.is_success, ('Online' if r.is_success else _safe_http_detail(r))
    except Exception as e:
        return False, f'Služba není dostupná: {type(e).__name__}'

