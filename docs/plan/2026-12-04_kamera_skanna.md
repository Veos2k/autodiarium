# Skanna handling direkt med kameran — 2026-12-04

Beslut av användaren 2026-12-04: överallt där användaren kan välja en fil att ladda upp (handlingar och bilder) ska det också gå att aktivera kameran och skanna ett dokument direkt i webbläsaren. Om personal tar ett vanligt foto med telefonens kamera-app och sedan laddar upp det synkas bilden i regel automatiskt till Google Foto eller Apple iCloud, vilket innebär en otillåten personuppgiftsöverföring / personuppgiftsincident enligt GDPR. Med direkt skanning i webbläsaren sparas bilden aldrig i telefonens bildbibliotek utan skickas direkt till diariet.

## Juridisk grund

- **Art. 5.1 f och art. 32 GDPR (integritet och konfidentialitet, inbyggt dataskydd art. 25):** Personuppgifter i skannade handlingar får inte läcka till privata molntjänster (Google Foto, iCloud) via mobilens kamerarulle. Direkt kamerafångst i webbläsarens arbetsminne (`getUserMedia` → `<canvas>` → `File` i `DataTransfer`) skriver aldrig till enhetens bildgalleri och rensar kameraström och minnesbuffert så fort dialogen stängs.
- **2 kap. 10–11 §§ TF & 3 § arkivlagen:** Skannade handlingar laddas upp som vanliga originalfiler (`image/jpeg` för en sida eller flersidig `application/pdf` vid flera sidor) genom de befintliga uppladdningsvägarna, så att original, PDF-kopia, OCR (`ocr.py`) och maskning fungerar oförändrat.

## Regler (KS1–KS5)

- **KS1 Alla dokument- och bilduppladdningar får knappen *Skanna med kamera* (`app.js`, `app.css`).**
  - Den globala filväljaren (`.filval` i `src/diarium/static/app.js`) lägger automatiskt till knappen **Skanna med kamera** (`button.filval-kamera[data-kamera-skanna]`) bredvid **Välj fil** / **Välj filer** för varje `<input type="file">` som tar emot dokument eller bilder (dvs. saknar `accept` eller tillåter `image/*`, `.jpg`, `.jpeg`, `.png` eller `.pdf`, och saknar `data-ingen-kamera="1"`).
  - Täcker samtliga 17 dokument- och bilduppladdningar (bl.a. `/skapa`, `/arenden/{id}`, `/lamna-in?val=fil`, `/lamna-in?val=elev|oro|olycka`, `/lamna-in?val=klagomal`, `/skapa` som huvudman, EHT-handlingar, klagomålsbilaga, mottagningsbevis, fullmakt, överklagande, dom, underskrivna styrdokument, delegationsbeslut och logotyp), samt även HTMX-inklistrade formulär via `htmx:afterSwap`.
  - Systemimporter som enbart tar emot CSV/Excel (`.csv`, `.xlsx`) eller krypterade backuper (`.gz`, `.tgz`, `.zip`, `.gpg`) får inte kameraknappen eftersom servern avvisar bilder/PDF där.
  - Klick på **Skanna med kamera** inuti `<label class="slapp">` får aldrig samtidigt öppna den vanliga filväljaren (`preventDefault` + `stopPropagation`).

- **KS2 Direkt kamerafångst i webbläsarens RAM — aldrig kamerarullen (`app.js`).**
  - Öppnar en modal `<dialog id="kamera-skanna">` med live-sökare (`<video autoplay playsinline muted>`) via `navigator.mediaDevices.getUserMedia` (aldrig `<input capture>` som kan spara i telefonens galleri).
  - Begär i första hand bakre kamera (`facingMode: { ideal: "environment" }`, hög upplösning för läsbar text) med fallback till `{ video: true }` och knapp **Byt kamera** (`environment` ↔ `user`).
  - Visar tydlig integritetstext i dialogen: *"Bilden sparas inte på telefonen eller i molnet — den skickas bara direkt till diariet."*
  - Stoppar alltid alla kameraspår (`track.stop()`), nollställer `video.srcObject` och tömmer fångade sidbuffertar ur minnet vid **Använd**, **Avbryt**, `Escape`, bakgrundsklick eller `pagehide`.
  - Vid saknat kamerastöd, ej HTTPS eller nekad behörighet visas ett tydligt svenskt felmeddelande i dialogen utan ohanterade JS-fel.

