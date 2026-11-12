# Kalendariet, Rättelser att godkänna och en begäran som flyttas (2026-11-12 kväll)

Användaren 2026-11-12, kväll, efter att ha gått igenom demon som rektor:

1. Kalendariets lista ska länka till själva dokumenten, inte bara till inställningssidan.
2. Kalendariet ska gå att fälla ihop och vara stängt när man kommer till sidan, så att det inte tar så mycket plats. När
   det är stängt ska en färgad bricka visa tiden till nästa åtgärd, som brickorna på andra ihopfällda rutor.
3. **Rättelser att godkänna** ska inte synas för den som får besluta. Registratorn (Rita) gör det.
4. I **Kommentarer** på en begäran sparar knappen både kommentaren och att begäran flyttas till en annan person. Det ska
   stå.
5. En begäran som är flyttad till en person ska bara stå hos den personen, tills den är klar eller flyttad igen.
6. Pilen framför **Vad begär personen?** sitter för tätt på rubriken.

## Beslut i den här omgången

- Fråga 5: användaren valde **B** 2026-11-12: begäran står hos den den är flyttad till. Den som får besluta ser den
  också när listan är klar för prövning (sökningen intygad), inte medan någon samlar. Registratorn ser alla.
- Fråga 3: användaren sade ja 2026-11-12: Rättelser att godkänna tas bort från beslutsfattarens vy. Bara registratorn
  godkänner (`/api/rattelser/{id}/godkann` kräver ADMIN).

## Regler

- K1. En kalenderrad som gäller ett dokument länkar till dokumentet självt (`/handlingar/{id}`). Finns också en sida där
  dokumentet ändras, står den som en mindre länk bredvid. Länken till dokumentet gäller alla roller.
- K2. Månadslistorna ligger i en ihopfälld ruta (`details#kalender-lista`) som är stängd när sidan öppnas. I
  sammanfattningen står en bricka med nästa åtgärd: datum, vad det gäller och tiden dit ("om 3 dagar", "i dag",
  "försenat sedan 2 dagar"). Röd bricka när det är försenat, gul när påminnelsen är inne.
- K3. **Rättelser att godkänna** visas bara för ADMIN. Andra som arbetar med begäran får en text som säger att
  registratorn godkänner, utan länk.
- K4. Knappen i Kommentarer säger vad den sparar. Är ingen person vald: "Spara kommentaren". Är en person vald:
  "Spara kommentaren och be <namn> ta hand om begäran". En hjälptext under valet säger samma sak utan JavaScript.
- K5. `guide.att_gora` visar en begäran hos den den är flyttad till. Den som får besluta ser den också när listan är
  klar för prövning. "Allt som pågår" på Idag är en översikt över alla öppna begäranden och ändras inte.
- K6. Pilen framför rubriken har luft mot texten.

## Ändringar

| # | Ändring | Fil | Läge |
|---|---|---|---|
| 1 | `fil` på kalenderraden + radens rubrik länkar dit | `kalendarium.py`, `kalendarium.html` | Klar |
| 2 | `details#kalender-lista` stängd, bricka med nästa åtgärd | `kalendarium.html`, `ui.py`, `app.css` | Klar |
| 3 | Rättelser att godkänna bara för ADMIN; texten i begäran blir rollmedveten | `idag.html`, `begaran.html` | Klar |
| 4 | Knapptext och hjälptext i Kommentarer | `begaran.html`, `app.js` | Klar |
| 5 | Begäran bara hos den den är flyttad till (regel B) | `guide.py` | Klar |
| 6 | Luft framför rubriken | `app.css` | Klar |

## För en starkare modell att granska

Det här arbetet gjordes av en modell som inte är stark (AGENTS.md avsnitt 0). Granska särskilt:

- **K5 i `guide.att_gora`:** att beslutsfattaren inte tappar en begäran hen måste pröva, att ingen punkt blir kvar hos
  fel person, och att `tilldelad_id` som är NULL fortfarande syns för den som får besluta. Läs också att "Allt som
  pågår" (`idag.pagaende_processer`) med flit lämnades oförändrad.
- **K3:** att bara ADMIN godkänner rättelser, och att ingen annan roll nu saknar en väg till sina rättelser.
- **K1:** att länken till `/handlingar/{id}` inte läcker en handling som rollen inte får se (behörigheten prövas på
  handlingens sida).

### Granskat av en stark modell (2026-11-12 eftermiddag)

- **K5:** rätt. En begäran utan ansvarig syns för alla som får besluta. En flyttad begäran syns bara hos den den är
  flyttad till tills sökningen är intygad, sedan också hos rektorn (regel B). Registratorn ser allt i Samla.
  Kvar som förut, inte ett nytt fel: en BESLUTSFATTARE utan beslutsrätt som får en tom begäran flyttad till sig ser den
  inte i Väntar på dig (grenen `antal == 0` kräver beslutsrätt). Det var likadant före 2075af2.
- **K3:** rätt. API:t för rättelser kräver ADMIN, så ingen annan roll hade en väg som nu försvann.
- **K1:** rätt. Länken går till handlingens sida, som själv prövar behörigheten.

## Läget

- 2026-11-12 kväll: alla sex punkterna gjorda. Sju nya tester i `test_kalendarium_fallbar.py`,
  `test_rattelser_beslutsfattare.py`, `test_begaran_kommentar_knapp.py` och `test_begaran_tilldelning.py`.
  Granskat med skärmbilder: kalendariet som registrator, begäran 2026-0002 (pilens luft, kommentarerna).
  Knapptexten provad i webbläsare: "Spara kommentaren" blir "Spara kommentaren och be Rita Registrator ta hand om
  begäran" när en person väljs.
- Regel B kontrollerad mot demots data: Bo ser inte längre begäran 3 och 4 (Ritas), men ser 1 och 2 som ingen ansvarar
  för. Rita ser alla fyra.
- Hela sviten 1709 grön (full135). Committad som 2075af2, pushad, deployad. Kontrollerat live: kalendariet stängt med
  bricka för båda rollerna, beslutsfattarens rader länkar till /handlingar/{id} och aldrig till /installningar, Bo ser
  bara begäran 2 och beslut 1 (3 och 4 är Ritas), Bo ser ingen Rättelser att godkänna trots 2 väntande förslag, Rita
  ser både dem och alla fyra begäranden. Alla fyra tjänsterna aktiva, /halsa 200.

## Öppet för en starkare modell (utöver granskningen ovan)

- `handling.html` och `arende.html` visar fortfarande knapparna Godkänn/Avslå för rättelser till alla roller, också
  beslutsfattaren. Servern svarar 403 (`/api/rattelser/{id}/godkann` kräver ADMIN), så det är bara knappar som inte
  fungerar. Det rördes inte här: användaren pekade ut sektionen på Idag. Texten om förslaget bör stanna kvar för alla,
  bara knapparna borde vara registratorns.
