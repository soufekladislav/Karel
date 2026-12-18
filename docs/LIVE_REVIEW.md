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
