# Ärenden och samlingsärenden

## Syfte
Koppla handlingar till rätt ärende eller skapa nytt/samlingsärende.

## Trigger
Ny klassad handling som behöver kopplas till ärende.

## Steg
1. Sök befintliga ärenden: `arende_sok(fraga="ämne")`
2. Om match: `handling_koppla(handling_id, arende_id)`
3. Om nytt ärende behövs: `arende_skapa(rubrik, typ, process_kod)`
4. Om inget specifikt ärende: skapa/koppla till samlingsärende

## Samlingsärenden
- Skapas per process och år
- Rubrik: "Allmän information 2027"
- Typ: "SAMLING"
- För lösa handlingar som inte passar i specifika ärenden

## Ärenden för begäran
- TF-begäran: typ "BEGARAN_TF"
- GDPR-begäran: typ "BEGARAN_GDPR"
- Skapas automatiskt av `begaran_skapa`

## Avsluta ärende
- När ärendet är slutbehandlat: `arende_avsluta(id, motivering)`
- Admin kan återöppna
