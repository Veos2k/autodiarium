# Omhändertagande av föremål i Personalingången — 2026-12-06

Beslut av användaren 2026-12-06: lägg till en ren, minimalistisk (*less is more*) och 100 % laguppfyllande väg i **Personalingången** (`/lamna-in`, bakom Porten) för dokumentation av **omhändertagna föremål** (t.ex. vapes, snus, mobiltelefoner m.m.) med lokalt AI-stöd som hjälper till att välja rätt laglig grund och renskriva både neutral rubrik och saklig rapporttext.

## Juridisk grund (kontrollerad ordagrant i `docs/lagkallor/skollag.txt`)

- **5 kap. 22 § skollagen:** Personal får från en elev omhänderta föremål som används på ett sätt som är *störande för utbildningen*, *kränkande för elever eller personal* eller *kan utgöra en fara för säkerheten i utbildningen*. Annan personal än rektor/lärare/handledare lämnar föremålet utan onödigt dröjsmål till rektor eller lärare för prövning enligt 23 §.
- **5 kap. 23 § 1 st. skollagen:** Återlämnas till eleven senast vid skoldagens slut. Vid upprepade tillfällen eller särskild anledning p.g.a. föremålets beskaffenhet (t.ex. nikotin/vape/snus hos minderårig) behöver det inte återlämnas förrän elevens vårdnadshavare informerats — dock **aldrig längre än t.o.m. fjärde dagen** efter verkställandet.
- **5 kap. 23 § 2 st. skollagen:** Kan föremålet antas bli förverkat enligt 36 kap. brottsbalken, 6 § narkotikastrafflagen eller 18 kap. 12 § vapenlagen (t.ex. misstänkt narkotikaklassad THC-vape, kniv eller vapen), ska rektorn eller den rektorn bestämt **skyndsamt anmäla omhändertagandet till Polismyndigheten**.
- **5 kap. 24 § skollagen:** Åtgärden ska **dokumenteras skriftligt av den som har genomfört åtgärden**, om föremålet inte har återlämnats efter lektionens slut.
- **2 kap. 10–11 §§ TF & 23 kap. 2 § 2 st. OSL:** Skriftlig dokumentation från personal i tjänst är en upprättad allmän handling (`UPPRATTAD`, `kanal = 'PERSONALPORTAL'`) i ärende om tillrättaförande av elev (`OSL 23:2 st. 2`, rakt skaderekvisit; neutral rubrik utan elevnamn enligt 5 kap. 2 § OSL).

## Regler (OF1–OF5)

- **OF1 Kort i Personalingången bakom Porten (`lamna_in.html`, `inlamning_rutter.py`, `foremal.py`).**
  - Under *Registrera uppgifter* (`#li-lamna`) visas kortet **Omhändertaget föremål** (`#li-val-foremal`, `href="/lamna-in?val=foremal"`).
  - Kräver att `lamna_in` är påslagen (annars `404`) och aktiv Porten-session (`GET` → Porten med `val=foremal`, `POST /lamna-in/foremal` och `POST /lamna-in/foremal/forslag` → `403` utan Porten).
  - Personalens verifierade namn och e-postadress tas alltid ur Porten-sessionen (`eht.anmal_namn(conn, s["epost"])`).

- **OF2 Minimalistiskt ensidesformulär (*less is more*) som täcker 100 % av 5 kap. 22–24 §§ (`lamna_in_foremal.html`, `app.js`, `app.css`).**
  - Kort 1-radsupplysning högst upp med diskret `?`-hjälp för lagtexten (inget informationsöverflöd).
  - Fält på en enda sida:
    1. **Vilken elev? \*** — kompakt elevval mot befintliga `GET /lamna-in/anmal/personer` (döljer `skydd = 1`) eller fritextnamn om eleven saknas i registret (`elev_namn`).
    2. **Vad omhändertogs och vad hände? \*** — 1-klickschips (`Vape`, `Snus`, `Mobiltelefon`, `Annat`) + ett textfält `beskrivning` (10–2000 tecken) + AI-knapp **Förbered dokumentation (AI)** i `[data-anmal-granska-del]`.
    3. **Grund (5 kap. 22 §) \*** — 3 kompakta valchips: `STORANDE` (*Störande för utbildningen*), `KRANKANDE` (*Kränkande*), `FARA` (*Fara för säkerheten*).
    4. **Hantering och återlämnande (5 kap. 23 §) \*** — 3 kompakta valchips: `SKOLDAGENS_SLUT` (*Skoldagens slut*), `VARDNADSHAVARE` (*Efter vårdnadshavarkontakt, max 4 dagar*), `POLIS` (*Misstänkt olagligt/farligt — rektor prövar polisanmälan*).
    5. **Vårdnadshavare informerad** (en kryssruta) + hopfälld `<details>` *Mer (frivilligt): tidpunkt och bifogad bild* (standard: i dag, högst 3 filer).

