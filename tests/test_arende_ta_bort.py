"""Ta bort ett ärende: bara ett ärende utan egen dokumentation, och numret används aldrig igen.

Granskningen 2026-11-11 (docs/plan/2026-11-11_granskning_sondag_till_onsdag.md), F1, F2, F3, F13, beslut B2 och B3.
Via HTTP (AGENTS.md T1), med det som inte får gå (T3) och det användaren ser (T4).
"""
import os
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import DELTAGARE_VAG, ELEV, UPPGIFT_VAG, id_for_roll, skapa_elevarende  # noqa: E402
from test_ui_flows import env, logga_in  # noqa: E402,F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _nytt(client, rubrik="Ledningsgruppens protokoll", typ="ARENDE", **mer):
    r = client.post("/api/arenden", data={"rubrik": rubrik, "typ": typ, **mer}, headers=_h(client))
    assert r.status_code == 200, r.text
    return r.json()


def _finns(db, aid):
    return sqlite3.connect(db).execute("SELECT COUNT(*) FROM arende WHERE id = ?", (aid,)).fetchone()[0] == 1


def _knapp(client, aid):
    s = BeautifulSoup(client.get(f"/arenden/{aid}", follow_redirects=True).text, "html.parser")
    return s.select_one(f'button[hx-post="/api/arenden/{aid}/ta-bort"]')


def _skal(client, aid):
    """Skälet som står vid den avstängda knappen (användaren 2026-11-11: knappen ska synas men vara avstängd, och säga
    varför, så att ingen undrar varför ärendet inte går att ta bort)."""
    s = BeautifulSoup(client.get(f"/arenden/{aid}", follow_redirects=True).text, "html.parser")
    ruta = s.select_one("#ta-bort-arende")
    assert ruta, "rutan Ta bort ärendet ska finnas för registratorn"
    knapp = ruta.select_one("button.fara")
    assert knapp is not None and knapp.has_attr("disabled") and not knapp.get("hx-post"), knapp
    skal = ruta.select_one("#ta-bort-hinder")
    assert skal and knapp.get("aria-describedby") == "ta-bort-hinder" and knapp.get("title"), "skälet ska stå i text"
    return skal.get_text(" ", strip=True)


def _ta_bort(client, aid):
    return client.post(f"/api/arenden/{aid}/ta-bort", headers=_h(client))


