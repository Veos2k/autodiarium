"""Rektorn bara när det behövs (beslut av användaren 2026-11-12, regel M1–M3).

M1: den som har letat skickar svaret "inget finns" själv; ingen andra kontroll.
M3: en begäran står hos den som får besluta bara när den behöver ett beslut som kräver delegation, eller är flyttad dit.
Plan: docs/plan/2026-11-12_rektorn_bara_nar_det_behovs.md. Allt via sidorna (AGENTS.md T1, T4).
"""
import os
import re
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401


def _h(client):
    return {"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"}


def _rad(db, sql, *args):
    c = sqlite3.connect(db)
    try:
        return c.execute(sql, args).fetchone()
    finally:
        c.close()


def _soup(client, vag):
    r = client.get(vag)
    assert r.status_code == 200, (vag, r.status_code)
    return BeautifulSoup(r.text, "html.parser")


def _vantar(client, bid):
    ruta = _soup(client, "/").select_one("#att-gora")
    return [a for a in ruta.select("a[href]") if re.match(rf"^/(begaran|beslut)/{bid}(#|$)", a["href"])]


def _tom(client, db, typ):
    """En ny begäran utan handlingar. Finns AI-stödets förslag tar registratorn bort dem på sidan (T1)."""
    bid = _rad(db, "SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = ? AND b.status = 'NY' "
                   "ORDER BY b.id", typ)[0]
    s = _soup(client, f"/begaran/{bid}")
    for hid in [x["value"] for x in s.select("#valda form input[name=handling_id]")]:
        assert client.post(f"/api/begaran/{bid}/ta-bort", data={"handling_id": hid}, headers=_h(client)).status_code == 200
    return bid


def test_m1_registratorn_skickar_svaret_inget_finns_sjalv(env):
    client, db = env
    logga_in(client, "ADMIN")
    for typ in ("BEGARAN_GDPR", "BEGARAN_TF"):
        bid = _tom(client, db, typ)
        s = _soup(client, f"/begaran/{bid}")
        knapp = s.select_one("details#inga-handlingar button[data-skicka-svar]")
        # Ändrat medvetet (G36, docs/plan/2026-12-05_genomgang_fel.md): utan e-post skickar knappen inget, och då säger
        # den det. Förut "Skicka svaret" också här.
        assert knapp and knapp.get_text(strip=True) == "Spara svaret och avsluta", typ
        assert "en annan kontrollerar" not in s.select_one("details#inga-handlingar").get_text().lower()
        r = client.post(f"/api/begaran/{bid}/inga-handlingar",
                        data={"sokta": "Diariet och e-posten", "svar": "Vi har inte hittat något.", "skicka": "1"},
                        headers=_h(client))
        assert r.status_code == 200, (typ, r.text[:300])
        status, svar_hid = _rad(db, "SELECT status, svar_handling_id FROM begaran WHERE id = ?", bid)
        assert status == "EXPEDIERAD" and svar_hid, (typ, status, svar_hid)
        assert _soup(client, f"/begaran/{bid}").select_one("section#nu")["data-steg"] == "klar"


def test_m1_spara_forst_och_skicka_sedan_som_samma_person(env):
    client, db = env
    logga_in(client, "ADMIN")
    bid = _tom(client, db, "BEGARAN_GDPR")
    r = client.post(f"/api/begaran/{bid}/inga-handlingar", data={"sokta": "Diariet", "svar": "Vi har inga uppgifter."},
                    headers=_h(client))
    assert r.status_code == 200
    punkt = _vantar(client, bid)
    assert punkt and "skicka svaret" in punkt[0].get_text().lower(), "den som sparade skickar"
    logga_in(client, "BESLUTSFATTARE")
    assert not _vantar(client, bid), "rektorn behövs inte"
    logga_in(client, "ADMIN")
    r = client.post(f"/api/begaran/{bid}/skicka", data={"text": "Vi har inga uppgifter."}, headers=_h(client))
    assert r.status_code == 200, r.text[:300]
    assert _rad(db, "SELECT status FROM begaran WHERE id = ?", bid)[0] == "EXPEDIERAD"


def _med_lista(db, hemlig):
    villkor = ("EXISTS" if hemlig else "NOT EXISTS")
    ansvarig = "" if hemlig else "AND b.tilldelad_id IS NULL"
    rad = _rad(db, f"""SELECT b.id FROM begaran b WHERE b.status = 'NY' AND b.sokning_intygad_at IS NULL
                       {ansvarig} AND EXISTS (SELECT 1 FROM begaran_handling x WHERE x.begaran_id = b.id)
                       AND {villkor} (SELECT 1 FROM begaran_handling bh JOIN handling h ON h.id = bh.handling_id
                                      WHERE bh.begaran_id = b.id AND (bh.status != 'OFFENTLIG'
                                      OR COALESCE(bh.lagrum, '') != '' OR COALESCE(h.sekretess_lagrum, '') != ''))
                       ORDER BY b.id""")
    assert rad, f"seed har en begäran med {'sekretess' if hemlig else 'bara offentliga handlingar'}"
    return rad[0]


