# Nattrundan 2026-10-23/24: frågor, huvudman, avgifter och en interaktiv introduktion

Beställt av användaren 2026-10-23 kl. 22.15, innan hen gick och lade sig: "Vänta inte på beslut från mig, utan bygg klart
allt så kan jag testa och kommentera resultatet imorgon." Den här filen är planen och loggen. Den uppdateras efter varje
steg, så att en annan modell eller session kan fortsätta (se Status och Nästa steg längst ner).

Bas: commit `86c61cf` (live på demon). Repo `~/projects/autodiarium`, demo `~/projects/autodiarium-demo` (port 8099).
Testsviten: `PATH=.venv/bin:$PATH timeout 1500 .venv/bin/python -m pytest -q -p no:cacheprovider --no-header`.
Driftsättning: se AGENTS.md och `docs/how-to/`.

## Uppdragen (användarens ord i korthet)

| # | Uppdrag | Del |
|---|---|---|
| U1 | "Frågor att ställa": en fråga per rad, lätt att svara på en i taget. Frågorna ska lirka fram varför problemet uppstod och leda till en diplomatisk lösning och en bättre situation för eleverna, "inte att det ska låta bra eller enbart följa lagen". | A |
| U2 | Formateringsfel: ett fält i samtalsraden är inte lika högt som de andra. | A |
| U3 | Siffran 1 i en cirkel (samtalsraden) är otydlig: gör det tydligt att det är samtal nummer 1. | A |
| U4 | Idag: "Sedan sist" ska vara hopfälld från början. | A |
| U5 | Inställningar → Huvudman (systemadmin): AI-stödet hämtar uppgifterna själv, till exempel från organisationsnumret (adress, telefon, öppettider, från skolans webbplats, allabolag, hitta osv). | B |
| U6 | Avgifter för utlämnande: kommunens/statens avgifter som standard. | A |
| U7 | En interaktiv introduktion (tutorial) per roll: startar första gången man loggar in, går att starta själv. Extremt tydlig, modern, för alla slags människor. Byggd av huvudmodellen. | C |

## Beslut som seniorn tog (användaren sover; allt går att ändra i morgon)

- **U1.** "Frågor att ställa" blir rader: *Till vem*, *Fråga*, *Svar* (8 rader, tomma hoppas över). Gammalt sparat
  utkast (en text) delas upp i frågor, en per rad. AI-stödets frågor bygger på ett relationsinriktat (restorativt)
  samtal: vad hände, vad tänkte och kände du då, vem har påverkats och hur, vad behöver du, vad kan göras för att det
  ska bli bra, plus frågor om orsaken (vad hände innan, har något förändrats, hur är det mellan eleverna i vanliga
  fall). Öppna frågor, inga ledande frågor, inga skuldfrågor ("varför gjorde du så?"). Frågorna riktas till rätt
  person (den utsatta, den som utsatte, vittnen, vårdnadshavare).
- **U5.** Källorna, i ordning: (1) Skolverkets öppna Skolenhetsregistret (inget konto, ingen nyckel): huvudmannens namn,
  adress och skolenheterna med adress, telefon, e-post och webbplats. (2) Skolans egen webbplats (adressen från
  registret): AI-stödet (den lokala modellen) läser sidan och hittar telefontider och öppettider. (3) Brave Search om
  systemadministratören har lagt in en API-nyckel (Brave kräver en nyckel; den kostar inget i den fria nivån men kräver
  ett konto). Allabolag och hitta.se läses inte direkt: deras villkor tillåter inte automatisk hämtning. Inget sparas
  förrän människan har sett förslaget och klickat Spara.
- **U6.** Avgifterna följer avgiftsförordningen (1992:191) 15–16 §§, som de flesta kommuner också använder: de första
  9 sidorna är gratis, 10 sidor kostar 50 kr och varje sida därutöver 2 kr. Det blir standard när inget annat är
  inställt, och en befintlig tom inställning fylls i.
- **U7.** Egen motor (ingen extern bibliotek, CSP tillåter bara egna skript): en dialog med strålkastare på den del av
  sidan som steget handlar om, Nästa/Tillbaka/Avsluta, stegräknare och framstegsrad, tangentbord (pilar, Esc),
  fokus i dialogen, skärmläsartext, fungerar på mobil, respekterar "mindre rörelse". Stegen står i Python
  (`tur.py`), per roll, och kan gå över flera sidor. Startar första gången (kolumnen `anvandare.tur_klar_at`), och
  från kontomenyn ("Visa introduktionen"). Enkel svenska, korta meningar, ett steg = en sak.

