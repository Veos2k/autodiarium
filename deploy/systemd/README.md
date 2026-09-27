# systemd-filer: nattlig säkerhetskopia och veckovis provläsning

Med de här filerna tar servern en säkerhetskopia varje natt och läser tillbaka (provläser) den senaste kopian varje vecka.
Resultatet syns under **Inställningar → Säkerhetskopia** och i loggen.

## Filerna

| Fil | Vad den gör |
|---|---|
| `diarium-sakerhetskopia.service` | Tar en kopia i huset, gör en krypterad blob, skickar blobben till molnet och tar bort kopior som är äldre än 90 dagar. |
| `diarium-sakerhetskopia.timer` | Kör tjänsten varje natt kl. 02.00 (upp till 10 minuter senare, slumpvis). Har servern varit avstängd körs den när servern startar. |
| `diarium-provlasning.service` | Läser tillbaka den senaste kopian i huset till en tillfällig plats, kontrollerar den och loggar resultatet. |
| `diarium-provlasning.timer` | Kör provläsningen varje söndag kl. 03.30. |

Sökvägarna `/opt/diarium` (programmet) och `/srv/diarium-kopior` (kopiorna, på en annan disk än databasen) är exempel. Ändra dem i `.service`-filerna.

## Installera

1. Skapa användaren `diarium` om den inte finns. Den ska kunna läsa databasen och filförrådet och skriva i `/srv/diarium-kopior`.
2. Skapa `/etc/diarium/diarium.env` (ägare root, `chmod 600`; systemd läser filen innan tjänsten byter användare):
   ```
   DIARIUM_DB=/srv/diarium/diarium.db
   DIARIUM_STORE=/srv/diarium/objects
   DIARIUM_BACKUP_MOTTAGARE=<fingeravtrycket för den publika gpg-nyckeln>
   DIARIUM_BACKUP_FJARR=gdrive-krypterad:diarium
   DIARIUM_GALLRINGSJOURNAL=/srv/diarium-kopior/gallringsjournal.jsonl
   ```
3. Importera den **publika** gpg-nyckeln och gör rclone-konfigurationen som användaren `diarium` (`sudo -u diarium gpg --import publik.asc`, `sudo -u diarium rclone config`). Se handboken för administratören, avsnittet om säkerhetskopiering.
4. Installera och starta timrarna:
   ```bash
   sudo cp deploy/systemd/*.service deploy/systemd/*.timer /etc/systemd/system/
   sudo systemctl daemon-reload
   sudo systemctl enable --now diarium-sakerhetskopia.timer diarium-provlasning.timer
   ```
5. Prova en gång direkt: `sudo systemctl start diarium-sakerhetskopia.service` och sedan `diarium-provlasning.service`.

## Kontrollera

```bash
systemctl list-timers 'diarium-*'          # när körs de nästa gång
journalctl -u diarium-sakerhetskopia -n 50 # vad hände i natt
```

## Utan systemd: cron

Lägg raderna i crontab för användaren `diarium` (`sudo crontab -u diarium -e`). Cron läser inte `diarium.env`, så läs in filen i raden
(då måste `diarium` kunna läsa filen: ägare root, grupp diarium, `chmod 640`):

```cron
0 2 * * *  set -a; . /etc/diarium/diarium.env; /opt/diarium/.venv/bin/diarium-sakerhetskopia /srv/diarium-kopior --blob --ladda-upp --rensa
30 3 * * 0 set -a; . /etc/diarium/diarium.env; /opt/diarium/.venv/bin/diarium-sakerhetskopia --provlas-senaste /srv/diarium-kopior
```

## Vad provläsningen på servern inte gör

Servern har bara den publika nyckeln och kan inte läsa upp den krypterade blobben. Den veckovisa provläsningen testar därför kopian i huset.
En gång per termin ska någon läsa tillbaka en **blob** på en dator som har den hemliga nyckeln och sedan registrera det under
Inställningar → Säkerhetskopia → Registrera provläsning.
