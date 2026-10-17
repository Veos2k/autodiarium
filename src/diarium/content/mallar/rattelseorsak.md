id: rattelseorsak
kategori: rattelse
taggar: ["rattelse", "orsak"]
variabler: ["handling_id", "falt", "gammalt_varde", "nytt_varde", "orsak"]
nar_anvands: När AI:n eller registratorn föreslår en rättelse av en granskad uppgift. Orsaken är obligatorisk.
---

# Förslag om rättelse

Handling: {{handling_id}}
Fält: {{falt}}
Nuvarande värde: {{gammalt_varde}}
Föreslaget värde: {{nytt_varde}}

Orsak (välj och förklara):
- Fel i klassning (avsikt, status eller process)
- Beskrivningen innehåller uppgift som inte får stå där (namn, hälsa, händelsedetalj)
- Fel datum för när handlingen kom in eller upprättades
- Fel sekretessmarkering eller lagrum
- Handlingen hör till ett annat ärende

Förklaring: {{orsak}}

Rättelsen gäller först när registratorn har godkänt den. Det gamla värdet sparas i loggen.
