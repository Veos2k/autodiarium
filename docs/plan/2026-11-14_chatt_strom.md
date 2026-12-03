# Strömmande svar i Fråga AI-chatten (2026-11-14)

Användaren 2026-11-14: "add streaming output to the Fraga AI-chat, but not the thinking token, only stream the actual
answer to the user". Utredningen: /tmp/natt/v3/stream_design.md (läsgranskning av koden och modellservern).

## Regler
| # | Regel |
|---|---|
| C1 | Bara svarstexten strömmas. Modellens tankar (reasoning_content) läses aldrig. Står tankarna i texten (`<think>…</think>`), tar `chatt.TankeFilter` bort dem, också när en tagg delas mellan två bitar. |
| C2 | När modellen tänker och servern inte skiljer ut tankarna, visas texten först när det är säkert att den är svaret (tankarna kom för sig, eller en tagg visade var tanken slutar). Annars kommer svaret i slutet, som förut. |
| C3 | Medan texten kommer renderas den säkert som DOM-noder (`createElement`/`textContent`, aldrig rå `innerHTML`) med samma utseende och `AI-svar – kontrollera källan`-rubrik som det färdiga svaret (beslut av användaren 2026-12-03). Det färdiga svaret från servern (`render_markdown` + ev. Ja/Nej-formulär) tar sedan över samma DOM-nod på plats utan flimmer eller hopp. |
| C4 | Samma väg, samma roller och samma CSRF som förut (`POST /api/chat`). Strömmen bara med `Accept: text/event-stream`; annars HTML som förut (utan JavaScript, och med `DIARIUM_CHATT_STROM=0`). |
| C5 | Loggen som förut: bara hur frågan gick, aldrig frågan eller svaret. |
| C6 | Stänger personen sidan, avbryts frågan och anropet till modellen (modellen tar en fråga i taget). En kommentar var 15:e sekund håller förbindelsen öppen genom en proxy. `X-Accel-Buffering: no` för nginx. |
| C7 | Verktygsrundor: steget ("Har sökt i diariet …" / "Skriver svaret …") kommer som händelsen steg. När verktyg är påslagna hålls all text kvar på servern tills rundan avslutas utan `tool_calls` (beslut av användaren 2026-12-03), så ett renderat mellansvar aldrig kan dyka upp, försvinna och ersättas av nästa runda. |

## Händelser
`steg` (text), `text` (en bit av svaret), `nollstall`, `klar` ({html}), `fel` ({status, detail}: 503, 504 eller 500).

## Filer
`chatt.py` (STROM, LLM_TRANSPORT, TankeFilter, _anropa_llm_strom), `api.py` (chat_post, _chatt_strom, _chatt_html,
_chatt_logg), `static/app.js` (lasStrom), `static/app.css`. Test: `tests/test_chatt_strom.py`.

## Läget
- 2026-11-14 natt: byggt. tests/test_chatt_strom.py (8) gröna; prövat i chromium och firefox mot en falsk modellserver som strömmar (texten växer bit för bit, ingen tanke syns, det färdiga svaret har fet stil och länkar).
- 2026-11-15 natt: committat 750da26 (full172: 1853 passed), driftsatt på demon. Prövat live över HTTPS: händelserna steg kommer medan modellen söker, texten kommer i 212 bitar, inga tankar i texten, klar har den rensade HTML:en. Kvar: ett test för att uppgiften stoppas när webbläsaren stänger anslutningen.
- 2026-11-21: testet tillagt (`tests/test_chatt_strom.py::test_stangd_anslutning_avbryter_modellen`): stängd SSE-ström avbryter bakgrundsuppgiften och modellserveranropet.
- 2026-12-03: beslut av användaren – när verktyg är påslagna hålls all text i `_anropa_llm_strom` kvar tills rundan avslutas utan `tool_calls` (med steget `"Skriver svaret …"` under tiden), så inget mellansvar någonsin kan dyka upp och bytas ut; live-renderad markdown som säkra DOM-noder (`renderaChattMarkdown`) och in-place-byte vid `klar` utan hopp. Verifierat i headless Firefox mot live Strata + full testsvit grön.
