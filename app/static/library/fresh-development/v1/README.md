# Fresh Development Standard v1.0.0
Schváleno vlastníkem 15. 12. 2026, Issue #47.

## Základní pravidlo: jedna komponenta, jeden zdroj
Fresh Library je stavebnice pro všechny aplikace Fresh Crackers, nikoli katalog odkazů na různě upravené kopie. Stránka skládá komponenty obdobně jako shortcode/widget. Sdílený frontend může být Jinja makro, HTML/CSS/JS modul nebo webová komponenta; nezavádíme nový framework jen kvůli této zásadě.

## Povinný postup
Použij závazný krátký [prompt.txt](prompt.txt) při každém vývojovém zadání a při přejímce. Agent nejprve čte manifest, existující komponenty a schválené Issue; nesmí vytvářet paralelní řešení stejné funkce. Přednost má oprava kanonické komponenty před lokálním hotfixem. Hostitelská výjimka musí být výslovná, omezená, otestovaná, zaznamenaná s důvodem a plánem odstranění.

## Vrstvy a kontrakt
- Designové tokeny: font, barvy, typografie, mezery a základní vizuální pravidla; žádné duplicitní deklarace stejného rozhodnutí.
- Komponenta: verzovaný balíček s jedním zdrojem markup/JS/CSS, dokumentací API, parametry, přístupností a regresními testy.
- Hostitel: konfigurace, data, navigační cíle, lokální ACL, autorizovaný backend a mapování doménových dat na kontrakt komponenty. UI nesmí získat servisní token ani nahradit ověření zápisu.
- Stránka: složení komponent, nikoli jejich kopie. Globální komponenty se načítají právě jednou v základní šabloně.
- AI Engine: modely, routing a billing. Fresh Chat: společné chatové rozhraní. GitHub: jediná pravda vývoje a pracovních stavů.

## Verze, distribuce a ochrana provozu
Kanonický zdroj první etapy je Karel/app/static/library; katalog, prompt a manifest jsou verzované v GitHubu. Každý host používá explicitně připnutou ověřenou verzi distribučního artefaktu, nikoli kopii k ručnímu upravování nebo dynamické načítání náhodného HEAD. Výpadek Karla nesmí zastavit ostatní hosty. Změnu prováděj pouze v kanonickém zdroji, bump verze, build, SHA-256, regresní test, řízená aktualizace hostů. Neprohlašuj všechny hosty za aktualizované, dokud nepřejdou CI a provozní přejímkou. Rollback znamená návrat k poslední ověřené verzi, ne ztrátu dat.

## Pořadí zavádění
1. Tento standard, centrální katalog a kontrolovaný export.
2. Designové tokeny a typografie (odstranění opakovaných deklarací).
3. Dialog a Kanban; validace skutečných zápisů.
4. Navigace a shell, formuláře, hledání a filtry.
5. Karty, tabulky, oznámení, přílohy a účty.
6. Převzetí knihovny ostatními hosty, CI kontroly shody a postupná migrace.
Katalog výslovně odlišuje kanonický balíček, hostitelský adaptér, standard bez implementace a historický kód. Nepřepisuj funkční aplikaci plošně. Každou etapu ověř samostatně.

## Distribuční nástroje v první etapě
CI Karla sestavuje artefakt fresh-library (ZIP a manifest se SHA-256). Lokálně: python scripts/build-fresh-library.py. Host použije skript scripts/sync-fresh-library.py, povinně zadá očekávaný SHA-256 z ověřeného buildu a explicitní --component. Bez --apply pouze ověří/ukáže rozdíly; s --apply přenese jen vybrané balíčky a jejich závislosti do zadaného static/library. Referenční historické balíčky a hostitelské adaptéry se tímto automaticky nepřenášejí. Po instalaci host zapojí komponentu dle jejího kontraktu, spustí CI a přejímku. Není aktivován automatický produkční rollout mezi repozitáři.
