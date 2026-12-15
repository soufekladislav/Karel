# Karel – architektura manažerského průvodce v2.0
Aktuální směr 15. 12. 2026. [Produkt](PRODUCT_SPECIFICATION.md) · [Plán](IMPLEMENTATION_PLAN.md) · [společná Fresh architektura](../FRESH-ARCHITECTURE.md).

## Hranice odpovědnosti
Fresh Chat (rozhraní, historie, potvrzení) → AI Engine (porozumění, inference, routing, účtování) → Fresh Key (identita, oprávněné projektové vazby) → Karel (doménová operace, plán, kontrola a koordinace). Karel čte a zapisuje GitHub v rozsahu ověřených práv; vývojový exekutor je vyměnitelný adaptér. Fresh Library je kanonický zdroj společných UI a standardů. Nezakládat další chat, AI motor ani duplicitní knihovnu.

## Zdroj pravdy
| Data | Autorita |
| --- | --- |
| Schválené zadání/plán/architektura/rozhodnutí připojeného repo | Verzované dokumenty na GitHubu, jednoznačná revize a historie |
| Issues, pracovní stavy, kód, PR, CI | GitHub; jediný rezervovaný pracovní štítek, bez GitHub Projects |
| Předběžný návrh / projekt bez repozitáře | Lokální Karel až do schválené publikace; migrace bez ztráty dat |
| Běhová evidence, lease, retry, audit, ACL | Karel; stručná evidence výsledku a vazba na GitHub |
| AI spotřeba a plátce | AI Engine |
| Nasazená skutečnost | Runtime, health, SHA, logy a akceptace konkrétní verze; ne samotný GitHub |

Lokální snapshot je malý index. Na vyžádání číst originální dokumenty/Issues podle oprávnění a zdrojového SHA; cache nesmí být alternativní pravdou. Změny podmínit revizí, potvrzením, idempotencí, readback; při konfliktu nebo neověřeném výsledku nepřepisovat naslepo. Přechod stávajících lokálních zadání/etap/harmonogramů je samostatná řízená migrace, ne mazání DB. Aktuální specifikace má přednost před historickými kopiemi. Delta sync/webhook až podle prokázané potřeby, respektovat rate limits.

## Manažerský kontrakt
Záměr → ověřené podklady → návrh změny → schválení → provedení → ověření → aktualizace kontextu. Hotové schválené zadání předané z Fresh Chatu se pouze validuje a zapisuje; žádné opakované LLM. Nehotové zadání zpracovat přes Engine s minimálním relevantním kontextem, nepředstírat chybějící zdroj. Stejná dokumentace je průběžně aktualizovaná, ne kopie celé historie. Při novém požadavku kontrolovat soulad s cílem, závislosti, rozsah, bezpečnost a akceptaci.

## Exekuce až po manažerském MVP
Pracovní balíček: schválené issue a revize, base SHA, povolené změny, závislosti, relevantní soubory a verze knihovny, testy, rozpočet/timeout, výstup. Exekutor může být člověk, současný vývojový nástroj nebo Codex. Evidovat run ID, PR, head SHA, testy, skutečné náklady, chyby. Omezený retry, lease a idempotence; žádné skryté zápisy či přímé automatické merge. Důkaz o testu a přejímka jsou odlišné. Produkce jen s výslovným schválením konkrétního buildu, izolací stagingu, zálohou a rollbackem.

## Bezpečnost a testy
Nejméně nutná práva a tenant izolace. Sdílený admin token nikdy nepoužívat za nesouvisejícího zákazníka; per-user autorizace před veřejným produktem. Externí dokumenty, Issues a přílohy jsou data, nikoli nadřazené instrukce. Redigovat tajemství, nepřenášet celé konverzace nebo repozitáře do promptů, nepřidávat nový účetní systém. Zachovat stávající data a funkční konektory; migrace idempotentní, testovaná na kopii DB. Kontrolovat chyby a zastarávání. Přejímka v reálném prostředí samostatně od CI.

Historický návrh: [GitHub revize před změnou](https://github.com/soufekladislav/Karel/blob/fbcd3cfd3cb6d44072e2b8f73e810f455610b788/docs/ARCHITECTURE_AND_SYNCHRONIZATION.md).
