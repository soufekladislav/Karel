# Fresh Automation – automatizovaný provoz a koordinace zátěže · standard v1.0.0

**Schválený směr vlastníka 11. 12. 2026. Povinný standard pro návrh nových automatizací a postupnou revizi existujících. Dokumentace není potvrzením nasazení.**

Navazuje na [společnou architekturu Fresh](../../../../../FRESH-ARCHITECTURE.md) a [Fresh provozní manifest](../../fresh-operational-manifest/v1/README.md). Platí pro AI Engine, Fresh Chat, všechny virtuální pracovníky, Fresh Core, WordPress/WooCommerce a další registrované služby a servery. Cíl: samoobslužný provoz s ohledem na celkový výkon serveru, nikoli izolované cron úlohy v jednotlivých aplikacích.

## 1. Automatizace jako výchozí režim
- Každá opakovatelná provozní nebo doménová úloha má automatický trigger (událost, interval, termín, závislost), jasného vlastníka, pravidla a ověřitelný výsledek. Ruční příkaz slouží jen k jednorázovému bootstrapu, diagnostice nebo oprávněnému mimořádnému zásahu, ne k rutinní práci.
- Automatizace respektuje oprávnění, obchodní pravidla, rozpočet, časová okna a existující schvalovací kontrakt. Automatický provoz neznamená automatický produkční deploy ani neautorizované nevratné změny.
- Deterministické měření, synchronizace, plánování a zápisy nevyžadují AI. AI Engine použít pouze při skutečném požadavku na inteligentní zpracování; respektovat limity a evidovat náklady.
- Doménové operace provádí příslušná aplikace. Karel spravuje plán a incidenty; AI Engine agreguje provozní důkazy. Žádné univerzální přímé zápisy do cizích DB.

## 2. Jeden koordinovaný plán pro sdílený server
- Evidence všech plánovaných i událostních úloh včetně cronů, WP cronů, importů, feedů, e-mailů, záloh, synchronizací, testů a AI workerů. Registrace serveru a skutečného sdíleného limitu (např. účet LVE), aplikace, typu a vlastníka. Zahrnout i neřízené úlohy jako rezervaci/zátěž, nepředstírat jejich kontrolu.
- Všechny řízené úlohy podléhají společné vstupní kontrole kapacity (admission control) napříč aplikacemi na témže serveru/účtu. Per-app lock není globální limit. Globální atomická rezervace kapacity před startem, per-app a resource limity jako další vrstvy.
- Čas spuštění není příkaz ke startu procesu. V termínu se úloha stane způsobilou ve frontě; dispatcher spouští pouze při dostupném rozpočtu. Sto úloh splatných v 07:00 nesmí vytvořit sto procesů nebo souběžných requestů.
- Rozkládat běžné intervaly pomocí stabilního offsetu/jitteru podle serveru a identifikátoru úlohy. Zohlednit pracovní špičky a naplánované zálohy. Úlohy s přesným obchodním časem (publikace, termín apod.) mají deadline, rezervaci a prioritu, nikoli nekontrolovaný souběh.
- Startovní pilot EXON: jeden běžící náročný background job na sdílený účet, další paralelismus až po měření. Lehký monitoring má vlastní malou rezervu a omezenou dobu běhu. Nejde o zjištěný skutečný limit EXONu.
- Nezávislý lehký dispatcher/heartbeat (na EXONu například cron), který funguje i při nedostupnosti Karla. Karel je řídicí UI, ne podmínka běhu bezpečnostního monitoringu. Nepřidávat nový trvalý proces nebo službu bez důvodu; mechanismus koordinace musí být společný, atomický a otestovaný.

## 3. Registr úloh a pravidla fronty
Povinná logická metadata (názvy adaptovat na existující kontrakt):
- stabilní job_id, server/resource_pool_id, app, operation, trigger/schedule, timezone, next_due_at UTC, deadline, dependencies, priority, resource_class, odhad CPU/RAM/processes/IO/API, concurrency_key, max_runtime, retry_policy, idempotency_key, owner, authorization/policy, enabled/pause, missed_run_policy;
- skutečný průběh: due/queued/running/succeeded/failed/deferred/skipped/cancelled/unknown, důvod odkladu, attempt, lease/heartbeat, started/finished, exit/error kód, naměřené prostředky pokud dostupné, výsledek a correlation_id. UTC v datech, lokální čas v UI, definované chování při změně času DST.
- atomický claim/lease s expirací a bezpečným ověřením vlastnictví, timeout a obnovitelnost. Po nejasném výsledku nejprve ověřit stav před opakováním; neprovést podruhé odeslání e-mailu, platbu či zápis.
- Priorita: P0 zdraví a bezpečnost a nezbytné provozní kontroly; P1 časově citlivé/autorizované uživatelské operace; P2 běžné synchronizace a údržba; P3 hromadné importy, analýzy a testy. Priority doplnit férovostí, stárnutím čekajících úloh a deadline. Chránit interaktivní web/chat/DB rezervovanou kapacitou; nelimitovat jen CPU.
- Stejný sdílený zdroj (databáze, mailbox, feed, repo, storage) nepřepisovat současně; zámky a pořadí podle skutečné závislosti, ne pouze podle aplikace. Dlouhé práce dělit do dávek s checkpointem, backpressure a obnovou.
- Retry s omezením počtu pokusů, exponenciálním backoffem a jitterem; respektovat rate limits a Retry-After. Při výpadku nevypouštět všechny zmeškané běhy současně. Pro refresh sloučit opakované požadavky na aktuální stav; události vyžadující přesné zpracování evidovat trvale a nezahodit. Povinná pravidla catch-up a maximální stáří.

