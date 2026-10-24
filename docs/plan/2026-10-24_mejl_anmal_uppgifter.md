# Avsändarnamn i mejlen, AI kopplar personer i anmälan, uppgifter först när ärendet är taget, AI-rubrik (2026-10-24)

Från användaren 2026-10-24 (efter 2026-10-24_anmal_ai_forst.md).

## Uppgifter

- [x] C1 Avsändarnamnet. "Det står nu alltid Diarium [logga in] ... Det borde vara olika beroende på vad för typ av
  mail som skickas." epost.skicka får `avsandare` (texten i hakparentesen) och varje väg sätter sin egen:
  Ditt konto, Nytt lösenord, Inloggningskod, Bekräfta e-post, Provmejl, Väntar på dig, Påminnelse, Kalendariet,
  Svar på begäran, Ny anmälan, Kvitto på anmälan, Elevhälsan (informera rektorn), Anmälan till huvudmannen.
  Utan avsändare: bara "Diarium".
- [x] C2 AI kopplar personerna i anmälan. "AI ska försöka lägga in så mycket information den kan i ärendet automatiskt,
  till exempel matcha de inblandade personerna mot rätt elev/personal." Skärmbild: "Anton B i klass 8B" och "Lisa i
  klass 8B" blev inte deltagare. AI-stödet skriver ut personerna som nämns (namn som det står, roll, klass); koden
  söker i registret (förnamn, efternamnets början, klass). Bara en träff: deltagare (aktör AI). Flera träffar: Oklara
  namn, en människa väljer. Ingen träff: inget. Ett namn som inte står i anmälan räknas inte (AI hittar inte på).
  Sidan visar vilka AI-stödet kopplade, så att en människa kan kontrollera.
- [x] C3 Uppgifter först när någon har tagit ärendet. "Det är lätt hänt att någon fyller i olika uppgifter för att
  förbereda, sedan tar någon annan ärendet och då läggs föreslagna uppgifter till och det blir dubletter."
  Ett elevärende utan ansvarig: ingen Lägg till en uppgift (sidan säger varför), och POST /api/arenden/{id}/uppgift
  svarar 409. Att sätta ansvarig under Byt ansvarig ger typens uppgifter, som Jag tar ärendet.
- [x] C4 Anmälan på ärendesidan i samma stil som resten (skärmbild 10-58-01): samma kort med färgrand och punkt,
  samma lista som Typ/Status överst, knappen på samma plats som i andra kort.
- [x] C5 Rubriken i Nytt elevärende formuleras av AI-stödet, med pilen tillbaka till originalet, som i diariets Nytt
  ärende (data-formulera="arende_rubrik"), men med regler för elevärenden: inga namn, sort och årskurs eller klass.

## Ordning

C1, C3, C5, C4, C2. Fullt test, commit, driftsätt, prova live.

## Logg
- C1 klar: epost.skicka(..., avsandare) och epost.avsandarnamn. Etiketter: Ditt konto, Nytt lösenord, Bekräfta e-post,
  Inloggningskod, Provmejl, Påminnelse, Väntar på dig, Kalendariet, Svar på begäran, Rättelse av svar, Ny anmälan,
  Kvitto på anmälan, Anmälan till huvudmannen, Information till rektorn (eht._mejla, standard Elevhälsan).
  Test test_epost_installning (det gamla [logga in]-testet ersatt, med skäl).
- C3 klar: service.uppgift_lagg_till vägrar (409) i ett elevärende utan ansvarig och utan uppgifter; arende_tilldela ger
  typens uppgifter när ett elevärende utan uppgifter får en ansvarig. Sidan döljer Lägg till en uppgift
  (#lagg-till-uppgift) och säger #uppgifter-vantar. tests/test_eht_uppgift_efter_ta.py.
- C5 klar: formulera.FALT["elevarende_rubrik"] (diariets regler + enhetlig form "Vad – klass", enkla ord). #ny-rubrik i
  eht.html och eht_kort.html har data-formulera. Test test_formulera::test_elevarendets_rubrik_renskrivs.
- C4 klar: #anmalan och #handelse har fas-ram fas-in (förut saknades färgen: punkten var osynlig men tog plats, så
  rubriken stod indragen), rubriken "Anmälan från webben" med hjälp, sorteringen som dl.uppgifter som Typ/Status.
- C2 klar: eht_ai.sortera_anmalan, anrop 1 ger också "personer" (namn som det står, roll, klass). eht.matcha_namn (förnamn,
  efternamn eller dess första bokstav, klass; namnet måste stå i anmälan) och eht.anmal_koppla_personer (en träff:
  deltagare med aktören AI, flera: oklara_namn; bara när händelsen inte har uppgifter). anmalan_data.ai_personer visas
  som #anmal-personer. Tester i test_eht_anmal.py.
- Klart: f14b6c2 (full65: 1460 passed), driftsatt. Prov med riktig AI: "Adam A i klass 7A" och "Bella i 7A" blev rätt elever, var sitt ärende, 55 s.
