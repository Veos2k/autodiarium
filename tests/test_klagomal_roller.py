"""Klagomålet: vem som gör vilket steg, och vilka lägen som är låsta.

Granskningen 2026-11-11 (docs/plan/2026-11-11_granskning_sondag_till_onsdag.md), F12, F20–F27, F31, beslut B4 och B5.
Rektorn gör inte styrelsens steg, och styrelsen skriver inte rektorns svar. Registratorn får föra in båda sidornas
steg. Via HTTP (AGENTS.md T1), med rollerna som inte får (T3) och det användaren ser (T4).
"""
import os
import sqlite3
import sys
from datetime import date, timedelta

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_klagomal import _h, _klagomal  # noqa: E402
from test_ui_flows import env, logga_in  # noqa: E402,F401

# Ändrat medvetet (2026-11-12): huvudmannen ser klagomålets text först när AI-stödet har kontrollerat den, och underlaget
# till styrelsen byggs av den kontrollerade texten (docs/plan/2026-11-12_huvudmannen_anonymt.md). Testerna här har därför
# ett AI-stöd som svarar (conftest.klagomal_ai). Vad som händer utan svar prövas i test_klagomal_anonymt.py.
pytestmark = pytest.mark.usefixtures("klagomal_ai")


def _byt(client, roll):
    client.cookies.clear()
    logga_in(client, roll)


def _p(client, aid, vag, **data):
    return client.post(f"/api/klagomal/{aid}/{vag}", data=data, headers=_h(client))


# Ändrat medvetet (K1–K4, docs/plan/2026-11-15_huvudmannens_ansvar.md): yttrandet och återrapporten har en text,
# beslutet har beslutsform och datum för återrapporten, och styrelsen väljer Räcker eller Räcker inte. Hjälpen fyller i
# dem, så att testen här prövar samma sak som förut. Kraven själva prövas i test_klagomal_k.py.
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


