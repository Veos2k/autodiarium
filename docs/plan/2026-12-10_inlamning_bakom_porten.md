# Inlämning bara för inloggade och för personal bakom porten

Datum: 2026-12-10. Beslut av användaren 2026-12-10: "the public intake page should not be visible to the internet.
the only intake should be either as a logged in user or a user verified to enter the employee portal pages."

## Regel

- **I1** Ett formulär som tar emot något till diariet (en begäran, ett klagomål, en anmälan, en fil) visas och tar
  emot bara för en inloggad användare eller för en person som har gått igenom porten på Personalingång (bekräftad
  e-post på jobbet, `porten.hitta`). Alla andra får porten (403), och inget skapas.
- **I2** Länkar i ett mejl till en person som redan har bekräftat sin adress får fortsätta fungera utan inloggning:
  `/lamna-in/oppna/{kod}`, `/lamna-in/bekrafta/{token}`, `/anmal/bekrafta/{token}`, `/komplettera/{token}`,
  `/samtal/{kod}`. Länken är beviset (bara den som har e-posten har den).
- **I3** Allmänheten (vårdnadshavare, journalister, myndigheter) lämnar en begäran om allmän handling eller ett
  klagomål med e-post, brev eller telefon. Tryckfrihetsförordningen kräver inget webbformulär. De öppna sidorna
  (hjälpen för externa, `/oppet`) säger det och visar skolans e-post.
- **I4** Driften: Caddy (`deploy/Caddyfile.example`) släpper bara igenom `/hamta/*`, `/static/*`, `/tema.css`,
  `/hjalp` och `/hjalp/externa/*` från internet. Det är avsiktligt (beslut av användaren 2026-12-10). I1 gäller ändå
  i appen, så att en server utan Caddy (som demon) inte tar emot något från okända.

## Vägar som ändras

| Väg | Förut | Nu |
|---|---|---|
| `GET`/`POST /oppet/begar` | öppen för alla | inloggad eller bakom porten (I1) |
| `GET`/`POST /klagomal/lamna` | öppen för alla | inloggad eller bakom porten (I1) |

Övriga vägar som tar emot något var redan bakom porten (`/lamna-in*`, `/anmal`) eller kräver inloggning.

## Status

| Del | Status |
|---|---|
| I1 i appen, test `tests/test_inlamning_bakom_porten.py` | Klar 2026-12-10 |
| I3 texterna för externa och länkarna på de öppna sidorna | Klar 2026-12-10 |
