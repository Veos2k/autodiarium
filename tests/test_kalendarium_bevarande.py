"""Bevarandetid per typ av handling och kalendariet (användaren 2026-10-18).

Vissa handlingar bevaras för alltid: typen i informationshanteringsplanen styr tiden. Utan typ gäller den längsta
tiden i processen, så att inget gallras för tidigt. Kalendariet visar när dokument och avtal ska ses över, med
påminnelser på Idag, med e-post och i en .ics-fil."""
import sqlite3
from datetime import date

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _conn(db):
    from diarium.db import connect
    return connect(db)


def test_typen_styr_bevarandetiden(env):
    _, db = env
    from diarium.service import berakna_bevaras_till
    c = _conn(db)
    d = "2027-03-01T10:00:00+01:00"
    assert berakna_bevaras_till(c, "3.1", d, "Betyg och betygskataloger") is None, "betygen bevaras för alltid"
    assert berakna_bevaras_till(c, "3.5", d, "Leverantörsfakturor och kvitton") == "2034-03-01"
    assert berakna_bevaras_till(c, "3.2", d, "Dokumentation av extra anpassningar och särskilt stöd") == "2037-03-01"
    # Utan typ: den längsta tiden i processen. Alla processer i mallen har någon typ som bevaras.
    assert berakna_bevaras_till(c, "3.1", d) is None
    assert berakna_bevaras_till(c, "3.2", d) is None
    # En typ som inte hör till processen räknas som ingen typ.
    assert berakna_bevaras_till(c, "3.5", d, "Betyg och betygskataloger") is None
    # En process där ingen typ bevaras: den längsta tiden, och processens egen tid om den är längre.
    from diarium import ihp
    assert ihp.tid(c, "3.5", None, 7) is None
    import diarium.ihp as m
    orig = m.typer
    try:
        m.typer = lambda conn, kod: [{"namn": "A", "bevarande": 7}, {"namn": "B", "bevarande": 10}]
        assert ihp.tid(c, "x", None, 7) == 10 and ihp.tid(c, "x", None, 12) == 12 and ihp.tid(c, "x", "A", 12) == 7
    finally:
        m.typer = orig


def test_registratorn_valjer_typ_i_handlingen(env):
    client, db = env
    from diarium.service import handling_andra
    c = _conn(db)
    hid = c.execute("SELECT id FROM handling WHERE process_kod = '3.5' AND gallrad_at IS NULL LIMIT 1").fetchone()
    if hid is None:
        hid = c.execute("SELECT id FROM handling WHERE gallrad_at IS NULL LIMIT 1").fetchone()
        handling_andra(c, hid[0], {"process_kod": "3.5"})
    hid = hid[0]
    handling_andra(c, hid, {"process_kod": "3.5", "handlingstyp": "Leverantörsfakturor och kvitton"})
    rad = c.execute("SELECT handlingstyp, bevaras_till FROM handling WHERE id = ?", (hid,)).fetchone()
    assert rad["handlingstyp"] == "Leverantörsfakturor och kvitton" and rad["bevaras_till"]
    handling_andra(c, hid, {"handlingstyp": "Ansökningar och beslut om statsbidrag"})
    assert c.execute("SELECT bevaras_till FROM handling WHERE id = ?", (hid,)).fetchone()[0] is None
    try:
        handling_andra(c, hid, {"handlingstyp": "Betyg och betygskataloger"})
        raise AssertionError("typen hör inte till processen")
    except ValueError as e:
        assert "typ av handling" in str(e)
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    val = s.select_one("#f-typ")
    assert val and val.select_one("option[selected]")["value"] == "Ansökningar och beslut om statsbidrag"
    assert "bevaras för alltid" in val.find_parent("td").get_text()


