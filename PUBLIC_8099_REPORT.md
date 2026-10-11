# Report: Exposing the autodiarium demo (Uvicorn, TCP 8099) to the public Internet

Date: 2026-10-08. Machine: `alien` (Ubuntu), LAN IP 192.168.0.77, user `villjam`.

## Status summary

| Item | Status |
|---|---|
| Uvicorn listens on `0.0.0.0:8099` | Done, verified |
| Works on `127.0.0.1:8099` and `192.168.0.77:8099` | Done, verified (HTTP 303 → `/inlogg`, `/inlogg` = 200) |
| Persistent and restartable via systemd | Done (systemd user service, enabled, linger on) |
| Host firewall blocks 8099? | No (UFW inactive, iptables/nft INPUT policy ACCEPT) |
| Reachable from the public Internet | **No.** Packets never reach the machine. The router most likely has no public WAN IP (CGNAT or double NAT). |

## 1. How the service was launched (before the change)

- Process: PID 1516742, `/home/villjam/projects/autodiarium/.venv/bin/python3 .venv/bin/uvicorn diarium.api:app --host 127.0.0.1 --port 8099`
- cwd: `/home/villjam/projects/autodiarium`
- stdout/stderr: `/tmp/diarium-web.log`
- Parent: `systemd --user` (PID 2721), but only because the process was re-parented. Its cgroup was `app.slice/ptyxis-spawn-....scope`, so it was started from a terminal.
- There was no systemd unit, cron entry, autostart file, Docker/compose file or launch script. A search of `~`, `/etc` and `/usr/local/bin` found nothing.
- Origin: the earlier agent session `01a116b7` (in `~/.prime/agent/sessions/`) ran a Python `restart_web()` helper:
  `subprocess.Popen(['.venv/bin/uvicorn','diarium.api:app','--host','127.0.0.1','--port','8099'], env=env, cwd=..., stdout=open('/tmp/diarium-web.log','w'), start_new_session=True)`
- Environment (read from `/proc/1516742/environ`): `DIARIUM_DB=/tmp/diarium-demo/d.db`, `DIARIUM_STORE=/tmp/diarium-demo/obj`, `DIARIUM_DEMO=1`, `DIARIUM_SCAN_DIR=/tmp/diarium-demo/skanner`, `DIARIUM_MCP_TOKEN=<secret>`.
- The companion processes `diarium-mcp` (PID 1516740) and `diarium-agent` (PID 1516739) were started the same way. I did not touch them, and they still run.
- Note: `docs/ATERSTALL.md` section 4 documents a similar manual start with `--host 127.0.0.1` but different paths (`/tmp/demo/...`). That documentation was not changed.

## 2. What was changed

There was no persistent configuration to edit, so I created one:

1. **`~/.config/autodiarium/demo-web.env`** (mode 600): the five `DIARIUM_*` variables above, copied exactly from the running process. It contains the MCP token, so do not commit it.
2. **`~/.config/systemd/user/autodiarium-demo-web.service`**:
   ```ini
   [Unit]
   Description=Autodiarium demo web server (uvicorn, public on TCP 8099)
   After=network-online.target

   [Service]
   WorkingDirectory=/home/villjam/projects/autodiarium
   EnvironmentFile=%h/.config/autodiarium/demo-web.env
   ExecStart=/home/villjam/projects/autodiarium/.venv/bin/uvicorn diarium.api:app --host 0.0.0.0 --port 8099
   StandardOutput=append:/tmp/diarium-web.log
   StandardError=append:/tmp/diarium-web.log
   Restart=on-failure
   RestartSec=3

   [Install]
   WantedBy=default.target
   ```
3. I stopped the old process (SIGTERM to 1516742). Then I ran `systemctl --user daemon-reload` and `systemctl --user enable --now autodiarium-demo-web.service`.

Linger is already enabled (`loginctl show-user villjam -p Linger` → `Linger=yes`), so the service starts at boot without a login.

Nothing else was changed: no repo files, no firewall, no router, no other services.

Commands:
```bash
systemctl --user status autodiarium-demo-web
systemctl --user restart autodiarium-demo-web
journalctl --user -u autodiarium-demo-web ; tail -f /tmp/diarium-web.log
# Undo: systemctl --user disable --now autodiarium-demo-web, then remove the two files
```

## 3. Verification results

```
$ sudo ss -lntp | grep ':8099'
LISTEN 0 2048  0.0.0.0:8099  0.0.0.0:*  users:(("uvicorn",pid=1613767,fd=8))

$ curl -v http://127.0.0.1:8099/
* Established connection to 127.0.0.1 (127.0.0.1 port 8099)
< HTTP/1.1 303 See Other
< server: uvicorn
< location: /inlogg

$ curl -v http://192.168.0.77:8099/
* Established connection to 192.168.0.77 (192.168.0.77 port 8099)
< HTTP/1.1 303 See Other
< server: uvicorn
< location: /inlogg
```
Restart test: `systemctl --user restart autodiarium-demo-web` → `active`, `GET /inlogg` → `200`.

