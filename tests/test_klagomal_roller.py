"""Klagomålet: vem som gör vilket steg, låsta lägen, åtkomst, logg och sökgräns.

Samlar tidigare test_klagomal_roller.py, test_klagomal_kr.py (KR1–KR3, KR5) och test_klagomal_atkomst.py
(F9–F12, F18–F27, F31, beslut B4–B6) med 100 % bevarade kontroller. Via HTTP (AGENTS.md T1, T3, T4)."""
import os
import sqlite3
import sys
from datetime import date, timedelta

import pymupdf as fitz
import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import skapa_elevarende  # noqa: E402
from test_klagomal import _h, _klagomal  # noqa: E402
from test_klagomal_skola_granskning import _q, _skapa as _skapa_skola  # noqa: E402
from test_ui_flows import env, logga_in  # noqa: E402,F401

pytestmark = pytest.mark.usefixtures("klagomal_ai")


def _byt(client, roll):
    client.cookies.clear()
    logga_in(client, roll)


def _p(client, aid, vag, **data):
    return client.post(f"/api/klagomal/{aid}/{vag}", data=data, headers=_h(client))


_FYLL = {"yttrande": {"yttrande_text": "Yttrandet."}, "atgardad": {"atgard_text": "Åtgärdat."},
         "atgard_bedomd": {"bedomning": "RACKER"},
         "beslut": {"beslutsform": "SAMMANTRADE",
                    "atgard_senast": (date.today() + timedelta(days=30)).isoformat()}}


def _steg(client, aid, steg, **data):
    return _p(client, aid, "steg", steg=steg, **{**_FYLL.get(steg, {}), **data})


def _k(db, aid, kol):
    return sqlite3.connect(db).execute(f"SELECT {kol} FROM klagomal WHERE arende_id = ?", (aid,)).fetchone()[0]


def _sida(client, vag):
    return BeautifulSoup(client.get(vag).text, "html.parser").select_one("#klagomal")


def _formular(ruta):
    return sorted({f["hx-post"].split("/")[-1] for f in ruta.select("form[hx-post]")}
                  | {i["value"] for i in ruta.select("form[hx-post] input[name=steg]")})


def _atgardad_som_rektor(client, aid):
    _byt(client, "BESLUTSFATTARE")
    r = _steg(client, aid, "atgardad")
    _byt(client, "HUVUDMAN")
    return r


def _till_brist(client, aid):
    _byt(client, "HUVUDMAN")
    assert _steg(client, aid, "beslut", beslut_typ="BRIST", beslut_motivering="Undervisningen kom efter.").status_code == 200
    assert _steg(client, aid, "aterkoppling").status_code == 200


def _uppgifter(db, aid):
    return {u["mall"]: u["id"] for u in _q(db, "SELECT id, mall FROM arende_uppgift WHERE arende_id = ?", (aid,))}


def _pdf(text):
    d = fitz.open()
    d.new_page().insert_text((72, 72), text)
    return d.tobytes()


def _ny_handling(client, text="Brev om lokalerna", arende_id=None):
    data = {"riktning": "INKOMMEN", "kanal": "BREV", **({"arende_id": str(arende_id)} if arende_id else {})}
    r = client.post("/api/skapa/filer", data=data, files=[("filer", ("brev.pdf", _pdf(text), "application/pdf"))],
                    headers=_h(client))
    assert r.status_code == 200, r.text
    return r.json()["nya"][0]


def _rad(db, sql, par=()):
    c = sqlite3.connect(db)
    try:
        return c.execute(sql, par).fetchone()
    finally:
        c.close()


def _dnr(db, hid):
    lopnr, anr = _rad(db, "SELECT h.lopnr, a.arende_nr FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
                          "WHERE h.id = ?", (hid,))
    return f"{anr or lopnr[:4] + '-0000'}-{lopnr[5:]}"


