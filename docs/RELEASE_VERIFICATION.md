# Ověření nasazení Karla
Verze je jediná hodnota APP_VERSION v app/main.py (MAJOR.MINOR.PATCH); pilotní stav je samostatný. Stejné číslo používá administrační konzole, lokální manifest, /healthz, X-Karel-Version, HTML application-version a verze statických souborů. GitHub commit ani úspěšné CI nejsou potvrzení nasazení na Exonu.
## Kontrola aktuálního nasazení
V kořeni skutečné Passenger aplikace:
```sh
pwd
grep '^APP_VERSION =' app/main.py
grep -n 'Testovací prostředí' app/templates/_sidebar.html
grep -n 'fresh-card-grid' app/static/workspace.css | head -3
curl -fsS https://ai-coder.freshcrackers.cz/healthz
```
Od 2.0.47 healthz vrací version. Pokud starší worker nebo jiné soubory, ověř skutečný Application root v cPanelu a nasazuj úplný runtime z ověřeného commitu, včetně app/templates a app/static. Zachovat .env, .htaccess, databázi, storage a Passenger konfiguraci. Po dokončeném nasazení restartovat aplikaci v cPanelu nebo touch tmp/restart.txt v jejím kořeni, pak ověřit /healthz a skutečné UI. Nepoužívat starý ZIP z jiného commitu.
## Fresh Chat a GitHub
Párování samo není aktivace nebo funkční relace. Admin konzole -> Fresh Chat -> ověř spojení na aktivním projektu; výsledek je bezpečná diagnostická kategorie. Stávající skript `scripts/self-audit.py --probe` ve skutečném Passenger virtualenv provede živý READ GitHub a kontrolní Chat grant pro vlastní projekt, revokuje relaci bez volání AI. Neprovádí GitHub zápis. Před spuštěním pracuj v kořeni aplikace, ne v jiné kopii. Výstup integration-chat.json a integration-github_read.json obsahuje stav, detail, čas a neveřejný fingerprint; sdílet pouze stav/detail/čas, nikdy .env. Funkční přejímka: otevřít chat, poslat jednoduchý dotaz, ověřit kontext, synchronizovat GitHub, ověřit Kanban a potvrzený zápis štítku na GitHub. GitHub zápis ověřit odděleně vytvořením či editací testovacího Issue. 
## Public CI
Workflow Public deployment evidence zjišťuje pouze veřejný health a statické soubory. Nepoužívá produkční klíče a neprovádí změny. Nedostupnost serveru je explicitní, nikoli úspěšné ověření. Shoda jednotlivých assets není důkaz shody celého runtime.

## Pravidelná GitHub synchronizace
Ve virtualenv Karla z kořene aplikace spusť:
```sh
python scripts/github-sync.py --limit 10 --age-minutes 15
```
Po ověření lze nastavit jeden cPanel cron po 15 minutách, s posunem vůči jiným úlohám (absolutní cesta k Pythonu a skriptu; před změnou ověř existující cron):
```cron
7,22,37,52 * * * * cd /home2/lauhannq/ai-coder.freshcrackers.cz && /home2/lauhannq/virtualenv/ai-coder.freshcrackers.cz/3.11/bin/python scripts/github-sync.py --limit 10 --age-minutes 15
```
Pouze projekty vlastněné administrátory a povolení vlastníci, pouze READ token; první import prázdného snímku, pracovní stavy vždy ze štítků GitHub Issues. File lock chrání před dvěma cron běhy, kontrola revize před uložením chrání proti souběžné změně. Nepředstírat plný delta sync: snímky mají stále bezpečné velikostní limity a stránkování. GitHub Projects nejsou pro běžnou synchronizaci ani přesuny potřeba.
## Projekt a úkol
Metadata Issue používají povolený zápisový Issues konektor, plná data + kontrola revize a readback. Termín release je milestone, ne individuální termín karty. Úprava dokumentu načítá plný originál a navrhuje samostatný PR; neprovádí merge. Pro dokumenty explicitně nastav GITHUB_CONTENT_WRITE_ENABLED=1 a GITHUB_CONTENT_WRITE_TOKEN s Contents:write a Pull requests:write pro konkrétní povolené repozitáře. Uživatelé bez tohoto oprávnění vidí odkaz na originál. Lokální projektová karta neprovádí skryté přejmenování repozitáře ani přepsání GitHub README.


## Historická přejímka 2.0.49 – nahrazena verzí 2.0.50

Následující body jsou historické; aktuální závazná přejímka a migrace: `docs/GITHUB_ISSUE_WORKFLOW.md`.
- Ověřit `/healthz` a APP_VERSION 2.0.49. Záloha DB a runtime před nasazením, zachovat .env a storage; pro tuto změnu bez nového DB schématu.
- V GitHub nastavit read token s přístupem k povoleným repozitářům a Issues; stávající proměnné GITHUB_PROJECTS_WRITE_TOKEN a GITHUB_PROJECTS_WRITE_ENABLED zachovány kvůli kompatibilitě, token nyní potřebuje **Issues: Read and write**, nikoli Projects. Zápis jen pro superadmina v povoleném rozsahu. Nevkládat token do chatu.
- V Karlovi importovat dostupné repozitáře přes /github/import; zkontrolovat mapování existujících projektů a neimportovat duplicity.
- Spustit dávku synchronizace, porovnat počty otevřených Issues alespoň v Karel a Ema. Starší uzavřené vyhledat filtrem; při neúplném indexu porovnat označené omezení. Nevyžadovat archiv celého kódu ani plné historie.
- Přesunout jednu existující otevřenou kartu do K testování a K nasazení, obnovit stránku i synchronizaci, ověřit shodu. GitHub Issue zůstává otevřené.
- Založit testovací Issue přímo v Karlovi, ověřit číslo na GitHubu a jednu kartu v Backlogu, žádný lokální Task. Znovu odeslat tentýž formulář nesmí založit druhé Issue.
- Upravit název/popisek, štítky, řešitele a milestone, ověřit originál. Upravit totéž z GitHubu a ověřit obnovu v Karlovi; při zastaralé revizi editor nesmí přepsat změny.
- Explicitně uzavřít testovací Issue a ověřit Hotovo. Ověřit zákaz zápisu pro neoprávněného uživatele a při nedostupném GitHubu zachování posledního snímku.
- Až po přejímce aktualizovat stavy #6/#9/#20; #7 přeorientovat na odstranění historických Projects vazeb, ne na jejich další rozvoj. Žádné automatické zavírání skutečných Issues.

### Publikace pro centrální EXON kontrolér (2.0.61)
Po úspěšném main runu `Karel sanity and connector tests` navazující job `publish` stáhne přesný CI artefakt `karel-release`, ověří `source_commit` a ZIP SHA-256 a publikuje pouze `download/karel.zip`, `download/manifest.json` a `download/karel.sha256` jako bot commit s jediným rodičem – prověřeným zdrojovým commitem. Push bez force, stale main se odmítne. Publikace není nasazení; kontrolér v repo AI---chat ověřuje tuto identitu, preflight a schválený příkaz. Do produkce až po úspěchu preflight, záloze, restartu a ověření živé verze. GitHub Issues zůstávají otevřené do odpovídající přejímky.
