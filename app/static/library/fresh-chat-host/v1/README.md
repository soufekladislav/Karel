# Fresh Chat · standard připojení aplikací v1

Referenční implementace: Fresh Chat `chat_connector.py`, Ema `ema/fresh_integration.py`, Karel `app/services/fresh_chat_host.py`, `app/templates/_fresh_chat_drawer.html`. Centrální UI Fresh Chatu; neimplementovat další lokální AI chat, historii nebo samostatné směrování modelů.

## Smlouva
- V superadminu Fresh Chatu vytvořit registraci aplikace (app_code, přesný HTTPS origin) a jednorázový kód. Kód vložit do superadminu hostitelské aplikace. 30 min, jednorázové použití.
- Hostitel drží vlastní servisní secret a svůj existující provozní API konektor AI Engine. Serverové POST /v1/embed/pair na Fresh Chat používá Authorization: Bearer (host secret), X-Fresh-Engine-Key (provozní konektor); payload app_code, origin, pair_code. Nikdy nedávat klíče do browseru, logu ani manifestu. Pro staging samostatná registrace.
- Použít centrální /static/fresh-chat-connector.js, plovoucí drawer a kontext lokální aplikace. Hostitel chráněným bootstrapem založí krátkodobou session, volá POST /v1/embed/sessions, předá browseru jen omezený grant. Fresh Chat server volá /v1/chat/context na hostiteli s jeho servisním klíčem. Kontext musí vycházet z aktuálních lokálních ACL, nikoli z browserem dodaných údajů. Neukládat raw reference, kontrolovat revizi, expiraci, odvolat relaci při odhlášení či změně oprávnění.
- Zatížení modelu a účtování centrálně přes Engine, uživatel přichází z hostitele, bez ručního mapování účtů. Oddělit kontextové čtení od zápisů. Ema má oddělené work API s Engine servisním klíčem a vlastní ACL; Karel zatím pouze kontextové čtení. Neprohlašovat zápis za dostupný automaticky.
- Zobrazení: jediné plovoucí tlačítko, nastavitelná šířka desktop, celá obrazovka mobil, správný kontext aktivního projektu, bez duplicitní lokální implementace. Historická data nemazat.

## Diagnostika a akceptace
Stavy nenastaveno / neověřeno / spárováno / ověřená relace / chyba. Zobrazit rozbalitelnou konfiguraci bez hodnot klíčů a čas skutečné kontroly. Ověřit bootstrap, callback, aktivní projekt, izolaci cizího účtu, odebrání přístupu, skutečnou odpověď a správné účtování. Relace bez modelu není důkaz funkční AI odpovědi. Kód MCP není párovací kód. Zdroj z referenční aplikace převezmi s ohledem na framework a verzi protokolu, nikoli slepým kopírováním.
