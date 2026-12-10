"""A user-facing preview link, NOT a deployment or production verification."""
import re
from urllib.parse import urlsplit

STAGE_HOST=re.compile(r"(?:(?:stage|staging|test|dev)-[a-z0-9][a-z0-9-]*|[a-z0-9][a-z0-9-]*-(?:stage|staging|test|dev))\.freshcrackers\.cz")
def preview_url(value):
    try:
        p=urlsplit(str(value or "").strip())
        if (p.scheme!="https" or not p.hostname or not STAGE_HOST.fullmatch(p.hostname) or
            p.username or p.password or p.port not in (None,443) or p.path not in ("","/") or
            p.query or p.fragment):
            return ""
        return "https://"+p.hostname
    except (ValueError,TypeError):
        return ""
