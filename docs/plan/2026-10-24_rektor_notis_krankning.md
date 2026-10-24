# Rektorn får en kort notis om kränkning, automatiskt (2026-10-24)

Från användaren 2026-10-24: "Rektorn behöver bara en kort notis om att en kränkning har hänt, så det borde ske
automatiskt med länk till ärendet ... Det ska helst inte finnas någon annan information i själva notismailet än att en
kränkning skett och länken till ärendet. Steget att skicka manuellt till rektor tas bort. För att rektorn ska se
ärendet så måste hen logga in. Notis via e-post till rektor ska skickas enbart vid kränkningsärende antingen via /anmal
eller om det skapas av någon som är inloggad."

## Uppgifter

- [x] D1 eht.meddela_rektor_krankning(conn, aid, utom=None): varje aktiv rektor (BESLUTSFATTARE) får en notis i
  diariet och ett mejl. Ämne "En kränkning har anmälts", text bara det och länken (inget nummer, inga namn, ingen
  sort eller plats). Avsändare Diarium [Kränkning]. En gång per händelse (notis eht_krankning). Inte till den som
  skapade ärendet.
- [x] D2 Vägarna: POST /api/arenden med typ KRANKNING (inloggad), och /anmal när AI-stödet sorterar anmälan som
  kränkning (eht_ai.sortera_anmalan). Inte för ärenden som systemet skapar av ett larmat mejl.
- [x] D3 Steget Informera rektorn tas bort som utskick: mallen heter "Dokumentera vad som hände" och knappen "Spara".
  Fälten finns kvar (statistiken om var och hur, och anmälan till huvudmannen bygger på dem; AI-stödet fyller i dem
  från anmälan). Ingen VERKAN.
- [x] D4 Övriga mejl till rektorn om elevärenden tas bort: "Ny anmälan" mejlas bara till elevhälsan (rektorn har
  notisen i diariet); Dokumentera skadan mejlar inte rektorn (notisen i diariet finns kvar). Mejlen som var och en
  själv valt under Mitt konto (Väntar på dig, Påminnelse) ändras inte.

## Logg
- D1–D4 klara. eht.meddela_rektor_krankning (notis eht_krankning, mejl "En kränkning har anmälts" + länk, avsändare
  Kränkning, en gång per händelse, inte till den som skapade). Anropas i POST /api/arenden (typ KRANKNING) och i
  eht_ai.sortera_anmalan när typen blev KRANKNING. INFORMERA_REKTOR heter Dokumentera vad som hände, knappen Spara,
  ingen VERKAN. Dokumentera skadan: bara notis i diariet. Ny anmälan mejlas bara till EHT.
  tests/test_eht_rektor_notis.py; gamla tester uppdaterade med skäl.
- Klart: 56ad587 driftsatt. Tillägg: efter inloggningen tillbaka till länken (kakan efter_inlogg), så att länken i mejlet leder till ärendet.
