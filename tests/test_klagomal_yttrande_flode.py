"""Tester för klagomålsprocessen: muntligt yttrande (Alternativ B), MCP, Fråga AI och fel #1–#7.

Täcker:
- Fel #1 + Alternativ B: HUVUDMAN ser inte trasig knapp "Rektorn har lämnat yttrandet", men kan anteckna
  muntligt yttrande med tydlig märkning (och inte skriftligt utan muntligt=1).
- Fel #2 + #7: Rektorn får notis vid begäran om yttrande, bristbeslut och ny fråga; följdfrågor efter
  yttrande visas i rektorns "Väntar på dig".
- Fel #3: Alla frågor måste besvaras om yttrandetexten är tom; HUVUDMAN kan inte stänga rektorns yttrande.
- Fel #4: När AI tvättat men registratorn inte godkänt visas tydlig registrator-status (inte AI-spinner),
  och styrelsens yttrandenotis skickas när texten är godkänd.
- Fel #5: Klagomål som väntar på rektorns yttrande/åtgärd syns i "Väntar på rektorn" och ger Försenat vid försening.
- Fel #6: Rektorn kan inte markera "Klaganden har fått beskedet" (aterkoppling) och låsa styrelsens beslut.
- MCP + Fråga AI: klagomal_muntligt_yttrande i mcp_server.py och anteckna_muntligt_yttrande i chatt.py.
"""
import asyncio
import os
import sqlite3
import sys
from datetime import date, timedelta

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_klagomal import _h, _klagomal  # noqa: E402
from test_ui_flows import env, logga_in  # noqa: E402,F401

SENAST = (date.today() + timedelta(days=14)).isoformat()
IGAR = (date.today() - timedelta(days=2)).isoformat()


def _byt(client, roll):
    client.cookies.clear()
    logga_in(client, roll)


def _p(client, aid, vag, **data):
    return client.post(f"/api/klagomal/{aid}/{vag}", data=data, headers=_h(client))


def _steg(client, aid, steg, **data):
    return _p(client, aid, "steg", steg=steg, **data)


def _soup(client, vag):
    return BeautifulSoup(client.get(vag).text, "html.parser")


def _k(db, aid, kol):
    c = sqlite3.connect(db)
    try:
        return c.execute(f"SELECT {kol} FROM klagomal WHERE arende_id = ?", (aid,)).fetchone()[0]
    finally:
        c.close()


def _till_yttrande(client):
    _byt(client, "ADMIN")
    aid = _klagomal(client)
    assert _steg(client, aid, "kvittera").status_code == 200
    _byt(client, "HUVUDMAN")
    assert _steg(client, aid, "begar_yttrande", yttrande_senast=SENAST).status_code == 200
    return aid


def test_fel1_och_alternativ_b_muntligt_yttrande_huvudman(env, klagomal_ai):
    """HUVUDMAN får inte den trasiga knappen utan en egen fällbar ruta för muntligt yttrande."""
    client, db = env
    aid = _till_yttrande(client)

    sida = _soup(client, f"/klagomal/{aid}")
    text = sida.get_text(" ", strip=True)
    assert "Rektorn har lämnat yttrandet" not in text
    assert "Väntar på rektorns yttrande" in text
    muntligt_ruta = sida.select_one("#klagomal-muntligt-yttrande")
    assert muntligt_ruta is not None
    assert muntligt_ruta.select_one("input[name=muntligt][value='1']") is not None
    assert muntligt_ruta.select_one("textarea[name=yttrande_text]") is not None

    # Utan muntligt=1 får HUVUDMAN alltid 403 (både med och utan text).
    assert _steg(client, aid, "yttrande").status_code == 403
    assert _steg(client, aid, "yttrande", yttrande_text="Skriftligt försök").status_code == 403

    # Med muntligt=1 men tom text -> 400 med X-Fel-Falt.
    r_tom = _steg(client, aid, "yttrande", muntligt="1", yttrande_text="   ")
    assert r_tom.status_code == 400 and r_tom.headers.get("X-Fel-Falt") == "yttrande_text"

    # Med muntligt=1 och text -> 200, märkt som muntligt yttrande av styrelsen i DB, UI och underlag.
    r_ok = _steg(client, aid, "yttrande", muntligt="1",
                 yttrande_text="Rektorn redovisade muntligt på styrelsemötet att schemat är justerat.")
    assert r_ok.status_code == 200, r_ok.text
    assert _k(db, aid, "yttrande_muntligt") == 1
    assert _k(db, aid, "yttrande_antecknat_av") is not None

    sida_efter = _soup(client, f"/klagomal/{aid}").get_text(" ", strip=True)
    assert "Muntligt yttrande" in sida_efter
    assert "antecknat av styrelsen" in sida_efter
    assert "schemat är justerat" in sida_efter

    from diarium import klagomal
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    try:
        md = klagomal.underlag_markdown(c, aid)
        assert "Muntligt yttrande" in md
        assert "antecknat av styrelsen" in md
    finally:
        c.close()

    # Revisorn ser aldrig fritexten i ett muntligt yttrande (T3).
    _byt(client, "REVISOR")
    assert "schemat är justerat" not in _soup(client, f"/arenden/{aid}").get_text(" ", strip=True)


