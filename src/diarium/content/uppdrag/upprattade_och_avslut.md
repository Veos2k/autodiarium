# Upprättade handlingar och ärendeavslut (P6)

## Syfte
Hantera utgående handlingar och avsluta ärenden.

## Upprättade handlingar
- Beslut, protokoll, utredningar som skickas ut
- Kommer in via BCC eller uppladdning
- Klassas som UPPRATTAD
- Upprättandetidpunkt: när expedierat, eller när ärendet är slutbehandlat

## Ärendeavslut
- När ärendet är slutbehandlat: `arende_avsluta(id, motivering)`
- Regler per process när ett ärende avslutas
- Admin kan återöppna
- AI:n avslutar direkt; Admin kan ångra

## Viktigt
- Utkast och AI:ns anteckningar sparas i audit_logg, inte som handlingar
- Beslutsdokumentet sparas som en upprättad handling i ärendet
