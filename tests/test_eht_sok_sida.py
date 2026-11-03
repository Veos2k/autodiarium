"""Sök för elevhälsan (användaren 2026-11-03): Elever och personal i menyn heter Sök. Där hittar elevhälsan alla
elevärenden, öppna och avslutade, handlingarna i dem (också texten i filerna) och elever och personal.

Via HTTP (AGENTS.md T1), med fel roll (T3), avgränsat till sin del av sidan (T4)."""
import os
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, id_for_roll, logga_in, rader, skapa_elevarende  # noqa: E402,F401

ORD = "zebrafinkens"


def _sida(client, **p):
    r = client.get("/eht/sok", params=p)
    assert r.status_code == 200, r.text[:200]
    return BeautifulSoup(r.text, "html.parser")


def _fil(client, aid, text):
    r = client.post(f"/api/eht/arenden/{aid}/fil", headers=cid(client), data={"riktning": "UPPRATTAD"},
                    files={"fil": ("kartlaggning.txt", text.encode(), "text/plain")})
    assert r.status_code == 200, r.text[:200]
    return r.json()["handling_id"]


def test_elevhalsan_hittar_avslutade_arenden_och_texten_i_handlingarna(env):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    nr = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,))
    _fil(client, aid, f"Kartläggning av läsförståelsen. Eleven ritade {ORD} bo på rasten.")
    r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Stödet är på plats."}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    # Utan sökord: alla elevärenden, också de avslutade.
    s = _sida(client)
    assert s.select_one(f"#sok-arenden a[href='/eht/arenden/{aid}']"), "det avslutade ärendet står i listan"
    assert "Avslutat" in s.select_one(f"#sok-arenden a[href='/eht/arenden/{aid}']").find_parent("tr").get_text()
    assert s.select_one("#klasser") and not s.select_one("#sok-handlingar-del")
    # Ärendenumret hittar ärendet; ett ord i filen hittar handlingen, med ett utdrag.
    assert _sida(client, q=nr).select_one(f"#sok-arenden a[href='/eht/arenden/{aid}']")
    s = _sida(client, q=ORD)
    rad = s.select_one(f"#sok-handlingar a[href='/eht/arenden/{aid}#handlingar']").find_parent("tr")
    assert rad.select_one("mark") and ORD in rad.select_one("mark").get_text().lower()
    assert rad.select_one("a[href^='/eht/filer/']") and nr in rad.get_text()
    assert client.get(rad.select_one("a[href^='/eht/filer/']")["href"]).status_code == 200
    assert s.select_one("#personer"), "elever och personal söks samtidigt"
    # Menyn: Sök, och samma sida under den gamla adressen.
    meny = s.find("nav", attrs={"aria-label": "Huvudmeny"})
    assert meny.select_one("a.active")["href"] == "/eht/sok" and meny.select_one("a.active").get_text() == "Sök"
    assert BeautifulSoup(client.get("/eht/personer").text, "html.parser").select_one("#sok-arenden")
    for roll in ("ADMIN", "REVISOR", "HUVUDMAN"):
        logga_in(client, roll)
        r = client.get("/eht/sok", params={"q": ORD}, follow_redirects=False)
        assert r.status_code in (303, 403, 404) and ORD not in r.text, roll


def test_bara_elevarenden_och_arenden_man_ar_inbjuden_till(env):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    hid = _fil(client, aid, f"Anteckning om {ORD} matsäck.")
    logga_in(client, "BESLUTSFATTARE")
    r = client.post("/api/arenden", data={"typ": "KLAGOMAL", "rubrik": "Klagomål på skolmaten"}, headers=cid(client))
    kid = r.json()["id"]
    with sqlite3.connect(db) as c:  # handlingen ligger nu i ett ärende i diariet, inte i ett elevärende
        c.execute("UPDATE handling SET arende_id = ? WHERE id = ?", (kid, hid))
    logga_in(client, "EHT")
    s = _sida(client, q=ORD)
    assert "Inga handlingar matchar" in s.select_one("#sok-handlingar-del").get_text(), "diariets handlingar syns inte"
    assert not _sida(client).select_one(f"#sok-arenden a[href='/eht/arenden/{kid}']")
    logga_in(client, "BESLUTSFATTARE")
    eva = id_for_roll(db, "EHT")
    assert client.post(f"/api/arenden/{kid}/eht-inbjudan", data={"anvandare_id": str(eva)},
                       headers=cid(client)).status_code == 200
    logga_in(client, "EHT")
    s = _sida(client, q=ORD)
    assert s.select_one(f"#sok-handlingar a[href='/eht/arenden/{kid}#handlingar']"), "inbjuden: handlingen syns"
    rad = _sida(client, status="alla").select_one(f"#sok-arenden a[href='/eht/arenden/{kid}']").find_parent("tr")
    assert "Inbjuden" in rad.get_text() and "Klagomål" in rad.get_text()
    # Rektorn ser bara elevärendena här (diariets ärenden har hen under Sök i diariet).
    logga_in(client, "BESLUTSFATTARE")
    assert not _sida(client, q=ORD).select_one(f"#sok-handlingar a[href='/eht/arenden/{kid}#handlingar']")


def test_filtren_och_ett_procenttecken(env):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    s = _sida(client, status="oppen", typ="ELEVHALSA")
    assert s.select_one("#sok-status option[value=oppen]").has_attr("selected")
    assert s.select_one(f"#sok-arenden a[href='/eht/arenden/{aid}']")
    assert not _sida(client, status="avslutad").select_one(f"#sok-arenden a[href='/eht/arenden/{aid}']")
    s = _sida(client, q="%")
    assert "Inga handlingar matchar" in s.select_one("#sok-handlingar-del").get_text()
    assert "Ingen i registret" in s.select_one("#personer").get_text(), "ett %-tecken söker inte på allt"