@pytest.mark.parametrize("typ", ["KRANKNING", "ELEVHALSA", "FRANVARO"])
def test_elevarende_gar_inte_att_ta_bort(env, typ):
    """Dokumentationen i ett elevärende ska finnas kvar. Förut gick ett avslutat kränkningsärende med deltagare och
    ifyllda uppgifter att ta bort helt."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = skapa_elevarende(client, typ)
    r = _ta_bort(client, aid)
    assert r.status_code == 409, r.text
    assert "elevärende" in r.json()["detail"].lower()
    assert _finns(db, aid)
    assert _knapp(client, aid) is None, "knappen ska vara avstängd på ett elevärende"
    assert "elevärende" in _skal(client, aid).lower()
    client.cookies.clear()
    logga_in(client, "SYSADMIN")
    assert _ta_bort(client, aid).status_code == 409 and _finns(db, aid)
    assert _knapp(client, aid) is None


def test_arende_med_egen_dokumentation_gar_inte_att_ta_bort(env):
    client, db = env
    logga_in(client, "ADMIN")
    # En deltagare.
    a = _nytt(client, "Skadegörelse i matsalen", "SKADEGORELSE")["id"]
    r = client.post(DELTAGARE_VAG.format(aid=a), data={"roll": "ELEV", "namn": ELEV}, headers=_h(client))
    assert r.status_code == 200, r.text
    r = _ta_bort(client, a)
    assert r.status_code == 409 and "deltagare" in r.json()["detail"], r.text
    assert _finns(db, a) and _knapp(client, a) is None
    assert "deltagare" in _skal(client, a)
    # En uppgift som är gjord.
    b = _nytt(client, "Tillsyn av lekplatsen")["id"]
    r = client.post(UPPGIFT_VAG.format(aid=b), headers=_h(client),
                    data={"text": "Ring kommunen.", "ansvarig": str(id_for_roll(db, "ADMIN")), "tidsmal_at": "2027-05-01"})
    assert r.status_code == 200, r.text
    uid = sqlite3.connect(db).execute("SELECT id FROM arende_uppgift WHERE arende_id = ?", (b,)).fetchone()[0]
    assert _knapp(client, b) is not None, "en uppgift som inte är gjord är bara struktur"
    r = client.post(f"/api/arenden/{b}/uppgift/{uid}/klar", headers=_h(client))
    assert r.status_code == 200, r.text
    r = _ta_bort(client, b)
    assert r.status_code == 409 and "uppgift" in r.json()["detail"], r.text
    assert _finns(db, b) and _knapp(client, b) is None
    # Ett avslutat ärende.
    c = _nytt(client, "Avtal om städning")["id"]
    r = client.post(f"/api/arenden/{c}/avsluta", data={"anteckning": "Avtalet är förnyat."}, headers=_h(client))
    assert r.status_code == 200, r.text
    r = _ta_bort(client, c)
    assert r.status_code == 409 and "avslutat" in r.json()["detail"], r.text
    assert _finns(db, c) and _knapp(client, c) is None
    assert "avslutat" in _skal(client, c)
    # En personuppgiftsincident.
    d = _nytt(client, "Mejl med elevlista skickades till fel mottagare", "PU_INCIDENT")["id"]
    r = _ta_bort(client, d)
    assert r.status_code == 409 and "incident" in r.json()["detail"], r.text
    assert _finns(db, d) and _knapp(client, d) is None


def test_arende_som_hor_ihop_med_ett_annat_ger_ett_svar_inte_ett_fel(env):
    """Förut: fel 500, eftersom kopplingen pekade på ärendet."""
    client, db = env
    logga_in(client, "ADMIN")
    a, b = _nytt(client, "Ett"), _nytt(client, "Två")
    r = client.post(f"/api/arenden/{a['id']}/lank", data={"arende_nr": b["arende_nr"]}, headers=_h(client))
    assert r.status_code == 200, r.text
    for aid in (a["id"], b["id"]):
        r = _ta_bort(client, aid)
        assert r.status_code == 409 and "hör ihop" in r.json()["detail"], r.text
        assert _finns(db, aid) and _knapp(client, aid) is None
        assert "hör ihop" in _skal(client, aid)
    lid = sqlite3.connect(db).execute("SELECT id FROM arende_lank WHERE from_id = ?", (a["id"],)).fetchone()[0]
    assert client.post(f"/api/arenden/{a['id']}/lank/{lid}/ta-bort", headers=_h(client)).status_code == 200
    assert _knapp(client, a["id"]) is not None
    assert _ta_bort(client, a["id"]).status_code == 200 and not _finns(db, a["id"])


def test_numret_anvands_aldrig_igen(env):
    client, db = env
    logga_in(client, "ADMIN")
    a = _nytt(client, "Fel ärende")
    assert _ta_bort(client, a["id"]).status_code == 200
    b = _nytt(client, "Rätt ärende")
    assert b["arende_nr"] != a["arende_nr"], "numret på ett borttaget ärende får inte ges till ett nytt"
    assert int(b["arende_nr"][5:]) == int(a["arende_nr"][5:]) + 1
    c = sqlite3.connect(db)
    rad = c.execute("SELECT arende_id, typ, roll, borttagen_at FROM arende_borttaget WHERE arende_nr = ?",
                    (a["arende_nr"],)).fetchone()
    assert rad and rad[0] == a["id"] and rad[1] == "ARENDE" and rad[2] == "ADMIN" and rad[3], rad
    # Sidan för det borttagna ärendet säger vad som hände, i stället för "finns inte".
    r = client.get(f"/arenden/{a['id']}")
    assert r.status_code == 404
    assert a["arende_nr"] in r.text and "borttaget" in r.text
    # Loggraden har numret och typen, inte rubriken (inga namn i loggen).
    logg = c.execute("SELECT fore FROM audit_logg WHERE tabell = 'arende' AND rad_id = ? AND atgard = 'DELETE'",
                     (str(a["id"]),)).fetchone()[0]
    assert a["arende_nr"] in logg and "Fel ärende" not in logg


def test_klagomal_dar_ett_steg_ar_gjort_gar_inte_att_ta_bort(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _nytt(client, "Klagomål på undervisningen", "KLAGOMAL")["id"]
    assert _knapp(client, aid) is not None, "ett nytt klagomål utan steg går att ta bort"
    r = client.post(f"/api/klagomal/{aid}/steg", data={"steg": "kvittera"}, headers=_h(client))
    assert r.status_code == 200, r.text
    r = _ta_bort(client, aid)
    assert r.status_code == 409 and "klagomål" in r.json()["detail"].lower(), r.text
    assert _finns(db, aid) and _knapp(client, aid) is None
    assert "Klagomålet har börjat hanteras" in _skal(client, aid)


def test_revisorn_och_rektorn_tar_inte_bort(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _nytt(client, "Fel ärende")["id"]
    for roll in ("REVISOR", "BESLUTSFATTARE", "EHT", "HUVUDMAN"):
        client.cookies.clear()
        logga_in(client, roll)
        assert _ta_bort(client, aid).status_code == 403, roll
        assert _finns(db, aid)
        sida = client.get(f"/arenden/{aid}", follow_redirects=True).text
        assert 'id="ta-bort-arende"' not in sida, f"{roll} ska inte se rutan alls"
