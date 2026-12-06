"""Bevarandetid per typ av handling och kalendariet (användaren 2026-10-18, K1–K2, L1).

Samlar även de mindre kalendarietesterna från tidigare separata filer (ihopfällbar lista, dokumentlänkar,
rubrikfältets typ och mappväljardialogen utanför details) utan att ta bort någon kontroll."""
import re
import sqlite3
from datetime import date

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401

SYSTEMRADER = ("ska finnas", "Ska finnas", "Se över", "Skriv under", "Lagwikin", "gallras", "arkivpaketet", "Nya regler")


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
    assert berakna_bevaras_till(c, "3.1", d) is None
    assert berakna_bevaras_till(c, "3.2", d) is None
    assert berakna_bevaras_till(c, "3.5", d, "Betyg och betygskataloger") is None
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
    assert any(t.startswith("Se över: Delegationsbeslut") for t in titlar)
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
    assert BeautifulSoup(client.get("/").text, "html.parser").select_one("#kalender-snart a[href='/kalendarium']")


def test_kalendariets_utseende_lankar_mappvaljare_och_roller(env):
    """K1–K2, L1, rubrikfältet, mappväljardialogen (2026-11-09) och behörighet för ADMIN, BESLUTSFATTARE, SYSADMIN, REVISOR."""
    from diarium import styrdokument
    client, db = env
    c = _conn(db)
    try:
        dok = next(x for x in styrdokument.oversikt(c) if x.get("handling_id"))
    finally:
        c.close()

    # ADMIN: ihopfällbar ruta med bricka, rubrikfält type="text", saknade dokument-länkar och Idag-länkar.
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/kalendarium").text, "html.parser")
    ruta = s.select_one("details#kalender-lista")
    assert ruta is not None and "fallbar" in (ruta.get("class") or []) and not ruta.has_attr("open")
    forsta = ruta.select_one(".kalender-manad li")
    assert forsta is not None and ruta.select(".kalender-manad")
    datum = forsta.select_one("strong").get_text(strip=True)
    bricka = ruta.select_one("summary .del-status .badge")
    assert bricka is not None and datum in bricka.get_text(" ", strip=True)
    assert any(ord_ in bricka.get_text(" ", strip=True) for ord_ in ("kvar", "i dag", "i morgon", "försenat"))
    # K1: dokumentlänk i kalendariet.
    dok_rader = [li for li in s.select("#kalender-lista li") if dok["titel"] in li.get_text()]
    assert dok_rader and dok_rader[0].select_one("a[href]")["href"] == f"/handlingar/{dok['handling_id']}"
    # Rubrikfältet är type="text" och app.css hanterar input:not([type]).
    falt = s.select_one("#ny-handelse input#k-titel")
    assert falt and falt.get("type") == "text"
    assert "input:not([type])" in client.get("/static/app.css").text
    # L1: saknade dokument i kalendariet och på Idag.
    namn_k = s.select("#kalender-lista ul.planering-namn li a[href^='/installningar/styrdokument/']")
    assert namn_k
    sida_mall = client.get(namn_k[0]["href"])
    assert sida_mall.status_code == 200 and "Mallen är ett förslag" in sida_mall.text
    s_idag = BeautifulSoup(client.get("/").text, "html.parser")
    rader_idag = s_idag.select("#kalender-snart tbody tr")
    assert rader_idag
    for tr in rader_idag:
        vad = tr.select_one("td.planering-vad")
        if any(t in vad.get_text() for t in SYSTEMRADER):
            assert vad.select_one("a.planering-titel[href]"), vad.get_text(" ", strip=True)
    namn_idag = s_idag.select("#kalender-snart ul.planering-namn li")
    assert namn_idag
    for li in namn_idag:
        a = li.select_one("a[href]")
        assert a and re.match(r"^/installningar(/styrdokument/\w+|/ihp|#beslutsratt)$", a["href"]), li
    # Mappväljardialogen syns inte för ADMIN.
    assert not BeautifulSoup(client.get("/installningar").text, "html.parser").select_one("dialog#mappvaljare")

    # SYSADMIN: Välj mapp-dialogen ligger utanför <details>.
    logga_in(client, "SYSADMIN")
    for vag in ("/installningar", "/sakerhetskopia"):
        ss = BeautifulSoup(client.get(vag).text, "html.parser")
        dlg = ss.select_one("dialog#mappvaljare")
        assert dlg and not dlg.find_parent("details"), vag
        knappar = {b["data-valj-mapp"] for b in ss.select("[data-valj-mapp]")}
        assert knappar and all(ss.select_one(f"input#{n}") for n in knappar), vag

    # BESLUTSFATTARE: ser dokumentlänk i kalendariet, men inga länkar till /installningar (T3).
    logga_in(client, "BESLUTSFATTARE")
    sb = BeautifulSoup(client.get("/kalendarium").text, "html.parser")
    dok_rader_b = [li for li in sb.select("#kalender-lista li") if dok["titel"] in li.get_text()]
    assert dok_rader_b and dok_rader_b[0].select_one("a[href]")["href"] == f"/handlingar/{dok['handling_id']}"
    assert not sb.select("a[href^='/installningar']")
    sb_idag = BeautifulSoup(client.get("/").text, "html.parser")
    assert sb_idag.select("#kalender-snart tbody tr") and not sb_idag.select("#planering a[href^='/installningar']")

    # REVISOR: får inte öppna kalendariet eller .ics (T3).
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


def test_demon_far_styrdokument_i_alla_lagen(tmp_path, monkeypatch, seedmall):
    monkeypatch.setenv("LOCAL_LLM_URL", "http://127.0.0.1:9")
    from seed_demo import seed_kopia
    from seed_demo_styrdok import fyll
    seed_kopia(str(tmp_path), seedmall)
    assert fyll(str(tmp_path)) >= 5
    from diarium import styrdokument
    c = _conn(str(tmp_path / "d.db"))
    lagen = {d["kod"] for d in styrdokument.oversikt(c)}
    assert lagen == {"GALLER", "SASES_OVER", "UNDERSKRIFT", "SAKNAS"}
    assert c.execute("SELECT signering FROM styrdokument WHERE status = 'GALLER' AND signering = 'DIGITAL'").fetchone()
    assert c.execute("SELECT COUNT(*) FROM handling h JOIN styrdokument s ON s.handling_id = h.id "
                     "WHERE s.status = 'GALLER' AND h.bevaras_till IS NOT NULL").fetchone()[0] == 0
