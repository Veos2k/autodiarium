# Skannade sidor och felregistrerade ärenden

Status: genomfört 2026-12-10 (se tabellen Läge). Uppdraget kommer från användaren 2026-12-10: en handling som bara är
en skannad sida ska också gå att klassa och maska, också när AI-stödet inte är igång. Ett ärende som registrerats fel
ska gå att rätta, och resultatet ska vara ett nytt ärende. Så enkelt som möjligt för användaren.

Planen är inte juridisk rådgivning. Tolkningen av lagen görs av skolan (kontrollistan för jurist har två nya rader).

## Del A: text på skannade sidor

### Problemet
En skannad sida är en bild. Den har ingen text. Då går den inte att söka i, AI-stödet kan inte klassa den utan
bildläsning, och maskning med en text ("maska Lina Berg") hittar ingenting. Förut fanns två vägar: AI-stödets bildläsning
(bara när AI-stödet är igång) och att rita en ruta för hand.

### Alternativ som jämfördes

| Alternativ | Fungerar utan AI-stödet | Svenska | Ny installation | Data lämnar servern | Bedömning |
|---|---|---|---|---|---|
| Tesseract 5 via PyMuPDF (`page.get_textpage_ocr`) | Ja | Bra (`swe`, å, ä, ö) | `apt install tesseract-ocr tesseract-ocr-swe`; PyMuPDF finns redan | Nej | **Valt.** Litet, snabbt på processorn, mogen svensk modell |
| OCRmyPDF (Tesseract i ett eget program) | Ja | Samma som Tesseract | Ett paket till, med Ghostscript och fler beroenden | Nej | Samma motor. PyMuPDF gör samma sak i processen, utan ett program till |
| PaddleOCR, EasyOCR, docTR | Ja | Svagare för svenska, eller kräver egen träning | PyTorch eller Paddle, stora modeller, gärna grafikkort | Nej | För tungt för en skolserver |
| AI-stödets bildläsning (finns, `ocr.py`) | Nej | Bra | Inget | Nej (lokal modell) | Kvar för bilder som inte är hela sidor, och när Tesseract saknas |
| Molntjänster (Google, Azure, AWS) | Ja | Bra | Konto och avtal | **Ja** | Uteslutet: elevuppgifter och sekretess, tredjeland |
| Bara rita rutor för hand (finns) | Ja | – | Inget | Nej | Kvar som reserv. Hittar inte namnen åt användaren |

### Hur det fungerar
- S1. När en handling öppnas för prövning gör `pdfkopia.pdf_kopia` en **sökbar kopia** (`… (sökbar kopia).pdf`) av en
  bild eller en skannad PDF. Originalet ändras aldrig. Sidbilden står kvar oförändrad, och texten ligger osynligt ovanpå
  (`skanning.lagg_till_text`). Texten sparas också som rollen `OCR`, så att handlingen går att söka och klassa.
- S2. Bara hela sidor läses: bilden täcker minst 80 % av bredden och 50 % av höjden och är minst 300 bildpunkter.
  Tesseract hittar annars på text i logotyper och små bilder. Upplösningen tas från bilden själv.
- S3. Rutorna över maskinläst text görs 1,5 punkter större åt alla håll, aldrig mindre. Maskningen kontrolleras som
  förut: ingen text får finnas kvar under en ruta (`redact.py`).
- S4. **En människa godkänner alltid.** Sidan säger "Skannad sida. … Texten kan vara fel." Portalen (`bladdra.py`)
  publicerar aldrig en maskinläst sida, och textkällorna vägrar en maskinläst källa (stänger hellre än läcker).
  Ändrat 2026-12-24: portalen visar en skannad sida när registratorn har läst och godkänt kopian
  (docs/plan/2026-12-23_oppet_diarium_maskning.md, ÖD5).
- S5. Utan Tesseract, eller utan text på sidan, ritar användaren rutan med musen eller med fingret. Det fungerar
  utan AI-stödet.
