"""Acceptanstester för AI-nischtaggar och tagghantering i Fråga AI (TG1–TG5).

Plan: docs/plan/2026-12-03_ai_taggar.md (beslut av användaren 2026-12-03).
"""
import asyncio
import json
import sqlite3

from bs4 import BeautifulSoup

from diarium import agent, chatt, db as db_mod, service
from test_chatt import FalskModell, svar
from test_flode import _post
from test_ui_flows import env, logga_in  # noqa: F401


def _tc(tool_name, **args):
    return {"role": "assistant", "content": None, "tool_calls": [
        {"id": f"c-{tool_name}", "type": "function", "function": {"name": tool_name, "arguments": json.dumps(args)}}]}


def _roll(client, roll):
    client.cookies.clear()
    logga_in(client, roll)


def test_tg1_klassa_schema_och_agent_nischforslag():
    s = agent.klassa_schema(["3.1"], ["anmalan", "krankande-behandling"])
    assert s["properties"]["taggar"]["items"]["enum"] == ["anmalan", "krankande-behandling"]
    nt = s["properties"]["nya_taggar"]
    assert nt["type"] == "array" and nt["maxItems"] == 1
    assert set(nt["items"]["properties"]["facett"]["enum"]) == {"amne", "dokumenttyp", "verksamhet", "motpart"}

    anropade = []

    class FalskSession:
        async def call_tool(self, namn, args):
            anropade.append((namn, args))

            class Res:
                isError = False
                content = []

            return Res()

    asyncio.run(agent.foresla_nya_taggar(FalskSession(), 42, {
        "nya_taggar": [
            {"namn": "Skolbuss", "facett": "amne", "motivering": "Handlingen rör skolskjuts och busskort."},
            {"namn": "Extra ignoreras", "facett": "amne", "motivering": "Ska inte anropas pga max 1."},
        ]
    }))
    assert len(anropade) == 1
    assert anropade[0] == ("tagg_foresla", {
        "namn": "Skolbuss",
        "facett": "amne",
        "motivering": "Handlingen rör skolskjuts och busskort.",
        "handling_id": 42,
    })

    # Ogiltig facett (t.ex. larm/sekretess) eller tomt namn skickas inte vidare.
    anropade.clear()
    asyncio.run(agent.foresla_nya_taggar(FalskSession(), 42, {
        "nya_taggar": [{"namn": "Hemligt", "facett": "sekretess", "motivering": "Test"}]
    }))
    assert anropade == []


def test_tg1_tagg_foresla_sparrar_elevnamn_personnummer_och_visas_pa_idag(env):
    client, db = env
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    elev = conn.execute("SELECT namn FROM person WHERE typ = 'ELEV' ORDER BY id LIMIT 1").fetchone()[0]
    hid = conn.execute("SELECT MIN(id) FROM handling WHERE gallrad_at IS NULL").fetchone()[0]

    # Elevnamn, personnummer, tom/ogiltig facett och för kort namn ska nekas.
    assert service.tagg_foresla(conn, elev, "amne", "Test", handling_id=hid)["status"] == "rejected"
    assert service.tagg_foresla(conn, "20120304-1234", "amne", "Test", handling_id=hid)["status"] == "rejected"
    assert service.tagg_foresla(conn, "Skolskjuts", "", "Test", handling_id=hid)["status"] == "rejected"
    assert service.tagg_foresla(conn, "X", "amne", "Test", handling_id=hid)["status"] == "rejected"

    # Giltigt nischförslag sparas som ogodkänt, kopplas till handlingen och syns på Idag för ADMIN.
    res = service.tagg_foresla(conn, "Fritidsklubb", "verksamhet", "Handlingen gäller fritidsklubben.", handling_id=hid)
    assert res["status"] == "created"
    conn.close()

    _roll(client, "ADMIN")
    html = client.get("/").text
    assert "Fritidsklubb" in html
    assert "Nya taggar att godkänna" in html


