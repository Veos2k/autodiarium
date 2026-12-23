# Diarieföring för hand

Gäller när Autodiarium inte går att använda, eller när ingen registrator är på plats. Rutinen ligger också i diariemappen på filservern, i mappen
`Diarieföring för hand/` (som `Rutin.md` och `Rutin.pdf`).

## När används rutinen?
- **Autodiarium går inte att nå** i mer än en arbetsdag, eller
- **ingen registrator är på plats** och kan diarieföra i Autodiarium, eller
- **skolan har slutat använda Autodiarium**, eller
- **systemadministratören har ställt Autodiarium i läget *Manuellt*** (Inställningar → Diariemapp på filserver).

Den som får registrera för hand: **rektor, registrator och systemadministratör.**

## 1. Starta (görs en gång)
1. **Skrivrätten öppnas av sig själv.** Ni får en notis i filservern när det har skett:
   - om Autodiarium inte har svarat på några timmar (det står i `LÄS MIG FÖRST` hur många), eller
   - om ingen registrator har varit inne i Autodiarium på en eller flera arbetsdagar, när skolan har valt det (det står också
     i `LÄS MIG FÖRST`), eller
   - inom 10 minuter efter att systemadministratören har ställt Autodiarium i läget *Manuellt*.

   Ingen behöver ändra några behörigheter.
2. **Skriv en rad utan nummer i `Manuell diarieförteckning.xlsx`:** datum, ditt namn och "Manuell diarieföring startad".
   Rader utan M-nummer läses inte in i Autodiarium.
3. **Ändra ingenting som redan finns** i mappen. Allt som Autodiarium har skrivit är redan diariefört.

## 2. Registrera en ny handling
1. **Ge handlingen nästa nummer** i den manuella serien: `M-ÅÅÅÅ-NNNN`, till exempel `M-2027-0001`.
   Numren tas i tur och ordning i `Manuell diarieförteckning.xlsx`. Hoppa aldrig över ett nummer.
2. **Fyll i en rad** på bladet *Handlingar* i `Manuell diarieförteckning.xlsx`:
   - nummer, datum då handlingen kom in eller upprättades (ÅÅÅÅ-MM-DD)
   - riktning (Inkommen eller Upprättad) och hur den kom in (kanal)
   - avsändare eller mottagare, beskrivning (skriv inga känsliga uppgifter i beskrivningen)
   - ärende, sekretess (lagrum), handlingstyp enligt informationshanteringsplanen
   - filens namn, ditt namn och dagens datum
3. **Spara filen i rätt ärendemapp** under `Ärenden/<år>/`, med namnet
   `M-ÅÅÅÅ-NNNN ÅÅÅÅ-MM-DD rubrik.pdf`. Pappershandlingar skannas till PDF. Originalet sparas i en pärm,
   sorterat på nummer.
4. **Nytt ärende:** skapa en mapp `Ärenden/<år>/M-ÅÅÅÅ-NNN ärendemening/` och skriv ärendet på bladet *Ärenden*.
   Mallen `Ärende-mall.md` visar vad som ska stå. Skriv inga namn eller känsliga uppgifter i ärendemeningen.
5. Handlingen ska registreras **senast dagen efter** att den kom in.

## 3. Begäran om allmän handling
1. **Registrera begäran** som en ny handling, enligt steg 2.
2. **Den som har rätt att besluta enligt delegationsordningen prövar** om handlingen kan lämnas ut. Delegationsordningen
   finns i `Styrdokument/`. Prövningen ska göras skyndsamt, normalt samma dag.
3. **Finns en maskad kopia** (`… (maskad ÅÅÅÅ-MM-DD).pdf`) som redan är godkänd? Då kan rektor lämna ut den.
4. **Behöver något maskas och ingen maskad kopia finns?** Då maskar rektor en kopia i PDF och sparar den som
   `M-ÅÅÅÅ-NNNN ÅÅÅÅ-MM-DD Maskad kopia.pdf`. Den maskade kopian får **ett eget M-nummer** och en egen rad
   ("Maskad kopia av <diarienummer>"). Lämna aldrig ut originalet med sekretessuppgifter.
5. **Vid avslag eller förbehåll:** skriv ett beslut med besvärshänvisning. Mallar finns i `Styrdokument/`.
   Registrera beslutet som en ny handling.

## 4. Gallring
- **Gallra bara enligt informationshanteringsplanen,** och bara efter ett beslut som registreras.
- **Raden i förteckningen sparas,** med datum för gallringen.

## 5. Tillbaka till Autodiarium
1. **Systemadministratören startar Autodiarium** om det har stannat, ser till att läget är *På* och väljer *Läs in handlingar som
   förts in för hand*.
2. **Autodiarium läser in varje rad** med M-nummer i `Manuell diarieförteckning.xlsx` som en ny handling, och behåller:
   - datumet då handlingen kom in
   - avsändaren
   - M-numret

   Filen tas bort ur mappen när den är inläst och kontrollerad. Raden får texten "inläst som <diarienummer>".
3. **Registratorn granskar de inlästa handlingarna** i Autodiarium, som vanligt på Idag. Sedan läggs de tillbaka i
   mappen under sina nya nummer.
4. **Mappen blir skrivskyddad igen av sig själv,** när Autodiarium har läst in allt och sköter mappen. Ni får en notis.
5. **Den manuella förteckningen sparas i `Kontroll/`** av Autodiarium, som
   `Manuell diarieförteckning <första>–<sista datum>.xlsx`. Den visar vilket M-nummer som blev vilket diarienummer.
   En ny, tom förteckning läggs i `Diarieföring för hand/`.

## Om Autodiarium inte kommer tillbaka
Fortsätt enligt denna rutin tills skolan har ett annat diariesystem. Mappen, `Diarieförteckning.xlsx` och
`Manuell diarieförteckning.xlsx` lämnas sedan över till det nya systemet. Formaten är öppna: PDF, Excel, CSV och text.
