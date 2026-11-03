"""/sok hämtar brickor, filnamn och dokumentets text för hela sidan i några få frågor, inte en per rad (analysen
2026-11-02, 3.2: "`/sok` gör en fråga per rad"). Via HTTP (AGENTS.md T1)."""
import re

from bs4 import BeautifulSoup

from diarium import soklista
from test_ui_flows import env, logga_in  # noqa: F401


def test_sok_gor_inte_en_fraga_per_rad(env, monkeypatch):
    client, db = env
    logga_in(client, "ADMIN")
    fragor = []
    forbered = soklista.forbered

    def raknande(conn):
        forbered(conn)
        # Rader som börjar med -- är SQLites egna frågor inne i sökindexet, inte våra.
        conn.set_trace_callback(lambda s: fragor.append(s) if not s.startswith("--") else None)
    monkeypatch.setattr(soklista, "forbered", raknande)
    r = client.get("/sok?q=handling+OR+anm%C3%A4lan+OR+e")
    assert r.status_code == 200
    rader = BeautifulSoup(r.text, "html.parser").select("table.traffar tbody tr td:first-child > a")
    assert len(rader) >= 10, len(rader)
    per_rad = [f for f in fragor if re.search(r"handling_id = \d+", f)]  # en fråga för en enda handling
    assert len(fragor) < len(rader), (len(fragor), len(rader), fragor[:5])
    assert not per_rad
    assert sum("ht.handling_id IN (" in f for f in fragor) == 1, "brickorna för hela sidan i en fråga"
