# Säkerhetsgranskning pass 03: ändrade regler (2026-12-10)

Status: genomfört 2026-12-10, release v2026.12.09.11. Granskningens rapport finns inte i repot.

Dokumentet säger vilka regler som gäller efter granskningen. Varje regel har ett test i `tests/test_sakerhet_pass03.py`
eller i testfilen för modulen.

## Åtkomst

| Regel | Var |
|---|---|
| Revisorns spärr mot elevärenden läser ärendets nummer som routern gör, i alla skrivsätt. | `auth.revisor_grind` |
| Bara rollerna som arbetar i ett elevärende (E4/E5) ändrar det, kopplar handlingar till eller från det och skickar rättelser eller expedierar i det. | `api.py` (`_far_arbeta`, `_far_skicka`) |
| Ett elevärende byter inte typ till ett vanligt ärende, eller tvärtom, på sidan. | `api.arende_uppgifter` |
| Revisorn och huvudmannen ser inte rubriker eller sidhjälp från elevärenden. | `idag.py`, `guide.py`, `api.py` |
| Elevhälsans listor visar bara det elevhälsan får se; rubriken i den anonyma listan tvättas mot ärendets deltagare. | `eht.py`, `eht_anonym.py` |
| En person som har slutat ser inga uppgifter, och hens länkar till Personalingången slutar gälla. | `personal_uppgift.py`, `service.satt_person_aktiv` |

## Inloggning

| Regel | Var |
|---|---|
| Ett konto spärras efter 10 fel koder på en timme; alla fel inloggningar har också ett gemensamt tak (100 på 15 minuter). | `auth.py`, `konto.py` |
| Glömt-länkar har ett eget tak per konto. | `konto.py` |
| Utan e-postserver, och utanför demoläget, svarar inloggningen 503. | `ui.py` |
| Inloggningens sidor nekar förfrågningar som webbläsaren märker som från en annan webbplats. | `api.py` |

## Indata och filer

| Regel | Var |
|---|---|
| Utan CSRF-huvud läses bara ett urlencoded formulär på högst 1 MB (413 annars). | `api.py` |
| `/anmal` läser formuläret först efter kontrollen av porten, och högst `ANMAL_MAX_FILER` filer. | `eht.py` |
| Diariets egna utskick känns igen med en HMAC av Message-ID, inte med ett huvud som avsändaren kan sätta. | `epost.utskick_markering`, `intake.py` |
| Filer som läses in kontrolleras för storlek, symboliska länkar, DOCTYPE i XML och zip-innehåll. | `watch.py`, `intake.py`, `pdfkopia.py`, `kallor.py` |
| Bilagor till ett klagomål får samma sekretessgolv som klagomålet. | `klagomal_rutter.py` |
| Ett dokument med en sida utan text visas inte i portalen, eftersom sidan inte kan svärtas. | `bladdra.py` |

## AI-stödet

| Regel | Var |
|---|---|
| AI-stödet tar aldrig bort sekretess som en människa har satt. | `service.sekretess_forslag_spara` |
| Chattens sekretessprövning kräver ett Ja från personen. | `chatt.py` |
| En begäran som AI-stödet hittar räknas bara om citatet står i handlingen. | `agent.bekrafta_begaran` |
| Handlingar med begränsad behandling (artikel 18) läses inte av AI-stödet eller OCR och räknas inte som gällande styrdokument. | `service.begransade`, `ocr.py`, `chatt.py`, `styrdokument.py`, `mcp_server.py` |

## Logg, säkerhetskopior och DPIA

| Regel | Var |
|---|---|
| Läsningar och prövningar som saknades i loggen loggas nu; att någon blir ansvarig för ett elevärende loggas. | `klagomal.py`, `service.py` |
| En återställning tar inte tillbaka MCP-nycklar, och gallringen efter kopian eller exporten görs om. | `backup.py`, `sakerhetskopia.aterspela_journal` |
| Svaret nej på frågan om konsekvensbedömning nekas när en bedömning gäller (409). | `dpia.andra` |
| Loggens kontroll läser hela kedjan med en fråga. | `db.verifiera_kedja` |

## Inte ändrat: behöver beslut

Förslag, inte beslutat. Punkterna gäller produkt, drift eller juridik:

- Delegation med ett startdatum i framtiden.
- Hur en felaktig elevärendetyp rättas.
- Mänsklig kontroll före publicering av svärtade eller anonymiserade kopior, och före automatisk registrering eller
  elevärenden från larm.
- ~~Avsändare med samma domän som mottagaren räknas som kända.~~ Ändrat 2026-12-11, se `2026-12-11_del_c_rekommendationer.md`.
- Signerade säkerhetskopior, hashade länkar i databasen och en gemensam kö till AI-modellen.