def test_tg2_tg3_api_skapa_och_ta_bort_inbyggd_och_egen_tagg(env):
    client, db = env
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    hid = c.execute("SELECT MIN(id) FROM handling WHERE gallrad_at IS NULL").fetchone()[0]
    elev = c.execute("SELECT namn FROM person WHERE typ = 'ELEV' ORDER BY id LIMIT 1").fetchone()[0]
    inbyggd = dict(c.execute("SELECT id, slug, namn FROM tagg WHERE slug = 'ekonomi'").fetchone())
    c.close()

    # T3: bara ADMIN/SYSADMIN får skapa eller ta bort taggar.
    for roll in ("BESLUTSFATTARE", "REVISOR", "EHT"):
        _roll(client, roll)
        assert _post(client, "/api/taggar", {"namn": "Skolbuss", "facett": "amne"}).status_code == 403
        assert _post(client, f"/api/taggar/{inbyggd['id']}/ta-bort", {}).status_code == 403

    _roll(client, "ADMIN")
    # Elevnamn och okänd facett nekas med 400 och rätt X-Fel-Falt.
    r_namn = _post(client, "/api/taggar", {"namn": elev, "facett": "amne"})
    assert r_namn.status_code == 400 and r_namn.headers.get("X-Fel-Falt") == "namn"
    r_fac = _post(client, "/api/taggar", {"namn": "Skolbuss", "facett": "hittapa"})
    assert r_fac.status_code == 400 and r_fac.headers.get("X-Fel-Falt") == "facett"

    # Skapa egen tagg + koppla till handlingen samtidigt.
    r_ny = _post(client, "/api/taggar", {
        "namn": "Skolbuss",
        "facett": "amne",
        "beskrivning": "Skolskjuts och busskort.",
        "handling_id": str(hid),
    })
    assert r_ny.status_code == 200, r_ny.text
    tid = r_ny.json()["id"]
    assert r_ny.json()["slug"] == "skolbuss"

    # Näradubblett nekas.
    r_dup = _post(client, "/api/taggar", {"namn": "Skolbussar", "facett": "amne"})
    assert r_dup.status_code == 400

    # T4: taggen syns på handlingen och i taggväljaren.
    assert "Skolbuss" in client.get(f"/handlingar/{hid}").text

    # Ta bort taggen utan att rensa handlingar -> döljs (aktiv=0), kvar på historisk handling men borta ur aktiva listor.
    r_dolj = _post(client, f"/api/taggar/{tid}/ta-bort", {})
    assert r_dolj.status_code == 200, r_dolj.text
    assert r_dolj.json()["atgard"] == "dold"
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    assert all(t["slug"] != "skolbuss" for t in service.tagg_lista(c))
    assert c.execute("SELECT aktiv FROM tagg WHERE id = ?", (tid,)).fetchone()["aktiv"] == 0
    c.close()
    assert "Skolbuss" in client.get(f"/handlingar/{hid}").text

    # Återaktivera samma tagg via POST /api/taggar.
    r_ater = _post(client, "/api/taggar", {"namn": "Skolbuss", "facett": "amne"})
    assert r_ater.status_code == 200 and r_ater.json()["ateraktiverad"] is True

    # Ta bort med rensa_handlingar=1 -> egen tagg tas bort helt ur tagg + handling_tagg.
    r_bort = _post(client, f"/api/taggar/{tid}/ta-bort", {"rensa_handlingar": "1"})
    assert r_bort.status_code == 200 and r_bort.json()["atgard"] == "borttagen"
    assert r_bort.json()["rensade_handlingar"] == 1
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    assert c.execute("SELECT 1 FROM tagg WHERE id = ?", (tid,)).fetchone() is None

    # Inbyggd tagg ur taggar.json: döljs (aktiv=0) och förblir dold även efter db.init_db() (omstart)!
    r_inb = _post(client, f"/api/taggar/{inbyggd['id']}/ta-bort", {})
    assert r_inb.status_code == 200 and r_inb.json()["atgard"] == "dold"
    db_mod.init_db(c)
    assert c.execute("SELECT aktiv FROM tagg WHERE id = ?", (inbyggd["id"],)).fetchone()["aktiv"] == 0
    assert all(t["slug"] != "ekonomi" for t in service.tagg_lista(c))
    c.close()


