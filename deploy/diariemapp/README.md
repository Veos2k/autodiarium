# The guard (vakt) for the diarium folder

Autodiarium writes a read-only copy of the diarium to a folder on a file server
([docs/how-to/diarium-folder.md](../../docs/how-to/diarium-folder.md)). **Autodiarium never changes permissions on the
file server.** A small guard on the file server does that, from `GET /diariemapp/vakt`. This folder holds the reference
guard for Nextcloud.

| File | What |
|---|---|
| `nextcloud-vakt.sh` | The guard. Configuration at the top (or the same names in `/etc/diariemapp-vakt.env`) |
| `diariemapp-vakt.service` | Runs the script once (root, because it runs `occ`) |
| `diariemapp-vakt.timer` | Every 10 minutes (`OnCalendar=*:0/10`) |

## The contract (any file server)

`GET <Autodiarium>/diariemapp/vakt` needs no login and answers `200` with exactly
`{"status": "ok"|"manuell"|"fel"|"av", "minuter": <int>}`, or `503` when Autodiarium's database does not answer.

1. Every 10 minutes: call the endpoint, timeout 30 s.
2. Valid answer (`ok`, `manuell`, `av`): save `minuter` and the time in a local state file. `ok` → the readers may
   only read; `manuell` → the readers may write; `av` → no change. `fel` → no change, and it does not move the saved
   time (the outage clock keeps counting from the last valid answer).
3. No valid answer (timeout, not `200`, bad JSON): if the last valid answer is older than the saved `minuter`
   (default 240; no saved time counts as older) → the readers may write. Otherwise no change. This also works when
   Autodiarium is gone for good.
4. Change a permission only when it differs, and tell the readers when it changes (Nextcloud: a notification).
5. The folder, the readers' group and the writer account come from the guard's own configuration, never from
   Autodiarium.

The endpoint must stay on the LAN: do not add `/diariemapp/vakt` to the reverse proxy's `@publik` paths. It has no token
(decision in the spec, 03-spec §18): the status is not secret, and permissions never depend on the "heard" time.

## Install on the Nextcloud host

1. **Team folder** (app *Team folders* / groupfolders) with the mount point `Diarium`. Groups:
   - `diarium`: the principal, the registrar and the system administrator. Permission: **read** only. The guard changes
     this to read + write + delete when needed.
   - `diarium-skrivare`: only the writer account (for example `diarium-spegel`). Advanced permissions (ACL): read, write,
     create, delete. No sharing.
2. Turn off sharing for the folder, exclude it from full-text search, and never point AI indexing (Context Chat) at it.
3. Copy the files:
   ```bash
   install -m 755 nextcloud-vakt.sh /usr/local/sbin/nextcloud-vakt.sh
   install -m 644 diariemapp-vakt.service diariemapp-vakt.timer /etc/systemd/system/
   ```
4. Set the configuration, for example in `/etc/diariemapp-vakt.env`:
   ```
   URL=https://diarium.skolan.se/diariemapp/vakt
   MAPP=Diarium
   GRUPP=diarium
   OCC="docker exec --user www-data nextcloud-aio-nextcloud php occ"
   ```
5. `systemctl daemon-reload && systemctl enable --now diariemapp-vakt.timer`

## Test

- `systemctl start diariemapp-vakt.service; journalctl -t diariemapp-vakt -n 5`.
- In Autodiarium, Inställningar → Diariemapp på filserver shows "Vakten på filservern hörde senast av sig".
- Set the mode to *Manuellt*: within 10 minutes the group `diarium` may write, and its members get a notification.
- Set it back to *På*: once nothing hand-written waits, the folder is read-only again.
- Stop Autodiarium for longer than *Öppna skrivrätten efter* (set it to 1 hour for the test): the folder becomes writable.

Another file server needs a guard for its own permission model against the same endpoint.
