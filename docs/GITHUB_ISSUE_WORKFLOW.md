# GitHub Issues — jednotný pracovní standard Karla (2.0.50)

GitHub je jediný zdroj pravdy pro úkoly, jejich obsah, pracovní stav, priority,
řešitele, milestones a historii. Karel je UI a dočasný pracovní index, nikoli
další úložiště úkolů. GitHub Projects nejsou potřeba. Codex, ChatGPT a další
oprávněné nástroje čtou a mění stejná Issues.

| Karel | GitHub label |
|---|---|
| Backlog | karel:status:backlog (bez štítku také Backlog) |
| K realizaci | karel:status:ready |
| Ve vývoji | karel:status:working |
| K testování | karel:status:testing |
| K nasazení | karel:status:release |
| Hotovo | karel:status:done |

Právě jeden rezervovaný štítek na klasifikovaném otevřeném Issue. Uzavřené
Issue je vždy Hotovo. Hotovo lze použít i jako pracovní stav otevřeného
Issue; uzavření je samostatná explicitní operace v editoru nebo GitHubu.
Konfliktní/nesrozumitelný rezervovaný štítek je viditelně označen, nepřesouvá
se automaticky; v editoru oprav na jediný platný štítek. Ostatní štítky (bug,
priorita apod.) se při drag/drop nemění. Nepoužívat GitHub Projects ani
lokální mapu jako zdroj stavu. Nové Issue bez štítku je Backlog.

## Zápis a čtení
- UI přesun volá autorizované REST Issues API: živé načtení, kontrola
  očekávaného stavu, vytvoření definice štítku podle potřeby, přidání cílového
  a odstranění výhradně původního rezervovaného štítku, živý readback.
- Neúspěšný nebo neověřený zápis není potvrzen, žádný lokální fallback.
  GitHub API neposkytuje atomický compare-and-swap pro více klientů.
  Souběžné změny kontrolujeme před zápisem a po něm; případný konflikt
  je viditelný, nikoli automaticky přepisovaný. Externí nástroj má také
  číst aktuální štítky, měnit pouze rezervované a ověřit výsledek.
- Po úspěchu se přehled aktualizuje z ověřeného GitHub Issue; při změně
  externím nástrojem se načte při obnově (ručně / každých 5 min na otevřeném
  boardu / pravidelný cron). Není to push webhook v reálném čase.
- Stávající env proměnné GITHUB_PROJECTS_WRITE_TOKEN a
  GITHUB_PROJECTS_WRITE_ENABLED jsou pouze kompatibilní názvy. Token
  potřebuje Issues: Read and write pro povolené repozitáře; Projects
  oprávnění není třeba. Sdílený serverový token pouze pro superadmina,
  nikdy pro nesouvisející tenant. Další uživatelé s vlastním GitHub
  oprávněním mohou měnit GitHub přímo; delegované per-user OAuth zatím není.

## Jednorázový přenos stavů 2.0.49
Než začneš pracovat v 2.0.50, zálohuj DB a zastav staré workery. Původní
mapa local_kanban je zachovaná jen jako migrační záznam, nikdy nerozhoduje
o sloupci. Není potřeba DB migrace. V reálném Passenger virtualenv:

```sh
python scripts/migrate-local-kanban.py
# zkontroluj JSON items a zkopíruj skutečný plan_sha256
python scripts/migrate-local-kanban.py --apply --expect SKUTECNY_HASH
```

Nástroj čte adminem vlastněné povolené repo a identitu; lze omezit
opakovatelným --repo owner/name. write = bez štítku, přidá stav;
already = GitHub už souhlasí; closed = GitHub je uzavřený, neotevírá se;
conflict/invalid/unverified = nepřepisuje, vyžaduje ruční kontrolu.
Výsledek se znovu načte, jen ověřené položky jsou odstraněny z migrační mapy.
Při výpadku zůstává položka v mapě a nový dry-run ukáže skutečný stav.
Pokud GitHub již má jiný pracovní stav, rozhoduje GitHub. Po potvrzení
správného stavu lze přesunem v Karlovi přepsat pouze explicitně zvolený stav;
konflikt více štítků nejdřív opravit v editoru GitHub.

## Produkční přejímka
1. Ověřit /healthz 2.0.50, zálohovat DB, nasadit kompletní runtime, restart.
2. Projít migrační plán, ověřit výsledky; GitHub musí ukázat AI-engine #16
   testing, Karel #17 a #38 ready (uživatelem určené výchozí hodnoty).
3. Přesunout zkušební otevřené Issue v Karlovi, ověřit právě jeden štítek
   v GitHubu a zachování ostatních štítků. Obnovit stránku i synchronizaci.
4. Změnit z GitHubu/Codexu a obnovit Karel; karta musí odpovídat.
5. Ověřit neúspěch při nedostupném GitHubu a chybějícím oprávnění,
   stale-state konflikt, uzavření a znovuotevření. Opakovat na Ema.
6. Zkontrolovat všechny repo, spustit scripts/github-sync.py.
   Produkční přejímka není nahrazena CI (mock GitHub).


## Kanban UI 2.0.51
Šest sloupců včetně Hotovo. Desktop využívá dostupnou šířku, menší
obrazovky mají horizontální posun uvnitř nástěnky a výběr sloupce.
Malá karta obsahuje pouze číslo, zkrácený název, případného řešitele
a indikátor uzavření či konfliktu. Kliknutí otevře přístupný dialog;
celé Issue, aktuální metadata a nejvýše prvních 20 komentářů se čtou
přímo z GitHubu, bez uložení detailu do lokální databáze nebo browser
storage; po zavření se obsah dialogu odstraní. Chyba načtení je viditelná,
nepoužívá se zastaralý popis ze snímku. Přesun v dialogu používá stejnou
ověřenou cestu jako drag/drop, obsah a open/closed stávající revizní
editor; rozšířená metadata lze měnit ve všech nastaveních Issue.
Během otevřeného dialogu se automatický reload pozastaví. Hotovo zobrazuje
poslední načtené uzavřené Issues, starší lze najít filtrem Uzavřené.

## Karel 2.0.58 · Fresh Kanban 1.0.1
Samostatný historický štítek `karel:status:in_progress` čteme jako Ve vývoji.
Příští přesun použije standardní cílový štítek. Více pracovních štítků
nebo neznámý stav dál vyžaduje kontrolu. Přetažená karta ihned ukazuje
„Ukládám“. Při chybě nebo po 45 s bez potvrzení se vrátí s varováním.
Před opakováním použij Obnovit, protože zápis mohl na GitHubu proběhnout.

## Pilot 2.0.61
Schválený přesun do K realizaci v Karlovi automaticky zařadí běh pouze na povoleném pilotním repozitáři Karel. Po skutečném zahájení runner zapíše working, po kontrolách, testech a draft PR ověří testing. Při blokaci zůstává poslední skutečný stav; historie operací ukazuje důvod podle stavu běhu. Žádné automatické produkční nasazení. Náklady pouze v administraci AI Engine. Podrobnosti viz LIVE_REVIEW.md.