def test_roller_rektorn_styrelsen_revisorn_och_migrering(env):
    """Rektorn gör inte styrelsens steg, styrelsen skriver inte rektorns svar, revisorn läser utan namn, äldre migreras."""
    from diarium.db import connect, init_db
    client, db = env

    # 1. Rektorn gör inte styrelsens steg, men gör sina egna.
    logga_in(client, "ADMIN")
    aid1 = _klagomal(client)
    assert _p(client, aid1, "fraga", text="Vilken undervisningstid gäller?").status_code == 200
    fid1 = _rad(db, "SELECT id FROM klagomal_fraga WHERE arende_id = ?", (aid1,))[0]
    _byt(client, "BESLUTSFATTARE")
    for svar in (_steg(client, aid1, "beslut", beslut_typ="INGA_BRISTER"), _steg(client, aid1, "jav_kontrollera"),
                 _steg(client, aid1, "begar_yttrande"), _steg(client, aid1, "underlag"),
                 _p(client, aid1, "jav", namn="En ledamot", skal="släkt"), _p(client, aid1, "fraga", text="En fråga till mig själv?"),
                 _p(client, aid1, f"fraga/{fid1}/ta-bort"), _p(client, aid1, "falt", beredare_id="1"),
                 _p(client, aid1, "falt", yttrande_senast="2027-01-01")):
        assert svar.status_code == 403, (svar.request.url, svar.status_code, svar.text)
    assert _k(db, aid1, "beslut_typ") is None and _k(db, aid1, "jav_kontrollerat_at") is None
    assert _rad(db, "SELECT COUNT(*) FROM klagomal_fraga WHERE arende_id = ?", (aid1,))[0] == 1
    assert _p(client, aid1, "falt", vad="Undervisningstiden i hemkunskap").status_code == 200
    assert _steg(client, aid1, "kvittera").status_code == 200
    assert _p(client, aid1, f"fraga/{fid1}/svar", svar="118 timmar i årskurs 7–9.").status_code == 200
    assert _p(client, aid1, "handelse", datum="2026-10-23", text="Samtal med vårdnadshavaren").status_code == 200
    ruta = _sida(client, f"/arenden/{aid1}")
    former = _formular(ruta)
    assert "svar" in former and "falt" in former and "handelse" in former, former
    for inte in ("jav", "fraga", "beslut", "begar_yttrande", "jav_kontrollera", "underlag"):
        assert inte not in former, (inte, former)
    assert ruta.select_one("select[name=beredare_id]") is None

    # 2. Styrelsen skriver inte rektorns svar.
    _byt(client, "ADMIN")
    aid2 = _klagomal(client)
    _byt(client, "HUVUDMAN")
    assert _p(client, aid2, "fraga", text="Vilken undervisningstid gäller?").status_code == 200
    fid2 = _rad(db, "SELECT id FROM klagomal_fraga WHERE arende_id = ?", (aid2,))[0]
    assert _p(client, aid2, f"fraga/{fid2}/svar", svar="Styrelsens eget svar").status_code == 403
    assert _rad(db, "SELECT svar FROM klagomal_fraga WHERE id = ?", (fid2,))[0] in (None, "")
    former2 = _formular(_sida(client, f"/klagomal/{aid2}"))
    assert "svar" not in former2 and "fraga" in former2 and "jav" in former2, former2

    # 3. Revisorn läser klagomålet (utan namn/fritext) men ändrar inget.
    _byt(client, "ADMIN")
    aid3 = _klagomal(client)
    assert _p(client, aid3, "falt", vad="Bedömning i slöjd", kontakt="anna.andersson@example.se").status_code == 200
    assert _p(client, aid3, "jav", namn="Kalle Karlsson", skal="har barn i klassen").status_code == 200
    assert _steg(client, aid3, "beslut", beslut_typ="BRIST", beslut_motivering="Läraren Olle Olsson bedömde utan underlag.").status_code == 200
    antal = _rad(db, "SELECT COUNT(*) FROM audit_logg")[0]
    _byt(client, "REVISOR")
    ruta3 = _sida(client, f"/arenden/{aid3}")
    assert ruta3 is not None, "revisorn ska se klagomålets steg"
    text3 = ruta3.get_text(" ", strip=True)
    assert "Fatta beslut" in text3 and "Brist konstaterad" in text3
    assert not ruta3.select("form[hx-post]") and not ruta3.select("button[hx-post]")
    for dolt in ("anna.andersson", "Kalle Karlsson", "Olle Olsson", "Bedömning i slöjd"):
        assert dolt not in text3, dolt
    assert _rad(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell LIKE 'klagomal%' AND id > "
                    "(SELECT MAX(id) FROM audit_logg) - 3 AND aktor_typ = 'SYSTEM'")[0] == 0
    assert antal
    assert _steg(client, aid3, "aterkoppling").status_code == 403
    assert client.get(f"/klagomal/{aid3}", follow_redirects=False).status_code == 403

    # 4. Äldre klagomål utan klagomal-rad skapas inte av att någon tittar, utan av init_db-migreringen.
    c = sqlite3.connect(db)
    c.execute("INSERT INTO arende (arende_nr, rubrik, typ, status, oppnad_at) VALUES ('2025-0900', 'Äldre klagomål', "
              "'KLAGOMAL', 'OPPEN', '2025-10-01T09:00:00+02:00')")
    aid_g = c.execute("SELECT id FROM arende WHERE arende_nr = '2025-0900'").fetchone()[0]
    c.commit(); c.close()
    assert client.get(f"/arenden/{aid_g}").status_code == 200
    assert _rad(db, "SELECT COUNT(*) FROM klagomal WHERE arende_id = ?", (aid_g,))[0] == 0, "att titta skriver ingenting"
    cc = connect(db)
    init_db(cc)
    cc.close()
    assert _rad(db, "SELECT inkom_at FROM klagomal WHERE arende_id = ?", (aid_g,))[0].startswith("2025-10-01")
    assert _rad(db, "SELECT aktor_typ FROM audit_logg WHERE tabell = 'klagomal' AND rad_id = ?", (str(aid_g),))[0] == "SYSTEM"
    assert _sida(client, f"/arenden/{aid_g}") is not None


