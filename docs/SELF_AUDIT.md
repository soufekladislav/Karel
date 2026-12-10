# Provozní kontrola a funkční manifest Karla

## Rozhraní
- /manifest.json: stále pouze superadmin. Funkční inventář v kódu rozlišuje implemented, partial, planned, retired. Implementace není důkaz provozního ověření.
- scripts/self-audit.py: kontroluje dostupnost DB, přítomnost tabulek, připojené GitHub cache, stáří a neúplnost snímků a poslední důkazy integrací. Volba --probe kontroluje skutečné spojení s GitHubem a Fresh Chatem na jediném aktivním projektu s repozitářem soufekladislav/Karel, s primárním admin účtem. Žádné generování AI ani GitHub mutace; dočasná relace Chatu se ihned ruší.
- storage/self-audit.json: privátní atomický export, pouze stavové kódy, počty, časy a verze souborů (ne důkaz restartu Passenger). Bez klíčů, detailů projektů, logů a uživatelských dat.
- AI Engine scripts/collect-operations.py načítá tento soubor ze schváleného lokálního adresáře Karla. /diagnostics/mcp sekce operations (source=karel) a connections obsahují functional_manifest, včetně čerstvosti a zjištění.
- Engine při --apply ukládá privátní redigovaný přehled všech interních aplikací do .fresh-ops/health-summary.json. Karel čte jen tento pevný sourozenecký adresář na produkčním Exonu. Ve Fresh Chatu se provozní přehled poskytuje pouze superadminovi v projektu vlastního repozitáře Karla.
- Report starší než 30 minut je zastaralý. Kolektor označuje dílčí vzorky aplikací starší než 15 minut. Kontrola GitHub WRITE nikdy neprovádí umělou změnu, potvrzení zápisu vyžaduje reálnou úlohu.

## Nasazení
1. Nasadit oba PR (Karel a Engine) do odpovídajících aplikací a restartovat Passenger. Bez migrace DB.
2. V příslušném virtualenv spustit nejdřív Karel scripts/self-audit.py --probe.
3. Poté Engine scripts/collect-operations.py --config ops-collect.json --apply.
4. V Karla /admin rozbalit Pravidelná kontrola. V MCP Engine načíst operations se source=karel a ověřit functional_manifest a čas. Prověřit také přehled aplikací v Karlovi.
5. Na Exonu nastavit pravidelný cron (doporučeno 10 minut Karel, 10 minut Engine s časovým posunem; použít flock a skutečné cesty k virtualenv). Neinstaluje se sám. Bez funkčního cronu se přehled označí jako zastaralý.
6. Ověřit konkrétní kontrolní nález a po ruční opravě znovu provést oba běhy. Pro úplnou funkční přejímku navázat testy Playwright a release evidence.

## Další etapa
Karel z nálezů připraví návrhy dalšího kroku. Automatické vytvoření nebo aktualizace Issues s deduplikací, fronta Codex, staging/QA a schválené vydání zatím nejsou implementovány. Žádné automatické zásahy do produkce. Nevyužívat dočasný MCP support klíč pro cron nebo serverový přenos.
