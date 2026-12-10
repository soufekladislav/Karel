"""Pair the opt-in Karel host using a hidden one-time code (no secrets printed)."""
import getpass
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import settings
from app.services.fresh_chat_host import configured, post_chat, TOKEN

def main():
    if not configured(pairing=True):
        print("Fresh Chat host není bezpečně nakonfigurován.", file=sys.stderr)
        return 1
    code = getpass.getpass("Jednorázový párovací kód: ")
    if not TOKEN.fullmatch(code):
        print("Neplatný párovací kód.", file=sys.stderr)
        return 1
    try:
        post_chat("/v1/embed/pair", dict(app_code=settings.fresh_chat_app_code,
            origin=settings.app_url, pair_code=code))
    except Exception:
        print("Fresh Chat párování nepotvrdil.", file=sys.stderr)
        return 1
    print("Host spárován. Ověř živý projektový kontext a účtování aplikace.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
