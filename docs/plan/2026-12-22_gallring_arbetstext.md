# Gallring tar också det som är sparat bredvid handlingarna

**Beslut av användaren 2026-12-22** ("fix both 1 and 2 according to your suggestions"). Detaljerna är seniorns förslag.

## Vad som var fel

Gallringen tog bort filen, texten i sökningen, avsändaren och deltagarnas namn. Kvar i databasen stod samma uppgifter en gång
till: formulären i elevärenden (`arende_uppgift.data`), den ursprungliga anmälan (`arende.anmalan_data`), den anonyma kopian,
styrelsens frågor och bedömningar, texterna i klagomål, och begärans text, namn och adress. Styrelsens beslut om gallring säger
att en handling förstörs så att den inte går att återskapa. Lästes en säkerhetskopia från före gallringen in, kom dessutom
deltagarnas namn tillbaka: bara handlingarna gallrades igen.

## Regler

| Id | Regel |
|---|---|
| GA1 | När ärendets sista handling gallras töms ärendets namn och texter (`gallring.ARENDETS_TEXT`). Raden, numret, rubriken, datumen och valen står kvar, så att diariet och statistiken stämmer. Rubriken har inga namn (egen regel) |
| GA2 | När en enda handling gallras töms formuläret den kom ur, också när ärendet har andra handlingar kvar |
| GA3 | Samma sak görs igen när en säkerhetskopia eller export från före gallringen läses in |
| GA4 | En ny textkolumn om ett ärende måste läggas till i `ARENDETS_TEXT` eller i `BEHALLS`. Ett test kräver det |
| GA5 | En makulering rör inte ärendets texter: ärendet kan pågå |

Inget gallras före sju år, så inga riktiga uppgifter har behövt rättas i efterhand. Demon har inga gallrade handlingar.

## Status

| Del | Status |
|---|---|
| GA1–GA5 (`gallring.py`, `service.gallra`, `sakerhetskopia.aterspela_journal`, `tests/test_gallring_arbetstext.py`) | Klar |