def test_rektorn_gor_inte_styrelsens_steg(env):
    """Förut fick alla fyra rollerna göra allt: rektorn kunde spara styrelsens beslut om sin egen skola."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    assert _p(client, aid, "fraga", text="Vilken undervisningstid gäller?").status_code == 200
    fid = sqlite3.connect(db).execute("SELECT id FROM klagomal_fraga WHERE arende_id = ?", (aid,)).fetchone()[0]
    _byt(client, "BESLUTSFATTARE")
    for svar in (_steg(client, aid, "beslut", beslut_typ="INGA_BRISTER"), _steg(client, aid, "jav_kontrollera"),
                 _steg(client, aid, "begar_yttrande"), _steg(client, aid, "underlag"),
                 _p(client, aid, "jav", namn="En ledamot", skal="släkt"), _p(client, aid, "fraga", text="En fråga till mig själv?"),
                 _p(client, aid, f"fraga/{fid}/ta-bort"), _p(client, aid, "falt", beredare_id="1"),
                 _p(client, aid, "falt", yttrande_senast="2027-01-01")):
        assert svar.status_code == 403, (svar.request.url, svar.status_code, svar.text)
    assert _k(db, aid, "beslut_typ") is None and _k(db, aid, "jav_kontrollerat_at") is None
    assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM klagomal_fraga WHERE arende_id = ?", (aid,)).fetchone()[0] == 1
    # Rektorns egna steg går: uppgifterna om klagomålet, kvittot, svaret på frågan och en rad i kronologin.
    assert _p(client, aid, "falt", vad="Undervisningstiden i hemkunskap").status_code == 200
    assert _steg(client, aid, "kvittera").status_code == 200
    assert _p(client, aid, f"fraga/{fid}/svar", svar="118 timmar i årskurs 7–9.").status_code == 200
    assert _p(client, aid, "handelse", datum="2026-10-23", text="Samtal med vårdnadshavaren").status_code == 200
    # Sidan visar rektorn bara det rektorn får göra.
    ruta = _sida(client, f"/arenden/{aid}")
    former = _formular(ruta)
    assert "svar" in former and "falt" in former and "handelse" in former, former
    for inte in ("jav", "fraga", "beslut", "begar_yttrande", "jav_kontrollera", "underlag"):
        assert inte not in former, (inte, former)
    assert ruta.select_one("select[name=beredare_id]") is None


def test_styrelsen_skriver_inte_rektorns_svar(env):
    client, db = env
    logga_in(client, "HUVUDMAN")
    aid_ = None
    _byt(client, "ADMIN")
    aid = _klagomal(client)
    _byt(client, "HUVUDMAN")
    assert _p(client, aid, "fraga", text="Vilken undervisningstid gäller?").status_code == 200
    fid = sqlite3.connect(db).execute("SELECT id FROM klagomal_fraga WHERE arende_id = ?", (aid,)).fetchone()[0]
    r = _p(client, aid, f"fraga/{fid}/svar", svar="Styrelsens eget svar")
    assert r.status_code == 403, r.text
    assert sqlite3.connect(db).execute("SELECT svar FROM klagomal_fraga WHERE id = ?", (fid,)).fetchone()[0] in (None, "")
    former = _formular(_sida(client, f"/klagomal/{aid}"))
    assert "svar" not in former and "fraga" in former and "jav" in former, former
    assert aid_ is None


def _atgardad_som_rektor(client, aid):
    """Ändrat medvetet (KR2, användaren 2026-11-21): bara rektorn återrapporterar, så ordningen för steget prövas som
    rektorn. Sedan tillbaka till styrelsen."""
    _byt(client, "BESLUTSFATTARE")
    r = _steg(client, aid, "atgardad")
    _byt(client, "HUVUDMAN")
    return r


def test_beslutet_gar_att_andra_tills_klaganden_har_fatt_beskedet(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    _byt(client, "HUVUDMAN")
    # Inget beslut är förvalt, och ett tomt val sparas inte.
    ruta = _sida(client, f"/klagomal/{aid}")
    assert ruta.select("input[name=beslut_typ]") and not ruta.select("input[name=beslut_typ][checked]")
    r = _steg(client, aid, "beslut", beslut_typ="")
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "beslut_typ"
    assert _steg(client, aid, "aterkoppling").status_code == 409, "inget besked utan beslut"
    assert _atgardad_som_rektor(client, aid).status_code == 409, "inget att åtgärda utan en konstaterad brist"
    assert _steg(client, aid, "beslut", beslut_typ="INGA_BRISTER").status_code == 200
    assert _atgardad_som_rektor(client, aid).status_code == 409
    # Fel val: beslutet går att ändra, och loggen har det gamla beslutet.
    assert _steg(client, aid, "beslut", beslut_typ="BRIST", beslut_motivering="Undervisningen kom efter bedömningen.").status_code == 200
    assert _k(db, aid, "beslut_typ") == "BRIST"
    fore = [r[0] for r in sqlite3.connect(db).execute(
        "SELECT fore FROM audit_logg WHERE tabell = 'klagomal' AND rad_id = ? AND orsak LIKE 'Beslutet%'", (str(aid),))]
    assert fore and "INGA_BRISTER" in fore[0], fore
    # P3-IMP-03: det tidigare sparade beslutet är förvalt när man öppnar Ändra beslutet.
    sida_efter = _sida(client, f"/klagomal/{aid}")
    assert sida_efter.select("input[name=beslut_typ]")
    assert sida_efter.select_one('input[name=beslut_typ][value="BRIST"][checked]')
    # P3-IMP-13: HUVUDMAN får läsa lagwikin.
    assert client.get("/wiki").status_code == 200
    # När klaganden har fått beskedet är beslutet låst.
    assert _steg(client, aid, "aterkoppling").status_code == 200
    r = _steg(client, aid, "beslut", beslut_typ="INGA_BRISTER")
    assert r.status_code == 409 and "beskedet" in r.json()["detail"], r.text
    assert _k(db, aid, "beslut_typ") == "BRIST"
    assert not _sida(client, f"/klagomal/{aid}").select("input[name=beslut_typ]")
    assert _steg(client, aid, "aterkoppling").status_code == 409, "beskedet ges en gång"
    assert _steg(client, aid, "atgardad").status_code == 403, "styrelsen återrapporterar inte (KR2)"
    assert _atgardad_som_rektor(client, aid).status_code == 200


def test_stegen_gors_en_gang_och_i_ordning(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    assert _steg(client, aid, "yttrande").status_code == 409, "yttrandet kan inte ha kommit in innan det är begärt"
    assert _steg(client, aid, "kvittera").status_code == 200
    forsta = _k(db, aid, "bekraftad_at")
    assert _steg(client, aid, "kvittera").status_code == 409
    assert _k(db, aid, "bekraftad_at") == forsta, "datumet för kvittot får inte skrivas över"
    r = _steg(client, aid, "begar_yttrande", yttrande_senast="den 5 december")
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "yttrande_senast"
    assert _steg(client, aid, "begar_yttrande", yttrande_senast="2026-12-05").status_code == 200
    assert _steg(client, aid, "begar_yttrande").status_code == 409
    assert _steg(client, aid, "yttrande").status_code == 200
    assert _steg(client, aid, "yttrande").status_code == 409
    assert _steg(client, aid, "nagot_annat").status_code == 400


def test_avslutat_klagomal_andras_inte(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    assert _p(client, aid, "fraga", text="Vilken undervisningstid gäller?").status_code == 200
    fid = sqlite3.connect(db).execute("SELECT id FROM klagomal_fraga WHERE arende_id = ?", (aid,)).fetchone()[0]
    c = sqlite3.connect(db)
    c.execute("DELETE FROM arende_uppgift WHERE arende_id = ?", (aid,))  # mallens uppgifter hör inte till det här testet
    c.commit(); c.close()
    # Ändrat medvetet (S3a, docs/plan/2026-11-13_sex_beslut.md): ett klagomål avslutas först när styrelsen har beslutat
    # och klaganden har fått beskedet.
    assert _steg(client, aid, "beslut", beslut_typ="INGA_BRISTER").status_code == 200
    assert _steg(client, aid, "aterkoppling").status_code == 200
    r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Klagomålet är besvarat."}, headers=_h(client))
    assert r.status_code == 200, r.text
    for svar in (_steg(client, aid, "kvittera"), _steg(client, aid, "beslut", beslut_typ="INGA_BRISTER"),
                 _p(client, aid, "falt", vad="Nytt"), _p(client, aid, "fraga", text="En fråga till?"),
                 _p(client, aid, f"fraga/{fid}/svar", svar="Sent svar"), _p(client, aid, f"fraga/{fid}/ta-bort"),
                 _p(client, aid, "jav", namn="En ledamot"), _p(client, aid, "handelse", datum="2026-10-23", text="Sent")):
        assert svar.status_code == 409, (svar.request.url, svar.status_code, svar.text)
        assert "avslutat" in svar.json()["detail"]
    ruta = _sida(client, f"/arenden/{aid}")
    assert ruta is not None and not ruta.select("form[hx-post]"), "ett avslutat klagomål visas utan formulär"


def test_fel_id_ger_404_inte_ett_fel_pa_servern(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    annat = client.post("/api/arenden", data={"rubrik": "Ledningsgruppens protokoll"}, headers=_h(client)).json()["id"]
    assert _p(client, aid, "fraga/99999/svar", svar="x").status_code == 404
    assert _p(client, aid, "fraga/99999/ta-bort").status_code == 404
    assert _p(client, aid, "handelse/99999/ta-bort").status_code == 404
    assert _p(client, aid, "jav/0/ta-bort").status_code == 404
    for inte_klagomal in (annat, 99999):
        for vag in ("jav/0/ta-bort", "fraga/1/svar", "fraga/1/ta-bort"):
            assert _p(client, inte_klagomal, vag, svar="x").status_code == 404, (inte_klagomal, vag)
        assert _steg(client, inte_klagomal, "kvittera").status_code == 404
    # Beredaren ska vara en av dem som går att välja, inte vem som helst (REVISOR eller rektor/BESLUTSFATTARE).
    for otil_roll in ("REVISOR", "BESLUTSFATTARE"):
        otil = sqlite3.connect(db).execute("SELECT id FROM anvandare WHERE roll = ?", (otil_roll,)).fetchone()[0]
        r = _p(client, aid, "falt", beredare_id=str(otil))
        assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "beredare_id", (otil_roll, r.text)


def test_fragorna_far_aldrig_samma_bokstav(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    for text in ("ett?", "två?", "tre?"):
        assert _p(client, aid, "fraga", text=text).status_code == 200
    c = sqlite3.connect(db)
    b = c.execute("SELECT id FROM klagomal_fraga WHERE arende_id = ? AND nr = 'b'", (aid,)).fetchone()[0]
    assert _p(client, aid, f"fraga/{b}/ta-bort").status_code == 200
    assert _p(client, aid, "fraga", text="fyra?").status_code == 200
    assert [r[0] for r in c.execute("SELECT nr FROM klagomal_fraga WHERE arende_id = ? ORDER BY id", (aid,))] == ["a", "c", "d"]


def test_handelse_i_kronologin_gar_att_ta_bort(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    r = _p(client, aid, "handelse", datum="23 oktober", text="Samtal")
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "datum"
    assert _p(client, aid, "handelse", datum="2026-10-23", text="Samtal med rektorn").status_code == 200
    hid = sqlite3.connect(db).execute("SELECT id FROM klagomal_handelse WHERE arende_id = ?", (aid,)).fetchone()[0]
    ruta = _sida(client, f"/arenden/{aid}")
    assert "Samtal med rektorn" in ruta.get_text()
    assert ruta.select_one(f'button[hx-post="/api/klagomal/{aid}/handelse/{hid}/ta-bort"]'), "knappen Ta bort"
    assert _p(client, aid, f"handelse/{hid}/ta-bort").status_code == 200
    assert "Samtal med rektorn" not in _sida(client, f"/arenden/{aid}").get_text()


def test_arende_som_byter_typ(env):
    client, db = env
    logga_in(client, "ADMIN")
    # Från klagomål, innan något steg är gjort: ärendet lämnar huvudmannens lista.
    aid = _klagomal(client, rubrik="Var inget klagomål")
    r = client.post(f"/api/arenden/{aid}/uppgifter", data={"rubrik": "Var inget klagomål", "typ": "ARENDE"}, headers=_h(client))
    assert r.status_code == 200, r.text
    assert _steg(client, aid, "kvittera").status_code == 404
    _byt(client, "HUVUDMAN")
    assert "Var inget klagomål" not in client.get("/klagomal").text
    assert client.get(f"/klagomal/{aid}").status_code == 404
    # Till klagomål: processen finns direkt, utan att någon behöver öppna sidan (förut skapades den när sidan visades).
    _byt(client, "ADMIN")
    annat = client.post("/api/arenden", data={"rubrik": "Blev ett klagomål"}, headers=_h(client)).json()["id"]
    r = client.post(f"/api/arenden/{annat}/uppgifter", data={"rubrik": "Blev ett klagomål", "typ": "KLAGOMAL"}, headers=_h(client))
    assert r.status_code == 200, r.text
    assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM klagomal WHERE arende_id = ?", (annat,)).fetchone()[0] == 1
    _byt(client, "HUVUDMAN")
    assert "Blev ett klagomål" in client.get("/klagomal").text
    # Ett klagomål som har börjat hanteras byter inte typ.
    assert _steg(client, annat, "kvittera").status_code == 200
    _byt(client, "ADMIN")
    r = client.post(f"/api/arenden/{annat}/uppgifter", data={"rubrik": "Blev ett klagomål", "typ": "ARENDE"}, headers=_h(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "typ", r.text
    assert sqlite3.connect(db).execute("SELECT typ FROM arende WHERE id = ?", (annat,)).fetchone()[0] == "KLAGOMAL"


def test_revisorn_laser_klagomalet_men_andrar_inget(env):
    """Förut såg revisorn ingenting av processen (beslut B5 2026-11-11: läsa, som i andra ärenden)."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    assert _p(client, aid, "falt", vad="Bedömning i slöjd", kontakt="anna.andersson@example.se").status_code == 200
    assert _p(client, aid, "jav", namn="Kalle Karlsson", skal="har barn i klassen").status_code == 200
    assert _steg(client, aid, "beslut", beslut_typ="BRIST", beslut_motivering="Läraren Olle Olsson bedömde utan underlag.").status_code == 200
    antal = sqlite3.connect(db).execute("SELECT COUNT(*) FROM audit_logg").fetchone()[0]
    _byt(client, "REVISOR")
    ruta = _sida(client, f"/arenden/{aid}")
    assert ruta is not None, "revisorn ska se klagomålets steg"
    text = ruta.get_text(" ", strip=True)
    assert "Fatta beslut" in text and "Brist konstaterad" in text
    assert not ruta.select("form[hx-post]") and not ruta.select("button[hx-post]")
    for dolt in ("anna.andersson", "Kalle Karlsson", "Olle Olsson", "Bedömning i slöjd"):
        assert dolt not in text, dolt
    # Att titta skriver ingenting utom läsningen själv, och revisorn kan inte ändra.
    nya = sqlite3.connect(db).execute("SELECT atgard, tabell FROM audit_logg WHERE id > (SELECT MIN(id) FROM "
                                      "(SELECT id FROM audit_logg ORDER BY id DESC LIMIT ?))", (1,)).fetchall()
    assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM audit_logg WHERE tabell LIKE 'klagomal%' AND id > "
                                       "(SELECT MAX(id) FROM audit_logg) - 3 AND aktor_typ = 'SYSTEM'").fetchone()[0] == 0, nya
    assert antal
    assert _steg(client, aid, "aterkoppling").status_code == 403
    assert client.get(f"/klagomal/{aid}", follow_redirects=False).status_code == 403


