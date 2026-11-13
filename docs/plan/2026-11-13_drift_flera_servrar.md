# Drift på flera servrar och en väg in för en extern AI-agent (2026-11-13)

Användaren 2026-11-13: skolan installerar Autodiarium på fyra datorer (webb, diarium, modellserver, AI-agent).
Användaren sa ja till förslagen (versionstaggar, ett uppdateringsskript, en sida om servrarna) och bad om "a way in
for an external ai-agent" med instruktioner. Vid den första installationen får den externa agenten **inte** komma in.
Både Autodiariums AI-stöd och skolans egen AI-agent använder **samma modellserver**.
Besluten nedan är seniorns (beslut: den här planen, på uppdrag av användaren 2026-11-13).

## Uppdelningen
- Diarieservern kör allt som öppnar databasen: webbservern, MCP-servern, diarium-agent och diarium-watch. SQLite får
  inte ligga på en nätverksdisk, så de kan inte delas upp.
- Webbservern är bara HTTPS-proxy (Caddy eller nginx) till diarieservern.
- Modellservern tar emot frågor från båda agenterna. Den har en fråga i taget; agenterna väntar på varandra.
- diarium-agent körs på diarieservern, inte på AI-agentens dator: MCP-nyckeln stannar där, och bara frågorna till
  modellen går över nätet.

## D1 Delad modellserver
**Läget:** Autodiarium skickar modellnamnet `local` och ingen nyckel. En delad server kan kräva båda.
**Beslut:** `LOCAL_LLM_KEY` (skickas som `Authorization: Bearer`, valfri) och `LOCAL_LLM_MODEL` (standard `local`).
Läses på ett ställe (`agent.llm_huvud()`, `agent.llm_modell()`) och används av agenten, chatten, planens granskning,
lagwikins utkast och `/halsa`.

## D2 En väg in för en extern AI-agent (avstängd från början)
**Läget:** MCP-servern lyssnar bara på 127.0.0.1 och har en nyckel, som AI-stödet använder.
**Beslut:**
- D2a En egen nyckel för den externa agenten: `diarium init --ny-extern-nyckel`, och `--ta-bort-extern-nyckel`.
  Utan nyckel kommer ingen extern agent in. Nyckeln sparas som hash (`installning.mcp_token_extern`), som den andra.
- D2b Loggen visar vem: verktygsanrop och förslag med den externa nyckeln har `aktor_id = "AI-extern"`. Den externa
  agentens anrop räknas inte som att AI-stödet är igång (`ai_puls`), och den har ett eget tak för anrop per minut.
- D2c `DIARIUM_MCP_HOST` (standard 127.0.0.1) och `DIARIUM_MCP_NAMN` (värdnamn som får stå i Host, för en proxy).
- D2d Samma verktyg som AI-stödet: nyckeln ger läsrätt till alla handlingar, också hemliga. Därför: bara via HTTPS
  genom proxyn, brandväggen släpper bara in AI-agentens dator, och skolan beslutar innan nyckeln skapas.
- D2e Instruktioner: `docs/how-to/deploy-servers.md`, avsnittet om den externa agenten.

## D3 Versioner och uppdatering
- D3a Seniorn taggar en version (`vÅÅÅÅ.MM.DD`, med `.2` osv. samma dag) först när hela testsviten är grön och
  ändringen är kontrollerad på demon. Skolan hämtar bara taggar.
- D3b `deploy/diarium-uppdatera [tagg]`: säkerhetskopia, hämta, byt version, `uv sync`, starta om, kontrollera
  `/halsa`. Utan tagg: den senaste. Varnar när filerna i `deploy/` har ändrats.
- D3c `docs/how-to/upgrade.md` beskriver taggar och skriptet.

## D4 Sidan om servrarna
`docs/how-to/deploy-servers.md`: uppdelningen, brandväggen, proxyn, den delade modellservern och den externa agenten.

## Läget
| Punkt | Läget |
|---|---|
| D1 | gjort: `agent.llm_huvud()`/`llm_modell()` i agenten, chatten, planens granskning, lagwikin och `/halsa` |
| D2 | gjort: egen nyckel (`--ny-extern-nyckel`, `--ta-bort-extern-nyckel`), `AI-extern` i loggen, egen puls och eget tak, `DIARIUM_MCP_HOST`/`DIARIUM_MCP_NAMN`; GET `/api/installningar` visar inte längre hemliga värden. Prövat med en riktig `diarium-mcp`: 200/401/421 som väntat |
| D3 | gjort: `deploy/diarium-uppdatera` (testat med låtsasprogram), `upgrade.md`, AGENTS.md avsnitt 7. Första taggen sätts efter hela sviten och demon |
| D4 | gjort: `docs/how-to/deploy-servers.md` |