def test_fel2_och_fel7_notiser_till_rektor_och_foljdfraga(env, klagomal_ai):
    """Rektorn får notis vid begäran om yttrande, ny fråga och bristbeslut; följdfråga hamnar i Väntar på dig."""
    from diarium.service import notis_text
    client, db = env
    aid = _till_yttrande(client)

    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    try:
        r_beg = c.execute(
            "SELECT * FROM notis WHERE roll = 'BESLUTSFATTARE' AND skal = 'klagomal_yttrande_begart' AND lank = ?",
            (f"/arenden/{aid}#klagomal-fragor",),
        ).fetchall()
        assert len(r_beg) >= 1, "rektorn ska få notis när styrelsen begär yttrande"
        assert notis_text("klagomal_yttrande_begart") != "klagomal_yttrande_begart"

        # Lägg till en fråga efter att yttrandet begärts -> notis till rektorn.
        assert _p(client, aid, "fraga", text="Hur följer ni upp undervisningstiden?").status_code == 200
        r_fr = c.execute(
            "SELECT * FROM notis WHERE roll = 'BESLUTSFATTARE' AND skal = 'klagomal_ny_fraga' AND lank = ?",
            (f"/arenden/{aid}#klagomal-fragor",),
        ).fetchall()
        assert len(r_fr) >= 1, "rektorn ska få notis vid ny fråga efter begäran"
        assert notis_text("klagomal_ny_fraga") != "klagomal_ny_fraga"

        # Rektorn lämnar yttrandet.
        _byt(client, "BESLUTSFATTARE")
        assert _steg(client, aid, "yttrande", yttrande_text="Vi följer upp varje månad.").status_code == 200

        # Styrelsen ställer en följdfråga EFTER yttrandet -> ska synas i rektorns Väntar på dig tills besvarad!
        _byt(client, "HUVUDMAN")
        assert _p(client, aid, "fraga", text="Kan ni förtydliga rutinerna i årskurs 8?").status_code == 200
        fid_foljd = c.execute("SELECT MAX(id) FROM klagomal_fraga WHERE arende_id = ?", (aid,)).fetchone()[0]

        _byt(client, "BESLUTSFATTARE")
        idag_text = _soup(client, "/").select_one("#att-gora").get_text(" ", strip=True)
        assert "följdfråga" in idag_text.lower() or "fråga" in idag_text.lower(), idag_text

        # När rektorn svarar på följdfrågan försvinner den ur Väntar på dig.
        assert _p(client, aid, f"fraga/{fid_foljd}/svar", svar="Ja, mentor följer upp veckovis.").status_code == 200

        # Styrelsen beslutar BRIST -> rektorn får notis klagomal_brist_beslut.
        _byt(client, "HUVUDMAN")
        assert _steg(client, aid, "beslut", beslut_typ="BRIST", beslut_motivering="Rutin saknas.",
                     beslutsform="SAMMANTRADE", atgard_senast=SENAST).status_code == 200
        r_brist = c.execute(
            "SELECT * FROM notis WHERE roll = 'BESLUTSFATTARE' AND skal = 'klagomal_brist_beslut' AND lank = ?",
            (f"/arenden/{aid}#klagomal-atgard",),
        ).fetchall()
        assert len(r_brist) >= 1, "rektorn ska få notis vid bristbeslut"
        assert notis_text("klagomal_brist_beslut") != "klagomal_brist_beslut"
    finally:
        c.close()


