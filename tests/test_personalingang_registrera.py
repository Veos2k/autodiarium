"""Personalingång: ny uppdelning (Registrera uppgifter: Kränkning, Olycksfall, Handling; Hämta uppgifter),
borttagen 112-box och "Sidan är för skolans..."-text, samt upplysning + ?-lathund om enklare kränkningar
(beslut av användaren 2026-11-23). Allt via HTTP (AGENTS.md T1, T3, T4)."""
import json
import os
import re
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from anmal_hjalp import falsk_post, porten  # noqa: E402
from test_eht_anmal import ANMALAN, nollstall  # noqa: E402,F401
from test_elevarende_p0 import env  # noqa: E402,F401
from test_en_sida import _utan_ai  # noqa: E402


@pytest.fixture
def mejl(monkeypatch):
    from diarium import eht
    eht._ANMAL_SENASTE.clear()
    return falsk_post(monkeypatch)


def _db(db):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    return c


def test_personalingang_utan_112_och_med_registrera_uppgifter(env, mejl):
    client, _ = env
    # Före porten: ingen 112-box och ingen "Sidan är för skolans"-text
    s_port = BeautifulSoup(client.get("/lamna-in").text, "html.parser")
    assert not s_port.select_one(".anmal-fara")
    assert "112" not in s_port.get_text()
    assert "Sidan är för skolans" not in s_port.get_text()

    # Bakom porten: Registrera uppgifter (Kränkning, Olycksfall, Handling) + Hämta uppgifter
    porten(client, ANMALAN["epost"])
    s = BeautifulSoup(client.get("/lamna-in").text, "html.parser")
    assert not s.select_one(".anmal-fara")
    assert "112" not in s.get_text()
    assert "Sidan är för skolans" not in s.get_text()
    assert _utan_ai(s)

    reg = s.select_one("#li-lamna")
    hamta = s.select_one("#li-hamta")
    assert reg.select_one("h2").get_text(strip=True) == "Registrera uppgifter"
    assert hamta.select_one("h2").get_text(strip=True) == "Hämta uppgifter"

    reg_kort = [(a["id"], a["href"], a.select_one("strong").get_text(strip=True)) for a in reg.select("a.li-val-ruta")]
    assert reg_kort == [
        ("li-val-elev", "/lamna-in?val=elev", "Kränkning"),
        ("li-val-olycka", "/lamna-in?val=olycka", "Olycksfall"),
        ("li-val-fil", "/lamna-in?val=fil", "Handling"),
    ], reg_kort
    assert [a["href"] for a in hamta.select("a.li-val-ruta")] == ["/lamna-in?val=tjanst", "/lamna-in?val=mina"]


def test_krankningsanmalan_upplyser_om_enklare_krankningar_med_fratecken_lathund(env, mejl):
    client, _ = env
    porten(client, ANMALAN["epost"])
    s = BeautifulSoup(client.get("/lamna-in?val=elev").text, "html.parser")
    assert not s.select_one(".anmal-fara")
    assert "112" not in s.get_text()
    assert _utan_ai(s)

    info = s.select_one('[data-steg="vad"] #anmal-enklare-info')
    assert info is not None, "upplysningen ska bara visas på första steget (data-steg=vad)"
    assert len(s.select("#anmal-enklare-info")) == 1
    info_text = info.get_text(" ", strip=True).lower()
    # Både vad som MÅSTE anmälas och vad som INTE ska anmälas framgår tydligt på första sidan
    assert "måste anmäla" in info_text
    assert "ska inte anmälas" in info_text
    assert "enklare" in info_text
    assert info.select_one('a[href="/lamna-in?val=olycka"]') is not None

    # ?-knapp direkt till höger om "Vad ska anmälas här?" i en div (inte <p>, som stänger sig före <details>)
    rubrik = info.select_one("div.anmal-regler-rubrik")
    assert rubrik is not None, "div.anmal-regler-rubrik saknas"
    assert rubrik.find("strong", recursive=False).get_text(strip=True) == "Vad ska anmälas här?"
    hjalp = rubrik.find("details", class_="hjalp", recursive=False)
    assert hjalp is not None, "?-lathund ska ligga direkt bredvid rubriken i div.anmal-regler-rubrik"
    lathund_text = hjalp.get_text(" ", strip=True)
    for ord_ in ("Allvarlig", "Upprepad", "personal", "trakasserier", "exempel"):
        assert ord_.lower() in lathund_text.lower(), ord_

    # Under "Vad är det? *" finns ENDAST de lagstadgade alternativen i 6 kap. 10 § 2–3 st. skollagen
    radios = s.select("fieldset#anmal-allvar input[type=radio][name=allvar]")
    assert [r["value"] for r in radios] == ["ALLVARLIG", "UPPREPAD", "PERSONAL"]
    for r in radios:
        lab = r.find_parent("label")
        assert lab is not None
        assert "6 kap. 10 §" in lab.get_text(" ", strip=True)
        assert lab.select_one(".urval-besk") and len(lab.select_one(".urval-besk").get_text(strip=True)) > 20


