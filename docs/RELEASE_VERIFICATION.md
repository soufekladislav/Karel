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
Párování samo není aktivace nebo funkční relace. Admin konzole -> Fresh Chat -> ověř spojení na aktivním projektu; výsledek je bezpečná diagnostická kategorie. Stávající skript `scripts/self-audit.py --probe` ve skutečném Passenger virtualenv provede živý READ GitHub a kontrolní Chat grant pro vlastní projekt, revokuje relaci bez volání AI. Neprovádí GitHub zápis. Před spuštěním pracuj v kořeni aplikace, ne v jiné kopii. Výstup integration-chat.json a integration-github_read.json obsahuje stav, detail, čas a neveřejný fingerprint; sdílet pouze stav/detail/čas, nikdy .env. Funkční přejímka: otevřít chat, poslat jednoduchý dotaz, ověřit kontext, synchronizovat GitHub, ověřit board a kontrolovaný přesun karty. 
## Public CI
Workflow Public deployment evidence zjišťuje pouze veřejný health a statické soubory. Nepoužívá produkční klíče a neprovádí změny. Nedostupnost serveru je explicitní, nikoli úspěšné ověření. Shoda jednotlivých assets není důkaz shody celého runtime.

## Pravidelná GitHub synchronizace
Ve virtualenv Karla z kořene aplikace spusť:
```sh
python scripts/github-sync.py --limit 10 --age-minutes 15
```
Po ověření lze nastavit cPanel cron každých 15 minut (absolutní cesta k Pythonu a skriptu):
```cron
*/15 * * * * cd /home2/lauhannq/ai-coder.freshcrackers.cz && /home2/lauhannq/virtualenv/ai-coder.freshcrackers.cz/3.11/bin/python scripts/github-sync.py --limit 10 --age-minutes 15
```
Pouze projekty vlastněné administrátory a povolení vlastníci, pouze READ token; první import prázdného snímku, zachování zvoleného boardu. File lock chrání před dvěma cron běhy, kontrola revize před uložením chrání proti souběžné změně. Nepředstírat plný delta sync: snímky mají stále bezpečné velikostní limity a stránkování. Zápisové testy vyžadují skutečný board a schválenou testovací kartu.
## Projekt a úkol
Metadata Issue používají povolený zápisový Projects/Issues konektor, plná data + kontrola revize a readback. Termín release je milestone, ne individuální termín karty. Úprava dokumentu načítá plný originál a navrhuje samostatný PR; neprovádí merge. Pro dokumenty explicitně nastav GITHUB_CONTENT_WRITE_ENABLED=1 a GITHUB_CONTENT_WRITE_TOKEN s Contents:write a Pull requests:write pro konkrétní povolené repozitáře. Uživatelé bez tohoto oprávnění vidí odkaz na originál. Lokální projektová karta neprovádí skryté přejmenování repozitáře ani přepsání GitHub README.
