# Demovideon 2026-12-07: uppföljning av fynden

Källa: inspelningen av videon "Från mejl till logg" 2026-12-07. Användaren bad samma dag att fynden rättas.
Testerna står i `tests/test_videouppfoljning.py`.

| # | Fynd | Orsak | Rättelse | Status |
|---|---|---|---|---|
| V1 | AI-stödets skäl visade interna koder (`KRANKNING_DISCIPLIN_ELEVSTOD`, `HALSA`, `(STORT)`) | Modellen skriver kategorierna ur sitt svarsschema i skälet | `katalog.KATEGORI_NAMN` ger varje kategori ett svenskt namn. `katalog.ren_motivering` byter koderna mot namnen när skälet sparas (`service.klassa`, `service.sekretess_forslag_spara` och AI-stödets säkerhetsskäl). Ett test kräver att listan har samma nycklar som `agent.KANSLIGA_KATEGORIER` | Klar |
| V2 | Stavfelet "galler" i skälet | Katalogen till AI:n var JSON med fältnamnet `galler_inte`, och modellen skrev av det | Katalogen skickas som text med svenska rubriker (`katalog.katalog_text`, "Avgränsning:"). Kontrollens systemprompt säger samma ord | Klar |
| V3 | "AI:n är osäker: AI:n är osäker: …" | Prefixet lades till en gång per osäkert lagrum | Prefixet läggs till en gång; varje olikt svar från kontrollen står en gång | Klar |
| V4 | Sekretessprövningen "varierade": ibland OSL 23:2, ibland "ingen sekretess" efter "Pröva nu" | Inte slumpen: AI-anropen har redan `temperature: 0`, och sex körningar av känslighetspasset på videons mejl gav samma lagrum varje gång (texten i skälet skiljer sig lite). Felet var ordningen: "Pröva om" klassar först om handlingen, och klassningen skrev över markeringen med sitt eget (ofta tomma) förslag. Medan sekretessprövningen väntade var "Ingen sekretess" ikryssad | Klassningen tar inte bort en markering som redan finns (som K5 för Personalingången, och som sekretessprövningen). Finner prövningen sedan inget, flaggas markeringen som tveksam för registratorn. Medan prövningen väntar är "Ingen sekretess" inte ikryssad. Förslag, inte beslutat: en registrator som vill ta bort markeringen gör det själv | Klar |
| V5 | Revisorn såg bara hela loggen (CSV), inte loggen för en handling | Ingen vy fanns | Handlingssidan visar revisorn "Loggen för handlingen": när, vem och vilka fält. Värdena visas inte, eftersom de kan bära det som är dolt för revisorn. Förslag, inte beslutat | Klar |
| V6 | En maskningsrutas lagrum gick inte att ändra | Rutan kunde bara tas bort | `POST /api/maskning/{id}/lagrum` (ADMIN, BESLUTSFATTARE) och ett val i rutlistan på beslutssidan. Bara förslag (status FORSLAG); ändringen loggas med gammalt och nytt lagrum | Klar |
| V7 | Oanvänd import av `TILL_MOTTAGAREN` i `service.py` | Rest efter c27e132 | Borttagen | Klar |

Ändrade äldre tester:
- `tests/test_dold_beskrivning.py`: en ny AI-klassning slutade förut dölja avsändaren. Med V4 döljs den fortfarande.
  Testet gäller att beskrivningen döljs, och det kontrolleras som förut.
- `tests/test_beslut_fatta.py`: testet tog det första valet `name="lagrum"` på sidan. Med V6 har rutlistan ett eget val
  före formuläret, så testet väljer nu valet i Maska mer-formuläret. Kontrollerna är desamma.