- **KS3 Flera sidor, rotation och ren klient-PDF utan externa beroenden (`app.js`).**
  - Användaren kan fota **en eller flera sidor** (upp till 20 sidor per skanning, i linje med `ocr.py`), se miniatyrer (`data:image/jpeg`, CSP-rent under `img-src 'self' data:` utan `blob:`-URL), rotera en sida 90° eller ta bort en suddig sida.
  - Upplösningen skalas varsamt till högst 2000 px på längsta sidan (JPEG kvalitet `0.85`) så texten blir skarp för OCR samtidigt som filstorleken hålls rimlig.
  - **En sida** → `skannat_ÅÅÅÅ-MM-DD_TTMMSS.jpg` (`image/jpeg`).
  - **Två eller fler sidor** (när fältet tar emot PDF) → kombineras i ren klient-JS (`byggPdfAvJpeg`) till en giltig flersidig PDF 1.4 (`skannat_ÅÅÅÅ-MM-DD_TTMMSS.pdf`, `application/pdf` med inbäddad `DCTDecode`-JPEG per sida), så att även enfilsfält (t.ex. delegationsbeslut, överklagande, styrdokument, fullmakt, EHT-handling) tar emot flersidiga pappershandlingar som en enda fil.
  - Fält som bara tar emot bilder (t.ex. `#varumarke_logga`) hålls till en sida (`image/jpeg`).

- **KS4 Sömlös inkoppling i alla befintliga uppladdningsflöden (`app.js`).**
  - Den skannade filen sätts på målets `<input type="file">` via `DataTransfer` och skickar både `input` och `change` (`bubbles: true`).
  - På `#skapa-filer` (med `#slapp` och `#skapa-fillista`) läggs skannade filer till befintlig fillista, triggar AI-förslag på huvudmannens klagomålssida och håller `.filval-namn` i synk även vid borttagning.
  - På övriga `multiple`-fält (`#anmal-filer`, `#klagomal-filer`) bevaras tidigare valda filer när en ny skannad fil läggs till; på enfilsfält ersätts föregående fil.

- **KS5 CSP, tillgänglighet och inga fasta AI-texter.**
  - Noll inline-JS och noll inline-CSS (all kod i `src/diarium/static/app.js`, all stil i `src/diarium/static/app.css` med temavariabler).
  - Ingen ändring av `CSP` krävs (`img-src 'self' data:` räcker, ingen WASM och inga externa CDN:er).
  - Ingen text i knappen eller dialogen nämner AI (uppfyller E3 på Personalingången).

## Dokumentläge med manuell perspektivbeskärning och efterbehandling (KS7–KS8, beslut av användaren 2026-12-04)

Webbläsare kan inte anropa Androids inbyggda Google ML Kit Document Scanner direkt (och inbyggda kameraappar riskerar att spara bilder i kamerarullen/molnet). Automatisk live-kantdetektering (tidigare KS6 i `c79a2c6`) togs bort efter verklig mobilkontroll av användaren 2026-12-04: utan ML-modell hittar Otsu/Sobel sällan kanterna på verkliga skrivbord och belastar mobilens CPU i onödan. Kvar finns de delar som fungerar snabbt och tillförlitligt i ren klient-JS (noll externa beroenden, noll WASM, noll live-polling i kameravyn, full CSP- och GDPR-efterlevnad):

- **KS6 Ingen live-kantdetektering i kameravyn (beslut av användaren 2026-12-04).**
  - Kameravyn kör noll bildanalys och noll `setInterval`-polling medan man siktar — bara en lätt statisk stödram (`.kamera-ram`), så batteri och CPU inte belastas.

- **KS7 Frivillig perspektivbeskärning med 4 hörnhandtag (`perspektivBeskar` i `app.js`).**
  - Efter **Fota sida** visas direkt en granskningsvy med den upprensade handlingen, med enknappsvalen **Använd bilden** / **Spara och fota fler** / **Fota om**, **Rotera 90°** och **Justera hörn** (4 dragbara hörnhandtag för både pekskärm och mus, med bekväm marginal från skärmkanten så Androids bakåtgest inte stör, + snabbknappen **Hela bilden**).
  - När användaren beskär rätar `perspektivBeskar` upp sneda pappersfoton till en rak rektangel med exakt projektiv 3×3-homografi (Heckberts slutna formel) och bilinjär pixelinterpolering.

- **KS8 Skanningsefterbehandling för rena dokument (`forbattraDokument` i `app.js`).**
  - **Dokument** (standard för alla dokumentfält): lokal belysningsnormalisering (morfologisk stängning som delar bort skuggor och gul inomhusbelysning mot lokal bakgrundskarta), ren vit bakgrund, tydlig mörk text, bevarade färger på bläck/stämplar och lätt oskarp mask för skarp OCR.
  - **Svartvit**: belysningsnormaliserad högkontrast-skanning med mjuk kantutjämning (aldrig taggig 1-bitars tröskling) för kvitton, anteckningar och svaga utskrifter.
  - **Original** (standard för logotypfältet `#varumarke_logga`): oförändrade färger.
  - Råbild och arbetsbuffert töms ur RAM så fort sidan sparas, fotas om eller dialogen stängs.

## Läget

| Steg | Status |
|---|---|
| Plan och Hindsight-initiativ (KS1–KS5) | klar (`f8fde26`, `v2026.12.04.2`) |
| Efterbehandling & perspektivbeskärning (KS7–KS8) | klar (`c79a2c6`, `v2026.12.04.3`) |
| Borttagen automatisk kantdetektering (KS6, beslut 2026-12-04) | klar vid release `v2026.12.04.4` |
| Full testsvit, commit, demo-deploy och release-tagg `v2026.12.04.4` | klar vid release `v2026.12.04.4` |
