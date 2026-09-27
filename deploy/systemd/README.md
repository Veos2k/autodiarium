# Säkerhetskopia med systemd

Webbservern kör schemat för säkerhetskopian själv: den tittar på inställningarna i diariet och
gör det som ska göras – ta en kopia, provläsa, skicka till molnet, ta bort gamla kopior.

Tider, mapp för kopior, molntjänst och nyckel ställs in på sidan Säkerhetskopia i webbläsaren.

## När behövs timern?

Timern (`diarium-schema.timer`) behövs bara om webbservern kör med `DIARIUM_SCHEMA=0` – till exempel
om flera servrar delar samma databas och bara en ska sköta kopiorna.

`--schema` gör bara det som inställningarna säger att det ska göras. Det är säkert att köra den
ofta.

## Installera

```bash
# Starta timern (behövs bara om DIARIUM_SCHEMA=0)
sudo cp deploy/systemd/diarium-schema.timer /etc/systemd/system/
sudo cp deploy/systemd/diarium-schema.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now diarium-schema.timer

# Kontrollera
systemctl status diarium-schema.timer
journalctl -u diarium-schema.service
```

## Cron istället för systemd

```
*/15 * * * * set -a; . /etc/diarium/diarium.env; set +a; /opt/diarium/.venv/bin/diarium-sakerhetskopia --schema
```