## 4. Adaptace na skutečný výkon serveru
- Sledovat CPU, PMEM/RAM, NPROC (procesy/vlákna podle skutečného limitu), EP, I/O, disk, DB a dostupnost služeb, fault/limit události, čekající úlohy a odezvu interaktivních služeb. U každé metriky zdroj, scope, čas, jednotku, skutečný dostupný limit; neznámý limit = unknown, nikoli nula nebo odhad vydávaný za fakt.
- Před zahájením kontrolovat čerstvost metrik a rezervované zdroje, během práce sledovat skutečnou zátěž. Prahy a rezervy konfigurovat per resource pool podle ověřených limitů, doporučené počáteční návrhy 70/85/95 % nejsou univerzální. Použít hysteresi a pozvolné obnovení.
- Při zátěži omezit počet paralelních jobů, odložit nekritické úlohy, zmenšit dávky; kritické služby chránit. Při neznámém či stale stavu konzervativní režim, nikoli nekontrolovaný start. Pokud nelze splnit deadline, zaznamenat incident a upozornit správce.
- Pozastavovat/ukončovat pouze vlastní registrované bezpečně přerušitelné joby s checkpointem. Žádný plošný kill procesů, automatický restart DB/Engine/Chat ani přepis cizího cronu. Restart služby pouze podle explicitně oprávněné, omezené a auditované akce.
- Po zotavení obnovovat postupně, nikoli hromadně. Rutinní monitoring musí zůstat lehký a nezávislý.

## 5. Karel – Servery a infrastruktura
- Jednotný přehled serverů, aplikací, registrovaných i zjištěných neřízených úloh, příštího termínu, fronty, čekání, aktuální/poslední zátěže, limitů, běhů, chyb a incidentů. Změny intervalů/priorit/pause v UI podle delegovaných serverových ACL, audit; správce jednoho serveru nemá přístup k jiným projektům.
- AI Engine agreguje časově označené redigované metriky a stav úloh podle Fresh provozního manifestu. Bez obsahu e-mailů/chatů, tajemství, raw env a neomezených logů. Agregace/omezená retence a rotace, nepřidávat velkou kopii dat.
- Incident deduplikovat, odlišovat zpoždění fronty, stale monitoring, chybu úlohy a výpadek aplikace. Upozorňovat na potřebu rozhodnutí nebo dlouhodobý problém, ne na každý úspěšný běh.

## 6. Migrace stávajícího provozu a akceptace
První prostředí EXON, bez změny hostingu. Inventarizovat existující cron/WordPress cron a ostatní spouštěče, včetně Adrenaline Race. Nejprve režim pozorování/simulace, poté řízená migrace jednoho jobu (existující sběr provozních dat AI Engine, následně GitHub sync); starý trigger vypnout až při ověření nového, bez dvojitého spuštění či přerušení kritické funkce. Zachovat provozní zálohu a rollback. Intervaly např. 10 min collector a 15 min GitHub sync jsou návrh SLA/konfigurace, ne povinný souběžný start.

Povinné testy před nasazením:
1. 100 úloh různých aplikací splatných v 07:00: žádný start nad společný kapacitní limit, férové postupné odbavení, doložené čekání a ochrana interaktivní rezervy.
2. Dvě instance dispatcheru a dva joby se stejným resource/idempotency klíčem: atomický claim, žádný duplicitní běh ani side effect.
3. Simulace zatížení CPU/RAM/NPROC/EP/I/O, chybějících nebo zastaralých metrik, dlouhého jobu a vyčerpaného limitu: adaptivní throttling, žádné plošné zabíjení, řízená obnova.
4. Výpadek Karla/Engine, restart workeru, expirovaný lease, API 429, nejasný výsledek, zmeškané běhy/DST: trvalá evidence, omezený retry, žádná catch-up lavina.
5. Oprávnění a izolace serverů, aplikací, projektů, tenantů; neautorizovaný restart/zápis odmítnut. Metriky bez tajemství.
6. Reálný EXON: alespoň dva automatické běhy bez zásahu, čerstvý centrální manifest a měřený souběh/zátěž při souběhu s webem; prokázat, že nedošlo ke zhoršení kritických služeb proti výchozím měřením. CI testy nejsou důkaz produkčního nasazení.

Implementační návaznost: Karel #31 (provozní smyčka), #8 (synchronizace), #4 (EXON), #17 (staging), AI-engine #16 (centrální manifest). Rozšiřovat stávající mechanismy, nebudovat samostatnou aplikační infrastrukturu jen pro tento standard.