- **OF3 Lokal AI för både förhandsförslag och snygg rapportering (`formulera.py`, `foremal.py`, `app.js`).**
  - Ny funktion `formulera.foremal_utkast(beskrivning, foremal="", klass="", elev_namn="")`:
    - Deterministiska lagkontroller först: flaggar direkt misstänkt förverkande/polisanmälan (narkotika/THC/cannabis/kniv/vapen → rekommenderar `POLIS` + 5 kap. 23 § 2 st.) och påminner lugnt vid vape/snus om att föremålet inte får kastas utan återlämnas efter vårdnadshavarkontakt senast dag 4 (samt orosanmälan vid misstanke om att barn far illa).
    - Lokal LLM föreslår: `grund` (`STORANDE`/`KRANKANDE`/`FARA`), `aterlamnande` (`SKOLDAGENS_SLUT`/`VARDNADSHAVARE`/`POLIS`), neutral PII-fri `rubrik` (högst 80 tecken, validerad med `validate_beskrivning` och strikt rensad från elevnamn), och sakligt renskriven `text` (body på god svenska utan värdeord, alla fakta bevarade).
  - `POST /lamna-in/foremal/forslag` (bakom Porten, max 30/timme/adress → `429`): returnerar JSON-förslaget till formuläret så användaren med ett klick kan applicera både text, föreslagen grund och föreslaget återlämnande (och spärras vid redigering enligt PT7).
  - Vid `POST /lamna-in/foremal` används godkänd AI-rubrik/text eller körs `foremal_utkast()` automatiskt (med kort timeout och trygg deterministisk fallback) så att både ärenderubrik, handlingsbeskrivning och PDF-dokumentets redogörelse alltid blir prydliga och laguppfyllande — samtidigt som personalens egna ord alltid bevaras i PDF:en om texten omformulerats.

- **OF4 Diarium, sekretess, tidsmål och uppgifter (`service.py`, `foremal.py`).**
  - Ny ärendetyp `"OMHANDERTAGANDE": "Omhändertaget föremål"` i `service.ARENDE_TYPER` (ej i `ELEVARENDE_TYPER` — sköts av rektor/registrator, rektor kan bjuda in EHT vid behov).
  - Handlingen sparas som `UPPRATTAD` (`kanal = 'PERSONALPORTAL'`, `process_kod = '3.1'`, `upprattad_av = "<Namn> (<epost>)"`, `sekretess_lagrum = ["OSL 23:2 st.2"]`, `granskad_av = NULL`). Eventuella bilagor kopplas till samma ärende med neutral beskrivning (`"Fil bifogad till omhändertagande av föremål"`).
  - Rektorn (`rektor_id`) tilldelas ärendet och får automatiska lagstadgade uppgifter i `arende_uppgift`:
    - `POLIS`: *"Pröva skyndsam anmälan till Polismyndigheten (5 kap. 23 § 2 st. skollagen)"* (tidsmål i dag) + notis `foremal_polis` till alla aktiva `BESLUTSFATTARE`.
    - `VARDNADSHAVARE`: *"Informera vårdnadshavare om omhändertaget föremål (5 kap. 23 § skollagen)"* (om inte redan gjort, +1 arbetsdag) + *"Återlämna omhändertaget föremål och dokumentera återlämnandet (senast dag 4, 5 kap. 23–24 §§ skollagen)"* (tidsmål `datum + 4 kalenderdagar`).
    - `SKOLDAGENS_SLUT`: *"Återlämna omhändertaget föremål vid skoldagens slut (5 kap. 23–24 §§ skollagen)"* (tidsmål i dag).
  - Noll PII i rubrik, `handling.beskrivning` och `audit_logg`. Notis `foremal_nytt` till aktiva `ADMIN` och `BESLUTSFATTARE`. Kvittosida med `#foremal-nr` och senaste återlämningsdag + best-effort kvittomejl.

- **OF5 Konventioner och dokumentation.**
  - `guide.KLART_API`: `POST /lamna-in/foremal/forslag$` och `POST /lamna-in/foremal$`.
  - `docs/reference/http-api.md` och `docs/reference/code-map.md`.
  - Medvetna testuppdateringar i `tests/test_personalingang_registrera.py` och `tests/test_en_sida.py`.

