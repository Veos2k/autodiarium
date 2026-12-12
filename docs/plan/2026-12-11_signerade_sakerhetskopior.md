# Signerade säkerhetskopior och exporter, och råd om skydd av servern (plan, 2026-12-11)

Bakgrund: säkerhetsgranskningen pass 03, punkt 32. En återställning litade på det som låg i mappen för kopior eller
exporter. En kopia kontrolleras mot sig själv (databasen är hel, loggkedjan är obruten, filerna har rätt innehåll) och en
export mot sin egen MANIFEST.sha256. Ingen av dem visar vem som gjorde kopian. Den som kan skriva i mappen kan lägga dit en
ändrad kopia, till exempel med ett eget konto som systemadministratör, och räkna om loggkedjan. Om någon sedan återställer
den kopian gäller ändringen och loggen ser hel ut. Kryptering löser inte det: alla som har den publika nyckeln kan
kryptera en egen kopia.

Användaren 2026-12-11: gör kontrollen och skriv rådet om drift (full diskkryptering, kopior som servern inte kan ändra).

Förslag, inte beslutat av användaren i detalj: namnen och texterna nedan, och att en osignerad kopia bara går att läsa
in från kommandoraden.

## Regler

| # | Regel | Test |
|---|---|---|
| S1 | Diariet har en hemlig nyckel i filen `kopia-nyckel` bredvid databasen (32 slumpade byte, läsbar bara för ägaren). Den skapas första gången den behövs. Den följer inte med kopior eller exporter. | `test_s1_nyckeln_ligger_bredvid_databasen_och_inte_i_kopian` |
| S2 | Varje kopia och varje export får en fil `SIGNATUR`: HMAC-SHA256 med nyckeln över en lista med sha256 och sökväg för alla andra filer i mappen. Exportens `MANIFEST.sha256` räknar inte `SIGNATUR` som en okänd fil. | `test_s2_kopia_och_export_far_signatur` |
| S3 | Återställning på sidan (kopia eller export) och provläsning kräver en signatur som stämmer med serverns nyckel. Kopian kontrolleras först som förut (hel, loggkedjan, filerna), sedan signaturen. En ändrad, osignerad eller annan servers kopia vägras med en kort förklaring, och diariet är orört. | `test_s3_andrad_kopia_vagras_pa_sidan`, `test_s3_andrad_export_vagras_pa_sidan`, `test_s3_provlasning_vagrar_osignerad_kopia` |
| S4 | En export som systemadministratören laddar upp på sidan kontrolleras mot MANIFEST.sha256 och signeras sedan av servern. Uppladdningen är inloggad och loggad; den är det sättet att flytta en export mellan servrar. | `test_s4_uppladdad_export_signeras_och_gar_att_lasa_in` |
| S5 | Kommandoraden (`diarium-sakerhetskopia --aterlas`, `--provlas`, `diarium-import`) kräver också signaturen. `--godta-osignerad` (bara `--aterlas` och `diarium-import`) läser ändå in, för en kopia som togs före den här ändringen eller när servern med nyckeln är förlorad. Det står i resultatet (`signatur`). | `test_s5_kommandoraden_kraver_signatur_utom_med_flaggan` |

## Varför HMAC och inte gpg

Servern har redan en hemlig sak som bara den ska ha: databasen. En nyckel i en fil bredvid den ger samma skydd som
diariet kan ge: den som inte kommer åt databasen kommer inte heller åt nyckeln. Den som kommer åt databasen behöver
ingen falsk kopia. En gpg-signatur skulle kräva en hemlig gpg-nyckel på servern och ger inget mer här.

## Råd om drift (docs/how-to/backup-restore.md)

- Full diskkryptering (LUKS) på servern och på disken eller servern med kopiorna. Den skyddar mot en stulen eller
  kasserad disk och en kopierad diskavbild. Den skyddar inte mot den som kommer in i en igång server: där måste nyckeln
  finnas, både för disken och för en krypterad databas. Därför krypterar diariet inte databasen själv.
- Kopiorna i huset är okrypterade med flit: de ligger bredvid databasen och skyddas av samma åtkomst. Krypteringen gäller
  kopior som lämnar huset (molnet).
- En kopia i huset håller också uppgifter som gallrats eller raderats sedan dess, så länge kopian sparas (90 dagar).
- En andra server i huset bör hämta kopiorna själv med ett eget konto (pull). Diariets server ska inte kunna logga in
  där. Kopiorna där ska inte gå att ändra eller ta bort under en tid (ögonblicksbilder eller lagring som bara går att
  lägga till). Då kan inte ett intrång i diariet förstöra kopiorna.
- Spara `kopia-nyckel` på samma säkra ställen som den hemliga backupnyckeln, så att kopior går att kontrollera på en ny
  server.

## Det som inte ändras

- Gallringsjournalen ligger kvar i mappen för kopior och är inte signerad. Den som kan skriva där kan ta bort rader, och
  då gallras de handlingarna inte igen vid en återställning. Kontrollen efter återställningen (`gallrat_igen`, `varning`)
  och rådet om pull och oföränderliga kopior gäller också den.
- Arkivpaket (eARKIV) och utdrag går inte att läsa in, så de signeras inte.

## Status

| Del | Status |
|---|---|
| S1–S5 med test | Klart 2026-12-11 (`tests/test_signerade_kopior.py`). Fyra äldre test ändrade medvetet: en ny server behöver nyckeln, och SIGNATUR står inte i manifestet. |
| Råd om drift | Klart 2026-12-11: `docs/how-to/backup-restore.md`, avsnittet Protect the server and the copies. Handboken Säkerhetskopia har ett stycke om signaturen. |
| Nyckelpar | 2026-12-12: HMAC med `kopia-nyckel` ersatt av Ed25519 och mappen `betrodda-nycklar`. Se `2026-12-11_nyckelstatus_och_namngivna_elever.md`, E1–E4. |
| Uppgradering | Kopior från före ändringen är osignerade. Sidan vägrar dem; kommandoraden läser dem med `--godta-osignerad`. Kopian som `deploy/diarium-uppdatera` tar före bytet görs av den gamla versionen och är osignerad. Nattens kopia efter uppgraderingen är signerad. |
