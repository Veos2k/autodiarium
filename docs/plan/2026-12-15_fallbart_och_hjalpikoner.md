# Plan: Öppet/stängt, stegstyrt fokus och textbantning (`?`-ikoner)

**Datum:** 2026-12-15 (beslut av användaren 2026-12-15)
**Syfte:** Anpassa hela Autodiarium för en liten skola så att varje roll bara ser det som behöver göras nu, att avklarade/sällananvända delar är ihopfällda, och att återkommande beskrivningstexter flyttas bakom `?`-ikoner (`_hjalp.html`) med högst en kort rad synlig där det behövs.

## Principer

1. **Fyra lägen för sektioner:**
   - *Alltid öppet:* Sidans primära arbetsyta (t.ex. `#att-gora` på Idag, handlingens metadata/fil, `#nu` på Begäran, `#uppgifter` i EHT, sökresultat).
   - *Stegstyrt:* Öppnar aktivt steg automatiskt och fäller ihop klara eller kommande steg (`Begäran`, `Beslut`, `Klagomål`, `EHT Elevärende`, `Styrdokument`/`IHP`, `#avsluta` på Ärende).
   - *Villkorligt öppet:* Ihopfällt som standard, öppet bara när något är aktivt/olöst (`#dag1-checklista`, `#huvudman-kort`, `#eht-inbjudan`, `#gallringsstopp-panel`, `#kommentarer`, `#uppgifter-lista`, tomma kort på `/huvudman`, `#arkivmyndighet`).
   - *Alltid ihopfällt:* Historik, loggar, konfiguration och ovanliga reservvägar (`#andringar`, `#handlingslogg`, `#lagg-till` filuppladdning, `#rundtur`, `#gjorda`, `#li-beslutade`, `#mina-historik`, `#ny-handelse`, `#sjalv-jav-ruta`).
2. **Tre-nivåers textregel:**
   - *Helt bakom `?`:* Allmänna förklaringar av hur sidan/funktionen fungerar.
   - *1 kort rad + `?`:* Inmatningsregler (sekretess/PII) och sällananvändare (`HUVUDMAN`, `REVISOR`, Personalingången).
   - *Alltid synlig:* Aktiva varningar, felmeddelanden och tvingande lagpåminnelser (gallringsstopp, förbehåll, försenat, makulerat).
3. **HTML- och tillgänglighetsregel:** Placera aldrig `<details class="hjalp">` inuti en `<summary>` (ogiltig HTML5-nästling).

## Status per etapp

| Etapp | Omfattning | Status |
|---|---|---|
| **Etapp 1** | `idag.html`, `handling.html`, `arende.html`, `begaran.html`, `beslut.html` | Klar |
| **Etapp 2** | `_klagomal.html`, `_klagomal_fragor.html`, `klagomal_sida.html`, `huvudman.html`, `huvudman_anmalan.html` | Klar |
| **Etapp 3** | `eht.html`, `eht_arende.html`, `tjanst.html`, `tjanst_lamna.html` | Klar |
| **Etapp 4** | `installningar.html`, `styrdokument.html`, `styrdokument_sida.html`, `ihp.html`, `gallring.html`, `kalendarium.html`, `inlamningar.html`, `mitt_konto.html`, `konsekvensbedomningar.html`, `revisor.html` | Klar |
| **Verifiering** | Full pytest-svit (`1850 passed`) + visuell och DOM-genomgång i headless Chrome över alla 6 roller + publika/personalingång (`37/37 OK`, desktop + mobil) | Klar |
