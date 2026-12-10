"""Pair the opt-in Karel host using a hidden one-time code (no secrets printed)."""
import getpass
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import settings
from app.services.fresh_chat_host import configured, pair_application, TOKEN, ChatHostError, PAIR_ERRORS
from app.database import SessionLocal

def main():
    if not configured(pairing=True):
        print("Fresh Chat host není bezpečně nakonfigurován.", file=sys.stderr)
        return 1
    code = getpass.getpass("Jednorázový párovací kód: ")
    if not TOKEN.fullmatch(code):
        print("Neplatný párovací kód.", file=sys.stderr)
        return 1
    try:
        with SessionLocal() as db:
            pair_application(db,code)
    except ChatHostError as exc:
        print(PAIR_ERRORS.get(exc.code,"Fresh Chat párování nepotvrdil."),file=sys.stderr)
        return 1
    except Exception:
        print("Fresh Chat párování nepotvrdil.", file=sys.stderr)
        return 1
    print("Host spárován. Ověř živý projektový kontext a účtování aplikace.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
