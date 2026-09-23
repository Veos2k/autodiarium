# Begäran om allmän handling (P2)

## Syfte
Hantera begäran enligt tryckfrihetsförordningen (TF). Begäran ska behandlas inom rimlig tid (eller skyndsamt i FULL-läge från 2029). Sökande kan vara anonym – efterforskning av sökande är förbjuden (16 c § SL).

## Trigger
Handling klassad som tf_begaran. Eller Admin registrerar begäran via UI (telefon/besök).

## Steg-för-steg med verktygsanrop

1. **Skapa begäran:**
   ```
   begaran_skapa(
     kalla_handling_id=123,
     text="Begäran om utlämnande av protokoll",
     kanal="MEJL",
     typ="TF"
   )
   ```
   Returnerar: {"id": begaran_id, "arende_id": arende_id}.

2. **Sök relevanta handlingar:**
   ```
   sok(fraga="protokoll", filter={"process_kod": "3.1"})
   ```
   Returnerar: lista av träffar med id, beskrivning, allman_status, inkom_at, sekretess_lagrum.

3. **För varje träff, föreslå prövning:**
   ```
   begaran_foresla(
     begaran_id=456,
     provning=[
       {"handling_id": 1, "status": "OFFENTLIG"},
       {"handling_id": 2, "status": "DELVIS", "lagrum": "OSL 23:2", "motivering": "Elevhälsouppgifter"}
     ]
   )
   ```

4. **För DELVIS/SEKRETESS, föreslå maskning:**
   ```
   maskning_foresla(
     fil_id=789,
     rutor=[
       {"sida": 1, "x0": 100, "y0": 200, "x1": 300, "y1": 250, "lagrum": "OSL 23:2"}
     ]
   )
   ```

5. **Skapa utkast till svar:**
   ```
   utkast_skapa(
     typ="svar",
     arende_id=789,
     text="Vi har mottagit din begäran..."
   )
   ```

6. **Admin granskar och beslutar (via UI).**

## Tidsmål
- **MINDRE (före 2029):** 1 arbetsdag (enkel begäran), 5 dagar (omfattande).
- **FULL (från 2029):** Skyndsamt (samma arbetsdag).
- Systemet sätter tidsmålet automatiskt vid `begaran_skapa`.
- Systemet larmar vid 50% och 100% av tidsmålet.

## Beslutsregler

### 1. Identifiera begäran
- Sökord: "begär ut", "vill ta del av", "allmän handling", "TF", "tryckfrihetsförordningen".
- Begäran kan vara implicit: "Jag vill se protokollet från styrelsemötet" = begäran om allmän handling.

### 2. Skapa begäran
- Använd `begaran_skapa` med rätt kanal (MEJL, BREV, TELEFON, BESOIK, MEJL).
- Spara kalla_handling_id (den inkommande handlingen).

### 3. Sök handlingar
- Använd `sok` med relevanta sökord.
- Sök även i andra system (lärplattform, journalsystem, ekonomi).
- Checklista: bocka av att alla system kontrollerats.

### 4. Pröva per uppgift
- För varje träff: bedöm OFFENTLIG, DELVIS eller SEKRETESS.
- OFFENTLIG: ingen lagrum/motivering krävs.
- DELVIS/SEKRETESS: kräver lagrum + motivering.
- Använd sekretesskatalogen (manual://sekretesskatalog).

### 5. Maskning
- För DELVIS: föreslå maskning per uppgift.
- Varje ruta MÅSTE ha lagrum.
- Originalet rörs aldrig – arbeta på kopia.

### 6. Beslut
- Om allt offentligt: Admin lämnar ut direkt.
- Om maskning/avslag: Beslutsfattare signerar.
- Beslutet sparas som handling i ärendet.
- Besvärshänvisning: överklaga till kammarrätten inom 3 veckor.

### 7. Expediera
- På stället: utan avgift.
- Papper/epost: enligt inställningarna.

## Edge cases
- STOR före 2029: 1 dag (enkel), 5 dagar (omfattande).
- STOR från 2029: skyndsamt (samma dag).
- Anonym sökande: efterforskning förbjuden (16 c § SL).
- Begäran om handling som inte finns: meddela att den saknas.

## Mallar
- `beslut_utlamnande`
- `beslut_avslag`
- `beslut_delvis_avslag`
- `svar_handling_finns_ej`

## Taggar (facetter)
- dokumenttyp: begäran
- amne: tf, allmän-handling
- process: p2

## Rätt/Fel-exempel
- **Rätt:** Begäran registrerad, alla system sökt, prövning per uppgift, lagrum vid sekretess.
- **Fel:** Begäran ignorerad, ingen prövning, inga lagrum, maskning utan lagrum.

## Stoppa och eskalera när
- Tidsmålet passerat utan beslut.
- Sekretessprövning osäker (viktig/ny lagstiftning).
