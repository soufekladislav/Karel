# Karel 2.0.60 · Revize a rozhodování o stavu

Superadmin otevře Nástěnku nebo Úkoly v aktivním GitHub projektu.
Stejné operace jsou dostupné v připojeném Fresh Chatu od verze 0.6.26.13.

| Pokyn | Výsledek |
| --- | --- |
| Udělej mi revizi projektu | Živé Issues podle stavu, výchozí commit, přehled PR a CI, kontrola dokumentace, doporučený další krok |
| Zkontroluj realizaci #40 | Aktuální zadání, checklist, odkazy na PR, omezené porovnání změn a kódu ve výchozí větvi |
| Zkontroluj nasazení | Porovnání verzí ze zdrojů s veřejnými health endpointy |
| Změň stav #40 na Ve vývoji | Návrh k potvrzení, zápis pracovního štítku, nové načtení Issue |
| Spusť DeepSeek pro #40 | Samostatný návrh ke schválení, podmínky a oprávnění dle CHAT_GITHUB_PILOT.md |

## Rozsah a meze

- Čtení probíhá na vyžádání, bez volání jazykového modelu. Počty vycházejí z jednoho seznamu, PR se vyřadí. Při limitu 500 záznamů včetně PR je vzorek výslovně neúplný. Otevřený úkol ve sloupci Hotovo se nezapočte mezi zavřené.
- Kontrola porovnává nejvýše 50 posledních PR, 50 běhů daného commitu, prvních 100 souborů jednoho souvisejícího sloučeného PR a nejvýše čtyři vybrané soubory do 220 kB s odkazem v zadání nebo změně. Doplňkové kontroly Karla pro #8, #9, #10, #20 a #40 hledají konkrétní části implementace. Přejmenování a jiné úpravy mohou změnit výsledky textové kontroly. Kontrola nemůže sama prokázat splnění obchodního cíle.
- Návrh přesunu do testování vyžaduje sloučený PR, doklady v kódu a úspěšné dostupné CI pro aktuální SHA. Nikdy automaticky neuzavírá Issue. U Hotovo se mění pouze pracovní štítek. Konflikt štítků nebo změna revize brání zápisu.
- Produkce se ověřuje jen u pevně určených služeb Karel, Fresh Chat a AI Engine. V projektu Karel se kontrolují všechny tři. Pokud chybí oprávnění ke čtení jiné aplikace, verzi nelze porovnat. Shoda čísla neověřuje přesný build, běh modelu ani přihlášení.
- DeepSeek zůstává omezený na soufekladislav/Karel. Odeslání workflow nepotvrzuje spuštění modelu. Po schválení použij Stav vývoje. Při chybě zkontroluj konkrétní běh Actions před opakováním. Zastavení vyžaduje samostatné potvrzení.

## Nasazení, přejímka a návrat

Sestav kompletní balíček Karla z potvrzeného commitu. Ověř SHA256 z manifestu.
Zálohuj předchozí verzi, zachovej .env a storage, rozbal overlay a restartuj Passenger.
Nejsou potřeba migrace DB. Ověř healthz 2.0.60, oba přehledy a revizi v chatu.
Porovnej počty s GitHubem, přesuň testovací úkol, ověř štítek a odmítnutí starého návrhu.
Vývoj otestuj s malým schváleným úkolem a ověř v Actions vygenerovanou změnu, testy a návrh PR.
Návrat k 2.0.59 přes předchozí balíček nemění GitHub ani neruší spuštěné běhy.

## 2.0.61 · Schválený interní pilot realizace (19. 12. 2026)

- K realizaci znamená autorizované schválení scope. Přesun v Karlovi nebo potvrzené Spustit realizaci na pilotním repo Karel předá jeden běh Actions; skutečný runner ověří hash zadání a SHA, teprve poté mění pracovní štítek na working. Nedostupné Actions = nepotvrzené spuštění, ready zůstává.
- Luna přes AI Engine nejprve ověří úplnost scope a vybere max. 4 existující soubory a akceptační kritéria. Jiný model není přijat jako Luna. DeepSeek připraví omezené změny, Luna porovná s původním zadáním; při odmítnutí nejvýše jeden opravný návrh. Testy izolovaně bez klíčů; při selhání testů zastavit, vyžádat opravu. Úspěšný draft PR a izolovaný test jsou podmínky automatického working → testing; žádný merge ani produkční deploy. Souběžná změna Issue brání předání. Automatický běh při externím přesunu na GitHubu zatím není podporovaný.
- Historie v detailu čte posledních pět běhů z Actions a kroky posledního běhu. Bez cen, bez interních promptů či přístupových údajů; rozsah může být omezen API. Náklady zůstávají v chráněném AI Engine admin/costs (source=karel, project=Karel), odkaz v superadminu Karla. Existující historické veřejné Actions summary mohou obsahovat starý odhad; nový běh jej nezapisuje.
- Záměrně ponechán stávající omezený adaptér DeepSeek přes AI Engine: Harness ani alternativní Codex nejsou tímto updatem nasazeny. Zatím pouze repo soufekladislav/Karel, Actions aktér soufekladislav a FRESH_AI_ENGINE_KEY. Ověřit konfiguraci Luna a DeepSeek (nesprávný model = stop), GitHub Actions oprávnění k PR. Ruční přejímka a schválené produkční nasazení zůstávají samostatné kroky #17.
- Ověření: malý schválený Issue s konkrétním existujícím souborem a testem; přesun do K realizaci, sledovat historie, verify, draft PR, readback karel:status:testing. Druhý pokus se záměrně nejednoznačným zadáním nesmí generovat PR ani přejít do testing. Přesný build a zdravotní stav ověřit po samostatném nasazení. Rollback předchozím balíčkem a zrušením nedokončeného běhu; GitHub stavy nevracet hromadně. Bez DB migrace.
