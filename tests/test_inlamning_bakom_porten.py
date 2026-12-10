"""Inlämning bara för inloggade och för personal bakom porten (docs/plan/2026-12-10_inlamning_bakom_porten.md, I1,
beslut av användaren 2026-12-10). Allt via HTTP (AGENTS.md T1)."""
import os
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import env, logga_in, rader  # noqa: E402,F401
from anmal_hjalp import falsk_post, porten  # noqa: E402

BEGARAN = {"text": "Jag vill ha protokollet från styrelsemötet i maj.", "onskad_form": "EPOST",
           "kontakt": "anna@example.com"}
KLAGOMAL = {"steg1": "PRATAT", "mottagare": "SKOLA", "omrade": "UNDERVISNING",
            "text": "Min son har inte fått sina prov tillbaka på sex veckor."}


def _antal(db):
    c = sqlite3.connect(db)
    try:
        return c.execute("SELECT COUNT(*) FROM arende").fetchone()[0]
    finally:
        c.close()


def test_okand_besokare_far_porten_och_inget_skapas(env, monkeypatch):
    client, db = env
    falsk_post(monkeypatch)
    fore = _antal(db)
    for url, data in (("/oppet/begar", BEGARAN), ("/klagomal/lamna", KLAGOMAL)):
        r = client.get(url)
        assert r.status_code == 403, url
        assert BeautifulSoup(r.text, "html.parser").find("form", id="porten"), f"{url}: porten visas"
        r = client.post(url, data=data)
        assert r.status_code == 403, url
    assert _antal(db) == fore, "inget ärende skapades"


def test_inloggad_och_personal_bakom_porten_kan_lamna_in(env, monkeypatch):
    client, db = env
    falsk_post(monkeypatch)
    porten(client)
    assert client.get("/oppet/begar").status_code == 200
    r = client.post("/oppet/begar", data=BEGARAN)
    assert r.status_code == 200, r.text[:300]
    assert client.get("/klagomal/lamna").status_code == 200
    fore = _antal(db)
    r = client.post("/klagomal/lamna", data=KLAGOMAL)
    assert r.status_code == 200, r.text[:300]
    assert _antal(db) == fore + 1
    client.post("/lamna-in/byt")
    client.cookies.clear()
    logga_in(client, "ADMIN")
    assert client.get("/oppet/begar").status_code == 200
    assert client.get("/klagomal/lamna").status_code == 200


def test_hjalpen_for_externa_visar_e_post_och_inte_formularen(env):
    """I3: allmänheten mejlar. De öppna hjälpsidorna länkar inte till formulär som de inte kan använda."""
    client, _ = env
    for sida in ("begara_handlingar", "klagomal_och_synpunkter", "myndigheter"):
        r = client.get(f"/hjalp/externa/{sida}")
        assert r.status_code == 200, sida
        s = BeautifulSoup(r.text, "html.parser")
        lankar = [a.get("href") or "" for a in s.find_all("a")]
        assert not [h for h in lankar if h.startswith(("/oppet/begar", "/klagomal/lamna"))], (sida, lankar)
        assert "e-post" in s.get_text().lower() or "mejl" in s.get_text().lower(), sida
