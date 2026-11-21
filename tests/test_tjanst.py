"""Uppgifter ur diariet för arbetet (TJ1–TJ12, docs/plan/2026-11-19_tjanstebehov.md). En anställd som behöver
uppgifter för sitt arbete gör ingen begäran enligt TF. Registratorn, rektorn och elevhälsan kan pröva och lämna ut, i ett
steg (beslut av användaren 2026-11-20). Det som lämnas ut kan bara visas i systemet i 7 dagar, aldrig laddas ner
(beslut av användaren 2026-11-20). Allt via HTTP (AGENTS.md T1), med de roller som inte får (T3), och med det personen
ser (T4)."""
import os
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401
from anmal_hjalp import falsk_post, porten  # noqa: E402

LISA = "lisa.larare@skolan.se"
BEGARAN = {"vad": "Utredningen om kränkningen i min klass, för att planera åtgärderna.", "uppdrag": "MENTOR",
           "varfor": "Jag är mentor och ska genomföra åtgärderna i klassen."}
PROVAR = ("ADMIN", "BESLUTSFATTARE", "EHT")


@pytest.fixture
def mejl(monkeypatch, env):
    return falsk_post(monkeypatch)


def _soup(r):
    return BeautifulSoup(r.text, "html.parser")


def _sql(db, sql, args=()):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    try:
        rader = [dict(r) for r in c.execute(sql, args)]
        c.commit()
        return rader
    finally:
        c.close()


def _roll(roll):
    from fastapi.testclient import TestClient
    from diarium.api import app
    r = TestClient(app)
    logga_in(r, roll)
    return r


def _h(c):
    return {"X-CSRF": c.cookies.get("csrf", "")}


