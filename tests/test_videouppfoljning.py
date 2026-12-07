"""Uppföljning av demovideon 2026-12-07 (docs/plan/2026-12-07_videouppfoljning.md).
V1 interna koder i AI-stödets motivering, V2 "galler_inte" i katalogen till AI:n, V3 dubbel "AI:n är osäker",
V5 revisorns logg per handling, V6 byta lagrum på en maskningsruta."""
import asyncio
import json
import sqlite3

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from diarium import agent, katalog, mcp_server, service
from diarium.db import connect
from test_maskning_manuell import _bo, _post, _utredning
from test_delegation import _karins_begaran
from test_ui_flows import env, logga_in, rader  # noqa: F401


def test_v1_motiveringen_visar_inga_interna_koder(env):
    _, db = env
    assert set(katalog.KATEGORI_NAMN) == set(agent.KANSLIGA_KATEGORIER)
    conn = connect(db)
    hid = conn.execute("SELECT id FROM handling WHERE granskad_av IS NULL ORDER BY id LIMIT 1").fetchone()[0]
    motivering = ("KRANKNING_DISCIPLIN_ELEVSTOD: eleven får inte stödet. HALSA: en diagnos nämns. "
                  "ELEVHALSA_KURATOR_PSYKOLOG_SPECIALPEDAGOG: specialpedagogen nämns. Uppgiften är känslig (STORT). "
                  "Kontrollen sa: 23:2 st.2:s galler_inte säger att beslutet är offentligt.")
    assert service.sekretess_forslag_spara(conn, hid, ["OSL 23:2 st.2"], [], motivering, ("AI", None)) == "satt"
    skal = " ".join(json.loads(conn.execute("SELECT ai_sakerhet_skal FROM handling WHERE id = ?", (hid,)).fetchone()[0]))
    logg = conn.execute("SELECT efter FROM audit_logg WHERE tabell = 'handling' AND rad_id = ? AND kanal = 'sekretess_natt' "
                        "ORDER BY id DESC LIMIT 1", (str(hid),)).fetchone()[0]
    conn.close()
    for text in (skal, json.loads(logg)["motivering"]):
        for kod in list(agent.KANSLIGA_KATEGORIER) + ["galler_inte", "(STORT)"]:
            assert kod not in text, (kod, text)
        assert "Kränkning, disciplin eller särskilt elevstöd: eleven" in text
        assert "Hälsa: en diagnos" in text and "(stort men)" in text and "avgränsning" in text


def test_v1_klassningen_sparar_motiveringen_utan_koder(env):
    _, db = env
    conn = connect(db)
    h = conn.execute("SELECT * FROM handling WHERE granskad_av IS NULL ORDER BY id DESC LIMIT 1").fetchone()
    service.klassa(conn, h["id"], "x", "ALLMAN", h["process_kod"] or "3.3", h["riktning"], h["inkom_at"] or "2027-01-10",
                   h["avsandare"], h["mottagare"], "Anmälan om en händelse", motivering="HALSA: en allergi nämns.",
                   aktor=("AI", None))
    efter = conn.execute("SELECT efter FROM audit_logg WHERE tabell = 'handling' AND rad_id = ? AND aktor_typ = 'AI' "
                         "ORDER BY id DESC LIMIT 1", (str(h["id"]),)).fetchone()[0]
    conn.close()
    assert "HALSA" not in efter and "Hälsa: en allergi" in json.loads(efter)["motivering"]


def test_v2_katalogen_till_ai_har_svenska_rubriker():
    for text in (mcp_server.manual_sekretesskatalog(), katalog.katalog_text(), agent.KONTROLL_SYSTEM):
        assert "galler_inte" not in text and "skaderekvit\"" not in text and "skaderekvit'" not in text
    text = mcp_server.manual_sekretesskatalog()
    assert "OSL 23:2 st.2 (rakt skaderekvisit)" in text and "Avgränsning: " in text and "beslutet är offentligt" in text


def test_v3_osaker_star_bara_en_gang(monkeypatch):
    sparat = []

    async def call_tool(namn, args):
        if namn == "sekretess_att_prova":
            return [5]
        if namn == "handling_hamta":
            return {"id": 5, "beskrivning": "Anmälan", "filer": [{"roll": "ORIGINAL", "extraherad_text": "Elsa i 4B."}]}
        if namn == "sekretess_forslag_spara":
            sparat.append(args)
        return {"ok": True}

    async def kanslighet(text, llm):
        return ["OSL 23:2 st.2", "OSL 21:1"], "Elsa i 4B."

    async def kontroll(sekretess_text, handling_text, lagrum, motivering, llm=None):
        return lagrum, True, "Kan inte avgöra."

    monkeypatch.setattr(agent, "granska_kanslighet", kanslighet)
    monkeypatch.setattr(agent, "kontrollera_lagrum", kontroll)
    asyncio.run(agent.sekretess_natt_once(call_tool, None, "katalog"))
    assert sparat and sparat[0]["motivering"].count("AI:n är osäker") == 1, sparat


