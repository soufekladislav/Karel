# Fresh Chat – první interní host pilot Karla (#12)

Navazuje na sdílený Fresh Chat connector a ověřovací protokol vyvíjený v Emě.
Pouze čtení konkrétního projektu, úkolů a lokálního GitHub metadata. Nejde o
hotové doménové write API, automatické mapování identity Fresh Key ani release.

## Staging nejprve
- Vytvořit samostatné staging prostředí dle #4 / EXON_STAGING_PILOT.
- Po záloze a ověření izolace použít stávající schema migration postup:
  nová tabulka fresh_chat_host_sessions; žádná změna historických dat.
- V centrálním Fresh Chatu založit oddělený host karel-stage pro skutečný HTTPS
  staging origin, nikoli produkční karel. Ověřit podporu hostů v nasazené verzi.
- V bezpečné staging .env: KAREL_FRESH_CHAT_ENABLED=true, KAREL_FRESH_CHAT_APP_CODE=karel-stage,
  KAREL_FRESH_CHAT_SECRET (vlastní náhodný URL-safe 40–128 znaků, nikdy do GitHubu),
  KAREL_FRESH_CHAT_USER_IDS (čárkami oddělená ID pilotních lokálních uživatelů).
  Bez těchto nastavení zůstává původní chat aktivní.
- Ve správném venv spustit python scripts/pair_fresh_chat.py a zadat jednorázový
  kód skrytým promptem. Pro pilot ověřit vazbu účtu v Superadminu Fresh Chatu podle
  existujícího Ema protokolu. Nikdy automaticky neslučovat uživatele jen podle e-mailu.
- Ověřit billing a účtování hosta v AI Engine / Fresh Chatu samostatně. Žádné
  nové kredity nebo produkční účtování tímto PR nezavádíme.

## Akceptace
1. Jediný centrální plovoucí chat při aktivním pilotu; původní historie je stále
   dostupná a dřívější schvalovací akce zachované, nové legacy AI dotazy zakázány.
2. Přihlášený pilot vybere projekt; centrální chat vrací správné úkoly a stav
   lokálního GitHub snímku. Nikdy nevydávat snapshot za nový GitHub audit.
3. Jiný projekt, jiný uživatel, neplatný bearer, změna role, expirace a logout
   nesmějí umožnit přístup. Klíče nejsou v HTML/JS ani JSON odpovědi.
4. Mobil a desktop, přihlášení a reálný callback; při problému deaktivovat pilot
   v .env a restartovat. Data starého chatu zůstávají.
5. Dokud pilot neprojde reálným testem, nepřepínat produkci. Zápisy přes Fresh Key,
   automatické identity a skutečné operace GitHub/Exon jsou samostatná navazující práce.

## Rozhraní
Browser POST /fresh-chat/bootstrap má původní same-origin ochranu.
Strojový POST /v1/chat/context je jediná výjimka, vyžaduje samostatný host bearer,
krátkodobou serverovou relaci uloženou jen jako hash a živé ACL.
Párování používá pevný centrální HTTPS origin a odmítá redirect.
