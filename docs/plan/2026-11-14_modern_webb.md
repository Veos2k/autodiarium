# Modern webbplattform i gränssnittet (natten 2026-11-13/14)

Användaren 2026-11-13: "applie your newly learned skill to autodiarium … impress me in the morning". Färdigheten är
Modern Web Guidance (GoogleChrome/modern-web-guidance), installerad i agentens färdigheter.
Besluten nedan är seniorns (beslut: den här planen, på uppdrag av användaren 2026-11-13).

## Regler för rundan
- Mindre egen JavaScript: byt mot det webbläsaren redan kan, när det fungerar likadant eller bättre.
- Webbläsare: allt som är Baseline "widely available" används fritt. Nyare saker bara som förbättring som faller
  tillbaka till dagens beteende, eller med guidens reservlösning.
- CSP ändras inte (ingen inline-JS). Ingen förhämtning av inloggade sidor: att öppna en handling loggas som läsning.
- Varje ändring har ett test eller en skärmbild före och efter. Svensk text som förut.

## Underlag
Granskningar (läs bara, ingen ändring): `/tmp/natt/v3/mwg_js.md`, `mwg_css.md`, `mwg_html.md`, och
`legacy-scan` (`/tmp/natt/v3/mwg_scan.json`, 6 fynd).

## Punkter
Guidens namn står inom parentes. Test: `tests/test_modern_webb.py` (W1–W19) och Playwright-körningen
`/tmp/natt/v3/pw_mw.py` i Chromium och Firefox.

| Punkt | Vad | Varför |
|---|---|---|
| W1 | Mappväljaren: `<dialog closedby="any">` och `<form method="dialog">`; Stäng och Avbryt utan eget skript. Reserv för webbläsare utan `closedBy`. | dialog |
| W2 | Enter skickar inte mitt i en inmatningsmetod (IME): `komponerar(e)` i fem lyssnare. | natural-interactions |
| W3 | Kopiera-knappen: Clipboard API, och ett synligt fel om kopieringen nekas. | copy-button |
| W4 | `aria-pressed` bort från knappar som byter läge (visa koden, formulera), läget i `data-lage`. | accessibility |
| W5 | Meddelandena: en namngiven region som finns från början; bara fel är `role=alert`; `ariaNotify` där det finns. | accessible-error-announcement |
| W6 | Fälten som växer med texten: `field-sizing: content`, skriptet är reserv. | form-fields-automatically-fit-contents |
| W7 | Stegformuläret rullar med `scroll-padding` i stället för en fast förskjutning. | css-layout |
| W8 | Felet läggs till i fältets `aria-describedby` och tas bort igen. Förut skrev det över hjälptexten. | accessible-error-announcement |
| W9 | Låsta knappar säger varför i en synlig text (`aria-describedby`), inte bara i `title`. | html |
| W10 | `htmx.min.js` har `defer`. | performance |
| W11 | `/tema.css`: `private, no-cache` och ETag (förut `no-store`, hämtades om vid varje sida). | performance |
| W12 | Windows kontrastteman: fokus, vald sida, flikar, steg och reglage syns. | color, accessibility |
| W13 | Mindre rörelse: snurrorna går långsamt i stället för att stanna eller gå i full fart. | spinner, motion |
| W14 | Klockfälten följer temats färgschema, inte datorns. | dark-mode |
| W15 | Chatten på mobil: `dvh` och `overscroll-behavior: contain`. Rubriker `text-wrap: balance`, brödtext `pretty`. | responsive-design, typography |
| W16 | `<meta name="color-scheme">` efter temat på alla sidor med eget huvud, så att mörka teman inte blinkar vitt. | dark-mode |
| W17 | Inloggningen: e-post och lösenord är `required`; koden har en egen form. | autofill-sign-in-form |
| W18 | Sida 1 av en PDF har `fetchpriority="high"`, de andra `loading="lazy"`. | optimize-image-priority |
| W19 | Tabellrutor som rullar i sidled går att nå med Tab och har ett namn. Rutor som inte rullar får inget tabbstopp. | responsive-table |
| W20 | Elevärenden: ?-ikonen för en hel del står först i delens innehåll (`div.sektion-om`), inte i rubrikraden. En knapp i en `<summary>` var ogiltig HTML. Beslut av användaren 2026-11-14. | accordion |
| W21 | Rubriktext i `<summary>` utan h2 där ingen hoppar mellan delarna: Kalendariet (Alla datum framöver) och ärendets Ändra rubrik och typ och Ta bort ärendet. Samma utseende (`.sum-rubrik`). Beslut av användaren 2026-11-14. Inställningar, begäran, Idag, klagomålets steg och beslutets steg har kvar sina rubriker: där hoppar man mellan delarna, och NVDA och VoiceOver läser rubrikerna. | accordion |
| W22 | ?-ikonen tar ingen egen rad (användaren 2026-11-14: "Om listan ? trycker ner allt en rad"). Elevärenden: "Om listan ?" står till höger på delens första textrad, på mobil bara ?. Typ i ny begäran (Skapa, begäran, handling): ? bredvid etiketten. Sekretess på handlingen: ? i radens rubrik. | — |

### Inte nu (skäl)
- Popover för kontomenyn och hjälprutorna: bara "newly available"; reserven kräver ett nytt beroende. Ta upp igen 2027-07.
- Invoker commands (`command`, `commandfor`): kräver polyfill. Ta upp igen omkring 2028.
- Förhämtning och speculation rules: aldrig. Att öppna en sida loggas som läsning.
- `::details-content` i stället för skriptet som animerar `<details>`: Firefox och Safari skulle tappa animationen som
  användaren bad om (2026-10-23). Beslut av användaren 2026-11-14: animationerna stannar som de är.
- Övriga rubriker inne i `<summary>` (55 ställen, se W21): tas upp om en skärmläsaranvändare behöver det.
- Namn på 41 tabeller (`<caption>`), `title` som enda förklaring (cirka 50 ställen), `<search>`-elementet,
  `scrollbar-gutter`, `prefers-contrast: more`, vytransitioner mellan sidor, animationer med `transform` i stället för
  `left`/`width`. Förslag, inte beslutat.

## Läget
| Punkt | Läget |
|---|---|
| W20–W22 | Gjort 2026-11-14 på morgonen. |
| W1–W19 | Gjort 2026-11-14 i natt. Fokustester gröna, Playwright i Chromium och Firefox grönt. Helsviten 1809 gröna. Driftsatt på demon. |