def test_beslut_stegordning_och_avslutat_klagomal(env):
    """Beslut ändras till beskedet, steg görs en gång i ordning, och avslutat klagomål är helt låst."""
    client, db = env
    logga_in(client, "ADMIN")
    aid1 = _klagomal(client)
    _byt(client, "HUVUDMAN")
    ruta = _sida(client, f"/klagomal/{aid1}")
    assert ruta.select("input[name=beslut_typ]") and not ruta.select("input[name=beslut_typ][checked]")
    r = _steg(client, aid1, "beslut", beslut_typ="")
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "beslut_typ"
    assert _steg(client, aid1, "aterkoppling").status_code == 409, "inget besked utan beslut"
    assert _atgardad_som_rektor(client, aid1).status_code == 409, "inget att åtgärda utan brist"
    assert _steg(client, aid1, "beslut", beslut_typ="INGA_BRISTER").status_code == 200
    assert _atgardad_som_rektor(client, aid1).status_code == 409
    assert _steg(client, aid1, "beslut", beslut_typ="BRIST", beslut_motivering="Undervisningen kom efter bedömningen.").status_code == 200
    assert _k(db, aid1, "beslut_typ") == "BRIST"
    fore = [r[0] for r in sqlite3.connect(db).execute(
        "SELECT fore FROM audit_logg WHERE tabell = 'klagomal' AND rad_id = ? AND orsak LIKE 'Beslutet%'", (str(aid1),))]
    assert fore and "INGA_BRISTER" in fore[0], fore
    sida_efter = _sida(client, f"/klagomal/{aid1}")
    assert sida_efter.select_one('input[name=beslut_typ][value="BRIST"][checked]')
    assert client.get("/wiki").status_code == 200
    assert _steg(client, aid1, "aterkoppling").status_code == 200
    r = _steg(client, aid1, "beslut", beslut_typ="INGA_BRISTER")
    assert r.status_code == 409 and "beskedet" in r.json()["detail"], r.text
    assert _k(db, aid1, "beslut_typ") == "BRIST"
    assert not _sida(client, f"/klagomal/{aid1}").select("input[name=beslut_typ]")
    assert _steg(client, aid1, "aterkoppling").status_code == 409
    assert _steg(client, aid1, "atgardad").status_code == 403
    assert _atgardad_som_rektor(client, aid1).status_code == 200

    # Stegen görs en gång och i ordning.
    _byt(client, "ADMIN")
    aid2 = _klagomal(client)
    assert _steg(client, aid2, "yttrande").status_code == 409
    assert _steg(client, aid2, "kvittera").status_code == 200
    forsta = _k(db, aid2, "bekraftad_at")
    assert _steg(client, aid2, "kvittera").status_code == 409
    assert _k(db, aid2, "bekraftad_at") == forsta
    r = _steg(client, aid2, "begar_yttrande", yttrande_senast="den 5 december")
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "yttrande_senast"
    assert _steg(client, aid2, "begar_yttrande", yttrande_senast="2026-12-05").status_code == 200
    assert _steg(client, aid2, "begar_yttrande").status_code == 409
    assert _steg(client, aid2, "yttrande").status_code == 200
    assert _steg(client, aid2, "yttrande").status_code == 409
    assert _steg(client, aid2, "nagot_annat").status_code == 400

    # Avslutat klagomål ändras inte.
    aid3 = _klagomal(client)
    assert _p(client, aid3, "fraga", text="Vilken undervisningstid gäller?").status_code == 200
    fid3 = _rad(db, "SELECT id FROM klagomal_fraga WHERE arende_id = ?", (aid3,))[0]
    c = sqlite3.connect(db)
    c.execute("DELETE FROM arende_uppgift WHERE arende_id = ?", (aid3,))
    c.commit(); c.close()
    assert _steg(client, aid3, "beslut", beslut_typ="INGA_BRISTER").status_code == 200
    assert _steg(client, aid3, "aterkoppling").status_code == 200
    assert client.post(f"/api/arenden/{aid3}/avsluta", data={"anteckning": "Klagomålet är besvarat."}, headers=_h(client)).status_code == 200
    for svar in (_steg(client, aid3, "kvittera"), _steg(client, aid3, "beslut", beslut_typ="INGA_BRISTER"),
                 _p(client, aid3, "falt", vad="Nytt"), _p(client, aid3, "fraga", text="En fråga till?"),
                 _p(client, aid3, f"fraga/{fid3}/svar", svar="Sent svar"), _p(client, aid3, f"fraga/{fid3}/ta-bort"),
                 _p(client, aid3, "jav", namn="En ledamot"), _p(client, aid3, "handelse", datum="2026-10-23", text="Sent")):
        assert svar.status_code == 409 and "avslutat" in svar.json()["detail"]
    ruta3 = _sida(client, f"/arenden/{aid3}")
    assert ruta3 is not None and not ruta3.select("form[hx-post]")


