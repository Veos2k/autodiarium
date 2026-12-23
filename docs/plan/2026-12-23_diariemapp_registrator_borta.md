# Diariemappen öppnas när ingen registrator är inne

Datum: 2026-12-23. Status: byggt på grenen `diariemapp-registrator-borta`. Användaren bestämmer om och när det släpps.

## Bakgrund

Vakten på filservern öppnar diariemappen för skrivning när Autodiarium slutar svara. Den märker inte om *personen* som
registrerar är borta. Användaren 2026-12-23: "maybe we should add to the dead mans switch that if i do not login at least once
a day on work days, the manual part should open up. I can always lock it again if i get back". Reglerna nedan är seniorens
förslag på hur det ska fungera.

## Regler

- **BO1** Ny inställning, *Öppna när ingen registrator varit inne på (arbetsdagar)*: `diariemapp_oppna_arbetsdagar`, 0–20.
  Standard är 0 = av, så inget ändras för en skola som uppgraderar. Miljövariabeln `DIARIUM_DIARIEMAPP_OPPNA_ARBETSDAGAR`
  gör att servern kan ställas in utan webbläsare.
- **BO2** Hela arbetsdagar räknas, från dagen efter att en registrator senast var inne till och med i går. Med 1 öppnas mappen
  alltså natten efter en arbetsdag utan registrator. Helger och röda dagar räknas inte (`service.arbetsdagar_mellan`).
- **BO3** *Inne* är det som någon med rollen registrator själv har gjort: den senaste egna raden i loggen, till exempel en
  inloggning. En flik som står öppen räknas inte. Annars skulle en glömd flik hålla mappen stängd för alltid.
- **BO4** Andra roller räknas inte. Loggar rektorn in är mappen fortfarande öppen.
- **BO5** Gäller bara i läget På. Autodiarium fortsätter att skriva i mappen och rör aldrig det som förts in för hand. Vakten
  får svaret `manuell` och gör som vanligt, så den behöver inte bytas.
- **BO6** Är en registrator inne igen stängs mappen inom 10 minuter. Väntar något som förts in för hand stängs den när det är
  inläst, som förut.
- **BO7** Semester är inget undantag. Är ingen registrator inne ska någon annan kunna diarieföra för hand. Arbetar en annan
  registrator under tiden är mappen stängd.
- **BO8** Har ingen registrator någonsin varit inne öppnas mappen inte.
- **BO9** `/diariemapp/vakt` säger inte varför mappen öppnas, för adressen kräver ingen inloggning. LÄS MIG FÖRST, rutinen och
  notisen från vakten säger när ni får diarieföra för hand.

## Status

| Del | Status |
|---|---|
| BO1–BO9, test `tests/test_diariemapp_borta.py` | Klar 2026-12-23 |
