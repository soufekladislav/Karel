# Karel 2.0.59 · GitHub v chatu

Pilot pro superadmina s povoleným zápisem do propojeného repozitáře. Používá
stávající Fresh Chat, potvrzovací kartu, editor, pracovní štítky a evidenci událostí.
GitHub Projects ani nová databázová tabulka nejsou potřeba.

## Nasazení

1. AI Engine 0.8.24 (AI-engine PR 58). Ověř v administraci aktivní trasu DeepSeek s coding a ceníkem. Health musí uvádět coding_provider_filter=true.
2. Fresh Chat 0.6.26.13 (AI---chat PR 105). Použij odpovídající verzi balíčku po sestavení, obnov Passenger.
3. Karel 2.0.59. Zachovej původní konfiguraci a data, po aplikaci overlaye restartuj Passenger. Zkontroluj párování, GITHUB_ALLOWED_OWNERS, GITHUB_PROJECTS_WRITE_ENABLED a GITHUB_PROJECTS_WRITE_TOKEN. Token vyžaduje Issues read/write. Pro vývoj navíc Contents read a Actions read/write vlastníka soufekladislav.
4. Vývoj je omezen na soufekladislav/Karel. Workflow karel-coding.yml musí být na main. V GitHub Actions nastav secret FRESH_AI_ENGINE_KEY pro volání Engine, povol vytváření PR přes GitHub Actions. Nepřidávej klíč do Issues ani do kódu. Volitelná proměnná KAREL_CODING_BUDGET_USD má výchozí hodnotu 0.50 a maximum 10. Dvě modelové úlohy mají každá polovinu limitu pro odhad. Faktura se může lišit.
5. Rollback proveď návratem předchozích balíčků. Předem zkontroluj a případně zastav aktivní Actions. Zápisy na GitHubu zůstávají zachované.

## Provozní přejímka

V plovoucím chatu na testovacím úkolu zkus následující příkazy. Číslo nahraď číslem skutečně vytvořeného úkolu.

- Vytvoř úkol: Ověření tlačítka (další řádek je popis)
- Ukaž #40
- Přepiš název #40: Ověření formuláře
- Doplň do úkolu #40: Ověř mobilní zobrazení
- Přepiš v úkolu #40 „mobilní“ na „desktopové“
- Přesuň #40 do testování
- Přesuň #40 a začni programovat
- Stav programování #40
- Zastav programování #40
- Opakuj programování #40

Zápis potvrď na kartě do 10 minut. Při vynechání čísla lze využít jednoznačné číslo
z předchozí zprávy uživatele ve stejném vlákně. Ověř také odmítnutí po cizí změně
Issue, změně práv a dvojím kliknutí. Zkontroluj GitHub a obnovenou nástěnku.
Příkazy jsou rozpoznávány podle sloves a čísel, bez příloh. Chybějící či nejasná
instrukce nesmí způsobit automatické provedení.

Stav Ve vývoji a přijetí požadavku GitHubem jsou samostatné výsledky. Při chybě
dispatch se štítek automaticky nevrací. Zkontroluj Actions před opakováním.
Stav hledá mezi posledními 100 běhy daného workflow. Vývoj předá přes AI Engine
zadání a omezený výběr zdrojů do DeepSeek. Pilot upravuje nejvýše čtyři existující
soubory vybraných typů, bez změn workflow či přístupových údajů. Testy běží v
samostatném jobu bez klíče Engine a zápisových oprávnění. Poslední job znovu
kontroluje zadání a publikuje návrh PR. Bez automatického merge či nasazení.