- S6. (Beslut av användaren 2026-12-24.) En skannad sida eller en bild som ligger på sidan eller upp och ned vrids rätt i
  kopian när den kommer in. Originalet ändras aldrig. Tesseract säger vad som är upp. Sidan vrids bara när den blir
  tydligt lättare att läsa: ett foto utan text, eller en sida där det inte går att avgöra, lämnas som den är. En sida
  som redan har text provas bara när filen kommer in. Handlingar som kom in tidigare ändras inte. Handlingens sida visar
  den rättvända kopian.

## Del B: felregistrerat ärende

### Problemet
Typen bestämmer vem som ser ett ärende. Ett elevärende (`KRANKNING`, `ELEVHALSA`, `FRANVARO`) ser bara elevhälsan och
rektorn; ett vanligt ärende ser registratorn. Sedan säkerhetsgranskningen pass 03 byter ett ärende därför aldrig typ
över spärren (400). Ett ärende som registrerats på fel sida gick inte att rätta.

### Vad lagen säger (tolkning, inte rådgivning)
- En handling som har kommit in är allmän (TF 2 kap. 4, 9 §§). Den får bara gallras med stöd av lag eller ett beslut
  om gallring: 2027–2028 enligt 29 kap. 16 f § skollagen (minst sju år, tidigare bara som för motsvarande kommunal
  verksamhet), från 2029 enligt arkivlagen 10 § och skolans gallringsbeslut.
- Ärendets registrering är också en del av arkivet. Det finns ingen gallringsregel för ett ärende som har fel typ.
- Slutsats: **det gamla ärendet tas inte bort.** Minsta som följer lagen är att spara det och visa vad som ändrades.

### Regler
- F1. En typ på andra sidan om spärren byter aldrig ärendet. Användaren väljer typen som förut och kryssar i
  "Gör ett nytt ärende av den här typen och flytta handlingarna dit". Utan krysset: 409 med en förklaring.
- F2. Diariet gör ett nytt ärende av rätt typ (`service.arende_skapa`, så det får typens steg och uppgifter) och flyttar
  handlingarna dit. Handlingarna behåller sina diarienummer. Varje flytt loggas.
- F3. Det gamla ärendet avslutas och får `arende.ersatt_av`. Sidan säger "Felregistrerat ärende" och numret på det nya.
  Det går inte att ändra eller öppna igen. Deltagare, uppgifter och anteckningar stannar i det gamla.
- F4. Det gamla ärendet syns inte i listorna, i elevhälsans lista eller i statistiken. Revisorn ser det, markerat
  "Felregistrerat", och kan kontrollera rättelsen. Export och arkivpaket tar med allt.
- F5. Registratorn kan flytta ett ärende in bakom spärren, men bara rektorn tar ut ett elevärende (registratorn ser
  inte elevärenden). Ett ärende med ett beslut, en begäran, en anmälan till huvudmannen eller ett överklagande flyttas
  inte (409): det avslutas i stället, och ett nytt ärende läggs för det som kommer sedan.
- Typer på samma sida om spärren byts som förut, i samma ärende.

Avvisade lösningar: en egen status FELREGISTRERAD (fler ställen att ändra, samma resultat) och att byta typ i samma
ärende (då har fel personer redan sett det, och loggen visar inte vilken grupp som såg vad).

## Läge
| Del | Ändring | Test |
|---|---|---|
| A | `skanning.py` (ny), `pdfkopia.py`, `redact.py`, `beslutsvy.py`, `bladdra.py`, `utdrag.py`, `agent.py`, `service.py` (expediering), `beslut.html` | `tests/test_skannade_sidor.py`, `tests/test_ocr.py`, `tests/test_sakerhet_pass03.py` |
| B | `db.py` (`arende.ersatt_av`), `service.arende_ersatt`, `api.arende_uppgifter`, `/oppna`, `soklista.MED_ERSATTA`, `auth.eht_grind`, `ui.py`, statistiken, `arende.html`, `_arende_rader.html` | `tests/test_felregistrerat_arende.py`, `tests/test_sakerhet_pass03.py` (ändrat medvetet: 409 i stället för 400) |
| Drift | `docs/how-to/deploy-production.md`: Tesseract i apt-raden | – |

## Kvar
- Jurist: raderna om `arende_ersatt` och `SOKBAR` i `docs/juridik/kontrollista.md`.
- Gamla PDF-kopior utan text i demon som redan har maskningar får ingen sökbar kopia av sig själva.