def test_v5_revisorn_ser_loggen_for_en_handling_utan_varden(env):
    client, db = env
    hid = rader(db, "SELECT handling_id FROM fil WHERE ursprungsnamn = 'dokument_1.pdf'")
    logga_in(client, "REVISOR")
    s = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    sektion = s.find(id="handlingslogg")
    assert sektion, "revisorn ska se loggen för handlingen"
    text = sektion.get_text(" ")
    assert "Registrerades" in text
    # Bara vad som hände och vilka fält, aldrig värdena: de kan bära det som är dolt för revisorn.
    c = sqlite3.connect(db)
    for (efter,) in c.execute("SELECT efter FROM audit_logg WHERE tabell = 'handling' AND rad_id = ? AND efter IS NOT NULL",
                              (str(hid),)):
        for v in json.loads(efter).values():
            if isinstance(v, str) and len(v) > 6:
                assert v not in text, v
    c.close()
    # De som arbetar i diariet ser värdena på andra ställen på sidan; sektionen är revisorns.
    c2 = TestClient(client.app)
    logga_in(c2, "ADMIN")
    assert not BeautifulSoup(c2.get(f"/handlingar/{hid}").text, "html.parser").find(id="handlingslogg")


def test_v6_byt_lagrum_pa_en_maskningsruta(env):
    client, db = env
    _bo(client)
    fil, bid = _utredning(db), _karins_begaran(db)
    assert _post(client, "/api/maskning", {"fil_id": str(fil), "text": "Elsa", "lagrum": "OSL 23:2"}).status_code == 200
    mid = rader(db, f"SELECT MAX(id) FROM maskning WHERE fil_id = {fil} AND status = 'FORSLAG'")
    s = BeautifulSoup(client.get(f"/beslut/{bid}").text, "html.parser")
    form = s.find("form", attrs={"hx-post": f"/api/maskning/{mid}/lagrum"})
    assert form and form.find("select", attrs={"name": "lagrum"}), "rutan ska ha ett val för lagrum"
    r = _post(client, f"/api/maskning/{mid}/lagrum", {"lagrum": "OSL 23:2 st.2"})
    assert r.status_code == 200, r.text
    assert rader(db, f"SELECT lagrum FROM maskning WHERE id = {mid}") == "OSL 23:2 st.2"
    logg = rader(db, f"SELECT fore || '|' || efter FROM audit_logg WHERE tabell = 'maskning' AND rad_id = '{mid}' "
                     "ORDER BY id DESC LIMIT 1")
    assert '"OSL 23:2"' in logg and '"OSL 23:2 st.2"' in logg
    s = BeautifulSoup(client.get(f"/beslut/{bid}").text, "html.parser")
    li = s.find("form", attrs={"hx-post": f"/api/maskning/{mid}/lagrum"}).find_parent("li")
    assert li.find("option", selected=True)["value"] == "OSL 23:2 st.2"
    # Fel lagrum, okänd ruta, borttagen ruta och fel roll.
    r = _post(client, f"/api/maskning/{mid}/lagrum", {"lagrum": "OSL 99:9"})
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "lagrum"
    assert _post(client, "/api/maskning/999999/lagrum", {"lagrum": "OSL 23:2"}).status_code == 404
    assert _post(client, f"/api/maskning/{mid}/ta-bort").status_code == 200
    assert _post(client, f"/api/maskning/{mid}/lagrum", {"lagrum": "OSL 23:2"}).status_code == 409
    rev = TestClient(client.app)
    logga_in(rev, "REVISOR")
    assert _post(rev, f"/api/maskning/{mid}/lagrum", {"lagrum": "OSL 23:2"}).status_code == 403


def test_v4_prova_om_tar_inte_bort_markeringen(env):
    client, db = env
    conn = connect(db)
    h = conn.execute("SELECT * FROM handling WHERE granskad_av IS NULL AND id IN (SELECT handling_id FROM fil "
                     "WHERE COALESCE(extraherad_text, '') != '') ORDER BY id LIMIT 1").fetchone()
    hid = h["id"]
    # AI-stödets prövning satte en markering (samma väg som MCP-verktyget sekretess_forslag_spara).
    service.sekretess_forslag_spara(conn, hid, ["OSL 23:2 st.2"], ["avsandare"], "Elevstöd.", ("AI", None))
    conn.close()
    # Någon klickar "Pröva om": medan prövningen väntar står inte "Ingen sekretess" ikryssad.
    logga_in(client, "ADMIN")
    r = client.post(f"/api/handlingar/{hid}/sekretess-forslag", headers={"X-CSRF": client.cookies.get("csrf", "")})
    assert r.status_code == 204, r.text
    conn = connect(db)
    # Klassningen kör först och hittar inget: markeringen ligger kvar.
    service.klassa(conn, hid, "x", "ALLMAN", "3.3", h["riktning"], h["inkom_at"] or "2027-01-10", h["avsandare"],
                   h["mottagare"], "Anmälan om en händelse", sekretess_lagrum=[], aktor=("AI", None))
    rad = conn.execute("SELECT sekretess_lagrum, sekretess_falt FROM handling WHERE id = ?", (hid,)).fetchone()
    conn.close()
    assert json.loads(rad[0]) == ["OSL 23:2 st.2"] and "avsandare" in json.loads(rad[1])
    s = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    assert not s.find(id="ingen-sekretess").has_attr("checked")
    assert s.find("input", attrs={"name": "sekretess_lagrum", "value": "OSL 23:2 st.2"}).has_attr("checked")
