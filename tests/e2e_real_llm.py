"""Manuell e2e mot riktig lokal LLM: uv run python tests/e2e_real_llm.py
Kräver llama-server på LOCAL_LLM_URL (default :8080). Körs inte av pytest."""
import os, re, subprocess, sys, tempfile, time, asyncio

tmp = tempfile.mkdtemp()
os.environ.update(DIARIUM_DB=f"{tmp}/d.db", DIARIUM_STORE=f"{tmp}/obj")
out = subprocess.run(["diarium-init"], capture_output=True, text=True, check=True).stdout
token = re.search(r"MCP token: (\w+)", out).group(1)

from diarium.db import connect
from diarium.intake import ingest
from diarium.store import get_store

eml = """From: Karin Svensson <karin.svensson@example.se>
To: arkiv@skolan.se
Subject: Anmälan om kränkande behandling
Date: Thu, 11 Feb 2027 08:14:00 +0100
Message-ID: <e2e-1@example.se>
Content-Type: text/plain; charset=utf-8

Hej rektor. Min dotter Elsa Svensson i åk 4B har under flera veckor blivit
kallad fula saker och knuffad på rasterna av två klasskamrater. Hon mår dåligt
och vill inte gå till skolan. Jag vill anmäla detta som kränkande behandling.
/Karin Svensson, 070-1234567
""".encode()
conn = connect(os.environ["DIARIUM_DB"])
hid = ingest(conn, get_store(), eml, "anmalan.eml", "application/eml")

srv = subprocess.Popen(["diarium-mcp"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    time.sleep(3)
    os.environ["DIARIUM_MCP_TOKEN"] = token
    from diarium.agent import process_inkorg_once
    asyncio.run(process_inkorg_once(token))
finally:
    srv.terminate()

h = dict(conn.execute("SELECT * FROM handling WHERE id=?", (hid,)).fetchone())
print({k: h[k] for k in ("allman_status", "process_kod", "riktning", "inkom_at", "avsandare",
                          "beskrivning", "sekretess_lagrum", "sekretess_falt", "bevaras_till")})
print([dict(r) for r in conn.execute("SELECT roll, handling_id, skal, lank FROM notis")])
taggar = [r[0] for r in conn.execute(
    "SELECT t.slug FROM handling_tagg ht JOIN tagg t ON t.id = ht.tagg_id WHERE ht.handling_id=?", (hid,))]
print("taggar:", taggar)
ok = taggar and h["process_kod"] and "Elsa" not in (h["beskrivning"] or "") and h["sekretess_lagrum"]
sys.exit(0 if ok else 1)
