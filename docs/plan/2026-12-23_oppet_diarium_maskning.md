# Öppet diarium: maskning efter offentlighets- och sekretesslagen, när handlingen klassas (2026-12-23)

Användaren 2026-12-23: svärtningen i det öppna diariet tog bort företagsnamn, personal, e-post och raderna Från/Till.
Det var fel. Allt är offentligt om inte en sekretessregel gäller. Det som ska maskas för allmänheten bestäms när
handlingen kommer in och klassas. Det prövas igen när någon begär handlingen, eftersom det beror på vem som begär.
Skannade handlingar visas när inget känsligt står i dem, och maskas som en PDF när något gör det.
Det öppna diariet är avstängt som standard och används inte på internet (kommunens råd: begäran via en särskild
e-postadress). Därför gäller bara offentlighets- och sekretesslagen här, inga särskilda regler för webben.

## Regler

ÖD1. Allt i en allmän handling är offentligt om inte en bestämmelse i OSL gäller för uppgiften. Inget maskas för att
     det är ett namn, en e-postadress, ett telefonnummer eller ett personnummer. Företag, de som arbetar där och
     skolans personal maskas inte. Undantagen är sekretessregler, till exempel 23:2 (elevhälsa, elevstödjande
     verksamhet, en elevs identitet av särskild anledning), 21:1 (hälsa), 21:3 (hot), 39:3 (personalens hemadress),
     31:16 (affärsförhållanden).
ÖD2. Den automatiska svärtningen i bladdra.py (2026-10-10, c1a3701) tas bort.
ÖD3. När AI-stödets sekretessprövning hittar ett lagrum föreslår den maskning för en okänd sökande, med samma
     verktyg som vid en begäran. Rutorna är allmänhetens version (maskning.publik = 1). Hittar prövningen inget
     lagrum maskas inget.
ÖD4. Registratorn läser allmänhetens version på /handlingar/{id}/oppet-kopia. Hen kan ta bort en ruta, byta lagrum,
     maska en text eller rita en ruta, och godkänner sedan eller väljer Visa inte filen. Godkännandet gäller exakt
     det som visas: ändras en fil eller en ruta, ska kopian läsas igen.
ÖD5. En skannad sida maskas som en PDF: den maskinlästa texten hjälper, och det som den missar ritar man en ruta
     över. Sidan visas när en människa har godkänt den.
ÖD6. Vid en begäran prövas handlingen på nytt för den som begär (12 kap. 1 och 3 §§ OSL). Begärans maskning är egen.
     Allmänhetens version ändrar den inte, och den ändrar inte allmänhetens version.
ÖD7. Kön med kopior att läsa visas bara när det öppna diariet är påslaget. Förslagen görs ändå när handlingen klassas.

## Källor

- OSL 23:2, 21:1, 21:3, 39:3, 31:16, 12:1, 12:3 (docs/lagkallor/osl.txt).
- Skolverket, Offentlighet, sekretess, tystnadsplikt och skyddade personuppgifter: elevers namn, personnummer och
  adress är som huvudregel offentliga.
- Kammarrätten om klasslistor: utgångspunkten är att elevers namn, adresser och telefonnummer inte omfattas av
  sekretess (JP Infonet 2021-03-12).
- Kammarrätten om ett LSS-boende i Stockholm: offentliganställdas namn ska bara i undantagsfall hemlighållas
  (allmanhandling.se, personalsekretess).
- HFD 2016 ref. 17: namn på anställda i ett anbud kan vara affärsförhållanden (31:16). Ett undantag, inte en regel.

## Läge

| Del | Läge |
|---|---|
| ÖD1–ÖD2, ingen automatisk svärtning | Klart 2026-12-23 |
| ÖD3, förslag när handlingen klassas | Klart 2026-12-23, provat med påhittade AI-svar i tests/test_maskning_noggrann.py |
| ÖD4–ÖD7, sidan, skannade sidor, begäran för sig | Klart 2026-12-23 (tests/test_bladdra.py) |
| Handlingar som redan är sekretessmarkerade | Inga förslag görs i efterhand. De syns inte i det öppna diariet förrän registratorn maskar dem på sidan, eller handlingen prövas igen |
| Långa handlingar | AI-stödet läser de första 8 000 tecknen i varje fil, som vid en begäran. Registratorn läser resten |

## Tillägg 2026-12-24 (beslut av användaren 2026-12-24: 1–3)

1. **Inget försvinner utan svart ruta.** Det svarta målas på bilden av sidan (redact.apply_redactions). Förut togs varje
   tecken som rutan nuddade bort, så en ruta som gick in lite på nästa rad tog bort hela den raden utan att det syntes.
   Ett tecken som rutan täcker till mer än hälften blir helt svart. Mindre än så: det som ligger utanför rutan syns.
2. **Beslutet stoppas när en ritad ruta eller en text inte är sparad**, på samma sätt som kopian i det öppna diariet.
3. **OSL 31:16** (affärsförhållanden hos ett företag som gör affärer med skolan) finns i listan över lagrum och i lagwikin.
   Tröskeln är hög ("av särskild anledning"). Vanliga offerter, avtal och fakturor är offentliga. AI-stödets första
   prövning föreslår inte lagrummet, men kontrollen kan byta till det.

Hittat vid testet och rättat: **på en sida som är sparad vriden i PDF:en hamnade en ritad ruta fel**, och texten som skulle
maskas syntes. Rutor sparas nu i sidans koordinater före vridning, som texten har. Rutor som ritades på en vriden sida före
rättningen ligger kvar på fel ställe: de visas nu där de verkligen är, och måste ritas om.
