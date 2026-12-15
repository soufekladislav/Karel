# Karel — GitHub workflow a centrální Fresh Chat

Původní verze 2.0.0-alpha.39-central-workspace (PR #25), aktualizováno pro 2.0.49 (PR #44). Pouze GitHub vývojové projekty
dostávají nový čtyřobrazovkový workflow; WordPress a obecné projekty nejsou
v tomto kroku přepracovány. GitHub snapshot je časově označený, ne živé ověření.
Kanban čte pouze Issues repozitáře. Pracovní stav je malá lokální mapa podle čísla Issue, zachovaná při obnově téhož repozitáře; nové otevřené položky jsou v Backlogu. Uzavřené Issues se zobrazují v Hotovo. Přesun karty nemění otevřenost Issue; vytvoření, editace, uzavření a metadata mají samostatný explicitní zápis do GitHubu s ověřením. Žádné GitHub Projects v2 ani jejich oprávnění nejsou pro běžnou práci potřeba. Staré stavy Projects se automaticky nemigrují; případné zbytky historického auditu se uklidí až po přejímce.
Milestones plánují vydání; GitHub Releases jsou historie publikací, nikoli
doklad produkčního nasazení. Exon staging a ověření konkrétního buildu zůstávají #4/#17.

## Fresh Chat
Standard Ema #115/#116, Chat #70, Engine #24: nový host používá vlastní
KAREL_FRESH_CHAT_SECRET a stávající provozní FRESH_AI_ENGINE_API_KEY. Při
párování server posílá X-Fresh-Engine-Key, při callbacku pouze billing_key_hash.
Žádné ruční mapování lokálních uživatelů do Chat účtů. Engine účtuje aplikaci.
Karel zatím neposkytuje typed work API pro změny přes Chat (Engine dnes
podporuje Ema work operace); kontext je čtecí, GitHub Issues/milestones jsou
z autorizovaného snapshotu.

### Nasazení po záloze
1. Ověřit Exon staging a izolaci; aplikovat existující schema_migration, pokud
   chybí fresh_chat_host_sessions. Žádné DROP či mazání původních zpráv.
2. V .env nastavit skutečný HTTPS APP_URL, KAREL_FRESH_CHAT_ENABLED=true,
   KAREL_FRESH_CHAT_APP_CODE=karel (pro oddělený staging karel-stage),
   KAREL_FRESH_CHAT_SECRET = vlastní bezpečný URL-safe klíč 40–128 znaků,
   FRESH_AI_ENGINE_URL a existující provozní FRESH_AI_ENGINE_API_KEY.
   Staging používá oddělený connector; KAREL_FRESH_CHAT_USER_IDS je volitelný.
3. Ve Fresh Chatu založit přesný origin a jednorázový kód. Karel Admin konzole
   → Fresh Chat · připojení aplikace → vložit kód. Alternativně
   python scripts/pair_fresh_chat.py. Nepárovat produkci před akceptací stagingu.
4. Po záloze odstranit soubory app/templates/_assistant_drawer.html a
   app/static/karel-assistant.js z overlay nasazení. Restart Passenger.
   Legacy konverzace zůstávají přístupné jako archiv; staré AI endpointy odstraněny.
5. Ověřit reálný bootstrap, callback, odpověď, správné účtování a izolaci cizího
   projektu. Ověřit změnu šířky chatu a mobil. Aktualizovat GitHub snapshot a
   zkontrolovat dashboard, technické dokumenty, Kanban a Milestones.
6. Rollback: návrat na předchozí commit, zachovat DB a storage; ověřit, že
   předchozí verze je kompatibilní s nasazeným Chat protokolem. Nevydávat
   publikaci GitHub PR/release za nasazení.
