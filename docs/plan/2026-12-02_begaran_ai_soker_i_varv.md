# AI-stödet söker i flera varv efter handlingarna i en begäran (2026-12-02)

Användaren 2026-12-02: AI-stödet ska söka mer öppet, som en loop: söka, titta på träffarna, söka igen med bättre eller
smalare ord, och föreslå först när det är nöjt. Och: när en handling med begränsad behandling (GDPR art. 18) träffar
ett sökord ska rutan AI-stödet säga det, utan att AI-stödet läser handlingen. Valen om hur det byggs är seniorens
(beslut: den här planen).

Fallet som visade felet (demon 2026-12-02): begäran 5 i ärende 2026-0017, "kopior av skolans sparade handlingar som
rör alkohol". AI-stödet sökte bara på "alkohol", fick handling 61 ("Anmälan om oro för elev – årskurs 9", texten
nämner alkohol) bland träffarna, men valde bort den. Det såg bara beskrivningen, inte ärendets rubrik eller var ordet
stod. Dessutom kom sekretessmarkeringen fram som en rad tecken (`[, ", O, S, L, …`), eftersom sökningen gav den som
text och inte som lista.

## Så söker AI-stödet

| # | Regel |
|---|---|
| BV1 | AI-stödet söker i **varv**. Varje varv är en fråga till modellen, som ser begäran, sina anteckningar, vad det redan har sökt på och de nya träffarna. Modellen svarar med nya sökord, sökord att se nästa sida för, handlingar att läsa mer av, vilka träffar som troligen hör till begäran, en anteckning till nästa varv, och om den är klar |
| BV2 | Sökningen slutar när modellen säger att den är klar, när den inte ber om något nytt, när de troliga är desamma som i varvet före (från varv 3), eller vid taket: **högst 4 varv, 30 sökningar (sökord och sidor), 12 lästa handlingar, 15 sökord i första varvet och sedan 6 per varv**. Samma sökord söks aldrig två gånger. Modellen får veta att sökningen redan hittar böjningar och sammansatta ord. Anteckningen är högst 150 tecken. (Ändrat 2026-12-02, användaren: 8 varv var för långsamt; provbänken visade rätt handlingar efter varv 2.) |
| BV10 | AI-stödet i en begäran tänker inte (`agent.ASK_LLM_UTAN_TANKE`) när det söker och granskar handlingarna av handlingarna (känslighet, lagrum, maskning, också för handlingar som en person lägger till). Valet tänker sedan 2026-12-15, se BV11. Beslut av användaren 2026-12-02: tanken gav inte fler rätt men tog dubbelt så lång tid (provbänkarna `tools/begaran_prov` och `tools/granskning_prov`: per sekretessmarkerad handling 26 s utan tanke mot 52 s på low) |
| BV11 | Valet av handlingar bland kandidaterna tänker (`agent.begaran_val_llm()`, `DIARIUM_BEGARAN_VAL_TANKE=0` stänger av). Kandidaterna står utan nummer framför sig (`- [id] …`), med sökordet som hittade dem. Skäl (provbänken `tools/begaran_prov` med Swift-Qwen4, 2026-12-15): utan tanke valde modellen ett protokoll från fel månad och handlingar som bara hittades med ett annat ord ("vin" i en begäran om alkohol), och numreringen fick den att välja positionen i listan i stället för id. Med tanke: 8 av 8 fall rätt, 0 extra, inte långsammare. Användaren bad 2026-12-15 om att ställa in tankenivån så att proven blir rätt |
| BV3 | En träff visar för modellen: id, datum, beskrivning, ärendets nummer och rubrik, sekretessmarkeringen (som lista), i vilka fält ordet träffade och ett kort utdrag ur texten där ordet står. Varje sökning säger hur många träffar det finns och vilken sida som visas ("visar 1–20 av 57") |
| BV4 | Att läsa mer av en handling går via `handling_hamta`, som förut: läsningen loggas (READ för en sekretessmarkerad handling). Modellen ser de första 3 000 tecknen av texten |
| BV5 | Till sist väljer modellen bland alla handlingar den har sett, som förut med id låsta till listan (högst 60, de troliga först). Den djupa granskningen av de valda handlingarna (känslighet och lagrum) och förslaget om maskning är oförändrade. AI-stödet lämnar aldrig ut något: en människa går igenom förslaget |
| BV6 | **Alla sökord loggas och visas**: varje sökning står i granskningsloggen (MCP-verktyget `begaran_sok`, med begärans id), och alla sökord står i rutan AI-stödet och i underlaget för svaret (högst 30, som taket i BV2) |
| BV7 | Handlingar med **begränsad behandling** (GDPR art. 18) och gallrade handlingar når aldrig modellen, varken i träffarna, i utdragen eller när den läser (som förut, beslut av användaren 2026-11-04) |
| BV8 | **Begränsade handlingar som träffar ett sökord** (användaren 2026-12-02): rutan AI-stödet på begärans sida säger hur många det är och länkar till dem, så att en människa prövar dem själv. Det räknas när sidan visas, från sökorden, och inte av modellen: modellen får varken id, innehåll eller antal. Bara personal som ser begäran ser rutan |
| BV9 | En registerbegäran (GDPR) söker som förut alltid också på avsändarens adress och namnet i brevet, och i ärendenas deltagare |

## Inte ändrat

- 25 kap. OSL (elevhälsans medicinska del) gäller bara tjänstebegäran (TJ5, TJ14). Skolsköterskan och skolläkaren för
  journal i ett eget system, utanför diariet (användaren 2026-12-02), så begäran om allmän handling har ingen egen
  spärr för det.
- MCP-verktyget `sok` ger fortfarande en lista med högst 20 träffar. Sekretessmarkeringen kommer nu som lista.

## Test

- `tests/test_begaran_varv.py` (röda före ändringen): en modell med manus (ingen riktig modell) söker i flera varv och
  hittar alkoholfallet via ärendets rubrik och utdraget; taken i BV2; att ett sökord inte söks två gånger; nästa sida;
  sekretessmarkeringen som lista; begränsade handlingar syns aldrig för modellen; rutan visar antalet begränsade
  träffar för registratorn, och revisorn ser inte begäran (403).
- `tests/test_begaran_ai.py` (grind) går igenom utan ändring.
- Provbänk med den riktiga modellen: `tools/begaran_prov/`, gamla och nya sättet, med och utan tanke.

## Läget

- 2026-12-02: planen skriven. Testerna (`tests/test_begaran_varv.py`, 7) var röda först, nu gröna. Byggt: varven i
  `agent._begaran_sok_i_varv`, MCP-verktyget `begaran_sok`, `service.begaran_sok` och `begaran_begransade_traffar`,
  rutan på begärans sida, sekretessmarkeringen som lista i `sok`. Också: `begaran_vantande` gav handlingar med
  begränsad behandling som kandidater från tidigare kontakt; nu inte (BV7). Full körning 228: 2279 gröna.
  Provbänken `tools/begaran_prov/` körs (gammalt mot nytt, med och utan tanke).
