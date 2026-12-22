"""Produktgranskningen 2026-12-22 (docs/plan/2026-12-22_granskning_design.md): det som väntar först, för elevhälsan (D2)
och personalen (D8), och sidan Så arbetar vi för huvudmannen (P6)."""
import sqlite3

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from anmal_hjalp import porten
from test_elevarende_p0 import skapa_elevarende
from test_personal_uppgifter import _falsk_llm_foremal
from test_ui_flows import env, logga_in  # noqa: F401


def _soup(client, vag):
    r = client.get(vag)
    assert r.status_code == 200, (vag, r.status_code)
    return BeautifulSoup(r.text, "html.parser")


def _grupp(client, aid):
    return _soup(client, "/eht").select_one(f"#vantar #kort-{aid}")


def test_d2_bara_det_som_gar_att_gora_nu_och_det_forsenade(env):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client, "KRANKNING")
    g = _grupp(client, aid)
    assert len(g.select("li.vantar-uppgift")) == 1
    kvar = int(g.select_one(".steg-kvar").get_text().split()[0])
    s = _soup(client, "/eht")
    assert s.select_one("#vantar .eht-fall-antal").get_text().split()[0] == str(len(s.select("#vantar li.vantar-uppgift")))
    # Ett senare steg som är försenat syns ändå.
    c = sqlite3.connect(db)
    c.execute("UPDATE arende_uppgift SET tidsmal_at = '2026-01-10' WHERE id = (SELECT MAX(id) FROM arende_uppgift "
              "WHERE arende_id = ? AND klar_at IS NULL AND ansvarig = (SELECT id FROM anvandare WHERE roll = 'EHT' ORDER BY id LIMIT 1))", (aid,))
    c.commit()
    c.close()
    g = _grupp(client, aid)
    assert len(g.select("li.vantar-uppgift")) == 2 and g.select_one(".bricka.fel")
    assert not kvar - 1 or g.select_one(".steg-kvar").get_text().startswith(str(kvar - 1))


def test_d8_det_som_vantar_star_forst_i_personalingangen(env, monkeypatch):
    client, db = env
    anonym = TestClient(client.app)
    porten(anonym, "ny.person@exempelskolan.se")
    s = _soup(anonym, "/lamna-in")
    assert s.find(id="li-vantar") is None, "inget väntar: ingen rad"
    # Ett omhändertaget föremål ger läraren uppgiften att lämna tillbaka det.
    monkeypatch.setattr("diarium.formulera._llm", _falsk_llm_foremal())
    c = sqlite3.connect(db)
    elev = c.execute("SELECT id FROM person WHERE aktiv = 1 AND typ = 'ELEV' AND COALESCE(skydd, 0) = 0 ORDER BY id LIMIT 1").fetchone()[0]
    c.close()
    r = anonym.post("/lamna-in/foremal", data={"person_id": str(elev), "foremal": "Mobiltelefon", "grund": "STORANDE",
                                               "beskrivning": "Omhändertog mobilen efter flera tillsägelser.",
                                               "aterlamnande": "SKOLDAGENS_SLUT"})
    assert r.status_code == 200, r.text[:300]
    s = _soup(anonym, "/lamna-in")
    rad = s.find(id="li-vantar")
    assert "att göra" in rad.get_text() and rad["href"] == "/lamna-in?val=mina"
    assert str(s).index('id="li-vantar"') < str(s).index('id="li-val-elev"')
    assert [a["id"] for a in s.select("details.li-fler a")] == ["li-val-klagomal", "li-val-foremal", "li-val-anteckning"]


def test_p6_huvudmannen_laser_sa_arbetar_vi_men_nar_inget_nytt(env):
    client, _ = env
    logga_in(client, "HUVUDMAN")
    s = _soup(client, "/sa-arbetar-vi")
    for a in s.select("main a[href^='/']"):
        assert client.get(a["href"], follow_redirects=False).status_code in (200, 303), a["href"]
    for vag in ("/sok", "/bladdra", "/granskning"):
        assert client.get(vag, follow_redirects=False).status_code == 403, vag
    client.cookies.clear()
    logga_in(client, "EHT")
    assert client.get("/sa-arbetar-vi", follow_redirects=False).status_code == 403
    assert _soup(client, "/hjalp").select_one("a[href='/sa-arbetar-vi']") is None