def test_underlaget_lovar_inte_mer_an_det_haller(env):
    """Underlaget byggs av texten i ärendet. Förut slutade det med "innehåller inga namn", och handlingen sparades
    utan bevarandetid och utan loggrad."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    assert _p(client, aid, "jav", namn="Kalle Karlsson", skal="har barn i klassen").status_code == 200
    assert _steg(client, aid, "underlag").status_code == 200
    hid = _k(db, aid, "underlag_handling_id")
    from diarium.db import connect
    from diarium.klagomal import underlag_markdown
    from diarium.service import berakna_bevaras_till
    c = connect(db)
    md = underlag_markdown(c, aid)
    assert "inga namn" not in md and "Kontrollera" in md
    h = c.execute("SELECT * FROM handling WHERE id = ?", (hid,)).fetchone()
    # Ändrat medvetet (K2, beslut av användaren 2026-12-06, docs/plan/2026-12-06_komplett_ihp_klassa.md):
    # Underlag till styrelsen hör nu till KlaSSa-process 1.1 Ledning och styrning i stället för 9.9 Övrigt.
    assert h["riktning"] == "UPPRATTAD" and h["process_kod"] == "1.1" and h["upprattad_at"] and h["arende_id"] == aid
    assert h["handlingstyp"] == "Underlag och rapporter till styrelsen"
    assert h["bevaras_till"] == berakna_bevaras_till(c, "1.1", h["upprattad_at"], h["handlingstyp"])
    assert c.execute("SELECT COUNT(*) FROM audit_logg WHERE tabell = 'handling' AND rad_id = ? AND aktor_typ = 'ANVANDARE'",
                     (str(hid),)).fetchone()[0] >= 2, "registreringen och uppgifterna ska stå i loggen"
    c.close()
    # Ett nytt underlag: knappen säger att det gamla ligger kvar.
    ruta = _sida(client, f"/arenden/{aid}")
    knapp = [f for f in ruta.select("form[hx-post]") if f.select_one("input[name=steg][value=underlag]")]
    assert knapp and "ligger kvar" in (knapp[0].get("hx-confirm") or "")


def test_aldre_klagomal_far_sin_process_av_migreringen_inte_av_att_nagon_tittar(env):
    """Ett klagomål från före 2026-11-10 har ingen rad i klagomal. Läget sätts med SQL här: det finns i äldre
    databaser, men ingen sida skapar det längre. Förut skapades raden när sidan visades, också för en revisor."""
    client, db = env
    logga_in(client, "REVISOR")  # den första anslutningen kör migreringarna (db.connect), så raden läggs in efter den
    c = sqlite3.connect(db)
    c.execute("INSERT INTO arende (arende_nr, rubrik, typ, status, oppnad_at) VALUES ('2025-0900', 'Äldre klagomål', "
              "'KLAGOMAL', 'OPPEN', '2025-10-01T09:00:00+02:00')")
    aid = c.execute("SELECT id FROM arende WHERE arende_nr = '2025-0900'").fetchone()[0]
    c.commit(); c.close()
    assert client.get(f"/arenden/{aid}").status_code == 200
    assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM klagomal WHERE arende_id = ?", (aid,)).fetchone()[0] == 0, \
        "att titta skriver ingenting"
    from diarium.db import connect, init_db
    cc = connect(db)
    init_db(cc)
    cc.close()
    c = sqlite3.connect(db)
    assert c.execute("SELECT inkom_at FROM klagomal WHERE arende_id = ?", (aid,)).fetchone()[0].startswith("2025-10-01")
    assert c.execute("SELECT aktor_typ FROM audit_logg WHERE tabell = 'klagomal' AND rad_id = ?", (str(aid),)).fetchone()[0] == "SYSTEM"
    assert _sida(client, f"/arenden/{aid}") is not None
