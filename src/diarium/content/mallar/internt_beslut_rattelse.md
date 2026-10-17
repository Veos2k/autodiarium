id: internt_beslut_rattelse
kategori: internt
taggar: ["internt", "rattelse", "beslut"]
variabler: ["handling_id", "falt", "gammalt_varde", "nytt_varde", "orsak", "godkant_av", "datum"]
nar_anvands: Registratorns beslut att godkänna en rättelse av en granskad uppgift i diariet.
---

# Beslut om rättelse i diariet

Handling: {{handling_id}}
Fält: {{falt}}
Tidigare värde: {{gammalt_varde}}
Nytt värde: {{nytt_varde}}

## Beslut
Uppgiften rättas.

## Skäl
{{orsak}}

Det tidigare värdet finns kvar i loggen. Själva filen ändras aldrig. Rättelsen syns i diariet från och med i dag.

Godkänt av: {{godkant_av}}
Datum: {{datum}}