## Status

- [x] A: U1, U2, U3, U4, U6 (klart, testat; committas tillsammans med B)
- [x] B: U5 huvudmannens uppgifter (klart, testat i webbläsare mot Skolverkets riktiga API)
- [x] C: U7 introduktionen
- [x] Rapport till användaren (svenska, enkelt språk): /tmp/natt/v3/rapport.md

## Logg

- 22.20 Planen skriven.
- 22.55 A klart. U1: `eht_mallar._FRAGOR` (rader till/fråga/svar, 8 st), `eht_ai.FRAGOR_RAD` (sju steg: vad hände,
  vad hände innan, hur det brukar vara, tankar och känslor, vem påverkas, vad behövs, vad kan var och en göra),
  `eht_ai.sla_ihop_fragor` (modellen upprepade varje fråga per elev), `eht_mallar.normalisera` (gammal text →
  rader). Prov med lokala modellen på ärende 2026-0011: 8 olika, konkreta frågor. U2: select var 45,2 px, nu 46 px
  (`min-height` i `.eht-rad-falt`). U3: "Samtal 1", "Fråga 1", "Åtgärd 1" i stället för cirkeln; "Lägg till fler
  samtal (upp till 4)". U4: `_idag_sedan_sist.html` är `details.fallbar` utan `open`. U6: `db.init_db` sätter
  `STATENS_AVGIFTER` en gång (`avgift_standard_satt`); `test_avgift` ändrat avsiktligt.
- 23.45 B klart. `huvudman_hamta.py` + `GET /api/installningar/huvudman/hamta` (GET: inget ändras, och app.js
  laddar om sidan efter varje lyckad POST). Mall `_huvudman_forslag.html`: tabell med förslag, nuvarande värde och
  källa; "Fyll i de valda" fyller formuläret, som sparar sig självt. Skolverkets API v1 (`/huvudman/{orgnr}`,
  `/skolenhet/{kod}`); v2 gav 404. Öppettider: AI-stödet läser skolans webbsida, och bara siffror som står där
  godtas. Brave: miljövariabeln `BRAVE_API_KEY` (Brave kräver konto; fri nivå finns). Prov: Stockholms kommun +
  Elinsborgsskolan gav namn, orgnr, adresser, e-post, telefon; sidan hade inga öppettider (rätt att inget föreslogs).
- 23.50 Full svit (full56) före commit av A+B.
- 00.05 full56: 1418 passed, 2 avgiftstester föll (de satte avgifterna själva, nu förvalda): anpassade med skäl i testet.
  A+B committat och driftsatt: 6258490. Kontrollerat live: Hämta-knappen, Skolverket-svar, Sedan sist hopfälld.
- 00.10 C påbörjad (rundturen).
- 00.50 C byggd: `tur.py` (steg per roll: ADMIN 12, SYSADMIN 14, BESLUTSFATTARE 9, REVISOR 7, EHT 10),
  `GET /api/tur`, `POST /api/tur/klar`, kolumn `anvandare.tur_klar_at`, motor sist i app.js, CSS sist i app.css.
  Startar av sig själv första gången (body data-tur-auto), inte i Visa som. Startas igen från Mitt konto
  (#rundtur), kontomenyn (systemadmin) och Hjälp. Tillgänglighet: role=dialog, aria-modal, fokus på rubriken,
  fokusfälla med Tab, inert på resten av sidan, pilar/Enter/Esc, minskad rörelse, forced-colors. Mobil: rutan
  längst ner, eller längst upp när delen som visas är i nedre halvan. Provat i Playwright: alla steg som
  registrator och systemadmin (1280 px), EHT (390 px), revisor (Tab, Esc, starta igen). Inga JS-fel.
  Tester: tests/test_tur.py (varje rolls mål finns på sidan, EHT ser bara EHT, Visa som, ej inloggad).
- 00.55 Full svit (full57).
- 01.10 full57: 1423 passed + 2 listor över personliga vägar fick /api/tur och /api/tur/klar (skäl i testet).
  C committat och driftsatt: b8ddd32. Kontrollerat live: rundturen startar för Rita och Eva, /api/tur svarar.
  Morgonrapport: /tmp/natt/v3/rapport.md. NATTEN KLAR.
