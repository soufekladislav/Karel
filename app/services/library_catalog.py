"""Structured catalogue of versioned reusable components and external discovery sources.

The catalogue is not an installer. External sources are links, not vetted code.
Account library entries remain private and are searched only for their owner.
"""
import unicodedata
import json
from pathlib import Path
from urllib.parse import urlencode

LIBRARY_ROOT = Path(__file__).resolve().parents[1] / 'static' / 'library'
DEVELOPMENT_ROOT = LIBRARY_ROOT / 'fresh-development' / 'v1'

# Incomplete runtime overlays must not take down the application or hide private items.
# A missing canonical source is reported explicitly, never replaced with an invented standard.
def _read_text(path):
    try:
        value=path.read_text(encoding="utf-8").strip()
        return value or None
    except (OSError,UnicodeError):
        return None

def _registry():
    try:
        obj=json.loads(_read_text(LIBRARY_ROOT/"manifest.json") or "")
        rows=obj["components"]
        required=("id","title","category","description","version","status","source","source_label","spec")
        if not isinstance(rows,list) or not rows or any(
            not isinstance(c,dict) or not all(isinstance(c.get(k),str) for k in required)
            or not isinstance(c.get("tags"),list) or not all(isinstance(t,str) for t in c["tags"])
            or not isinstance(c.get("assets"),list) or not all(isinstance(a,dict) and isinstance(a.get("label"),str) and isinstance(a.get("url"),str) for a in c["assets"])
            for c in rows):
            return (),False
        if len({c["id"] for c in rows})!=len(rows):return (),False
        return tuple(rows),True
    except (ValueError,TypeError,KeyError):
        return (),False

def development_prompt():
    return _read_text(DEVELOPMENT_ROOT/"prompt.txt") or "Fresh Development Standard je nedostupný. Nezahajuj nový vývoj, dokud není ověřen kanonický standard."

def development_standard():
    return _read_text(DEVELOPMENT_ROOT/"README.md") or ""

def health():
    _,valid=_registry()
    missing=[]
    if not valid:missing.append("manifest.json")
    if _read_text(DEVELOPMENT_ROOT/"prompt.txt") is None:missing.append("fresh-development/v1/prompt.txt")
    if _read_text(DEVELOPMENT_ROOT/"README.md") is None:missing.append("fresh-development/v1/README.md")
    return {"ok":not missing,"missing":missing,"prompt_available":_read_text(DEVELOPMENT_ROOT/"prompt.txt") is not None}

# Compatibility for registry contract tests. Live catalogue reads the actual file.
BUILTIN_COMPONENTS = _registry()[0]
DISCOVERY_SOURCES = (
    {"title": "GitHub Topics · Python", "url": "https://github.com/topics/python", "description": "Repozitáře a knihovny podle tématu."},
    {"title": "Awesome Python", "url": "https://github.com/vinta/awesome-python", "description": "Kurátorovaný seznam knihoven a nástrojů."},
    {"title": "Best of Python", "url": "https://github.com/lukasmasuch/best-of-python", "description": "Katalog open-source Python knihoven s metrikami."},
    {"title": "PyPI", "url": "https://pypi.org/", "description": "Balíčky a konkrétní verze Python závislostí."},
    {"title": "FastAPI šablony", "url": "https://github.com/topics/fastapi-template", "description": "Základy celých aplikací a boilerplate."},
    {"title": "Admin rozhraní", "url": "https://github.com/topics/admin-dashboard?l=python", "description": "Dashboardy a administrační komponenty."},
    {"title": "GitHub Marketplace", "url": "https://github.com/marketplace", "description": "Akce CI/CD a integrace, nikoliv katalog libovolných UI komponent."},
)

def normalize(value):
    return "".join(c for c in unicodedata.normalize("NFKD", str(value or "").casefold())
                   if not unicodedata.combining(c))

def matches(query, *values):
    haystack=normalize(" ".join(str(v or "") for v in values))
    return all(word in haystack for word in normalize(query).split())

def search_components(query=""):
    return [c for c in _registry()[0] if matches(query,c["title"],c["category"],c["description"]," ".join(c["tags"]),c["version"])]

def search_items(items,query=""):
    return [i for i in items if matches(query,i.title,i.category,i.description)]

def github_discovery_url(query=""):
    return "https://github.com/search?"+urlencode({"type":"repositories","q":query.strip() or "language:Python"})

def context_catalog():
    return [{"id": c["id"], "name": c["title"], "version": c["version"],
             "status": c["status"], "description": c["description"],
             "source": c["source"], "specification": c["spec"],
             "catalog_page": "/library?"+urlencode({"q":c["title"]})+"#component-"+c["id"]}
            for c in _registry()[0]]

def suggestions(items, query):
    comps=search_components(query)
    private=search_items(items,query)
    rows=[{"title":c["title"],"subtitle":c["description"][:160],"meta":c["version"],
           "url":"/library?"+urlencode({"q":c["title"]})+"#component-"+c["id"]} for c in comps]
    rows.extend({"title":i.title,"subtitle":i.category,"meta":"Vlastní knihovna",
                 "url":"/library?"+urlencode({"q":i.title})+"#library-item-"+str(i.id)} for i in private)
    return {"results":rows[:8],"has_more":len(rows)>8}