def test_fel3_alla_fragor_kravs_och_styrelsen_kan_inte_stanga_i_fortid(env, klagomal_ai):
    """Med flera frågor och tom yttrandetext måste ALLA frågor vara besvarade; styrelsen kan inte stänga i förtid."""
    client, db = env
    aid = _till_yttrande(client)
    assert _p(client, aid, "fraga", text="Fråga ett?").status_code == 200
    assert _p(client, aid, "fraga", text="Fråga två?").status_code == 200
    c = sqlite3.connect(db)
    fids = [r[0] for r in c.execute("SELECT id FROM klagomal_fraga WHERE arende_id = ? ORDER BY id", (aid,))]
    c.close()

    # Rektorn svarar bara på fråga 1 av 2.
    _byt(client, "BESLUTSFATTARE")
    assert _p(client, aid, f"fraga/{fids[0]}/svar", svar="Svar på ett.").status_code == 200

    # HUVUDMAN försöker klicka steg=yttrande utan muntligt -> 403!
    _byt(client, "HUVUDMAN")
    assert _steg(client, aid, "yttrande").status_code == 403
    assert _k(db, aid, "yttrande_at") is None

    # Rektorn försöker skicka in tomt yttrande när fråga 2 fortfarande är obesvarad -> 400!
    _byt(client, "BESLUTSFATTARE")
    r_halv = _steg(client, aid, "yttrande")
    assert r_halv.status_code == 400 and r_halv.headers.get("X-Fel-Falt") == "yttrande_text"
    assert _k(db, aid, "yttrande_at") is None

    # När fråga 2 också besvaras går tomt yttrande igenom!
    assert _p(client, aid, f"fraga/{fids[1]}/svar", svar="Svar på två.").status_code == 200
    assert _steg(client, aid, "yttrande").status_code == 200
    assert _k(db, aid, "yttrande_at") is not None


def test_fel4_registrator_vantar_status_och_notis_vid_godkannande(env, monkeypatch):
    """När AI tvättat klart men registratorn inte godkänt ska styrelsen inte se AI-spinner utan registratorstatus."""
    from diarium import klagomal

    async def falsk_tvatt(texter, karta, llm=None, vad="", skydd=()):
        return {n: t for n, _e, t in texter}

    monkeypatch.setattr("diarium.eht_anonym.tvatta_texter", falsk_tvatt)

    client, db = env
    aid = _till_yttrande(client)
    _byt(client, "BESLUTSFATTARE")
    assert _steg(client, aid, "yttrande", yttrande_text="Vi har ändrat schemaläggningen.").status_code == 200

    # Kör AI-tvätten (utan registratorns godkännande).
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    try:
        assert asyncio.run(klagomal.anonymisera(c, aid)) is True
        # Styrelsen ska INTE ha fått "klagomal_yttrande"-notis innan registratorn godkänt.
        assert c.execute(
            "SELECT COUNT(*) FROM notis WHERE roll = 'HUVUDMAN' AND skal = 'klagomal_yttrande' AND lank = ?",
            (f"/klagomal/{aid}",),
        ).fetchone()[0] == 0
    finally:
        c.close()

    # Styrelsen öppnar sidan: ska se registrator-väntetext, INTE AI-spinnern #klagomal-vantar.
    _byt(client, "HUVUDMAN")
    sida = _soup(client, f"/klagomal/{aid}")
    assert sida.select_one("#klagomal-vantar") is None, "AI är klar, ingen AI-spinner ska visas"
    reg_notis = sida.select_one("#klagomal-vantar-registrator")
    assert reg_notis is not None and "registratorn" in reg_notis.get_text(" ", strip=True).lower()
    assert "schemaläggningen" not in sida.get_text(" ", strip=True)

    # Registratorn godkänner den tvättade texten -> nu får styrelsen notisen och ser texten!
    _byt(client, "ADMIN")
    reg_sida = _soup(client, f"/arenden/{aid}")
    summa = reg_sida.select_one("#klagomal-tvatt-godkann input[name=summa]")["value"]
    assert client.post(f"/api/klagomal/{aid}/tvatt", data={"summa": summa}, headers=_h(client)).status_code == 200

    c = sqlite3.connect(db)
    try:
        assert c.execute(
            "SELECT COUNT(*) FROM notis WHERE roll = 'HUVUDMAN' AND skal = 'klagomal_yttrande' AND lank = ?",
            (f"/klagomal/{aid}",),
        ).fetchone()[0] >= 1
    finally:
        c.close()

    _byt(client, "HUVUDMAN")
    sida_klar = _soup(client, f"/klagomal/{aid}")
    assert sida_klar.select_one("#klagomal-vantar-registrator") is None
    assert "schemaläggningen" in sida_klar.get_text(" ", strip=True)


def test_fel5_klagomal_i_vantar_pa_rektorn_och_forsenat(env, klagomal_ai):
    """Klagomål som väntar på rektorns yttrande syns i 'Väntar på rektorn' och ger Försenat när datumet passerat."""
    client, db = env
    _byt(client, "ADMIN")
    aid = _klagomal(client)
    _byt(client, "HUVUDMAN")
    assert _steg(client, aid, "begar_yttrande", yttrande_senast=IGAR).status_code == 200

    sida = _soup(client, "/huvudman")
    vantar = sida.select_one("#vantar-rektorn")
    assert vantar is not None
    vantar_text = vantar.get_text(" ", strip=True)
    assert f"/klagomal/{aid}" in str(vantar)
    assert "Försenat" in vantar_text

    # Ska också synas som Försenat i styrelsens Att göra.
    from diarium import huvudman_ansvar
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    try:
        ag = huvudman_ansvar.att_gora(c)
        assert any(r["sort"] == "Försenat" and r["lank"] == f"/klagomal/{aid}" for r in ag), ag
    finally:
        c.close()