## 4. Host firewall

- `sudo ufw status verbose` → `Status: inactive`. No rule was needed, and UFW was not enabled.
- nftables/iptables (iptables-nft): `INPUT`, `FORWARD` and `OUTPUT` policy is `ACCEPT`. The only rules are Tailscale's:
  - `ts-input` accepts `tailscale0` and UDP 41641, and drops 100.64.0.0/10 traffic that does not come from `tailscale0`.
  - `ts-forward` and `ts-postrouting` handle Tailscale forwarding and NAT.
  - Nothing affects TCP 8099 from the LAN or WAN.

## 5. Public path diagnosis: public IPv4 → router → DMZ → 192.168.0.77:8099

Findings:
- Default gateway: 192.168.0.1 (TP-Link router, MiniUPnPd/2.2.2), over Wi-Fi `wlp5s0`.
- Public IPv4 as seen from the Internet: **176.10.146.207** (`h-176-10-146-207.na.cust.bahnhof.se`, AS8473 Bahnhof AB, Stockholm). This address itself is a normal public address, not in 100.64.0.0/10.
- External TCP test (check-host.net) of `176.10.146.207:8099`: 7 nodes in total (FR, RU, SE, US, ES, HK, RU). All timed out, except HK, which got "Connection refused".
- `sudo tcpdump -ni wlp5s0 'tcp port 8099'` during an external test: **0 packets captured**. Nothing reaches the machine.
- `176.10.146.207:8000` also times out from outside. The skoldiarie Uvicorn already listens on `0.0.0.0:8000`, so the DMZ forwards nothing at all. The problem is not specific to 8099.
- The router's own view of its WAN:
  - UPnP `WANIPConnection:1 GetExternalIPAddress` → HTTP 200 but an **empty** `NewExternalIPAddress`.
  - NAT-PMP (from `tailscale netcheck`) → `ResultCode: NetworkFailure`, `PublicAddr: invalid IP`.
  - MiniUPnPd normally behaves like this when its WAN address is private/reserved.
- `tracepath 1.1.1.1`: hop 1 is 192.168.0.1. **Hop 2 does not reply.** Hop 3 is 176.10.180.232 (Bahnhof).

**Conclusion:** the TP-Link router most likely has a private WAN address. Two causes are possible:
- (a) an ISP device (fiber media converter or CPE router) in front of it does NAT, so this is **double NAT**, or
- (b) Bahnhof uses **CGNAT** on this connection.

In both cases the DMZ setting on the TP-Link cannot make the machine reachable from the Internet. The exact WAN address was not read, because that needs a login to the router UI.

### Next steps (for the user / next session)
1. TP-Link web UI (http://192.168.0.1) → Status / Internet → read the **WAN IPv4**.
   - If it is `176.10.146.207`, the router has the public IP. Then check the DMZ/NAT settings, and check that the ISP does not filter inbound traffic. Test again with check-host.net while `tcpdump` runs.
   - If it is private (`10.x`, `100.64–127.x`, `172.16–31.x`, `192.168.x`): see step 2.
2. If there is double NAT: on the device in front, use bridge mode, or forward/DMZ to the TP-Link's WAN IP.
   If there is CGNAT: ask Bahnhof for a public IPv4 address (often free or cheap). If they cannot give one, use a tunnel, for example Cloudflare Tunnel or a VPS with a reverse SSH/WireGuard tunnel. Tailscale Funnel only supports ports 443/8443/10000, so it cannot give a public `:8099`.
3. Test again: `curl -v http://176.10.146.207:8099/` from outside (for example a phone on mobile data), or use check-host.net while `sudo tcpdump -ni wlp5s0 'tcp port 8099'` runs.

## 6. Security warnings (no action taken yet)

- **Demo mode:** `DIARIUM_DEMO=1`. The login page has one button per demo user, so anyone who reaches the site can log in without a password. The site also uses plain HTTP, with no TLS. Make sure this is acceptable before the public path works.
- **Other ports will be exposed:** the host firewall accepts everything, and DMZ forwards all ports. When the public path starts to work, **TCP 22 (sshd) and TCP 8000 (skoldiarie) will also be public**, which breaks the "only 8099" requirement. The recommended rules, to add before or together with the public-path fix (keep the Tailscale admin access):
  ```bash
  sudo ufw default deny incoming
  sudo ufw default allow outgoing
  sudo ufw allow in on tailscale0      # Tailscale SSH / admin
  sudo ufw allow 41641/udp             # Tailscale direct connections
  sudo ufw allow 8099/tcp              # the public web service
  sudo ufw enable
  sudo ufw status verbose
  ```
  Check that LAN services you need (if any) are allowed too, before you enable UFW.
- `docs/ATERSTALL.md` still describes the manual `--host 127.0.0.1 --port 8099` start. Update it if the systemd service is the new standard method. Then also stop starting a second :8099 server by hand, because it will fail with "address in use".