- **OF6 Personalingångens AI får sidkontext + personalflöden + hjälpsidor/handbok + publik lagwiki samt ny wikisida `skollagen-5.md` (beslut av användaren 2026-12-06).**
  - Ny publik wikisida `src/diarium/content/wiki/skollagen-5.md` som sammanfattar **5 kap. 22–24 §§ skollagen** (omhändertagande av föremål, 4-dagarsfrist, förverkande/polisanmälan, skriftlig dokumentation), **6 a kap. 5–10 §§ skollagen** (väskundersökning vs absolut förbud mot kroppsvisitation/fickor, anmälan vid misstanke om brott) samt hantering av vapes/snus (inkl. olagliga engångsvapes > 2 ml / > 20 mg/ml nikotin).
  - `POST /lamna-in/fraga` läser `HX-Current-URL` (eller `sida`) så att `porten.fraga()` vet exakt vilken generell väg på Personalingången personen arbetar på (inkl. vilka fält och steg sidan innehåller — men aldrig vad användaren skrivit i formuläret, inga filer och inga ärenden!), alla 6 registreringsvägar + 2 hämtningsvägar, relevanta utdrag ur personalhandboken och hjälpsidorna (`content/handbok/anstallda.md`, `content/externa/klagomal_och_synpunkter.md`, `begara_handlingar.md`, `vardnadshavare.md`) samt relevanta utdrag ur den publika lagwikin (`katalog.ladda_wiki()`).
  - `content/handbok/anstallda.md` uppdateras med punkt 8 för *Klagomål* och *Omhändertaget föremål* på Personalingången.
  - Hjälpen avgränsas tydligt till allt som rör Personalingången, personalflödena, hjälpen och lagwikin; elevnamn maskas alltid (`utan_namn`) och inga ärenden/filer exponeras.

- **OF7 Tydlig "tänker"-indikator (Aurora Glass Hairline) i Personalingångens chatt (beslut av användaren 2026-12-06).**
  - `app.js` återanvänder `byggAuroraVisir` även för `form#chatt-form[data-lamna-in]` via delegerade HTMX-lyssnare på `#chatt`: direkt vid `htmx:beforeRequest` visas användarens fråga och `.chatt-tanker` (Aurora Glass Hairline + `"Tänker …"`, som efter 8 s växlar till `"Letar i lathunden, hjälpen och lagwikin …"`) i `#chatt-logg`, `#li-fraga-skicka` får `.upptagen` (`aria-busy="true"`), och fältet töms i `htmx:beforeSend` samt återställs vid fel. Enter (utan Shift) skickar frågan precis som i den inloggade chatten.
  - Befintlig `.li-fraga-vantar`-fallback i `app.css` bevaras för no-JS och `test_porten.py`, men döljs med `#chatt:has(.chatt-tanker) .li-fraga-vantar { display: none; }` när Aurora-indikatorn visas.

## Läget

| Steg | Status |
|---|---|
| Plan och Hindsight-initiativ | klar (`kp-93cfd31fe99f4fd1bed3729bbd9dfd7d`) |
| Röda tester (`tests/test_foremal.py`) | klar (3 tester, röda före implementation) |
| Implementation (`foremal.py`, `formulera.py`, `service.py`, `inlamning_rutter.py`, `api.py`, `guide.py`, mall, JS, CSS, docs) | klar |
| Fokuserade tester + visuell Firefox-E2E mot live-AI | klar (`59 passed`, Firefox 6-kort 3×2 + 859 px kompakt formulär + live Strata AI + PDF + Bo Idag, 0 JS-fel) |
| Full testsvit, commit, push, deploy och live-kontroll | klar (`8cb5549`) |
| OF6: Lagwikisida `skollagen-5.md` + sidkontext, personalflöden, hjälpsidor/handbok & lagwiki i Personalingångens AI | klar (`skollagen-5.md`, `porten.py`, `inlamning_rutter.py`, `anstallda.md`, `_li_fraga.html`, `http-api.md`, `test_foremal.py`) |
| OF7: Aurora Glass Hairline "tänker"-indikator i Personalingångens chatt | klar (`app.js`, `app.css`, Firefox visuell E2E mot live-AI grön med 0 JS-fel, full svit `2 439 passed`, sedan förenad med diariets chatt i G54) |
| OF8: `#btn-foremal-ai` och `#btn-anmal-granska` rapporterar arbete/klart/fel till `window.diariumAiChatt` (G51) | klar (`app.js`, `test_foremal.py`, Chromium visuell E2E mot live-AI grön, full svit `2 450 passed`) |
| OF9: Längre köväntan (75 s) och **Försök igen**-knapp i Fråga AI och under textfältet när AI står i kö | klar (`formulera.py`, `app.js`, `test_foremal.py`, Chromium visuell E2E för timeout → klick på Försök igen → live-AI grön, full svit `2 451 passed`) |