def test_kalendariet_visar_oversyn_och_egna_handelser(env):
    client, db = env
    from diarium import kalendarium
    c = _conn(db)
    titlar = [h["titel"] for h in kalendarium.handelser(c, idag=date(2026, 11, 1))]
    assert "Lagwikin kontrolleras mot lagtexten" in titlar
    assert "Nya regler: arkivlagen och registrering gäller fullt ut" in titlar
    assert any("styrdokument ska finnas" in t for t in titlar)
    assert any(t.startswith("Se över: Delegationsbeslut") for t in titlar), "det underskrivna beslutet ses över om ett år"
    logga_in(client, "ADMIN")
    r = client.post("/api/kalendarium", data={"titel": "Hyresavtalet förnyas", "datum": "2027-03-31", "upprepa": "12",
                                               "paminn": "60", "beskrivning": "Säg upp senast nio månader före."},
                    headers=_h(client))
    assert r.status_code == 200, r.text
    assert client.post("/api/kalendarium", data={"titel": "", "datum": "x"}, headers=_h(client)).status_code == 400
    s = BeautifulSoup(client.get("/kalendarium").text, "html.parser")
    assert "Hyresavtalet förnyas" in s.get_text() and s.select_one("#ny-handelse form")
    kid = rader(db, "SELECT id FROM kalender WHERE titel = 'Hyresavtalet förnyas'")
    assert client.post(f"/api/kalendarium/{kid}/klar", headers=_h(client)).status_code == 200
    assert rader(db, f"SELECT datum FROM kalender WHERE id = {kid}") > "2027-03-31", "nästa år"
    ics = client.get("/kalendarium.ics")
    assert ics.headers["content-type"].startswith("text/calendar")
    assert "BEGIN:VEVENT" in ics.text and "TRIGGER:-P60D" in ics.text and "Hyresavtalet förnyas" in ics.text
    assert client.post(f"/api/kalendarium/{kid}/ta-bort", headers=_h(client)).status_code == 200
    # Idag visar det som snart är dags.
    assert BeautifulSoup(client.get("/").text, "html.parser").select_one("#kalender-snart a[href='/kalendarium']")


def test_kalendariet_bara_for_registrator_och_beslutsfattare(env):
    client, _ = env
    logga_in(client, "REVISOR")
    assert client.get("/kalendarium").status_code == 403
    assert client.get("/kalendarium.ics").status_code == 403


def test_paminnelse_med_epost_en_gang(env, monkeypatch):
    _, db = env
    from diarium import kalendarium, epost
    skickat = []
    monkeypatch.setattr(epost, "installd", lambda: True)
    monkeypatch.setattr(epost, "skicka", lambda till, amne, text, **k: skickat.append((till, text)))
    c = sqlite3.connect(db)
    c.execute("UPDATE anvandare SET epost = 'rita@example.se' WHERE roll = 'ADMIN'")
    c.commit()
    c.close()
    kalendarium._senast[0] = None
    assert kalendarium.schema_tick(db) > 0 and skickat and "kalendarium" in skickat[0][1]
    kalendarium._senast[0] = None
    n = len(skickat)
    assert kalendarium.schema_tick(db) == 0 and len(skickat) == n, "samma påminnelse skickas inte igen"


def test_demon_far_styrdokument_i_alla_lagen(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCAL_LLM_URL", "http://127.0.0.1:9")
    from seed_demo import seed
    from seed_demo_styrdok import fyll
    seed(str(tmp_path))
    assert fyll(str(tmp_path)) >= 5
    from diarium import styrdokument
    c = _conn(str(tmp_path / "d.db"))
    lagen = {d["kod"] for d in styrdokument.oversikt(c)}
    assert lagen == {"GALLER", "SASES_OVER", "UNDERSKRIFT", "SAKNAS"}
    assert c.execute("SELECT signering FROM styrdokument WHERE status = 'GALLER' AND signering = 'DIGITAL'").fetchone()
    # Styrdokumenten bevaras för alltid.
    assert c.execute("SELECT COUNT(*) FROM handling h JOIN styrdokument s ON s.handling_id = h.id "
                     "WHERE s.status = 'GALLER' AND h.bevaras_till IS NOT NULL").fetchone()[0] == 0
