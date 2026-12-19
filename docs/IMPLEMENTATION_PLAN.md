# Karel – realizační plán v2.0 (15. 12. 2026)
Aktuální schválený směr: [produktová specifikace](PRODUCT_SPECIFICATION.md). Tento dokument je referenční plán schopností, ne kopie stavů Kanbanu. Živé stavy, odpovědnosti a práce jsou v jednotlivých Issues. Sedm manažerských schopností je nadřazený produktový proces; neměnit automaticky existující lokální sedmistupňové záznamy zákazníků.

## Priorita M0–M2: manažerský průvodce jako první ucelený MVP
| Milník | Výsledek a akceptace | Issues |
| --- | --- | --- |
| M0 – stabilní základ | Funkční knihovna, existující Kanban, synchronizace v obou směrech, bezpečný import, přístupová a produkční diagnostika. Nepřestavovat UX plošně. | #20, #6, #9, #47, #5 |
| M1 – pochopení a příprava projektu | Vedený dialog česky pro nový i existující projekt; kompletní schválené zadání, architektura, zdroje, rozhodnutí a nejistoty. Fresh Chat předá hotový obsah bez druhého AI zpracování; při potřebě analýzy jen relevantní data přes Engine. Po schválení verzovaná dokumentace v GitHubu s ověřeným zápisem/PR a čtením. | #40, #15 |
| M2 – plán a zadání práce | Z jednoho potvrzeného cíle Karel připraví 3–7 funkčních etap s výstupem, závislostmi, akceptací, odhady jen s podklady, navázané malé Issues. Jeden schválený další úkol, detekce duplicit a blokací, změnové řízení. Uživatel v jiném chatu vidí stejný stav. | #12, #9, #8, #40, #15 |
| M3 – řízení realizace | Nejprve předání člověku/současnému nástroji, poté vyměnitelný Codex adaptér; přesné Issue, kontext, SHA, standardy, rozpočet a výsledek PR/test. Závisí na přejímce M1–M2. | #10, #17 |
| M4 – řízené testování a nasazení | Izolované Exon staging, konkrétní build, CI, uživatelská přejímka, schválené produkční nasazení, backup/rollback/health. Pilot jen Karel, další hosté až po úspěchu. | #4, #17 |
| M5 – provoz a rozvoj | Deduplikované incidenty, ověřené opravy, náklady, monitoring, bezpečnost a změnový plán. | #31 |
| M6 – rozšíření produktu | Samostatná GitHub autorizace zákazníků (#17), WordPress (#16, #19), správa dat (#18), rozšíření sdílených standardů (#38, #47, #49); běžné opravy bezpečnosti/funkčních regresí průběžně. | #17, #16, #19, #18, #38, #47, #49 |

## První realizační sekvence
1. Přejmout stávající GitHub a Fresh Library (#20, #47) a vyřešit blokující regresi knihovny; #5 bezpečnost průběžně bez ničivých zásahů.
2. #40 – nejbližší vývojový úkol: skutečná autorizovaná operace Fresh Chat → Karel → autoritativní zadání GitHub, zachování úplného obsahu, revize, readback, chybové scénáře. Pokud už je obsah schválen, 0 dalších AI volání.
3. #15 – manažerský vstup a kontinuita, nový projekt i převzetí existujícího. Bez duplicity formulářů a chatů.
4. #12 + #9 – výstup plánu, zadání a ověřené publikace malých Issues, závislosti, akceptační scénář, změnová kontrola. #8 případné nutné delta/cache opravy; neřešit GitHub Projects (#7 vyřazen).
5. Akceptovat M1–M2 na skutečném Karlovi: nové zadání, navržený plán, schválený zápis, jeden úkol připraven k realizaci, změna z GitHubu viditelná v Karlovi, bez opakované analýzy celé historie.
6. Po přejímce M1–M2 zprovoznit #10/#17 a #4. Lze nejprve použít ručně připravený commit; nečekat na vlastní coding worker, nevyvíjet ho před přejímkou manažerského MVP.

## Závazné pracovní brány
Backlog → K realizaci (konkrétní schválený scope) → Ve vývoji (skutečně zahájeno) → K testování (ověřené výsledky/PR, scénář) → K nasazení (uživatel schválil konkrétní build) → Hotovo (ověřený výsledek, případně uzavření Issue). Status podle GitHub labels. Zastřešující Epic není realizační job. Chybný nebo neověřený zápis neprohlašovat za dokončení. Nedokončené závislosti nezadávat vývojáři jako ready, pokud nejsou vyřešeny. Odložená práce zůstává Backlog; zrušené zadání zavřít jako not_planned, nikoli hotové.

## Termíny a kapacita
Jedna hlavní realizační větev práce a krátké samostatné přejímky; bez potvrzené kapacity nejsou stanovena nová data. Nezaměňovat tento plán za existující lokální harmonogram nebo ověřenou produkci. Staré kalendářní odhady jsou historické. Po schválení konkrétní kapacity lze datum a odhad doplnit do živého plánu; nevytvářet další paralelní harmonogram.

## Definition of Done
Doložený uživatelský výsledek, verze dokumentů a kódu, GitHub Issue/PR, automatické testy, reálný akceptační scénář, zaznamenaná přejímka, produkční důkaz pokud je součástí rozsahu. Žádná duplicita sdílených komponent. Změnu architektury a rozsahu aktualizovat v dokumentaci. 

### Interní pilot M3 dne 19. 12. 2026 (schválen vlastníkem)
Zrychlený pilot #10/#17 nezávisle na dokončení chatové přejímky. Začít jedním až dvěma malými Issues. Schválené zadání → kontrola Karlem → programování → kontrola a nejvýše jedna oprava → izolované automatické testy → návrh PR a ověřený přesun do testing. Při chybě viditelná historie, žádný neověřený posun. Běžnému uživateli nezobrazovat náklady; centralizovaný přehled pro superadmin. Přímé produkční nasazení až po schválení konkrétního buildu, ruční ověření po nasazení; staging volitelný podle projektu. Integrace Harness a rozšíření na ostatní repo až po první reálné přejímce.
