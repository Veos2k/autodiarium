#!/bin/bash
# The guard (vakt) for the diarium folder in a Nextcloud Team folder: Autodiarium's reference guard.
# Contract: docs/how-to/diarium-folder.md and deploy/diariemapp/README.md. Autodiarium never changes permissions.
# Runs every 10 minutes on the Nextcloud host (diariemapp-vakt.timer). Configuration: the variables below, or the
# same names in the environment (the systemd unit's EnvironmentFile).
# It reads Autodiarium's /diariemapp/vakt (no login; {"status": ..., "minuter": N}, no data):
#   - Autodiarium has not answered for N minutes (set in Autodiarium; the last value is remembered,
#     default 240), or status is "manuell": the group diarium (principal, registrar, sysadmin) may write.
#   - status "ok": the group diarium may only read.
#   - anything else ("av", "fel", or 404 before the feature exists): no change.
# The readers get a Nextcloud notification when the access changes.
set -u
URL=${URL:-https://diarium.example.se/diariemapp/vakt}   # Autodiarium, reached over the LAN
MAPP=${MAPP:-Diarium}
GRUPP=${GRUPP:-diarium}
STATE=${STATE:-/var/lib/diariemapp-vakt}
OCC=${OCC:-docker exec --user www-data nextcloud-aio-nextcloud php occ}   # or: sudo -u www-data php /var/www/nextcloud/occ
occ() { $OCC "$@"; }

mkdir -p "$STATE"
# Nextcloud is stopped (update, AIO backup): try again next time.
occ status --output=json >/dev/null 2>&1 || exit 0
id=$(occ groupfolders:list --output=json | python3 -c '
import json, sys
print(next((str(f["id"]) for f in json.load(sys.stdin) if f["mount_point"] == sys.argv[1]), ""))' "$MAPP")
[ -n "$id" ] || exit 0

svar=$(curl -s -m 30 -w '\n%{http_code}' "$URL")
read -r del minuter < <(printf '%s' "$svar" | python3 -c '
import json, sys
*body, kod = sys.stdin.read().split("\n")
if kod == "404":
    print("saknas -"); sys.exit()
try:
    d = json.loads("\n".join(body)) if kod == "200" else {}
    print(d.get("status", "nere") if kod == "200" else "nere", int(d.get("minuter", 0)) or "-")
except Exception:
    print("nere -")')
[ "$minuter" != "-" ] && echo "$minuter" > "$STATE/minuter"
MINUTER=${MINUTER:-$(cat "$STATE/minuter" 2>/dev/null || echo 240)}

nu=$(date +%s)
onskat=""
if [ "$del" = nere ]; then
  [ -f "$STATE/nere_sedan" ] || echo "$nu" > "$STATE/nere_sedan"
  [ $((nu - $(cat "$STATE/nere_sedan"))) -ge $((MINUTER * 60)) ] && onskat=skriva orsak=nere
else
  rm -f "$STATE/nere_sedan"
  case "$del" in
    manuell) onskat=skriva orsak=manuell ;;
    ok) onskat=lasa ;;
  esac
fi
[ -n "$onskat" ] || exit 0

if [ "$onskat" = skriva ]; then
  occ groupfolders:group "$id" "$GRUPP" read write delete >/dev/null || exit 1
else
  occ groupfolders:group "$id" "$GRUPP" read >/dev/null || exit 1
fi
[ "$(cat "$STATE/lage" 2>/dev/null)" = "$onskat" ] && exit 0
echo "$onskat" > "$STATE/lage"

case "$onskat/${orsak:-}" in
  skriva/nere)
    kort="Diarium: Autodiarium svarar inte. Mappen Diarium går nu att skriva i."
    lang="Autodiarium har inte svarat sedan $(date -d "@$(cat "$STATE/nere_sedan")" "+%-d/%-m kl. %H.%M"). Ni kan nu diarieföra för hand i mappen Diarium, enligt rutinen i mappen 'Diarieföring för hand'. Mappen blir skrivskyddad igen när Autodiarium är tillbaka och har läst in det som förts in för hand." ;;
  skriva/manuell)
    kort="Diarium: manuellt läge. Mappen Diarium går nu att skriva i."
    lang="Autodiarium är i läget Manuellt. Diarieför för hand i mappen Diarium, enligt rutinen i mappen 'Diarieföring för hand'." ;;
  *)
    kort="Diarium: Autodiarium sköter mappen Diarium igen. Den är skrivskyddad."
    lang="Autodiarium svarar och har läst in allt som förts in för hand. Diarieför i Autodiarium som vanligt." ;;
esac
logger -t diariemapp-vakt "$onskat (${orsak:-ok}): $kort"
occ group:list --output=json | python3 -c '
import json, sys
print("\n".join(json.load(sys.stdin).get(sys.argv[1], [])))' "$GRUPP" | while read -r u; do
  [ -n "$u" ] && occ notification:generate -l "$lang" "$u" "$kort" >/dev/null
done
exit 0
