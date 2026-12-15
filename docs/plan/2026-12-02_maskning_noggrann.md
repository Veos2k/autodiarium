# Noggrann maskning, kontrollerad i varv (2026-12-02)

Användaren 2026-12-02: gör maskningsverktyget mer detaljerat, så att AI:n kan maska ända ned till enskilda tecken.
Lägg till en loop där AI:n tittar på resultatet (som bild) och kontrollerar att allt är maskat som den avsåg, inte mer
och inte mindre. Hittar den ett fel rättar den och tittar igen, tills den inte hittar något fel. Testa det sedan.

Samma dag, om regel M2 (docs/plan/2026-11-12_rektorn_bara_nar_det_behovs.md): registratorn lämnar ut det som är helt
offentligt själv, om lagen tillåter det (beslut av användaren 2026-12-02). Lagen tillåter det: OSL 6 kap. 3 § säger
att den anställde som ansvarar för vården av handlingen i första hand prövar om den ska lämnas ut, och låter
myndigheten pröva i tveksamma fall eller när den anställde vägrar eller ställer förbehåll. M2 står kvar.

## Problemet (provbänken tools/granskning_prov 2026-12-02)

`service.maskning_foresla` och **Maska mer** (`POST /api/maskning`) sökte med pymupdf `search_for`: en delsträng, utan
hänsyn till stor bokstav.
- För lite: AI:n maskade "Gustav Gran", och ett senare "Gustav" var läsbart (4–7 av 18 sekretessmarkerade handlingar).
- För mycket: "Liv" maskade också "livet" och "Olivia", "hon" också "honom".
- AI:n såg aldrig resultatet.

## Regler

| Nr | Regel |
|---|---|
| MN1 | En text maskas bara som hela ord (ett ord är bokstäver och siffror). Stor eller liten bokstav spelar ingen roll. Gäller AI:n och Maska mer. |
| MN2 | AI:n kan maska en del av ett ord, ned till enskilda tecken, med `hela_ord: false` (till exempel de fyra sista siffrorna i ett personnummer). En människa ritar en ruta för det. |
| MN3 | Maskar AI:n ett helt namn (två eller tre ord med stor bokstav), maskar koden också varje del för sig som hela ord. Kontrollen (MN5) kan ta bort en del som träffar någon annan. |
| MN4 | Nytt MCP-verktyg `maskning_visa(fil_id, rutor)`. Det sparar ingenting. Det svarar med numrerade träffar (sida, text, orden runt omkring), texter som inte hittades, texten som går att läsa efter maskningen, och en bild per sida med de svarta rutorna och deras nummer. |
| MN5 | Kontroll i varv: efter förslaget tittar AI:n på bilderna och texten och svarar ok, eller vilka nummer som ska bort och vilka texter som ska till. Högst `MASK_VARV` = 4 varv. Det slutar när AI:n inte hittar något fel eller inget ändras. Först då sparas rutorna som förslag (FORSLAG). En människa prövar som förut. |
| MN6 | Kontrollen tänker inte (BV10). Bilderna är 100 dpi, högst `MASK_BILDER` = 4 sidor per fil; texten täcker resten. En bild tar ca 20 s på llamAmpere (prov 2026-12-02). |
| MN7 | Instruktionen är kort och bygger på sunt förnuft: maska det som kan peka ut eleven, familjen eller andra privatpersoner och som lagrummet skyddar, inget annat. Att maska för mycket är också fel. |
| MN8 | Provbänk: `tools/granskning_prov/kor.py --maskning` kör förslag och kontroll på de 18 sekretessmarkerade handlingarna i en kopia av demons databas och räknar läsbara elevnamn, för mycket maskade ord, varv och tid. |
| MN9 | Kontrollen får inte ta bort rutan över ett helt namn (två eller tre ord med stor bokstav) som AI:n själv valde. Ett vanligt ord eller en namndel får den ta bort som förut. Skäl: provet 2026-12-15 med Swift-Qwen4, där kontrollen tog bort alla rutor och bara lade tillbaka förnamnet. Test: `tests/test_maskning_helt_namn.py`. |
| MN11 | I frågan om personal skriver modellen skälet först och listan sedan. Skäl: samma prov, där modellen skrev eleven i listan över personal fast skälet sa "Bella Berg är eleven"; eleven blev läsbar. |
| MN12 | Personal på en annan myndighet som skriver i sitt arbete (till exempel en socialsekreterare), med tjänste-e-post och tjänstetelefon, är inte privatperson och maskas inte. Privat adress och privat telefon maskas. Skäl och källor: J2 i planen 2026-12-15. Test: `tests/test_maskning_myndighet.py`. |
| MN10 | Instruktionen säger att också ett kort mejl från en förälder kan avslöja något känsligt om barnet. Skäl: samma prov, där ett mejl om att en elev blev knuffad inte maskades alls. |

Utan en modell för kontrollen (testernas falska modeller) går maskningen som förut: förslaget sparas direkt, men
med MN1 och MN3.

## Läget

| Steg | Status |
|---|---|
| Plan | Klar 2026-12-02 |
| Röda tester | Klara: `tests/test_maskning_noggrann.py` (7 tester, också Maska mer via HTTP och revisorn nekas) |
| Kod MN1–MN7 | Klar, inte incheckad: `redact.hitta`, `redact.visa`, MCP-verktyget `maskning_visa`, `ask_llm(bilder=)`, `agent._kontrollera_maskning`, Maska mer med hela ord. Hela sviten grön (full233, 2289). Kontrollen prövar inte om bedömningen (första provet: den tog bort föräldern i en förälders eget mejl); den jämför med det AI:n bestämde |
| Provbänk MN8 | Körd 2026-12-02 på de 18 handlingarna (`/tmp/natt/v3/mp/`). Läsbara elevnamn efteråt: gamla verktyget 5 av 18 handlingar, nytt utan kontroll 1 ("Wilmas"), nytt med kontroll 0. Tid per handling: 15 s utan kontroll, 64 s med (12 handlingar 1 varv, 5 handlingar 2 varv). Kontrollen tog bort onödiga rutor för initialer ("V E" maskade varje "e"; nu rättat i koden). Kvar: personalens namn (t.ex. Eva Elevhälsa, Karl Kurator) och ordet "Klasskamraten" maskas fortfarande ibland, också med kontroll. Beslut av användaren 2026-12-02: kontrollen är på, och personalens namn maskas inte. Första försöket (kontrollen med bilder fick själv ta bort personalens namn) gjorde eleven läsbar i 4 av 10 handlingar. Nu: en egen fråga utan bilder före kontrollen (`agent._utan_personal`, osäker = inte personal), och kontrollen jämför bara med det AI:n bestämt. Prov på 10 handlingar (`/tmp/natt/v3/mp_personal2/`): inga läsbara elevnamn, personalen omaskad i alla 7 handlingar med personal, cirka 74 s per handling |
| Flera lagrum (2026-12-07) | Klar: en handling markerad med flera lagrum (t.ex. OSL 23:2 och 23:2 st.2) fick bara prövningens lagrum på rutorna, och beslutet sade att det andra lagrummet saknade maskning. Nu väljer AI:n lagrum per ruta bland handlingens lagrum (`agent.foresla_maskning`), och kontrollen körs per lagrum. Test: `test_varje_ruta_far_lagrummet_som_skyddar_den` |
