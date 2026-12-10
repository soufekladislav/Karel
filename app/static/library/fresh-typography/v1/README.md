# Fresh Typography v1.0.0

Referenční zdroj: Fresh Chat `static/account.css`. Poppins 400/500/600/700/800, system-ui fallback. Základ 14 px, line-height 1.55, h1 clamp(23px,3vw,30px), h2 16 px, h3 15 px, navigace/tlačítka/label 13 px. Metadata 12 px (záměrně větší než minimum 10–11 px v Chatu, kvůli čitelnosti pracovních aplikací). Mobilní textové vstupy 16 px. Nadpis a hodnota integrace nesmí být zeslabeny obecným pravidlem pro metadata. Text musí být čitelný při 100% a 200% zoomu, ovládací prvky přístupné klávesnicí, bez ořezu textů na šířce 375 px. Dlouhé hodnoty zalamovat, tabulky/kanban případně posouvat.

`typography.css` obsahuje základní tokeny a adaptér stávajících selektorů Karla. Nepřenášet celý starý app.css do jiných aplikací. Nové komponenty mají používat tokeny; zachovat vlastní workflow a rozložení aplikace. Případná přejímka na reálném desktopu a mobilu je nutná.