def _intyga(client, bid):
    r = client.post(f"/api/begaran/{bid}/till-provning", data={"sokt_i": "E-post", "sokning_intyg": "1", "beslutsfattare": ""},
                    headers=_h(client))
    assert r.status_code == 200, r.text[:300]


def test_m3_offentlig_lista_star_hos_registratorn_inte_hos_rektorn(env):
    client, db = env
    bid = _med_lista(db, hemlig=False)
    logga_in(client, "ADMIN")
    _intyga(client, bid)
    punkt = _vantar(client, bid)
    assert punkt and punkt[0]["href"] == f"/beslut/{bid}", "registratorn lämnar ut själv"
    logga_in(client, "BESLUTSFATTARE")
    assert not _vantar(client, bid), "allt är offentligt: rektorn behövs inte"


def test_m3_lista_med_sekretess_star_hos_den_som_far_besluta(env):
    client, db = env
    bid = _med_lista(db, hemlig=True)
    logga_in(client, "ADMIN")
    rita = _rad(db, "SELECT id FROM anvandare WHERE roll = 'ADMIN' ORDER BY id")[0]
    assert client.post(f"/api/begaran/{bid}/kommentar", data={"text": "Jag tar den.", "tilldela": str(rita)},
                       headers=_h(client)).status_code == 200
    _intyga(client, bid)
    assert _vantar(client, bid), "registratorn ser att den väntar"
    logga_in(client, "BESLUTSFATTARE")
    assert _vantar(client, bid), "sekretessen kräver någon med delegation, och registratorn har ingen"


def test_revisorn_kan_inte_skicka(env):
    client, db = env
    logga_in(client, "ADMIN")
    bid = _tom(client, db, "BEGARAN_GDPR")
    logga_in(client, "REVISOR")
    r = client.post(f"/api/begaran/{bid}/inga-handlingar", data={"sokta": "x", "svar": "y", "skicka": "1"}, headers=_h(client))
    assert r.status_code == 403


# ---------- M7 (beslut av användaren 2026-11-12, alternativ B): med delegation blir svaret ett beslut ----------

def test_m7_med_delegation_blir_svaret_ett_beslut_som_skickas(env):
    client, db = env
    logga_in(client, "ADMIN")
    bid = _tom(client, db, "BEGARAN_TF")
    logga_in(client, "BESLUTSFATTARE")
    kort = _soup(client, f"/begaran/{bid}").select_one("details#inga-handlingar")
    assert kort.select_one("button[data-beslut-skicka]").get_text(strip=True) == "Fatta beslut och skicka"
    assert not kort.select_one("button[data-skicka-svar]"), "med delegation finns inget svar utan beslut"
    assert "besvärshänvisning" in kort.get_text().lower() or "överklagar" in kort.get_text().lower()
    r = client.post(f"/api/begaran/{bid}/inga-handlingar",
                    data={"sokta": "Diariet och rektors e-post", "beslut": "1", "skicka": "1"}, headers=_h(client))
    assert r.status_code == 200, r.text[:300]
    typ, text = _rad(db, "SELECT b.typ, f.extraherad_text FROM beslut b JOIN fil f ON f.id = b.dokument_fil_id "
                         "WHERE b.arende_id = (SELECT arende_id FROM begaran WHERE id = ?) ORDER BY b.id DESC", bid)
    assert typ == "AVSLAG" and "överklaga" in text.lower() and "Diariet och rektors e-post" in text
    status, svar_hid = _rad(db, "SELECT status, svar_handling_id FROM begaran WHERE id = ?", bid)
    assert status == "EXPEDIERAD" and svar_hid, "beslutet är skickat i samma klick"
    assert _soup(client, f"/begaran/{bid}").select_one("section#nu")["data-steg"] == "klar"


def test_m7_med_delegation_gar_ett_svar_utan_beslut_inte_att_skicka(env):
    client, db = env
    logga_in(client, "ADMIN")
    bid = _tom(client, db, "BEGARAN_TF")
    logga_in(client, "BESLUTSFATTARE")
    r = client.post(f"/api/begaran/{bid}/inga-handlingar", data={"svar": "Vi hittar inte handlingen.", "skicka": "1"},
                    headers=_h(client))
    assert r.status_code == 409, r.text[:300]
    assert _rad(db, "SELECT status FROM begaran WHERE id = ?", bid)[0] == "NY"


def test_m7_utan_delegation_sager_svaret_hur_man_far_ett_beslut(env):
    client, db = env
    logga_in(client, "ADMIN")
    bid = _tom(client, db, "BEGARAN_TF")
    kort = _soup(client, f"/begaran/{bid}").select_one("details#inga-handlingar")
    assert kort.select_one("button[data-skicka-svar]") and not kort.select_one("button[data-beslut-skicka]")
    svar = kort.select_one("textarea#inga-svar-tf").get_text()
    assert "Det är bara ett skriftligt beslut som går att överklaga." in svar
