# Prövning och maskning (P3/P4)

## Syfte
Pröva sekretess per uppgift och föreslå maskning.

## Trigger
Begäran med träffar som behöver prövas.

## Prövning (P3)
1. För varje träff: bedöm OFFENTLIG, DELVIS eller SEKRETESS
2. DELVIS/SEKRETESS kräver lagrum + motivering
3. `begaran_foresla(begaran_id, provning)`

## Maskning (P4)
1. Originalet rörs aldrig
2. För varje sekretessuppgift: föreslå ruta med lagrum
3. `maskning_foresla(fil_id, [{"sida": n, "x0": x, "y0": y, "x1": x, "y1": y, "lagrum": "OSL 23:2"}])`
4. Varje ruta MÅSTE ha lagrum
5. Status blir alltid FORSLAG – människa godkänner

## Regler
- Maska så lite som möjligt
- Maska per uppgift, inte per dokument
- Aldrig maska bara för att det är obekvämt
- Varje ruta får en redaction-annotering med lagrum
- Resultatet rastreras och metadata tas bort
