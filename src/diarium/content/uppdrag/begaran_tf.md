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
       {"handling_id": 2, "status": "DELVIS", "lagrum": "OSL 23:2", "motivering": "Elevhälsouppgifter"},
       {"handling_id": 3, "status": "SEKRETESS", "lagrum": "OSL 21:1", "motivering": "Adressuppgifter"}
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