def test_olycksfall_genom_porten_och_hela_flodet_via_http(env, mejl):
    """T1 + T3: /lamna-in?val=olycka går genom porten, skapar OLYCKA-ärende med UPPRATTAD/PERSONALPORTAL utan tvångssekretess."""
    client, db = env

    # Utan port-session: porten visas, inte formuläret
    r_utan = client.get("/lamna-in?val=olycka")
    assert r_utan.status_code == 200
    assert BeautifulSoup(r_utan.text, "html.parser").select_one("form#porten input[name=val][value=olycka]")

    # Gå genom porten med val=olycka -> landar på /lamna-in?val=olycka
    assert client.post("/lamna-in/porten", data={"epost": ANMALAN["epost"], "val": "olycka"}).status_code == 200
    lank = re.search(r"/lamna-in/oppna/[\w-]+", mejl[-1][2]).group(0)
    r_oppna = client.post(lank, follow_redirects=False)
    assert r_oppna.status_code == 303 and r_oppna.headers["location"] == "/lamna-in?val=olycka"

    s = BeautifulSoup(client.get("/lamna-in?val=olycka").text, "html.parser")
    assert s.select_one("#anmal-vag").get_text(strip=True) == "Olycksfall"
    assert not s.select_one(".anmal-fara")
    assert not s.select_one("#anmal-enklare-info")
    assert s.select_one('input[type=hidden][name=sort_forval][value="OLYCKA"]')
    assert _utan_ai(s)

    # Skicka steg 1 -> redirect till /anmal/bekrafta/{token} -> skicka steg 2
    form_data = {
        "vad": "På lunchrasten snubblade en elev i 4B vid gungorna och fick ett skrubbsår på knät.",
        "allvar": "ANNAT",
        "sort_forval": "OLYCKA",
        "lost": "Ja, det har upphört",
    }
    r1 = client.post("/anmal", data=form_data, follow_redirects=False)
    assert r1.status_code == 303, r1.text[:300]
    bekrafta_url = r1.headers["location"]
    s2 = BeautifulSoup(client.get(bekrafta_url).text, "html.parser")
    assert s2.select_one("#anmal-vag").get_text(strip=True) == "Olycksfall"
    assert s2.select_one('input[type=hidden][name=sort_forval][value="OLYCKA"]')

    r2 = client.post(bekrafta_url, data=form_data)
    assert r2.status_code == 200, r2.text[:300]
    s_klar = BeautifulSoup(r2.text, "html.parser")
    nr = s_klar.find(id="anmal-nr").get_text(strip=True)
    assert "diariet" in s_klar.find(id="anmal-spar").get_text().lower()
    assert _utan_ai(s_klar)

    c = _db(db)
    a = c.execute("SELECT id, typ, rubrik FROM arende WHERE arende_nr = ?", (nr,)).fetchone()
    assert a["typ"] == "OLYCKA"
    assert a["rubrik"].startswith("Anmälan om olycka eller tillbud")
    h = c.execute("SELECT riktning, kanal, upprattad_av, avsandare, sekretess_lagrum, beskrivning FROM handling WHERE arende_id = ?",
                  (a["id"],)).fetchone()
    assert (h["riktning"], h["kanal"], h["upprattad_av"], h["avsandare"]) == ("UPPRATTAD", "PERSONALPORTAL", "Ola Idrott", None)
    assert h["beskrivning"] == "Anmälan om olycka eller tillbud"
    assert json.loads(h["sekretess_lagrum"] or "[]") == []
    assert c.execute("SELECT COUNT(*) FROM notis WHERE skal = 'eht_ny_anmalan' AND lank = ?",
                     (f"/eht/arenden/{a['id']}",)).fetchone()[0] == 0
    c.close()
