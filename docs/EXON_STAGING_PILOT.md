# Exon: první staging Karla (P0 #4, #17)

Toto je příprava pilotu, nikoli nasazený staging ani release automatizace. Provozní postup navazuje na [EXON_PRODUCTION_ACCEPTANCE.md](EXON_PRODUCTION_ACCEPTANCE.md).

1. V cPanelu zjistit skutečný produkční Passenger App Root a aktivní Python virtualenv. Spustit stávající `scripts/production_audit.py` pro redigovanou inventuru; ověřit zálohu a obnovu.
2. Vytvořit samostatnou HTTPS subdoménu (navržené jméno dev-karel.freshcrackers.cz), Python app a venv, prázdnou staging DB s vlastním uživatelem, storage a vlastní .env. Nepoužít produkční .env ani produkční DB. Pro testy používat syntetické údaje a vypnuté produkční automatizace.
3. Z ověřeného checkoutu této větve a ve venv s dependencies spustit:
   ```bash
   python scripts/exon_staging_preflight.py --production /SKUTECNY/PROD/APP_ROOT --staging /SKUTECNY/STAGING/APP_ROOT
   ```
   Výstup JSON obsahuje jen booleany; exit 1 blokuje další krok. Kontroluje oddělení cest, konfigurace DB, HTTPS originu, session secret a storage. Nespouští aplikaci, nic nezapisuje a neověřuje runtime DB, DNS ani oprávnění k DB. Pro produkci s nastavením mimo .env je potřeba doložit skutečnou efektivní konfiguraci zvlášť. Nejde o důkaz izolace.
4. Až po úspěšném preflightu a ruční kontrole izolace nasadit přesně určený otestovaný commit do stagingu podle provozního checklistu, nainstalovat requirements, řízeně provést případnou migraci, restartovat Passenger. Ověřit přihlášení, health, manifest, logy a skutečný build.
5. Teprve poté implementovat nasazovací adapter a akceptaci z UI Karla. Produkční nasazení vyžaduje samostatný souhlas a ověřitelný rollback.

V tomto kroku se nezavádí DeepSeek, Gemini, WordPress ani vzdálené shell příkazy z chatu.
