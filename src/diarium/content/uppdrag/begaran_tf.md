# Begäran om allmän handling (P2)

## Syfte
Hantera begäran enligt tryckfrihetsförordningen (TF).

## Trigger
Handling klassad som tf_begaran.

## Steg
1. Skapa begäran: `begaran_skapa(kalla_handling_id=id, text=beskrivning, kanal="MEJL", typ="TF")`
2. Sök handlingar: `sok(fraga="ämne", filter={...})`
3. För varje träff, föreslå bedömning: `begaran_foresla(begaran_id, [{"handling_id": id, "status": "OFFENTLIG/DELVIS/SEKRETESS", "lagrum": "...", "motivering": "..."}])`
4. Skapa utkast till svar: `utkast_skapa(typ="svar", arende_id=aid, text=...)`
5. Admin granskar och beslutar

## Tidsmål
- MINDRE (före 2029): 1 arbetsdag (enkel), 5 dagar (omfattande)
- FULL (från 2029): Skyndsamt (samma arbetsdag)
- Systemet sätter tidsmålet automatiskt

## Viktigt
- Sökande kan vara anonym – efterforska inte
- Vårdnadshavare har rätt till uppgifter om sitt eget barn
- Avslag kräver skriftligt beslut med lagrum och besvärshänvisning
- Maska per uppgift, inte per dokument
