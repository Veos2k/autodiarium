id: andringskontroll_ai
kategori: dokument
variabler: ["nuvarande_modell", "ny_modell", "skal", "antal_testhandlingar", "beslut", "ort", "datum", "underskrift_namn", "underskrift_roll", "version", "faststalld_datum", "faststalld_av", "tidigare_version"]
nar_anvands: Innan AI-modellen, dess inställningar eller verktygen ändras.
---

# Ändringskontroll: byte eller uppdatering av AI-modell

> Mall. Granskas av jurist innan den används första gången.

## Syfte
Säkerställer att en ändring av AI-stödet inte försämrar sekretesskydd eller kvalitet.

## Lagstöd
- Artikel 35 dataskyddsförordningen: konsekvensbedömning vid ändrad behandling.
- [Artikel 4 AI-förordningen](/wiki/ai-forordningen#a4).

## Ändringen
- Nuvarande modell och version: {{nuvarande_modell}}
- Ny modell och version: {{ny_modell}}
- Skäl: {{skal}}

## Kontroller före driftsättning
- [ ] Modellen körs lokalt; inga uppgifter lämnar huvudmannen.
- [ ] Alla automatiska tester är gröna.
- [ ] Testet med riktig modell är godkänt (klassning, sekretessförslag, larm).
- [ ] Jämförelse på minst {{antal_testhandlingar}} avidentifierade handlingar: inte sämre än nuvarande modell när det gäller sekretess och larm.
- [ ] Konsekvensbedömningen är uppdaterad om behandlingen ändras.
- [ ] Plan för att gå tillbaka till föregående modell finns.

## Beslut
Ändringen {{beslut}} (godkänns / godkänns inte).

## Underskrifter
{{ort}} den {{datum}}

______________________
{{underskrift_namn}}, {{underskrift_roll}}

## Version
Version {{version}}, fastställd {{faststalld_datum}} av {{faststalld_av}}. Ersätter version {{tidigare_version}}.