def test_tg4_fraga_ai_hantera_tagg_lagg_till_och_ta_bort_via_bekraftelse(env, monkeypatch):
    client, db = env
    c = sqlite3.connect(db)
    hid = c.execute("SELECT MIN(id) FROM handling WHERE gallrad_at IS NULL").fetchone()[0]
    c.close()

    # T3: BESLUTSFATTARE och REVISOR får inte hantera_tagg i chatten.
    for roll in ("BESLUTSFATTARE", "REVISOR"):
        namn = {t["function"]["name"] for t in chatt.verktyg_for(roll)}
        assert "hantera_tagg" not in namn

    # ADMIN ber Fråga AI på /handlingar/{hid} lägga till en ny nischtagg.
    _roll(client, "ADMIN")
    modell = FalskModell(
        _tc("hantera_tagg", atgard="lagg_till", namn="Skolskogen", facett="verksamhet",
            beskrivning="Utomhuspedagogik och skolskog."),
        svar("Klicka Ja nedan för att lägga till taggen."),
    )
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = client.post(
        "/api/chat",
        data={"fraga": "Lägg till en ny tagg Skolskogen", "sida": f"/handlingar/{hid}"},
        headers={"X-CSRF": client.cookies.get("csrf")},
        follow_redirects=False,
    )
    assert r.status_code == 200, r.text
    soup = BeautifulSoup(r.text, "html.parser")
    form = soup.select_one("form.chatt-bekrafta")
    assert form is not None and form["action"] == "/api/taggar"
    assert "Skolskogen" in form.get_text()

    # Inget har ändrats i databasen innan användaren klickar Ja!
    c = sqlite3.connect(db)
    assert c.execute("SELECT 1 FROM tagg WHERE slug = 'skolskogen'").fetchone() is None
    c.close()

    # Användaren klickar Ja -> formuläret skickas till /api/taggar och sätter taggen på handlingen.
    falt = {i["name"]: i.get("value", "") for i in form.select("input[name]")}
    r_ja = _post(client, form["action"], falt)
    assert r_ja.status_code == 200, r_ja.text
    tid = r_ja.json()["id"]
    c = sqlite3.connect(db)
    assert c.execute("SELECT godkand, aktiv FROM tagg WHERE id = ?", (tid,)).fetchone() == (1, 1)
    assert c.execute("SELECT 1 FROM handling_tagg WHERE handling_id = ? AND tagg_id = ?", (hid, tid)).fetchone() is not None
    c.close()

    # Försök lägga till en redan befintlig aktiv tagg (Skolskjuts) -> ingen bekräftelse, tydligt svar till AI:n.
    modell_dup = FalskModell(
        _tc("hantera_tagg", atgard="lagg_till", namn="Skolskjuts", facett="amne"),
        svar("Skolskjuts finns redan."),
    )
    monkeypatch.setattr(chatt, "anropa_llm", modell_dup)
    r_dup = client.post(
        "/api/chat",
        data={"fraga": "Skapa taggen Skolskjuts", "sida": "/"},
        headers={"X-CSRF": client.cookies.get("csrf")},
        follow_redirects=False,
    )
    assert r_dup.status_code == 200
    assert BeautifulSoup(r_dup.text, "html.parser").select_one("form.chatt-bekrafta") is None
    assert any("finns redan" in v for v in modell_dup.verktygssvar())

    # Nu ber ADMIN Fråga AI på startsidan ta bort taggen inkl. från handlingarna.
    modell2 = FalskModell(
        _tc("hantera_tagg", atgard="ta_bort", namn="Skolskogen", rensa_handlingar=True),
        svar("Klicka Ja nedan för att ta bort taggen."),
    )
    monkeypatch.setattr(chatt, "anropa_llm", modell2)
    r2 = client.post(
        "/api/chat",
        data={"fraga": "Ta bort taggen Skolskogen helt", "sida": "/"},
        headers={"X-CSRF": client.cookies.get("csrf")},
        follow_redirects=False,
    )
    assert r2.status_code == 200, r2.text
    form2 = BeautifulSoup(r2.text, "html.parser").select_one("form.chatt-bekrafta")
    assert form2 is not None and form2["action"] == f"/api/taggar/{tid}/ta-bort"
    falt2 = {i["name"]: i.get("value", "") for i in form2.select("input[name]")}
    r_ja2 = _post(client, form2["action"], falt2)
    assert r_ja2.status_code == 200, r_ja2.text
    assert r_ja2.json()["atgard"] == "borttagen"
    c = sqlite3.connect(db)
    assert c.execute("SELECT 1 FROM tagg WHERE id = ?", (tid,)).fetchone() is None
    c.close()