def test_fel6_rektor_far_inte_markera_besked_aterkoppling(env, klagomal_ai):
    """Rektorn (BESLUTSFATTARE) får inte markera 'Klaganden har fått beskedet' och låsa styrelsens beslut."""
    client, db = env
    aid = _till_yttrande(client)
    _byt(client, "BESLUTSFATTARE")
    assert _steg(client, aid, "yttrande", yttrande_text="Utredningen är klar.").status_code == 200

    _byt(client, "HUVUDMAN")
    assert _steg(client, aid, "beslut", beslut_typ="INGA_BRISTER", beslutsform="SAMMANTRADE").status_code == 200

    _byt(client, "BESLUTSFATTARE")
    assert _steg(client, aid, "aterkoppling").status_code == 403
    assert _k(db, aid, "aterkoppling_at") is None
    assert "Klaganden har fått beskedet" not in _soup(client, f"/arenden/{aid}").get_text(" ", strip=True)

    # HUVUDMAN kan däremot markera beskedet.
    _byt(client, "HUVUDMAN")
    assert _steg(client, aid, "aterkoppling").status_code == 200
    assert _k(db, aid, "aterkoppling_at") is not None


def test_mcp_och_fraga_ai_muntligt_yttrande(env, klagomal_ai, monkeypatch):
    """MCP-verktyget klagomal_muntligt_yttrande och Fråga AI-verktyget anteckna_muntligt_yttrande fungerar."""
    from diarium import chatt, mcp_server
    client, db = env
    monkeypatch.setenv("DIARIUM_DB", db)

    # 1. MCP-verktyg: registrerar muntligt yttrande på ett klagomål där yttrande är begärt.
    aid1 = _till_yttrande(client)
    res = mcp_server.tool_klagomal_muntligt_yttrande(aid1, "Rektorn berättade muntligt att vikarie är tillsatt.")
    assert res["ok"] is True and res["muntligt"] is True and res["yttrande_at"]
    assert _k(db, aid1, "yttrande_muntligt") == 1
    assert "vikarie är tillsatt" in (_k(db, aid1, "yttrande_text") or "")

    # MCP-verktyg nekar om yttrande redan är lämnat.
    with pytest.raises(ValueError):
        mcp_server.tool_klagomal_muntligt_yttrande(aid1, "Försök igen.")

    # 2. Fråga AI (chatt.py): HUVUDMAN får verktyget anteckna_muntligt_yttrande och Ja/Nej-bekräftelse.
    verktyg_hm = {v["function"]["name"] for v in chatt.verktyg_for("HUVUDMAN")}
    assert "anteckna_muntligt_yttrande" in verktyg_hm
    assert "anteckna_muntligt_yttrande" not in {v["function"]["name"] for v in chatt.verktyg_for("REVISOR")}

    aid2 = _till_yttrande(client)
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    try:
        hm = dict(c.execute("SELECT * FROM anvandare WHERE roll = 'HUVUDMAN' LIMIT 1").fetchone())
        rev = dict(c.execute("SELECT * FROM anvandare WHERE roll = 'REVISOR' LIMIT 1").fetchone())

        svar, bekr = chatt.bekrafta(
            c, hm, f"/klagomal/{aid2}", "anteckna_muntligt_yttrande",
            {"text": "Rektorn redogjorde muntligt på styrelsemötet för nya rutiner."},
        )
        assert bekr is not None, svar
        assert bekr["action"] == f"/api/klagomal/{aid2}/steg"
        assert bekr["falt"]["steg"] == "yttrande"
        assert bekr["falt"]["muntligt"] == "1"
        assert "nya rutiner" in bekr["falt"]["yttrande_text"]

        # Revisor får inte använda verktyget.
        svar_r, bekr_r = chatt.bekrafta(c, rev, f"/klagomal/{aid2}", "anteckna_muntligt_yttrande", {"text": "Nej"})
        assert bekr_r is None and "fel" in svar_r

        # Sidans sammanhang för HUVUDMAN känner till /klagomal/{aid2} utan råa kontaktuppgifter.
        assert "klagomål" in chatt.sida_text(f"/klagomal/{aid2}").lower()
        sam = chatt.sidans_sammanhang(c, f"/klagomal/{aid2}", user=hm)
        assert "yttrande" in sam.lower()
    finally:
        c.close()

    # Bekräftelsen går hela vägen genom HTTP (T1).
    _byt(client, "HUVUDMAN")
    r_http = client.post(bekr["action"], data=bekr["falt"], headers=_h(client))
    assert r_http.status_code == 200, r_http.text
    assert _k(db, aid2, "yttrande_muntligt") == 1