def _ny(client, db, data=None):
    porten(client, LISA)
    r = client.post("/lamna-in/tjanst", data=data or BEGARAN, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/lamna-in/mina", r.text[:300]
    return _sql(db, "SELECT id FROM tjanstebegaran ORDER BY id DESC LIMIT 1")[0]["id"]


def _arende(db, lagrum, nr=0):
    """(ärendenummer, handlingens id) för en handling i ett ärende med markeringen och en fil. lagrum None: utan
    markering. En markering som demon inte har sätts med SQL: registratorn sätter den på handlingens sida (Sekretess),
    så tillståndet går att nå genom sidorna (AGENTS.md T1)."""
    villkor = "h.sekretess_lagrum IS NULL" if lagrum is None else "h.sekretess_lagrum = ?"
    rad = _sql(db, "SELECT a.arende_nr, h.id AS hid FROM handling h JOIN arende a ON a.id = h.arende_id "
                   f"WHERE a.typ = 'ARENDE' AND {villkor} AND h.gallrad_at IS NULL "
                   "AND EXISTS (SELECT 1 FROM fil f WHERE f.handling_id = h.id) ORDER BY h.id",
               () if lagrum is None else (lagrum,))
    assert len(rad) > nr, lagrum
    return rad[nr]["arende_nr"], rad[nr]["hid"]


def _markera(db, hid, lagrum):
    _sql(db, "UPDATE handling SET sekretess_lagrum = ? WHERE id = ?", (lagrum, hid))


def _lamna(c, tid, hid, behov=True):
    data = {"atgard": "lamna", "handling_id": str(hid), **({"behov": "1"} if behov else {})}
    return c.post(f"/api/tjanst/{tid}/beslut", data=data, headers=_h(c))


def test_valet_formularet_och_privatperson(env, mejl):
    """TJ1, TJ2: valet finns bakom porten, och den som vill begära som privatperson går till den vanliga begäran."""
    client, db = env
    s = _soup(client.get("/lamna-in?val=tjanst"))
    assert s.select_one("form#porten") and not s.select_one("form#tjanst-form"), "bakom porten"
    assert client.post("/lamna-in/tjanst", data=BEGARAN).status_code == 403
    porten(client, LISA)
    s = _soup(client.get("/lamna-in"))
    assert s.select_one('a#li-val-tjanst[href="/lamna-in?val=tjanst"]')
    s = _soup(client.get("/lamna-in?val=tjanst"))
    form = s.select_one('form#tjanst-form[action="/lamna-in/tjanst"]')
    assert {f["name"] for f in form.select("input, textarea, select") if f.get("name")} >= {"vad", "arende_nr", "uppdrag", "varfor"}
    assert form.select_one("textarea[name=vad][required]") and form.select_one("textarea[name=varfor][required]")
    assert s.select_one('a#tjanst-privat[href="/oppet/begar"]'), "som privatperson: en vanlig begäran"
    om = s.select_one("#tjanst-om").get_text(" ", strip=True)
    assert "7 dagar" in om and "laddas inte ner" in om


def test_formularet_provas(env, mejl):
    client, db = env
    porten(client, LISA)
    for andring, falt in (({"vad": ""}, "vad"), ({"varfor": " "}, "varfor"), ({"uppdrag": "KUNG"}, "uppdrag"),
                          ({"arende_nr": "inte ett nummer"}, "arende_nr")):
        r = client.post("/lamna-in/tjanst", data={**BEGARAN, **andring})
        assert r.status_code == 400 and _soup(r).select_one(f"#fel-{falt}"), andring
    assert _sql(db, "SELECT COUNT(*) AS n FROM tjanstebegaran")[0]["n"] == 0


def test_registrator_rektor_och_elevhalsan_ser_den_pa_sin_startsida(env, mejl):
    """TJ4 (beslut av användaren 2026-11-20): alla tre kan pröva, och begäran står där allt annat som väntar står.
    Revisorn och huvudmannen ser den inte."""
    client, db = env
    tid = _ny(client, db)
    assert "Väntar" in _soup(client.get("/lamna-in/mina")).select_one(f"#tjanst-{tid}").get_text()
    for roll, start in (("ADMIN", "/"), ("BESLUTSFATTARE", "/"), ("EHT", "/eht")):
        c = _roll(roll)
        s = _soup(c.get(start))
        assert s.find(id="att-gora" if start == "/" else "eht-tjanst").select_one(f'a[href="/tjanst/{tid}"]'), roll
        s = _soup(c.get(f"/tjanst/{tid}"))
        assert BEGARAN["varfor"] in s.select_one("#tjanst-begaran").get_text() and LISA in s.get_text(), roll
        assert s.select_one("#tjanst-prova form.tjanst-sok"), roll
    s = _soup(_roll("ADMIN").get("/"))
    assert s.find(id="pagaende").select_one(f'a[href="/tjanst/{tid}"]'), "Allt som pågår"
    for roll in ("REVISOR", "HUVUDMAN"):
        c = _roll(roll)
        assert c.get(f"/tjanst/{tid}", follow_redirects=False).status_code in (403, 404), roll
        assert c.get("/tjanst", follow_redirects=False).status_code in (403, 404), roll
        assert _lamna(c, tid, 1).status_code == 403, roll
    assert client.get(f"/tjanst/{tid}", follow_redirects=False).status_code in (302, 303, 401, 403), "utan inloggning"


def test_nivaerna(env, mejl):
    """TJ5: varje handling har en nivå efter sin markering. En handling markerad 25 kap. OSL går inte att välja."""
    client, db = env
    tid = _ny(client, db)
    rektor = _roll("BESLUTSFATTARE")
    nr, hid = _arende(db, '["OSL 23:2 st.2"]')
    rad = _soup(rektor.get(f"/tjanst/{tid}?arende_nr={nr}")).select_one(f"#th-{hid}")
    assert "Behov" in rad.select_one(".tjanst-niva").get_text() and rad.select_one(f'input[name=handling_id][value="{hid}"]')
    nr0, hid0 = _arende(db, None)
    rad = _soup(rektor.get(f"/tjanst/{tid}?arende_nr={nr0}")).select_one(f"#th-{hid0}")
    assert "Öppen" in rad.select_one(".tjanst-niva").get_text()
    nr2, hid2 = _arende(db, '["OSL 23:2 st.2"]', 1)
    _markera(db, hid2, '["OSL 23:2"]')
    rad = _soup(rektor.get(f"/tjanst/{tid}?arende_nr={nr2}")).select_one(f"#th-{hid2}")
    assert "Elevhälsan" in rad.select_one(".tjanst-niva").get_text() and rad.select_one("input[name=handling_id]")
    _markera(db, hid2, '["OSL 25:1"]')
    rad = _soup(rektor.get(f"/tjanst/{tid}?arende_nr={nr2}")).select_one(f"#th-{hid2}")
    assert "Spärrad" in rad.select_one(".tjanst-niva").get_text() and not rad.select_one("input[name=handling_id]")
    r = _lamna(rektor, tid, hid2)
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "handling_id"
    assert _sql(db, "SELECT COUNT(*) AS n FROM tjanstebegaran_handling")[0]["n"] == 0


def test_lamna_ut_bara_visa_i_systemet_i_7_dagar(env, mejl):
    """TJ5, TJ7, TJ8: behovet intygas, personen får ett mejl med bara en länk, och handlingen visas i systemet som
    bilder av sidorna, utan nedladdning (beslut av användaren 2026-11-20: en nedladdad fil kan synkas till en molntjänst).
    Varje visning loggas utan namn och adress. En annan adress får inget, och efter 7 dagar är den stängd."""
    client, db = env
    tid = _ny(client, db)
    rektor = _roll("BESLUTSFATTARE")
    nr, hid = _arende(db, '["OSL 23:2 st.2"]')
    r = _lamna(rektor, tid, hid, behov=False)
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "behov"
    fore = len(mejl)
    assert _lamna(rektor, tid, hid).status_code in (200, 204, 303)
    t = _sql(db, "SELECT status, beslut_at, oppen_till FROM tjanstebegaran WHERE id = ?", (tid,))[0]
    assert t["status"] == "KLAR"
    from datetime import datetime
    assert (datetime.fromisoformat(t["oppen_till"]) - datetime.fromisoformat(t["beslut_at"])).days == 7
    (till, amne, text), = mejl[fore:]
    assert till == LISA and "/lamna-in/mina" in text and nr not in text and "7 dagar" in text
    s = _soup(client.get("/lamna-in/mina"))
    rad = s.select_one(f"#tjanst-{tid}")
    lank = rad.select_one("a[href^='/lamna-in/mina/visa/']")
    assert lank and not rad.select_one("a[download]") and not rad.select_one("a[href^='/lamna-in/mina/fil/']")
    r = client.get(lank["href"])
    assert r.status_code == 200 and r.headers.get("Cache-Control") == "no-store"
    vy = _soup(r).select_one("#tjanst-visa")
    sidor = vy.select("img.tjanst-sida")
    assert sidor and not vy.select_one("a[download]") and "ladda" not in vy.get_text().lower()
    bild = client.get(sidor[0]["src"])
    assert bild.status_code == 200 and bild.headers["content-type"] == "image/png"
    assert bild.headers.get("Cache-Control") == "no-store" and "attachment" not in bild.headers.get("Content-Disposition", "")
    logg = _sql(db, "SELECT * FROM audit_logg WHERE tabell = 'tjanstebegaran' AND atgard = 'TJANST_OPPNAD'")
    assert len(logg) == 1 and LISA not in str(logg[0])
    assert _sql(db, "SELECT oppnad_at FROM tjanstebegaran_handling WHERE handling_id = ?", (hid,))[0]["oppnad_at"]
    assert "Öppnad" in _soup(rektor.get("/tjanst")).select_one(f"#tjanst-rad-{tid}").get_text()
    # Originalet går inte att hämta: bara sidorna som bilder.
    fil = _sql(db, "SELECT id FROM fil WHERE handling_id = ? AND mime = 'application/pdf'", (hid,))[0]["id"]
    assert client.get(f"/lamna-in/mina/fil/{fil}").status_code == 404
    from fastapi.testclient import TestClient
    from diarium.api import app
    annan = TestClient(app)
    assert annan.get(lank["href"], follow_redirects=False).status_code in (403, 404)
    porten(annan, "olle.annan@skolan.se")
    assert annan.get(lank["href"]).status_code == 404 and annan.get(sidor[0]["src"]).status_code == 404
    _sql(db, "UPDATE tjanstebegaran SET oppen_till = '2000-01-01T00:00:00+01:00' WHERE id = ?", (tid,))
    assert client.get(lank["href"]).status_code == 404 and client.get(sidor[0]["src"]).status_code == 404


@pytest.mark.parametrize("roll", ["ADMIN", "EHT"])
def test_registratorn_och_elevhalsan_lamnar_ut_i_ett_steg(env, mejl, roll):
    """Beslut av användaren 2026-11-20: registratorn och elevhälsan lämnar ut lika snabbt som rektorn, också elevhälsans
    egna uppgifter. Elevhälsan läser filen i begäran innan den beslutar; läsningen loggas och vägen stängs efter beslutet."""
    client, db = env
    tid = _ny(client, db)
    c = _roll(roll)
    nr, hid = _arende(db, '["OSL 23:2 st.2"]', 1)
    _markera(db, hid, '["OSL 23:2"]')
    s = _soup(c.get(f"/tjanst/{tid}?arende_nr={nr}"))
    las = s.select_one(f"#th-{hid} a[href^='/tjanst/{tid}/fil/']")
    assert las, s.select_one(f"#th-{hid}")
    r = c.get(las["href"])
    assert r.status_code == 200 and r.headers.get("Cache-Control") == "no-store"
    assert _sql(db, "SELECT COUNT(*) AS n FROM audit_logg WHERE tabell = 'tjanstebegaran' AND atgard = 'TJANST_LAST'")[0]["n"] == 1
    fore = len(mejl)
    assert _lamna(c, tid, hid).status_code in (200, 204, 303)
    assert _sql(db, "SELECT status FROM tjanstebegaran WHERE id = ?", (tid,))[0]["status"] == "KLAR"
    assert _sql(db, "SELECT status, grund FROM tjanstebegaran_handling WHERE handling_id = ?", (hid,))[0] == \
        {"status": "UTLAMNAD", "grund": "BEHOV"}
    assert [m[0] for m in mejl[fore:]] == [LISA]
    assert _soup(client.get("/lamna-in/mina")).select_one(f"#tjanst-{tid} a[href^='/lamna-in/mina/visa/']")
    assert c.get(las["href"]).status_code == 404, "efter beslutet läser man i diariet som vanligt"
    for annan in ("REVISOR", "HUVUDMAN"):
        assert _roll(annan).get(las["href"], follow_redirects=False).status_code in (403, 404), annan


def test_avslag_med_forklaring(env, mejl):
    client, db = env
    tid = _ny(client, db)
    rektor = _roll("BESLUTSFATTARE")
    assert rektor.post(f"/api/tjanst/{tid}/beslut", data={"atgard": "avsla", "skal": ""}, headers=_h(rektor)).status_code == 400
    r = rektor.post(f"/api/tjanst/{tid}/beslut", data={"atgard": "avsla", "skal": "Du behöver inte utredningen. Prata med mig."},
                    headers=_h(rektor))
    assert r.status_code in (200, 204, 303)
    s = _soup(client.get("/lamna-in/mina"))
    assert "Prata med mig" in s.select_one(f"#tjanst-{tid}").get_text()
    eht = _roll("EHT")
    assert eht.post(f"/api/tjanst/{tid}/beslut", data={"atgard": "avsla", "skal": "igen"}, headers=_h(eht)).status_code == 409
    assert mejl and mejl[-1][0] == LISA and "Prata med mig" not in mejl[-1][2], "bara en länk i mejlet"


def test_tjanst_ux_i_eht_och_idag_och_inte_i_menyn(env, mejl):
    """Användaren 2026-11-21: Begäran om uppgifter (Personal som ber om uppgifter för sitt arbete) ska ha en tydlig
    CSS-ruta i samma formspråk som ärendena på /eht och Idag, tydligt kopplad till 'Begäran om uppgifter', och inte
    finnas i huvudmenyn."""
    client, db = env
    tid = _ny(client, db)
    for roll in ("ADMIN", "BESLUTSFATTARE", "EHT", "REVISOR", "HUVUDMAN"):
        c = _roll(roll)
        start = "/eht" if roll == "EHT" else ("/huvudman" if roll == "HUVUDMAN" else "/")
        s = _soup(c.get(start))
        nav = s.select_one("header nav.nav")
        assert nav and not nav.select('a[href="/tjanst"]'), f"inte i huvudmenyn för {roll}"
        if roll in ("REVISOR", "HUVUDMAN"):
            assert not s.select(f'a[href="/tjanst/{tid}"]'), f"{roll} ska inte se tjänstebegäran"
    # På /eht (EHT och BESLUTSFATTARE): ren kortruta (.vantar-grupp.vantar-tjanst) med 'Begäran om uppgifter',
    # uppdrag, tydlig åtgärdslänk och länk till listan.
    for roll in ("EHT", "BESLUTSFATTARE"):
        s = _soup(_roll(roll).get("/eht"))
        kort = s.select_one("#eht-tjanst.vantar-grupp")
        assert kort is not None, f"{roll} ska se #eht-tjanst som ett vantar-grupp-kort"
        text = kort.get_text(" ", strip=True)
        assert "Begäran om uppgifter" in text and "Personal som ber om uppgifter för sitt arbete" in text
        assert "Mentor till eleven" in text and BEGARAN["vad"][:40] in text
        assert kort.select_one(f'a.knapp[href="/tjanst/{tid}"]'), "tydlig åtgärdsknapp/länk"
        assert kort.select_one('a[href="/tjanst"]'), "länk till alla begäranden"
    # På Idag (ADMIN och BESLUTSFATTARE): tydlig koppling till Begäran om uppgifter i både Väntar på dig och Allt som pågår.
    for roll in ("ADMIN", "BESLUTSFATTARE"):
        s = _soup(_roll(roll).get("/"))
        ag = s.find(id="att-gora")
        tjanst_ruta = ag.select_one("#fas-tjanst")
        assert tjanst_ruta is not None, f"{roll} ska se en egen tydlig ruta för Begäran om uppgifter på Idag"
        ag_text = tjanst_ruta.get_text(" ", strip=True)
        assert "Begäran om uppgifter" in ag_text and "Personal som ber om uppgifter för sitt arbete" in ag_text
        assert BEGARAN["vad"][:40] in ag_text and tjanst_ruta.select_one(f'a[href="/tjanst/{tid}"]')
        pag = s.find(id="pagaende")
        assert "begäran om uppgifter" in pag.select_one("summary").get_text(" ", strip=True).lower()
        assert pag.select_one(f'a[href="/tjanst/{tid}"]')


def test_fristaende_handling_utan_arende_kan_valjas_och_lamnas_ut(env, mejl):
    """Användaren 2026-11-21: fristående handlingar som inte hör till något ärende ska gå att hitta och välja i en
    tjänstebegäran — både via diarienummer/löpnummer, via filtret 'Handlingar utan ärende' och via fritextsökning."""
    client, db = env
    reg = _roll("ADMIN")
    # Skapa en fristående handling via HTTP (AGENTS.md T1) så att den saknar arende_id.
    import pymupdf
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 72), "Protokoll om arbetsmiljo och rastvakter hostterminen 2026.")
    pdf_bytes = doc.tobytes()
    r = reg.post("/api/skapa/filer", files={"filer": ("rastvakter.pdf", pdf_bytes, "application/pdf")},
                 data={"riktning": "UPPRATTAD", "upprattad_av": "Skolledningen", "kanal": "EGEN"}, headers=_h(reg))
    assert r.status_code == 200, r.text[:300]
    hid = r.json()["nya"][0]
    rad = _sql(db, "SELECT id, lopnr, arende_id FROM handling WHERE id = ?", (hid,))[0]
    assert rad["arende_id"] is None and rad["lopnr"]
    from diarium.service import diarienummer
    dnr = diarienummer(rad["lopnr"], None)
    assert "-0000-" in dnr
    tid = _ny(client, db, {**BEGARAN, "vad": "Rastvaktsprotokollet från höstterminen"})
    # 1) Hitta via diarienummer och via enbart löpnummer.
    for sok_q in (dnr, rad["lopnr"].split("-")[1]):
        s = _soup(reg.get(f"/tjanst/{tid}?q={sok_q}"))
        traff = s.select_one(f"#tjanst-traffar #th-{hid}")
        assert traff is not None, (sok_q, s.select_one("#tjanst-prova").get_text(" ", strip=True)[:300])
        assert "utan ärende" in traff.get_text(" ", strip=True).lower()
    # 2) Hitta via knappen/filtret 'Visa handlingar utan ärende' (?utan_arende=1), och bara fristående visas.
    s = _soup(reg.get(f"/tjanst/{tid}"))
    assert s.select_one(f'a[href="/tjanst/{tid}?utan_arende=1"]'), "länk för att visa handlingar utan ärende"
    s = _soup(reg.get(f"/tjanst/{tid}?utan_arende=1"))
    assert s.select_one(f"#tjanst-traffar #th-{hid}"), "fristående handling syns under utan_arende=1"
    nr_med_arende, hid_med_arende = _arende(db, None)
    assert not s.select_one(f"#tjanst-traffar #th-{hid_med_arende}"), "handling i ärende ska inte visas under utan_arende=1"
    # 3) Lägg till i urvalet, lämna ut och visa för personalen (hela vägen via HTTP).
    assert reg.post(f"/api/tjanst/{tid}/urval", data={"handling_id": [str(hid)]}, headers=_h(reg)).status_code == 200
    assert _lamna(reg, tid, hid, behov=False).status_code in (200, 204, 303), "öppen fristående handling kräver inte behov-kryss"
    vy = _soup(client.get(f"/lamna-in/mina/visa/{tid}/{hid}"))
    assert vy.select("img.tjanst-sida")
    # 4) Spärrad fristående handling (OSL 25 kap.) får aldrig väljas; REVISOR och HUVUDMAN får 403.
    tid2 = _ny(client, db, {**BEGARAN, "vad": "Test spärrad fristående"})
    _markera(db, hid, '["OSL 25:1"]')
    s2 = _soup(reg.get(f"/tjanst/{tid2}?utan_arende=1"))
    assert not s2.select_one(f"#th-{hid} input[name=handling_id]")
    assert reg.post(f"/api/tjanst/{tid2}/urval", data={"handling_id": [str(hid)]}, headers=_h(reg)).status_code == 400
    for roll in ("REVISOR", "HUVUDMAN"):
        assert _roll(roll).get(f"/tjanst/{tid2}?utan_arende=1", follow_redirects=False).status_code in (403, 404), roll

