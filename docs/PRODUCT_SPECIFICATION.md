# Karel – produktová specifikace v2.0
**Rozhodnutí vlastníka 15. 12. 2026. Aktuální závazný produktový směr.** Nahrazuje specifikaci z 18. 11.; stav implementace je oddělený od cíle. [Realizační plán](IMPLEMENTATION_PLAN.md) · [Architektura](ARCHITECTURE_AND_SYNCHRONIZATION.md) · [Epic #1](https://github.com/soufekladislav/Karel/issues/1).

## Poslání a zákazník
Karel je AI manažerský průvodce digitálním produktem. Pomáhá člověku s nápadem, který nemusí znát programování, GitHub ani správu serveru, proměnit obchodní záměr ve funkční, otestovanou a dlouhodobě udržovanou aplikaci. Prvním zákazníkem je Fresh Crackers a pilotním projektem Karel sám. Komunikace primárně česky, architektura počítá s jazykem uživatele. Uživatel vlastní produkt, rozhoduje o cílech, prioritách, rozpočtu a přejímce; Karel udržuje kontinuitu, připravuje a koordinuje práci, hlídá důslednost. Není IDE, programátor ani nový AI motor.

## Cílový manažerský proces
1. Pochopit projekt: vedený dialog, uživatelé, problém, účel, výsledný produkt, obchodní cíl, funkce, omezení, nejasnosti a kritéria úspěchu. Nejprve dohoda o produktu, ne technické formuláře.
2. Připravit projekt: existující repo načíst a auditovat, nové bezpečně založit/připojit; vyjasnit architekturu, UX, integrace, data, oprávnění, Fresh Library a rozsah. Schválit dokumentaci.
3. Naplánovat realizaci: etapy, funkční výstupy, závislosti, priority, odpovědnosti, odhady a akceptace. Z plánu připravit malé jednoznačné Issues, žádné duplicity. Rozlišit skutečný stav od cíle, neschválený návrh od závazku.
4. Řídit vývoj: zadat schválenou práci člověku či AI exekutoru (Codex nebo jiný adaptér); předat přesný kontext, zdrojový SHA, standardy a kritéria. Kontrolovat rozsah, změny, PR, závislosti a blokace. Nové požadavky posoudit proti schválenému cíli; při změně rozsahu aktualizovat stejnou dokumentaci po souhlasu.
5. Řídit testování: automatické testy, ověřený build, izolovaný staging, testovací scénář v jazyce uživatele, přejímka a návrat k opravě. Bez ověření nelze vykazovat hotovo.
6. Řídit nasazení: explicitní souhlas s konkrétním buildem, záloha, migrace podle potřeby, release, kontrola skutečného SHA/health a rollback.
7. Řídit provoz a rozvoj: monitoring, incidenty bez duplicit, náklady, bezpečnost a návrhy další práce.

## Paměť a dokumentace
Pro připojený GitHub projekt jsou schválené produktové zadání, realizační plán, architektura, rozhodnutí, standardy, kód, Issues a jejich stavy v GitHubu. Používat existující dokumenty, ne mechanicky zakládat osm kopií. Rozpracované návrhy před připojením nebo schválením mohou být v Karlovi; po publikaci je autoritativní potvrzená revize GitHubu. Lokální údaje nesmějí tichým přepsáním převážit nad GitHubem. Dokumenty musí být úplné dle potřeby; krátká projektová karta není kompletní specifikace. Kontext vybírat podle úkolu, s odkazy a SHA, chybějící údaje označit; neztratit rozhodnutí zkrácením promptu. U nového projektu bez repozitáře zachovat schválený lokální základ až do řízeného přenosu.

## Rozdělení práce a zdroje
Fresh Chat je jediná společná komunikace, AI Engine jediná AI inteligence a billing, Fresh Key identity/vazby, Fresh Library závazné komponenty a vývojový standard. Karel vlastní doménové řízení, autorizaci operací, návrhy, audit a běhové důkazy. GitHub Issues a štítky karel:status:* jsou jediný pracovní stav; žádné GitHub Projects ani duplicitní lokální Tasks pro repozitář. Uživatel, lidé i AI pracují nad stejným zdrojem. Přímý zápis a synchronizaci ověřovat. Samostatné uživatelské autorizace a bezpečné scope jsou nutné před komercializací, nikoli náhrada interního pilotu.

## UX a autonomie
Přehled (cíl, etapa, blokace, další krok); Zadání (schválené dokumenty a rozhodnutí); Vývoj (plán, Issues, Kanban); Testování a nasazení; Provoz. Fresh Chat napříč, knihovna společná. Technické detaily na vyžádání, žádné nové samostatné obrazovky bez funkční potřeby. Karel samostatně vyřeší běžná rozhodnutí v odsouhlasených pravidlech, zásadní dopady, náklady a změny rozsahu konzultuje. Schválení má konkrétní scope; nevyžadovat duplicitní potvrzení téže operace, neobcházet ACL. Produkce vždy samostatný souhlas a ověřený rollback. Uživateli nezastírat blokace, náklady ani nefunkční integrace.

## Přejímka prvního manažerského MVP
Na vlastním projektu Karla: uživatel v češtině vysvětlí produkt, Karel vytvoří nebo převezme úplné zadání, předloží rozdílový návrh, po souhlasu uloží a ověří autoritativní dokumentaci, sestaví funkční plán a navázané Issues s akceptací/závislostmi, umí určit jediný další vhodný úkol, odhalit rozpor, změnu cíle i blokaci. Jiný chat nebo vývojář pracuje nad týmž zadáním. Uživatel nemusí nic ručně přepisovat. Ověřit i neúspěšný zápis, konflikt, chybějící oprávnění a obnovu. **Teprve potom automatizovat předání Codexu a celý testovací/release cyklus.** Do té doby může implementaci dělat současný vývojový nástroj. WordPress je pozdější specializovaný adaptér, ne paralelní P0 produkt. Průběžná stabilizace existujících funkcí a bezpečnost jsou výjimkou z odkladu.

## Ekonomika a měření
Měřit čas majitele na operativu, opakované požadavky, skutečné náklady AI z Engine, náklady realizace a provozu, počet neúspěšných přejímek, dobu k výsledku. Žádné smyšlené odhady nebo termíny; rozpočet, čas a pokusy omezit před spuštěním exekuce. Produkční funkce potvrzovat důkazem, ne PR/CI.

Historické znění: [revize 18. 11. v GitHubu](https://github.com/soufekladislav/Karel/blob/fbcd3cfd3cb6d44072e2b8f73e810f455610b788/docs/PRODUCT_SPECIFICATION.md).