def test_fel_id_fragor_handelser_typbyte_och_underlag(env):
    """404 på okända id, frågebokstäver, händelse ta bort, ärendetypbyte och underlagets klassificering."""
    from diarium.db import connect
    from diarium.klagomal import underlag_markdown
    from diarium.service import berakna_bevaras_till
    client, db = env
    logga_in(client, "ADMIN")

    # 1. Fel id ger 404; ogiltig beredare ger 400.
    aid = _klagomal(client)
    annat = client.post("/api/arenden", data={"rubrik": "Ledningsgruppens protokoll"}, headers=_h(client)).json()["id"]
    for vag in ("fraga/99999/svar", "fraga/99999/ta-bort", "handelse/99999/ta-bort", "jav/0/ta-bort"):
        assert _p(client, aid, vag, svar="x").status_code == 404
    for inte_klagomal in (annat, 99999):
        for vag in ("jav/0/ta-bort", "fraga/1/svar", "fraga/1/ta-bort"):
            assert _p(client, inte_klagomal, vag, svar="x").status_code == 404, (inte_klagomal, vag)
        assert _steg(client, inte_klagomal, "kvittera").status_code == 404
    for otil_roll in ("REVISOR", "BESLUTSFATTARE"):
        otil = _rad(db, "SELECT id FROM anvandare WHERE roll = ?", (otil_roll,))[0]
        r = _p(client, aid, "falt", beredare_id=str(otil))
        assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "beredare_id"

    # 2. Frågorna får aldrig samma bokstav efter borttagning.
    for text in ("ett?", "två?", "tre?"):
        assert _p(client, aid, "fraga", text=text).status_code == 200
    b = _rad(db, "SELECT id FROM klagomal_fraga WHERE arende_id = ? AND nr = 'b'", (aid,))[0]
    assert _p(client, aid, f"fraga/{b}/ta-bort").status_code == 200
    assert _p(client, aid, "fraga", text="fyra?").status_code == 200
    assert [r[0] for r in sqlite3.connect(db).execute(
        "SELECT nr FROM klagomal_fraga WHERE arende_id = ? ORDER BY id", (aid,))] == ["a", "c", "d"]

    # 3. Händelse i kronologin validerar datum och går att ta bort.
    r = _p(client, aid, "handelse", datum="23 oktober", text="Samtal")
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "datum"
    assert _p(client, aid, "handelse", datum="2026-10-23", text="Samtal med rektorn").status_code == 200
    hid_h = _rad(db, "SELECT id FROM klagomal_handelse WHERE arende_id = ?", (aid,))[0]
    ruta = _sida(client, f"/arenden/{aid}")
    assert "Samtal med rektorn" in ruta.get_text()
    assert ruta.select_one(f'button[hx-post="/api/klagomal/{aid}/handelse/{hid_h}/ta-bort"]')
    assert _p(client, aid, f"handelse/{hid_h}/ta-bort").status_code == 200
    assert "Samtal med rektorn" not in _sida(client, f"/arenden/{aid}").get_text()

    # 4. Underlaget lovar inte mer än det håller och klassificeras under 1.1.
    assert _p(client, aid, "jav", namn="Kalle Karlsson", skal="har barn i klassen").status_code == 200
    assert _steg(client, aid, "underlag").status_code == 200
    uhid = _k(db, aid, "underlag_handling_id")
    c = connect(db)
    md = underlag_markdown(c, aid)
    assert "inga namn" not in md and "Kontrollera" in md
    h = c.execute("SELECT * FROM handling WHERE id = ?", (uhid,)).fetchone()
    assert h["riktning"] == "UPPRATTAD" and h["process_kod"] == "1.1" and h["upprattad_at"] and h["arende_id"] == aid
    assert h["handlingstyp"] == "Underlag och rapporter till styrelsen"
    assert h["bevaras_till"] == berakna_bevaras_till(c, "1.1", h["upprattad_at"], h["handlingstyp"])
    assert c.execute("SELECT COUNT(*) FROM audit_logg WHERE tabell = 'handling' AND rad_id = ? AND aktor_typ = 'ANVANDARE'",
                     (str(uhid),)).fetchone()[0] >= 2
    c.close()
    knapp = [f for f in _sida(client, f"/arenden/{aid}").select("form[hx-post]")
             if f.select_one("input[name=steg][value=underlag]")]
    assert knapp and "ligger kvar" in (knapp[0].get("hx-confirm") or "")

    # 5. Ärende som byter typ (KLAGOMAL ↔ ARENDE, låst efter kvittera).
    aid_t = _klagomal(client, rubrik="Var inget klagomål")
    assert client.post(f"/api/arenden/{aid_t}/uppgifter", data={"rubrik": "Var inget klagomål", "typ": "ARENDE"},
                       headers=_h(client)).status_code == 200
    assert _steg(client, aid_t, "kvittera").status_code == 404
    _byt(client, "HUVUDMAN")
    assert "Var inget klagomål" not in client.get("/klagomal").text
    assert client.get(f"/klagomal/{aid_t}").status_code == 404
    _byt(client, "ADMIN")
    annat2 = client.post("/api/arenden", data={"rubrik": "Blev ett klagomål"}, headers=_h(client)).json()["id"]
    assert client.post(f"/api/arenden/{annat2}/uppgifter", data={"rubrik": "Blev ett klagomål", "typ": "KLAGOMAL"},
                       headers=_h(client)).status_code == 200
    assert _rad(db, "SELECT COUNT(*) FROM klagomal WHERE arende_id = ?", (annat2,))[0] == 1
    _byt(client, "HUVUDMAN")
    assert "Blev ett klagomål" in client.get("/klagomal").text
    assert _steg(client, annat2, "kvittera").status_code == 200
    _byt(client, "ADMIN")
    r = client.post(f"/api/arenden/{annat2}/uppgifter", data={"rubrik": "Blev ett klagomål", "typ": "ARENDE"}, headers=_h(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "typ", r.text
    assert _rad(db, "SELECT typ FROM arende WHERE id = ?", (annat2,))[0] == "KLAGOMAL"


def test_kr1_kr2_kr3_vem_markerar_aterrapporterar_och_avslutar(env):
    """Tidigare test_klagomal_kr.py (KR1–KR3): bara rektorn markerar skola-klagomål, återrapportering och avslut."""
    client, db = env
    # KR1: bara rektorn markerar klagomål till skolan som gjort.
    logga_in(client, "ADMIN")
    aid_s, _nr = _skapa_skola(client)
    upp = _uppgifter(db, aid_s)
    assert set(upp) == {"SKOLA_BEKRAFTA", "SKOLA_SVARA"}
    assert client.post(f"/api/arenden/{aid_s}/uppgift/{upp['SKOLA_BEKRAFTA']}/klar", headers=_h(client)).status_code == 403
    knappar = BeautifulSoup(client.get(f"/arenden/{aid_s}").text, "html.parser").select(
        "#uppgifter-lista form[hx-post$='/klar'], form[hx-post$='/klar']")
    assert knappar == []
    _byt(client, "BESLUTSFATTARE")
    eva = _q(db, "SELECT id FROM anvandare WHERE roll = 'EHT' AND aktiv = 1 ORDER BY id")[0]["id"]
    assert client.post(f"/api/arenden/{aid_s}/eht-inbjudan", data={"anvandare_id": str(eva)}, headers=_h(client)).status_code == 200
    _byt(client, "EHT")
    assert client.post(f"/api/arenden/{aid_s}/uppgift/{upp['SKOLA_SVARA']}/klar", headers=_h(client)).status_code == 403
    _byt(client, "BESLUTSFATTARE")
    assert len(BeautifulSoup(client.get(f"/arenden/{aid_s}").text, "html.parser").select(
        "#uppgifter-lista form[hx-post$='/klar']")) == 2  # listan; rutan Gör det här nu har en egen knapp (NS1)
    for mall in ("SKOLA_BEKRAFTA", "SKOLA_SVARA"):
        assert client.post(f"/api/arenden/{aid_s}/uppgift/{upp[mall]}/klar", headers=_h(client)).status_code == 200
    assert _q(db, "SELECT COUNT(*) AS n FROM arende_uppgift WHERE arende_id = ? AND klar_at IS NULL", (aid_s,))[0]["n"] == 0

    # KR2: styrelsen återrapporterar inte åtgärden; rektorn och registratorn kan.
    _byt(client, "ADMIN")
    aid2 = _klagomal(client)
    _till_brist(client, aid2)
    assert _steg(client, aid2, "atgardad").status_code == 403
    assert not _sida(client, f"/klagomal/{aid2}").select_one("#klagomal-atgard")
    _byt(client, "BESLUTSFATTARE")
    assert "Åtgärda det styrelsen har beslutat" in BeautifulSoup(client.get("/").text, "html.parser").find(id="att-gora").get_text(" ", strip=True)
    form_r = _sida(client, f"/arenden/{aid2}").select_one("#klagomal-atgard")
    assert form_r and "Din återrapport" in form_r.get_text(" ", strip=True)
    _byt(client, "ADMIN")
    assert "Åtgärda det styrelsen har beslutat" in BeautifulSoup(client.get("/").text, "html.parser").find(id="att-gora").get_text(" ", strip=True)
    form_a = _sida(client, f"/arenden/{aid2}").select_one("#klagomal-atgard")
    assert form_a and "Rektorns återrapport" in form_a.get_text(" ", strip=True)
    assert _steg(client, aid2, "atgardad").status_code == 200

    # KR3a: styrelsen avslutar klagomålet (rektorn får 403, 409 före åtgärdsbedömning och efter avslut).
    aid3 = _klagomal(client)
    _till_brist(client, aid3)
    assert _steg(client, aid3, "avsluta").status_code == 409
    _byt(client, "BESLUTSFATTARE")
    assert _steg(client, aid3, "atgardad").status_code == 200
    _byt(client, "HUVUDMAN")
    assert _steg(client, aid3, "atgard_bedomd").status_code == 200
    _byt(client, "BESLUTSFATTARE")
    assert _steg(client, aid3, "avsluta").status_code == 403
    assert client.post(f"/api/arenden/{aid3}/avsluta", data={"anteckning": "Klart."}, headers=_h(client)).status_code == 403
    s3 = BeautifulSoup(client.get(f"/arenden/{aid3}").text, "html.parser")
    assert not s3.select("form[hx-post$='/avsluta']") and not s3.select("#klagomal-avsluta")
    assert "Styrelsen avslutar klagomålet" in s3.find(id="avsluta").get_text(" ", strip=True)
    _byt(client, "HUVUDMAN")
    ruta3 = _sida(client, f"/klagomal/{aid3}")
    assert "Avsluta klagomålet" in ruta3.select_one(".klagomal-steg").get_text(" ", strip=True) and ruta3.select_one("#klagomal-avsluta")
    assert "Avsluta klagomålet" in BeautifulSoup(client.get("/huvudman").text, "html.parser").get_text(" ", strip=True)
    assert _steg(client, aid3, "avsluta").status_code == 200
    assert _q(db, "SELECT status FROM arende WHERE id = ?", (aid3,))[0]["status"] == "AVSLUTAD"
    assert _steg(client, aid3, "avsluta").status_code == 409

    # KR3b: registratorn för in styrelsens avslut utan brist.
    _byt(client, "ADMIN")
    aid4 = _klagomal(client)
    assert _steg(client, aid4, "beslut", beslut_typ="INGA_BRISTER").status_code == 200
    assert _steg(client, aid4, "aterkoppling").status_code == 200
    assert _sida(client, f"/arenden/{aid4}").select_one("#klagomal-avsluta")
    assert _steg(client, aid4, "avsluta").status_code == 200
    assert _q(db, "SELECT status FROM arende WHERE id = ?", (aid4,))[0]["status"] == "AVSLUTAD"


def test_kr5_sokgransen_raknas_per_person(env):
    """Tidigare test_klagomal_kr.py (KR5): 60 sökningar/timme per verifierad e-post, oberoende av länk."""
    from diarium import eht_utkast
    from diarium.db import connect
    client, db = env
    conn = connect(db)
    try:
        tok = {}
        for namn, epost in (("a1", "kr5.anna@skolan.se"), ("a2", "KR5.Anna@skolan.se"), ("b", "kr5.bertil@skolan.se")):
            fel, tok[namn] = eht_utkast.skapa(conn, {"epost": epost, "beskrivning": "x"}, mejla=False)
            assert not fel
    finally:
        conn.close()
    for _ in range(59):
        assert client.get(f"/anmal/bekrafta/{tok['a1']}/personer?q=Ve").status_code == 200
    assert client.get(f"/anmal/bekrafta/{tok['a2']}/personer?q=Ve").status_code == 200
    assert client.get(f"/anmal/bekrafta/{tok['a1']}/personer?q=Ve").status_code == 429
    assert client.get(f"/anmal/bekrafta/{tok['a2']}/personer?q=Ve").status_code == 429
    assert client.get(f"/anmal/bekrafta/{tok['b']}/personer?q=Ve").status_code == 200


def test_atkomst_koppla_bilaga_och_elevarende(env):
    """Tidigare test_klagomal_atkomst.py (F9–F11, B6): koppla handling, ladda upp bilaga, spärr för elevärende."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    annat = client.post("/api/arenden", data={"rubrik": "Ledningsgruppens protokoll"}, headers=_h(client)).json()["id"]
    elev = skapa_elevarende(client, "KRANKNING")
    hid = _ny_handling(client, "Hemligt brev", arende_id=annat)

    # 1. Huvudmannen kan inte dra in en handling ur diariet, men får ladda upp bilaga bara i klagomål.
    _byt(client, "HUVUDMAN")
    for nyckel in (str(hid), _dnr(db, hid), _dnr(db, hid)[-5:]):
        assert client.post(f"/api/arenden/{aid}/koppla-handling", data={"handling": nyckel}, headers=_h(client)).status_code == 403
    assert _rad(db, "SELECT arende_id FROM handling WHERE id = ?", (hid,))[0] == annat
    s = BeautifulSoup(client.get(f"/klagomal/{aid}").text, "html.parser")
    assert not s.select_one(f'form[hx-post="/api/arenden/{aid}/koppla-handling"]')
    assert s.select_one(f'form[hx-post="/api/arenden/{aid}/bilaga"] input[type=file]')
    fil = {"file": ("svar.pdf", _pdf("Svar"), "application/pdf")}
    for fel in (annat, elev):
        assert client.post(f"/api/arenden/{fel}/bilaga", files=fil, headers=_h(client)).status_code == 409
        assert _rad(db, "SELECT COUNT(*) FROM handling WHERE arende_id = ?", (fel,))[0] == (1 if fel == annat else 0)
    r_bil = client.post(f"/api/arenden/{aid}/bilaga", files=fil, headers=_h(client))
    assert r_bil.status_code == 200 and _rad(db, "SELECT arende_id FROM handling WHERE id = ?", (r_bil.json()["handling_id"],))[0] == aid

    # 2. Registratorn: bilaga bara i klagomål, 400 på tom fil, kopplar med helt dnr eller 5 sista, inte id eller makulerad.
    _byt(client, "ADMIN")
    assert client.post(f"/api/arenden/{annat}/bilaga", files=fil, headers=_h(client)).status_code == 409
    r_tom = client.post(f"/api/arenden/{aid}/bilaga", files={"file": ("tom.pdf", b"", "application/pdf")}, headers=_h(client))
    assert r_tom.status_code == 400 and r_tom.headers.get("X-Fel-Falt") == "file"
    post = lambda nyckel, mal=aid: client.post(f"/api/arenden/{mal}/koppla-handling", data={"handling": nyckel}, headers=_h(client))  # noqa: E731
    r_id = post(str(hid))
    assert r_id.status_code == 400 and r_id.headers.get("X-Fel-Falt") == "handling"
    assert post(_dnr(db, hid), annat).status_code == 409
    r_ok = post(_dnr(db, hid))
    assert r_ok.status_code == 200 and "avslutat" not in r_ok.text
    assert _rad(db, "SELECT arende_id FROM handling WHERE id = ?", (hid,))[0] == aid
    andra = _ny_handling(client, "Brev om schemat")
    assert post(_dnr(db, andra)[-5:]).status_code == 200
    assert _rad(db, "SELECT arende_id FROM handling WHERE id = ?", (andra,))[0] == aid
    borta = _ny_handling(client, "Fel fil")
    nr_borta = _dnr(db, borta)
    assert client.post(f"/api/handlingar/{borta}/makulera", data={"skal": "FEL_FIL", "text": "Fel fil laddades upp."},
                       headers=_h(client)).status_code == 200
    assert post(nr_borta).status_code == 400 and _rad(db, "SELECT arende_id FROM handling WHERE id = ?", (borta,))[0] is None

    # 3. Handling i ett elevärende flyttas inte till klagomålet.
    _byt(client, "BESLUTSFATTARE")
    r_el = client.post("/api/skapa/filer", data={"riktning": "INKOMMEN", "kanal": "BREV", "arende_id": str(elev)},
                       files=[("filer", ("brev.pdf", _pdf("Utredning"), "application/pdf"))], headers=_h(client))
    assert r_el.status_code == 200
    hid_el = r_el.json()["nya"][0]
    r_flytt = client.post(f"/api/arenden/{aid}/koppla-handling", data={"handling": _dnr(db, hid_el)}, headers=_h(client))
    assert r_flytt.status_code == 409 and "elevärende" in r_flytt.json()["detail"]
    assert _rad(db, "SELECT arende_id FROM handling WHERE id = ?", (hid_el,))[0] == elev


def test_atkomst_underlag_och_logg_utan_namn(env):
    """Tidigare test_klagomal_atkomst.py (F18–F19, H6): loggen har inga namn/fritext; huvudmannen läser bara underlaget."""
    client, db = env
    logga_in(client, "ADMIN")

    # 1. Loggen har inga namn och ingen fritext.
    aid_log = _klagomal(client)
    P = lambda vag, **d: client.post(f"/api/klagomal/{aid_log}/{vag}", data=d, headers=_h(client))  # noqa: E731
    assert P("falt", vad="Bedömning i slöjd för Tindra", kontakt="anna.andersson@example.se", enhet="Bergaskolan").status_code == 200
    assert P("jav", namn="Kalle Karlsson", skal="har barn i klassen").status_code == 200
    assert P("fraga", text="Hur bedömdes Tindra?").status_code == 200
    fid = _rad(db, "SELECT id FROM klagomal_fraga WHERE arende_id = ?", (aid_log,))[0]
    assert P(f"fraga/{fid}/svar", svar="Läraren Olle Olsson bedömde.").status_code == 200
    assert P("handelse", datum="2026-10-23", text="Samtal med Anna Andersson").status_code == 200
    assert P("steg", steg="beslut", beslut_typ="BRIST", beslut_motivering="Olle Olsson bedömde utan underlag.",
             beslutsform="SAMMANTRADE", atgard_senast=(date.today() + timedelta(days=30)).isoformat()).status_code == 200
    rader_log = sqlite3.connect(db).execute(
        "SELECT atgard, tabell, COALESCE(fore, '') || ' ' || COALESCE(efter, '') || ' ' || COALESCE(orsak, '') "
        "FROM audit_logg WHERE tabell LIKE 'klagomal%'").fetchall()
    assert len(rader_log) >= 7, rader_log
    for ord_ in ("Tindra", "anna.andersson", "Kalle", "Karlsson", "barn i klassen", "Olle", "Olsson", "Anna Andersson"):
        assert not [r for r in rader_log if ord_ in r[2]], ord_
    text_log = " ".join(r[2] for r in rader_log)
    assert "BRIST" in text_log and "Bergaskolan" in text_log and "2026-10-23" in text_log
    assert _rad(db, "SELECT kontakt FROM klagomal WHERE arende_id = ?", (aid_log,))[0] == "anna.andersson@example.se"

    # 2. Huvudmannen läser underlaget men inga handlingar i klartext; andra roller nekas.
    aid = _klagomal(client)
    r = client.post(f"/api/arenden/{aid}/bilaga", files={"file": ("klagomal.pdf", _pdf("Klagomålet"), "application/pdf")},
                    headers=_h(client))
    hid = r.json()["handling_id"]
    bilaga_fil = _rad(db, "SELECT id FROM fil WHERE handling_id = ? ORDER BY id LIMIT 1", (hid,))[0]
    assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "underlag"}, headers=_h(client)).status_code == 200
    underlag = _rad(db, "SELECT underlag_handling_id FROM klagomal WHERE arende_id = ?", (aid,))[0]
    annan = _ny_handling(client, "Hör inte hit")
    annan_fil = _rad(db, "SELECT id FROM fil WHERE handling_id = ? ORDER BY id LIMIT 1", (annan,))[0]
    _byt(client, "HUVUDMAN")
    s = BeautifulSoup(client.get(f"/klagomal/{aid}").text, "html.parser")
    lankar = [a["href"] for a in s.select("#klagomal a[href]")]
    assert not [l for l in lankar if l.startswith("/handlingar/")]
    fil_lankar = sorted({l for l in lankar if l.startswith(f"/klagomal/{aid}/fil/")})
    assert len(fil_lankar) == 1, lankar
    r_pdf = client.get(fil_lankar[0])
    assert r_pdf.status_code == 200 and r_pdf.content[:4] == b"%PDF"
    fil_id = int(fil_lankar[0].rsplit("/", 1)[1])
    assert _rad(db, "SELECT handling_id FROM fil WHERE id = ?", (fil_id,))[0] == underlag
    hm = _rad(db, "SELECT id FROM anvandare WHERE roll = 'HUVUDMAN'")[0]
    assert _rad(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'fil' AND rad_id = ? AND atgard = 'READ' AND aktor_id = ?",
                (str(fil_id), str(hm)))[0] >= 1
    assert client.get(f"/klagomal/{aid}/fil/{bilaga_fil}").status_code == 404
    assert client.get(f"/klagomal/{aid}/fil/{annan_fil}").status_code == 404
    assert client.get(f"/filer/{annan_fil}", follow_redirects=False).status_code == 403
    assert client.get(f"/handlingar/{hid}", follow_redirects=False).status_code == 403
    for roll in ("REVISOR", "EHT"):
        _byt(client, roll)
        assert client.get(fil_lankar[0], follow_redirects=False).status_code == 403, roll


def test_huvudman_sjalv_jav_klagomal_och_anmalan(env):
    """P3-EXT-03: per-användare självanmält jäv för HUVUDMAN på klagomål och huvudmansanmälan (maskad för jävig, synlig för annan ledamot, 403 för övriga)."""
    from diarium.auth import kod_hash
    from diarium.eht_mallar import ALLVAR
    client, db = env
    with sqlite3.connect(db) as c:
        c.execute("INSERT INTO anvandare (namn, epost, roll, aktiv, token_hash) VALUES (?, ?, 'HUVUDMAN', 1, ?)",
                  ("Hanna Huvudman", "hanna@exempel.se", kod_hash("hanna-hm-token")))
    csrf = lambda: {"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"}

    _byt(client, "ADMIN")
    kl_aid = client.post("/api/klagomal", data={
        "rubrik": "Klagomål om schema i musik", "omrade": "UNDERVISNING", "kanal": "E-post",
        "vad": "Hemlig klagomålsdetalj som jävig ledamot inte ska se"}, headers=csrf()).json()["id"]

    anm_id = (_rad(db, "SELECT id FROM huvudman_anmalan ORDER BY id LIMIT 1") or [None])[0]
    if not anm_id:
        _byt(client, "BESLUTSFATTARE")
        kr_aid = (_rad(db, "SELECT id FROM arende WHERE typ = 'KRANKNING' ORDER BY id LIMIT 1") or [None])[0]
        if not kr_aid:
            kr_aid = client.post("/api/arenden", data={"typ": "KRANKNING", "rubrik": "Kränkning på skolgården",
                                                       "allvar": next(iter(ALLVAR))}, headers=csrf()).json()["id"]
        assert client.post(f"/api/eht/arenden/{kr_aid}/huvudman", data={"granskad": "1"}, headers=csrf()).status_code in (200, 204)
        anm_id = _rad(db, "SELECT id FROM huvudman_anmalan ORDER BY id LIMIT 1")[0]

    _byt(client, "HUVUDMAN")
    assert "sjalv-jav-ruta" in client.get(f"/klagomal/{kl_aid}").text
    assert client.post(f"/api/klagomal/{kl_aid}/sjalv-jav", headers=csrf()).status_code == 200
    assert client.post(f"/api/huvudman/{anm_id}/sjalv-jav", headers=csrf()).status_code == 200

    s_kl = BeautifulSoup(client.get(f"/klagomal/{kl_aid}").text, "html.parser")
    assert s_kl.find(id="eget-jav-dold") and "Hemlig klagomålsdetalj" not in s_kl.get_text() and "Klagomål om schema i musik" not in s_kl.get_text()
    s_anm = BeautifulSoup(client.get(f"/huvudman/{anm_id}").text, "html.parser")
    assert s_anm.find(id="eget-jav-dold") and s_anm.find(id="uppfoljning") is None
    s_hem = client.get("/huvudman").text
    assert "Dolt (eget jäv anmält)" in s_hem and "Klagomål om schema i musik" not in s_hem and "Klagomål om schema i musik" not in client.get("/huvudman/sok?q=musik").text
    assert client.post(f"/api/klagomal/{kl_aid}/steg", data={"steg": "kvittera"}, headers=csrf()).status_code == 403
    assert client.post(f"/api/huvudman/{anm_id}/last", headers=csrf()).status_code == 403

    logg_rader = sqlite3.connect(db).execute("SELECT efter, orsak FROM audit_logg WHERE tabell = 'huvudman_jav' ORDER BY id DESC LIMIT 2").fetchall()
    assert len(logg_rader) == 2 and all("Hugo" not in (e or "") and "Hemlig" not in (e or "") for e, _ in logg_rader)

    client.cookies.clear()
    assert client.post("/inlogg", data={"namn": "Hanna Huvudman", "token": "hanna-hm-token"}, follow_redirects=False).status_code == 303
    s_kl_h = BeautifulSoup(client.get(f"/klagomal/{kl_aid}").text, "html.parser")
    assert s_kl_h.find(id="eget-jav-dold") is None and s_kl_h.find(id="klagomal") and "Hugo Huvudman" in s_kl_h.get_text(" ", strip=True)
    s_anm_h = BeautifulSoup(client.get(f"/huvudman/{anm_id}").text, "html.parser")
    assert s_anm_h.find(id="eget-jav-dold") is None and s_anm_h.find(id="uppfoljning") is not None

    for roll in ("ADMIN", "BESLUTSFATTARE", "REVISOR"):
        _byt(client, roll)
        assert client.post(f"/api/klagomal/{kl_aid}/sjalv-jav", headers=csrf()).status_code == 403
        assert client.post(f"/api/huvudman/{anm_id}/sjalv-jav", headers=csrf()).status_code == 403
