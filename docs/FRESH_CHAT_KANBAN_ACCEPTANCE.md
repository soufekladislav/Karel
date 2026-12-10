# Fresh Chat a interaktivní GitHub Kanban (PR #26)

## Fresh Chat
1. V Karel /admin je stav jednotlivých konfiguračních proměnných. Žádné klíče se nevypisují.
2. APP_URL musí být přesně https://ai-coder.freshcrackers.cz (na stagingu jeho vlastní origin).
3. KAREL_FRESH_CHAT_APP_CODE=karel, KAREL_FRESH_CHAT_ENABLED=true.
4. KAREL_FRESH_CHAT_SECRET: samostatný dlouhý náhodný URL-safe klíč (např.
   python -c 'import secrets; print(secrets.token_urlsafe(48))' pouze na vlastním serveru).
5. FRESH_AI_ENGINE_API_KEY: existující samostatný provozní konektor Karla, nikoli
   klíč MCP diagnostiky ani interní servisní klíč Chatu. Ověřit aktivitu a kredity v Engine.
6. Restart Python aplikace po změně prostředí. Ve Fresh Chatu založit nový párovací kód pro
   přesný origin (platí 30 min). Vložit jej do Karel admin konzole. Karel bezpečně
   rozlišuje konfiguraci, expirovaný kód, odmítnutí konektoru a nedostupnost.
7. Ověřit, že Fresh Chat hlásí aktivní aplikaci a skutečně odpoví na dotaz v kontextu projektu.
   Nezaměňovat syntaktickou validitu konfigurace za ověření klíče.

## Kanban
- Čtecí token: GITHUB_READ_TOKEN (repozitory, Issues, Projects v2 read), GITHUB_ALLOWED_OWNERS.
- Zápis: GITHUB_PROJECTS_WRITE_ENABLED=true a samostatný GITHUB_PROJECTS_WRITE_TOKEN
  s oprávněním Projects write pro skutečného vlastníka boardu, a nezbytným read scope.
  Serverový token je dostupný jen superadminovi; neprivilegovaní uživatelé nemají přístup k zápisu.
- GitHub Projects v2 je zdroj stavu karty. Přesun neuzavírá/neotevírá Issue automaticky.
- Karta musí existovat v jednoznačném dostupném GitHub Projectu. Zápis mapuje vybraný
  sloupec na skutečnou existující single-select hodnotu pole Status/Stav, provádí live kontrolu
  projektu/repozitáře/Issue, mutation a následný readback. Neznámé nebo nejednoznačné stavy
  se nepřepisují. Přidání Issue do dalšího boardu zůstává přímo na GitHubu.
- Kliknutím rozbal detail; drag/drop na desktopu, výběr stavu pro mobil/klávesnici.
- Synchronizace načítá stránky Issues/PR/Milestones/Releases a Projects v2, včetně
  osobních boardů z vazeb Issues. Obnova z Kanbanu ručně a automaticky při otevření
  / nejvýše po pěti minutách v aktivní záložce; při otevřeném detailu se automatický
  reload odloží. Snímek je časově označený. Oprávnění, bezpečnostní limity
  (2000 issues včetně PR z REST endpointu, 1000 PR, 500 milestones/release,
  100 boardů, 2000 karet na board) a kapacita stávajícího DB sloupce zůstávají;
  překročení limitu se nesmí vydávat za kompletní import. Stávající codec odmítne
  příliš velký snímek bez přepsání posledního validního.
- Při akceptaci ověř skutečný přesun v GitHubu a opačný směr změny po synchronizaci.
  Automatické testy jsou s mock API, nejde o potvrzení produkčního připojení.
