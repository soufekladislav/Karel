"""Structured catalogue of versioned reusable components and external discovery sources.

The catalogue is not an installer. External sources are links, not vetted code.
Account library entries remain private and are searched only for their owner.
"""
import unicodedata
from pathlib import Path
from urllib.parse import urlencode

LIBRARY_ROOT = Path(__file__).resolve().parents[1] / 'static' / 'library'
DEVELOPMENT_ROOT = LIBRARY_ROOT / 'fresh-development' / 'v1'

def development_prompt():
    return (DEVELOPMENT_ROOT / 'prompt.txt').read_text(encoding='utf-8').strip()

def development_standard():
    return (DEVELOPMENT_ROOT / 'README.md').read_text(encoding='utf-8').strip()

BUILTIN_COMPONENTS = (
    {
        "id":"fresh-development","title":"Fresh Development – vývojový standard","version":"1.0.0",
        "category":"Standard / architektura a vývoj","status":"závazný standard · první adopce Karel",
        "description":"Reuse first: jeden zdroj komponent, deklarativní skládání stránek, centrální design, verzování a ověřené změny. Povinný prompt pro vývoj.",
        "tags":("vývojový standard","prompt","architektura","shortcode","komponenta","Codex"),
        "source":"https://github.com/soufekladislav/Karel/tree/main/app/static/library/fresh-development/v1",
        "source_label":"Fresh Library · kanonický standard",
        "spec":"/static/library/fresh-development/v1/README.md",
        "assets":({"label":"Prompt","url":"/static/library/fresh-development/v1/prompt.txt"},),
    },
    {
        "id":"fresh-design","title":"Fresh Design – centrální designové tokeny","version":"1.0.0",
        "category":"UI / design","status":"kanonický balíček · adopce Karel",
        "description":"Jedna definice fontu, barev značky, typografických tokenů a základních poloměrů; host používá CSS proměnné.",
        "tags":("design","tokeny","font","barevnost","CSS"),
        "source":"https://github.com/soufekladislav/Karel/tree/main/app/static/library/fresh-design/v1",
        "source_label":"Fresh Library · kanonické tokeny",
        "spec":"/static/library/fresh-design/v1/README.md",
        "assets":({"label":"CSS","url":"/static/library/fresh-design/v1/tokens.css"},),
    },
    {
        "id": "fresh-search-filter",
        "title": "Fresh Search Filter",
        "version": "1.1.0",
        "category": "UI / vyhledávání",
        "status": "standard schválen · provozní přejímka čeká",
        "description": "Jednotné vyhledávání a filtrování přímo ve zdroji (IMAP, GitHub Issues, další API). Rychlé lokální návrhy, stránkování, počty ze zdroje, rozlišení neúplného snímku a přístupová práva.",
        "tags": ("search", "filter", "autocomplete", "vyhledávání", "filtrování", "návrhy", "JavaScript", "CSS", "Ema"),
        "source": "https://github.com/soufekladislav/Ema/pull/122",
        "source_label": "Ema PR #122",
        "spec": "/static/library/fresh-search-filter/v1/README.md",
        "source_adapter": "GitHub Issues API",
        "assets": (
            {"label": "JavaScript", "url": "/static/library/fresh-search-filter/v1/search-filter.js"},
            {"label": "CSS", "url": "/static/library/fresh-search-filter/v1/search-filter.css"},
        ),
    },
    {
        "id":"fresh-operational-manifest","title":"Fresh provozní manifest","version":"1.0.0",
        "category":"Standard / provoz a diagnostika",
        "status":"standard schválen · implementace podle aplikace",
        "description":"Centrální manifest AI Engine, skutečné provozní důkazy a chyby z aplikací, povinný proklik v superadminu.",
        "tags":("manifest","diagnostika","provoz","errors","AI Engine","superadmin","health","monitoring"),
        "source":"https://github.com/soufekladislav/AI---chat/blob/main/templates/admin_dashboard.html",
        "source_label":"Fresh Chat · referenční superadmin",
        "spec":"/static/library/fresh-operational-manifest/v1/README.md",
        "assets":(),
    },
    {
        "id":"fresh-automation","title":"Fresh Automation – automatizovaný provoz","version":"1.0.0",
        "category":"Standard / provoz a automatizace",
        "status":"standard schválen · implementace a provozní přejímka čeká",
        "description":"Společné plánování úloh napříč aplikacemi a servery: řízení souběhu a kapacity, fronta, priority, jitter, ochrana interaktivního provozu, adaptivní dávkování a evidence běhů.",
        "tags":("automatizace","automation","cron","scheduler","fronta","souběh","výkon","limity","EXON","monitoring","job","server"),
        "source":"https://github.com/soufekladislav/Karel/blob/main/app/static/library/fresh-automation/v1/README.md",
        "source_label":"Karel · kanonický standard Fresh Automation",
        "spec":"/static/library/fresh-automation/v1/README.md",
        "assets":(),
    },
    {
        "id":"fresh-widgets","title":"Fresh Widgets – Chat a zpětná vazba","version":"1.0.0",
        "category":"UI / sdílené komponenty",
        "status":"jedna referenční implementace · Karel a Ema · provozní přejímka čeká",
        "description":"Sdílený plovoucí Fresh Chat s celo-výškovým drawerem, dynamickou šířkou a mobilním režimem; jednotný dialog zpětné vazby na všech přihlášených stránkách.",
        "tags":("chat","feedback","zpětná vazba","drawer","komponenta","Ema","Karel","UX"),
        "source":"https://github.com/soufekladislav/Karel/tree/main/app/static/library/fresh-widgets/v1",
        "source_label":"Karel · kanonický balíček Fresh Widgets",
        "spec":"/static/library/fresh-widgets/v1/README.md",
        "assets":({"label":"JavaScript","url":"/static/library/fresh-widgets/v1/widgets.js"},{"label":"CSS","url":"/static/library/fresh-widgets/v1/widgets.css"}),
    },
    {
        "id":"fresh-chat-host","title":"Fresh Chat – připojení aplikace","version":"1.0.0",
        "category":"Standard / integrace",
        "status":"standard schválen · Ema a Karel · provozní přejímka dle aplikace",
        "description":"Centrální chat, jednorázové párování, lokální ACL, grant, kontext, oddělené work API a účtování přes AI Engine.",
        "tags":("Fresh Chat","connector","chat","párování","integrace","Ema","Karel","host"),
        "source":"https://github.com/soufekladislav/Ema/blob/main/ema/fresh_integration.py",
        "source_label":"Ema · referenční host",
        "spec":"/static/library/fresh-chat-host/v1/README.md",
        "assets":(),
    },
    {
        "id":"fresh-typography","title":"Fresh Typography / UX","version":"1.1.0",
        "category":"Standard / UX a design",
        "status":"referenční styl Fresh Chat · adaptér Karel",
        "description":"Poppins, typografie, čitelné formuláře, přístupnost a UX menu: výška viewportu, správa dole, profil jako odkaz na účet.",
        "tags":("UX","CSS","Poppins","typografie","písmo","design","Fresh Chat","accessibility"),
        "source":"https://github.com/soufekladislav/AI---chat/blob/main/static/account.css",
        "source_label":"Fresh Chat · account.css",
        "spec":"/static/library/fresh-typography/v1/README.md",
        "assets":({"label":"CSS","url":"/static/library/fresh-typography/v1/typography.css"},{"label":"Menu UX CSS","url":"/static/library/fresh-typography/v1/menu.css"},),
    },
    {
        "id":"fresh-form","title":"Fresh Form – editace a formuláře","version":"1.0.0",
        "category":"Standard / UX a formuláře",
        "status":"standard schválen · komponenta pro skryté vstupy",
        "description":"Jednotné formuláře, režim editace, validace, zachování rozepsaného obsahu, revize vzdálených dat a bezpečné zobrazení zadávaných hesel a klíčů.",
        "tags":("formulář","editace","heslo","klíč","password","secret","UX","CSS","JavaScript"),
        "source":"https://github.com/soufekladislav/Karel",
        "source_label":"Karel · Fresh Form",
        "spec":"/static/library/fresh-form/v1/README.md",
        "assets":({"label":"JavaScript","url":"/static/library/fresh-form/v1/form.js"},{"label":"CSS","url":"/static/library/fresh-form/v1/form.css"}),
    },
    {
        "id":"fresh-feedback","title":"Fresh Feedback – zpětná vazba","version":"1.1.0",
        "category":"Standard / UX a integrace",
        "status":"standard v1.1 · adaptér Ema · ostatní aplikace k revizi",
        "description":"Zákaznický dialog na všech přihlášených stránkách, náhled pouze v Superadminu, centrální editace a evidence v Karlovi.",
        "tags":("feedback","zpětná vazba","chyba","nápad","Karel","Fresh Chat"),
        "source":"https://github.com/soufekladislav/AI---chat/blob/main/frontend/src/main.tsx",
        "source_label":"Fresh Chat · původní dialog",
        "spec":"/static/library/fresh-feedback/v1/README.md",
        "assets":({"label":"JavaScript","url":"/static/library/fresh-feedback/v1/feedback.js"},{"label":"CSS","url":"/static/library/fresh-feedback/v1/feedback.css"}),
    },
)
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
    return [c for c in BUILTIN_COMPONENTS if matches(query,c["title"],c["category"],c["description"]," ".join(c["tags"]),c["version"])]

def search_items(items,query=""):
    return [i for i in items if matches(query,i.title,i.category,i.description)]

def github_discovery_url(query=""):
    return "https://github.com/search?"+urlencode({"type":"repositories","q":query.strip() or "language:Python"})

def context_catalog():
    return [{"id": c["id"], "name": c["title"], "version": c["version"],
             "status": c["status"], "description": c["description"],
             "source": c["source"], "specification": c["spec"],
             "catalog_page": "/library?"+urlencode({"q":c["title"]})+"#component-"+c["id"]}
            for c in BUILTIN_COMPONENTS]

def suggestions(items, query):
    comps=search_components(query)
    private=search_items(items,query)
    rows=[{"title":c["title"],"subtitle":c["description"][:160],"meta":c["version"],
           "url":"/library?"+urlencode({"q":c["title"]})+"#component-"+c["id"]} for c in comps]
    rows.extend({"title":i.title,"subtitle":i.category,"meta":"Vlastní knihovna",
                 "url":"/library?"+urlencode({"q":i.title})+"#library-item-"+str(i.id)} for i in private)
    return {"results":rows[:8],"has_more":len(rows)>8}
