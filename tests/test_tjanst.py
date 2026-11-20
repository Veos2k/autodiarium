"""Uppgifter ur diariet för arbetet (TJ1–TJ12, docs/plan/2026-11-19_tjanstebehov.md). En anställd som behöver
uppgifter för sitt arbete gör ingen begäran enligt TF: rektorn prövar behovet, elevhälsan prövar sina egna uppgifter, och
elevhälsans medicinska del lämnas aldrig ut härifrån. Allt via HTTP (AGENTS.md T1), med de roller som inte får (T3), och
med det personen ser (T4)."""
import os
import re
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


def _rektor(client):
    from fastapi.testclient import TestClient
    from diarium.api import app
    r = TestClient(app)
    logga_in(r, "BESLUTSFATTARE")
    return r


def _roll(roll):
    from fastapi.testclient import TestClient
    from diarium.api import app
    r = TestClient(app)
    logga_in(r, roll)
    return r


def _h(c):
    return {"X-CSRF": c.cookies.get("csrf", "")}


def _skicka(client, data=None):
    porten(client, LISA)
    r = client.post("/lamna-in/tjanst", data=data or BEGARAN, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/lamna-in/mina", r.text[:300]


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


def _ny(client, db):
    _skicka(client)
    return _sql(db, "SELECT id FROM tjanstebegaran ORDER BY id DESC LIMIT 1")[0]["id"]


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
    assert "skolsköterskan" in s.select_one("#tjanst-om").get_text(), "det medicinska lämnas inte ut här"


def test_formularet_provas(env, mejl):
    client, db = env
    porten(client, LISA)
    for andring, falt in (({"vad": ""}, "vad"), ({"varfor": " "}, "varfor"), ({"uppdrag": "KUNG"}, "uppdrag"),
                          ({"arende_nr": "inte ett nummer"}, "arende_nr")):
        r = client.post("/lamna-in/tjanst", data={**BEGARAN, **andring})
        assert r.status_code == 400 and _soup(r).select_one(f"#fel-{falt}"), andring
    assert _sql(db, "SELECT COUNT(*) AS n FROM tjanstebegaran")[0]["n"] == 0


def test_rektorn_provar_och_andra_roller_ser_inget(env, mejl):
    """TJ4, TJ9: punkten står hos rektorn. Registratorn, revisorn, huvudmannen och elevhälsan (innan den behövs) ser
    den inte."""
    client, db = env
    tid = _ny(client, db)
    s = _soup(client.get("/lamna-in/mina"))
    assert "Väntar på rektorn" in s.select_one(f"#tjanst-{tid}").get_text()
    rektor = _rektor(client)
    s = _soup(rektor.get("/"))
    assert s.find(id="att-gora").select_one(f'a[href="/tjanst/{tid}"]')
    s = _soup(rektor.get(f"/tjanst/{tid}"))
    assert BEGARAN["varfor"] in s.select_one("#tjanst-begaran").get_text() and LISA in s.get_text()
    for roll in ("ADMIN", "REVISOR", "HUVUDMAN", "EHT"):
        c = _roll(roll)
        assert c.get(f"/tjanst/{tid}").status_code in (403, 404), roll
        assert c.post(f"/api/tjanst/{tid}/beslut", data={"atgard": "avsla", "skal": "x"}, headers=_h(c)).status_code == 403, roll
        if roll == "ADMIN":
            assert not _soup(c.get("/")).find(id="att-gora").select_one(f'a[href="/tjanst/{tid}"]')
    assert client.get(f"/tjanst/{tid}", follow_redirects=False).status_code in (302, 303, 401, 403), "utan inloggning"


def test_nivaerna(env, mejl):
    """TJ5: varje handling har en nivå efter sin markering. Det medicinska går inte att välja."""
    client, db = env
    tid = _ny(client, db)
    rektor = _rektor(client)
    nr, hid = _arende(db, '["OSL 23:2 st.2"]')
    s = _soup(rektor.get(f"/tjanst/{tid}?arende_nr={nr}"))
    rad = s.select_one(f"#th-{hid}")
    assert "Behov" in rad.select_one(".tjanst-niva").get_text() and rad.select_one(f'input[name=handling_id][value="{hid}"]')
    nr0, hid0 = _arende(db, None)
    rad = _soup(rektor.get(f"/tjanst/{tid}?arende_nr={nr0}")).select_one(f"#th-{hid0}")
    assert "Öppen" in rad.select_one(".tjanst-niva").get_text()
    nr2, hid2 = _arende(db, '["OSL 23:2 st.2"]', 1)
    _markera(db, hid2, '["OSL 23:2"]')
    rad = _soup(rektor.get(f"/tjanst/{tid}?arende_nr={nr2}")).select_one(f"#th-{hid2}")
    assert "Elevhälsan" in rad.select_one(".tjanst-niva").get_text()
    # En handling från elevhälsans medicinska insats (registratorn markerar den OSL 25:1 på handlingens sida).
    _markera(db, hid2, '["OSL 25:1"]')
    rad = _soup(rektor.get(f"/tjanst/{tid}?arende_nr={nr2}")).select_one(f"#th-{hid2}")
    assert "Spärrad" in rad.select_one(".tjanst-niva").get_text() and not rad.select_one("input[name=handling_id]")
    r = rektor.post(f"/api/tjanst/{tid}/beslut", data={"atgard": "lamna", "handling_id": str(hid2), "behov": "1"}, headers=_h(rektor))
    assert r.status_code == 400 and "skolsköterskan" in r.text
    assert _sql(db, "SELECT COUNT(*) AS n FROM tjanstebegaran_handling")[0]["n"] == 0


def test_lamna_ut_kraver_behovet_och_loggas(env, mejl):
    """TJ5, TJ7, TJ8: rektorn intygar behovet, personen får ett mejl med bara en länk, öppnar handlingen bakom porten,
    och varje öppning loggas utan namn och adress. En annan adress får inget."""
    client, db = env
    tid = _ny(client, db)
    rektor = _rektor(client)
    nr, hid = _arende(db, '["OSL 23:2 st.2"]')
    r = rektor.post(f"/api/tjanst/{tid}/beslut", data={"atgard": "lamna", "handling_id": str(hid)}, headers=_h(rektor))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "behov"
    fore = len(mejl)
    r = rektor.post(f"/api/tjanst/{tid}/beslut", data={"atgard": "lamna", "handling_id": str(hid), "behov": "1"}, headers=_h(rektor))
    assert r.status_code in (200, 204, 303), r.text[:300]
    assert _sql(db, "SELECT status FROM tjanstebegaran WHERE id = ?", (tid,))[0]["status"] == "KLAR"
    (till, amne, text), = mejl[fore:]
    assert till == LISA and "/lamna-in/mina" in text and nr not in text
    s = _soup(client.get("/lamna-in/mina"))
    lank = s.select_one(f"#tjanst-{tid} a[href^='/lamna-in/mina/fil/']")
    assert lank, s.select_one(f"#tjanst-{tid}")
    r = client.get(lank["href"])
    assert r.status_code == 200 and r.headers.get("Cache-Control") == "no-store"
    logg = _sql(db, "SELECT * FROM audit_logg WHERE tabell = 'tjanstebegaran' AND atgard = 'TJANST_OPPNAD'")
    assert len(logg) == 1 and LISA not in str(logg[0])
    assert _sql(db, "SELECT oppnad_at FROM tjanstebegaran_handling WHERE handling_id = ?", (hid,))[0]["oppnad_at"]
    # Rektorn ser vad som har öppnats (uppföljningen).
    s = _soup(rektor.get("/tjanst"))
    assert "Öppnad" in s.select_one(f"#tjanst-rad-{tid}").get_text()
    # En annan adress, och utan porten: inget.
    from fastapi.testclient import TestClient
    from diarium.api import app
    annan = TestClient(app)
    assert annan.get(lank["href"], follow_redirects=False).status_code in (403, 404)
    porten(annan, "olle.annan@skolan.se")
    assert annan.get(lank["href"]).status_code == 404
    # Efter 14 dagar är handlingen inte öppen längre.
    _sql(db, "UPDATE tjanstebegaran SET oppen_till = '2000-01-01T00:00:00+01:00' WHERE id = ?", (tid,))
    assert client.get(lank["href"]).status_code == 404


def test_elevhalsan_provar_sina_uppgifter(env, mejl):
    """TJ5, TJ6: rektorn får inte lämna ut elevhälsans egna uppgifter. De går till elevhälsan, som säger ja eller nej."""
    client, db = env
    tid = _ny(client, db)
    rektor = _rektor(client)
    nr, hid = _arende(db, '["OSL 23:2 st.2"]', 1)
    _markera(db, hid, '["OSL 23:2"]')
    r = rektor.post(f"/api/tjanst/{tid}/beslut", data={"atgard": "lamna", "handling_id": str(hid), "behov": "1"}, headers=_h(rektor))
    assert r.status_code in (200, 204, 303)
    assert _sql(db, "SELECT status FROM tjanstebegaran WHERE id = ?", (tid,))[0]["status"] == "ELEVHALSAN"
    assert _sql(db, "SELECT status FROM tjanstebegaran_handling WHERE handling_id = ?", (hid,))[0]["status"] == "VANTAR"
    assert not _soup(client.get("/lamna-in/mina")).select_one(f"#tjanst-{tid} a[href^='/lamna-in/mina/fil/']")
    assert "elevhälsan" in _soup(client.get("/lamna-in/mina")).select_one(f"#tjanst-{tid}").get_text()
    assert rektor.post(f"/api/tjanst/{tid}/elevhalsan", data={f"grund-{hid}": "MEN"}, headers=_h(rektor)).status_code == 403
    eht = _roll("EHT")
    s = _soup(eht.get(f"/tjanst/{tid}"))
    assert s.select_one(f'form[hx-post="/api/tjanst/{tid}/elevhalsan"] select[name="grund-{hid}"]')
    r = eht.post(f"/api/tjanst/{tid}/elevhalsan", data={f"grund-{hid}": "VET_INTE"}, headers=_h(eht))
    assert r.status_code == 400
    fore = len(mejl)
    r = eht.post(f"/api/tjanst/{tid}/elevhalsan", data={f"grund-{hid}": "SAMTYCKE"}, headers=_h(eht))
    assert r.status_code in (200, 204, 303), r.text[:300]
    rad = _sql(db, "SELECT status, grund FROM tjanstebegaran_handling WHERE handling_id = ?", (hid,))[0]
    assert rad == {"status": "UTLAMNAD", "grund": "SAMTYCKE"}
    assert _sql(db, "SELECT status FROM tjanstebegaran WHERE id = ?", (tid,))[0]["status"] == "KLAR"
    assert [m[0] for m in mejl[fore:]] == [LISA]
    assert _soup(client.get("/lamna-in/mina")).select_one(f"#tjanst-{tid} a[href^='/lamna-in/mina/fil/']")


def test_avslag_med_forklaring(env, mejl):
    client, db = env
    tid = _ny(client, db)
    rektor = _rektor(client)
    assert rektor.post(f"/api/tjanst/{tid}/beslut", data={"atgard": "avsla", "skal": ""}, headers=_h(rektor)).status_code == 400
    r = rektor.post(f"/api/tjanst/{tid}/beslut", data={"atgard": "avsla", "skal": "Du behöver inte utredningen. Prata med mig."},
                    headers=_h(rektor))
    assert r.status_code in (200, 204, 303)
    s = _soup(client.get("/lamna-in/mina"))
    assert "Prata med mig" in s.select_one(f"#tjanst-{tid}").get_text()
    assert rektor.post(f"/api/tjanst/{tid}/beslut", data={"atgard": "avsla", "skal": "igen"}, headers=_h(rektor)).status_code == 409
    assert mejl and mejl[-1][0] == LISA and "Prata med mig" not in mejl[-1][2], "bara en länk i mejlet"


def test_elevhalsan_laser_bara_det_rektorn_skickade(env, mejl):
    """TJ6: elevhälsan läser handlingen innan den prövar, men bara de filer som rektorn har skickat till den i den här
    begäran. Varje läsning loggas. Revisorn och registratorn kommer inte åt vägen."""
    client, db = env
    tid = _ny(client, db)
    rektor = _rektor(client)
    nr, hid = _arende(db, '["OSL 23:2 st.2"]', 1)
    _markera(db, hid, '["OSL 23:2"]')
    rektor.post(f"/api/tjanst/{tid}/beslut", data={"atgard": "lamna", "handling_id": str(hid), "behov": "1"}, headers=_h(rektor))
    eht = _roll("EHT")
    s = _soup(eht.get(f"/tjanst/{tid}"))
    lank = s.select_one(f"#tjanst-elevhalsan a[href^='/tjanst/{tid}/fil/']")
    assert lank, s.select_one("#tjanst-elevhalsan")
    r = eht.get(lank["href"])
    assert r.status_code == 200 and r.headers.get("Cache-Control") == "no-store"
    assert _sql(db, "SELECT COUNT(*) AS n FROM audit_logg WHERE tabell = 'tjanstebegaran' AND atgard = 'TJANST_LAST'")[0]["n"] == 1
    annan = _sql(db, "SELECT id FROM fil WHERE handling_id != ? ORDER BY id LIMIT 1", (hid,))[0]["id"]
    assert eht.get(f"/tjanst/{tid}/fil/{annan}").status_code == 404, "bara det som rektorn skickade"
    for roll in ("REVISOR", "ADMIN", "HUVUDMAN"):
        assert _roll(roll).get(lank["href"], follow_redirects=False).status_code in (403, 404), roll
