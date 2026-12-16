# Granskning 2026-12-16: fixar av fynden

Veckans genomgång av tilläggen 2026-12-09–2026-12-16 gav fyra kodfynd (`KR7`–`KR10`) och en liten städning.
Användaren bad oss utreda och åtgärda dem. Alla tester finns i nya testfiler; befintliga tester ändras bara när de
bygger på ett felaktigt antagande (T2).

## KR7 – två samtidiga underskrifter kunde hoppa över registreringen

`styrdok_arbete.skriv_under` läste de tidigare underskrifterna innan den skrev in den nya. Två ledamöter som skrev
under samtidigt kunde båda se för få tidigare underskrifter, och ingen av dem registrerade dokumentet.
**Fix:** låsningen (`BEGIN IMMEDIATE`) tas före läsningen av dokumentet och underskrifterna. Insättning, logg och
räkningen görs i samma transaktion. `_registrera` körs efter commit, eftersom `intake.ingest` öppnar sin egen
transaktion. En redan full underskriftslista ger `Upptagen`.
**Test:** `tests/test_styrdok_underskrift_samtidighet.py`.

## KR8 – anonym kopia kunde godkännas av fel person

Planen `2026-12-11_del_c_rekommendationer.md`, punkt 34, säger att den som ansvarar för ärendet godkänner kopian,
och att rektorn gör det först när ingen aktiv användare är ansvarig. Listningen följde regeln, men GET och POST på
`/eht/arenden/{id}/anonym-kopia` kontrollerade bara rollen.
**Fix:** `eht_anonym.far_godkanna` används av båda rutterna; fel person får 403. `godkann` lämnas oförändrad så att
befintliga flödestester och conftest kan anropa den direkt.
**Test:** `tests/test_anonym_kopia_behorighet.py`. I `tests/test_anonyma_elevarenden.py` ändrades hjälparen till att
godkänna som elevhälsan (den ansvariga) i stället för rektorn, och sidtittaren loggar in som elevhälsan innan
kopian öppnas. Skälet: testet antog att rektorn alltid fick godkänna, vilket strider mot planen.

## KR9 – två samtidiga AI-starter för konsekvensbedömningar

`dpia.starta_ai` kontrollerade att inget AI-jobb pågick och satte `ai_status = 'KOR'` i en senare transaktion.
Två klick kunde därför starta två trådar.
**Fix:** kontrollen och anspråket görs i en `BEGIN IMMEDIATE`-transaktion. Den andra anroparen får `RuntimeError`
och inget jobb startas.
**Test:** `tests/test_dpia_ai_samtidighet.py`.

## KR10 – diariemappens lås gällde bara i samma process

`_LAS` är ett `threading.Lock` och skyddade inte mot att kommandot `diarium-diariemapp synka` och webbtjänstens
schematråd skrev i mappen samtidigt.
**Fix:** `_fillas` tar ett icke-blockerande `fcntl.flock` på `<databasen>.diariemapp.lock` runt `synka`,
`skriv_las_mig` och `las_in`. Är låset taget hoppar `synka` över (`{"hoppade": "pagar"}`), `skriv_las_mig` svarar
`False` och `las_in` svarar med ett felmeddelande. Minnesdatabaser hoppar över fillåset.
**Test:** `tests/test_diariemapp_processlas.py`.

## Städning

`styrelse_arsrapport.py`: tog bort den oanvända `json`-importen och den oanvända variabeln `till` (`berakna` får
bara startdatumet `fran`).

## Status

| Punkt | Status | Test |
|---|---|---|
| KR7 samtidiga underskrifter | Klar | `tests/test_styrdok_underskrift_samtidighet.py` |
| KR8 behörighet anonym kopia | Klar | `tests/test_anonym_kopia_behorighet.py` |
| KR9 samtidiga DPIA-AI-starter | Klar | `tests/test_dpia_ai_samtidighet.py` |
| KR10 diariemapp processlås | Klar | `tests/test_diariemapp_processlas.py` |
| Städning årsrapport | Klar | befintliga tester |
| Uppföljning: 404 före 403 på POST anonym-kopia, semesterersättare + rollkoll i `far_godkanna`/`att_granska`, stäng `NextcloudMal`, XML DOCTYPE-skydd, ASCII-identifierare | Klar | `tests/test_anonym_kopia_behorighet.py`, `tests/test_diariemapp_processlas.py`, `tests/test_diariemapp_mal.py` |
| Full testsvit | 1942 passed | `/tmp/natt/full.log` |
