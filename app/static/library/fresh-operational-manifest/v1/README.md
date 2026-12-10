# Fresh provozní manifest · standard v1

Schválený směr: centrální AI Engine, zdroj dat konkrétní aplikace, jeden vstup do diagnostiky. Referenční implementace odkazu: Fresh Chat `templates/admin_dashboard.html` a `chat_auth.py`.

## UI (povinné)
Superadmin každé aplikace má sekci „Provoz a aktualizace“ s odkazem „Centrální manifest a diagnostika“ na https://aiengine.freshcrackers.cz/admin/diagnostics (nová záložka, noopener/noreferrer). Samostatný lokální manifest lze nabídnout jako technický detail, nikoli náhradu centrálního pohledu. Odkaz neobsahuje klíč. V běžném uživatelském menu nejsou provozní tajemství.

## Data (povinné)
AI Engine je centrální diagnostický agregátor. Každá aplikace poskytuje vlastní aktuální inventář funkcí, verzi a prostředí, čas kontroly, stav DB a schématu, výsledky integrací a provozní zjištění. Rozlišuj implementováno / částečně / plánováno / odstraněno a skutečně ověřený provoz. Neodvozuj funkčnost z existence konfigurace, souboru nebo jedné HTTP 200 odpovědi. Chybějící či zastaralý důkaz není úspěch.

Exon: doporučený soukromý export `storage/operational-manifest.json` (schema `fresh.app.operations.v1`, app = přesný kód z registru Engine, version, generated_at UTC, environment = production, capabilities, integrations, findings, database, database_schema). Pouze registrované strojové kódy a stavy, žádný obsah zákaznických dat. Při dalším rozšíření schválit nové kódy i na straně Engine. Karel zatím používá adaptér `storage/self-audit.json` se stejnou sémantikou. Fresh Chat má existující bezpečný veřejný inventář /fresh-manifest.json (nikoli kompletní provozní stav). Kolektor načítá DB události a redigované logy přímo z autorizovaných lokálních adresářů. Doplňuj skutečné typy událostí; neodesílej volné texty, tokeny, cookies, osobní obsah nebo celé konfigurace. Explicitně zobrazuj chybějící tabulky, části, čas a rozsah pokrytí. Manifest není PWA manifest ani update manifest.

## Provoz
Sběr po 10 min, data starší 30 min jsou zastaralá; jednotlivé běhy a logy mohou mít kratší limity. MCP je časově omezený podpůrný přístup, nikdy servisní klíč. Centrální diagnostika musí zobrazit aplikaci i při chybějícím manifestu. Nasazení vyžaduje reálnou kontrolu zdroje, centrálního přenosu a přístupu uživatele. Nepřístupný zdroj není automaticky porucha všech funkcí. Oprava = reprodukce, Issue, PR, QA a nový důkaz. Bez automatického produkčního merge/deploy.

## Akceptace
1. Odkaz v superadminu směřuje do centrální diagnostiky.
2. Stav je načten z konkrétní aplikace, bez klíčů a soukromého obsahu.
3. Po simulované chybě a nové kontrole je chyba v Engine, po opravě nový důkaz.
4. Výpadek kolektoru či chybějící export je viditelný.
5. Ověřit oddělení produkce/stagingu, přístup a čerstvost.
