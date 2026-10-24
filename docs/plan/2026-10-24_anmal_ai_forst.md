# Anmälan med AI först, anmälan i varje elevs ärende, kontroll av AI-texten (2026-10-24)

Från användaren 2026-10-24 (efter P1–P5 i 2026-10-24_eht_per_elev.md).

## Uppgifter

- [x] A1 Anmälan i varje elevs ärende. "Borde inte samma handling länkas in i varje enskild ärende så att man kan följa
  alla steg oavsett vilken elev man utgår ifrån?" Beslut: det som kom in (anmälan, mejlet som larmade) gäller hela
  händelsen och länkas in i varje ärende i händelsen (tabell `handling_lank`). Det skolan skriver (formulären) gäller en
  elev och står bara i den elevens ärende. Länken visas i handlingslistan med "samma handling som i 2026-NNNN", filen
  går att öppna, och AI-stödet läser den som underlag. Sekretessen prövas som förut, per handling och elev.
- [x] A2 AI-stödet kontrollerar sig själv. "Att AI:n blandade ihop en sådan sak är allvarligt och behöver förebyggas."
  Två steg: (1) först skriver modellen ut fakta, vem som sa eller gjorde vad, ordagrant ur underlaget, och skriver
  texten utifrån dem; (2) ett andra anrop jämför varje mening med underlaget och rättar fel person, fel ordning och
  sådant som inte står där. Det som rättades visas för människan. Gäller steg 3 i utredningen och formulären som
  AI-stödet fyller i ur ärendet. Regeln står också i systemprompten för alla anrop i eht_ai.
- [x] A3 Formateringsfel (skärmbild 10-09-23): siffrorna i stegen i utredningen står utanför rutan.
- [x] A4 /anmal med AI först. "Väldigt få anmäler något om det ser avancerat och svårt ut." Så få fält som möjligt: vad
  har hänt (med egna ord), vem du är, namn och kontakt (frivilligt utom för personal). AI-stödet sorterar: sort (en av
  de 20 i ANMAL_GRUPPER, alltså ärendets typ och mall), eleverna, när, var, hur, vad som gjordes direkt, och en saklig
  sammanfattning. Sedan fyller AI-stödet det första formuläret i varje ärende enligt mallen för ärendets typ.
  Anmälarens egna ord står i original: handlingen (PDF:en) är bara det som kom in, och ärendesidan visar texten
  ordagrant bredvid AI-stödets sortering, som är märkt som AI. Svarar AI-stödet inte: Anmälan till elevhälsan
  (ELEVHALSA), och ärendet säger att sorten inte är bestämd.
- [x] A5 Statistiken: välj ett eller flera läsår. Flera läsår: siffrorna gäller alla valda, diagrammen visar en stapel
  per läsår. Ett läsår: som förut, med samma tid förra läsåret.
- [x] A6 Flimret är kvar (skärmbild 10-17-13: rutor saknas, i rektanglar). Grafikminnet: 24 091 av 24 576 MiB
  upptaget, Strata 21,6 GB. Sidan kan bara minska sin del: ta bort backdrop-filter i toppmenyn. Inga ändringar i GPU.

## Ordning

A3, A1, A2, A5, A6, A4. Fullt test, commit, driftsätt, prova live.

## Logg
- A3 klar: .eht-tresteg nollställde vänstermarginalen; nu 1.5rem.
- A1 klar: handling_lank, länkas i service.eget_elevarende (bara INKOMMANDE), visas med "Samma handling som i", AI-underlaget läser den. Test i test_eht_per_elev.py.
- A2 klar: eht_ai.kontrollera (andra anropet: påståenden med citat ur underlaget, sedan rättad text och vad som ändrades).
  Används i fyll_uppgift (textfälten som AI skrev) och formulera_falt. Sidan visar vad som rättades, eller att kontrollen
  inte blev gjord. Systemprompterna säger också att kontrollera vem som sa vad. Riktig AI på samma svar: "Enligt Hanna
  skojade hon bara" (rätt). Kontrollen tar nu också bort värdeord som "oberoende", "erkänner". Steg 3 tar ca 90 s.
- A5 klar: läsår som kryssrutor; flera läsår ger en kolumn och en stapel per läsår, ingen jämförelse med förra läsåret.
- A6: backdrop-filter borttaget (toppmenyn, instruktionen, tillbaka-länken). Mer kan sidan inte göra: grafikminnet är fullt.
- A4 klar: /anmal har bara vad (egna ord), vem du är, och frivilligt namn och kontakt. Ärendet skapas som Anmälan till
  elevhälsan; efter svaret sorterar AI-stödet i bakgrunden (eht_ai.sortera_anmalan): sort ur ANMAL_GRUPPER (typ och
  rubrik, bara så länge ärendet saknar uppgifter), sammanfattning, det första formuläret för typen enligt mallen, och
  kontrollen mot anmälarens ord. Original ordagrant i anmalan_data.original och i handlingen. Ärendesidan #anmalan.
  Natten sorterar det som missades (sortera_alla), knappen Sortera nu/igen (POST /api/eht/arenden/{id}/sortera).
  Riktig AI: en anmälan om en bild i Snapchat blev NATKRANKNING på 53 s, med datum (i går), allvar, plats, hur, direkt.
- Fynd i provet: "Hanna Holms mobil" (genitiv) hittades inte. hitta_personer läser nu också ordet utan -s.
- Kontrollen listade språkrättelser ("la" till "lade") som rättelser; nu bara fakta.
- full62: 1452 gröna.
