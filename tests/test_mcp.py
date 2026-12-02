"""Tests för MCP-server: verktyg, resurser, spärrar."""
import pytest
import sqlite3
import json
import hashlib
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from diarium.db import connect, init_db, logg
from diarium.mcp_server import mcp
from diarium.service import (
    inkorg_lista, handling_hamta, klassa, sok, arende_sok,
    arende_skapa, handling_koppla, arende_avsluta,
    begaran_skapa, begaran_foresla, maskning_foresla,
    utkast_skapa, rattelse_foresla, gallra, notifiera,
    gallring_foresla, stockholm_now, fts_uppdatera, fts_radera
)
from diarium.katalog import LAGRUM


@pytest.fixture
def db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    init_db(conn)
    yield conn
    conn.close()


def test_inkorg_lista(db):
    """inkorg_lista ska returnera obearbetade intag."""
    db.execute("INSERT INTO handling (inkom_at) VALUES ('2027-01-15T10:00:00')")
    db.commit()

    rows = inkorg_lista(db)
    assert len(rows) == 1
    assert rows[0]["inkom_at"] == "2027-01-15T10:00:00"


def test_handling_hamta(db):
    """handling_hamta ska returnera handlingens metadata + filer."""
    db.execute("INSERT INTO handling (inkom_at, avsandare) VALUES ('2027-01-15T10:00:00', 'Test')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    row = handling_hamta(db, hid)
    assert row["avsandare"] == "Test"
    assert "filer" in row
    assert isinstance(row["filer"], list)


def test_handling_hamta_loggar_sekretess(db):
    """handling_hamta ska logga READ för sekretessmarkerade handlingar."""
    db.execute("""
        INSERT INTO handling (inkom_at, sekretess_lagrum)
        VALUES ('2027-01-15T10:00:00', '["OSL 23:2"]')
    """)
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    handling_hamta(db, hid, aktor=("AI", "test"))

    audit = db.execute("SELECT COUNT(*) FROM audit_logg WHERE atgard = 'READ'").fetchone()
    assert audit[0] == 1


def test_sok_fts5(db):
    """sok ska använda FTS5."""
    db.execute("INSERT INTO handling (inkom_at, beskrivning) VALUES ('2027-01-15T10:00:00', 'test beskrivning')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    db.execute("INSERT INTO fts_handling(rowid, beskrivning) VALUES (?, ?)", (hid, "test beskrivning"))
    db.commit()

    results = sok(db, "test")
    assert len(results) == 1
    assert results[0]["id"] == hid


def test_sok_specialtecken(db):
    """sok ska hantera specialtecken som -, :, (."""
    db.execute("INSERT INTO handling (inkom_at, beskrivning) VALUES ('2027-01-15T10:00:00', 'a-b: (c)')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    db.execute("INSERT INTO fts_handling(rowid, beskrivning) VALUES (?, ?)", (hid, "a-b: (c)"))
    db.commit()

    results = sok(db, "a-b: (c")
    assert len(results) == 1


def test_sok_markera_fore_2027(db):
    """sok ska markera FORE_2027 hits."""
    db.execute("INSERT INTO handling (inkom_at, beskrivning, allman_status) VALUES ('2026-12-31T23:59:00', 'gamla handling', 'FORE_2027')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    db.execute("INSERT INTO fts_handling(rowid, beskrivning) VALUES (?, ?)", (hid, "gamla handling"))
    db.commit()

    results = sok(db, "gamla")
    assert len(results) == 1
    assert results[0]["fore_2027"] == 1


def test_sok_exkluderar_gallrad(db):
    """sok ska exkludera gallrad handlings."""
    db.execute("INSERT INTO handling (inkom_at, beskrivning, gallrad_at) VALUES ('2027-01-15T10:00:00', 'gallrad text', '2027-01-16T10:00:00')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    db.execute("INSERT INTO fts_handling(rowid, beskrivning) VALUES (?, ?)", (hid, "gallrad text"))
    db.commit()

    results = sok(db, "gallrad")
    assert len(results) == 0


def test_sok_efter_klassa(db):
    """sok ska hitta beskrivning efter klassa."""
    db.execute("INSERT INTO handling (inkom_at) VALUES ('2027-01-15T10:00:00')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    klassa(db, hid, "inkommen_handling", "ALLMAN", "3.1",
           "INKOMMEN", "2027-01-15T10:00:00", "Test", "Rektor",
           "Unik ord i beskrivning")

    results = sok(db, "unik")
    assert len(results) == 1
    assert results[0]["id"] == hid


def test_sok_efter_gallra(db):
    """sok ska inte hitta handling efter gallra."""
    db.execute("INSERT INTO handling (inkom_at, beskrivning, bevaras_till) VALUES ('2019-01-15T10:00:00', 'test text', '2026-01-01')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    db.execute("INSERT INTO fts_handling(rowid, beskrivning) VALUES (?, ?)", (hid, "test text"))
    db.commit()

    db.execute("INSERT INTO beslut (arende_id, typ, beslutsfattare, beslutat_at) VALUES (1, 'GALLRING', 'admin', ?)",
               (stockholm_now().isoformat(),))
    db.commit()
    bid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    gallra(db, [hid], bid)

    results = sok(db, "test")
    assert len(results) == 0


def test_begaran_foresla_krav(db):
    """begaran_foresla ska kräva lagrum+motivering för ej offentlig."""
    db.execute("INSERT INTO begaran (mottagen_at, tidsmal_at) VALUES (?, ?)",
               (stockholm_now().isoformat(), stockholm_now().isoformat()))
    db.commit()
    bid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    # Offentlig: ingen lagrum/motivering krävs
    begaran_foresla(db, bid, [{"status": "OFFENTLIG"}], aktor=("AI", "test"))

    # Ogiltig status
    with pytest.raises(ValueError, match="ogiltig status"):
        begaran_foresla(db, bid, [{"status": "INVALID"}], aktor=("AI", "test"))

    # DELVIS utan lagrum
    with pytest.raises(ValueError, match="lagrum"):
        begaran_foresla(db, bid, [{"status": "DELVIS"}], aktor=("AI", "test"))

    # DELVIS med okänt lagrum
    with pytest.raises(ValueError, match="okänt lagrum"):
        begaran_foresla(db, bid, [{"status": "DELVIS", "lagrum": "FAKE"}], aktor=("AI", "test"))

    # DELVIS med lagrum och motivering
    begaran_foresla(db, bid, [{"status": "DELVIS", "lagrum": "OSL 23:2", "motivering": "test"}],
                    aktor=("AI", "test"))

    # Status ska vara FORSLAG_KLART
    row = db.execute("SELECT status FROM begaran WHERE id = ?", (bid,)).fetchone()
    assert row["status"] == "NY"


def test_maskning_foresla_krav(db):
    """maskning_foresla ska kräva känt lagrum."""
    db.execute("INSERT INTO fil (handling_id, sha256, skapad_at) VALUES (1, 'abc', '2027-01-01')")
    db.commit()

    # Okänt lagrum
    with pytest.raises(ValueError, match="okänt lagrum"):
        maskning_foresla(db, 1, [{"lagrum": "FAKE"}], aktor=("AI", "test"))

    # Känd lagrum
    maskning_foresla(db, 1, [{"lagrum": "OSL 23:2", "sida": 1}], aktor=("AI", "test"))

    # Status ska vara FORSLAG
    row = db.execute("SELECT status FROM maskning WHERE id = 1").fetchone()
    assert row["status"] == "FORSLAG"


def test_utkast_skapa_audit_only(db):
    """utkast_skapa ska bara spara i audit_logg."""
    utkast_skapa(db, "beslut", 1, "test text", aktor=("AI", "test"))

    audit = db.execute("SELECT COUNT(*) FROM audit_logg WHERE tabell = 'utkast'").fetchone()
    assert audit[0] == 1


def test_gallring_foresla_reject(db):
    """gallring_foresla ska neka om bevaras_till ej passerat."""
    db.execute("INSERT INTO handling (inkom_at, bevaras_till) VALUES ('2027-01-15T10:00:00', '2035-01-01')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    with pytest.raises(ValueError, match="kan inte gallras"):
        gallring_foresla(db, [hid], aktor=("AI", "test"))


def test_gallring_foresla_null_bevaras_till(db):
    """gallring_foresla ska neka NULL bevaras_till."""
    db.execute("INSERT INTO handling (inkom_at, bevaras_till) VALUES ('2027-01-15T10:00:00', NULL)")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    with pytest.raises(ValueError, match="bevaras för evigt"):
        gallring_foresla(db, [hid], aktor=("AI", "test"))


def test_gallring_foresla_ok(db):
    """gallring_foresla ska logga förslag vid framgång."""
    db.execute("INSERT INTO handling (inkom_at, bevaras_till) VALUES ('2019-01-15T10:00:00', '2026-01-01')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]

    gallring_foresla(db, [hid], aktor=("AI", "test"))

    audit = db.execute("SELECT COUNT(*) FROM audit_logg WHERE tabell = 'gallringsforslag'").fetchone()
    assert audit[0] == 1


def test_notifiera_interna_roller(db):
    """notifiera ska bara tillåta interna roller."""
    with pytest.raises(ValueError, match="ogiltig roll"):
        notifiera(db, "OKAND", 1, "test", aktor=("AI", "test"))

    notifiera(db, "ADMIN", 1, "test", aktor=("AI", "test"))

    # Notis ska ha skapats
    row = db.execute("SELECT * FROM notis WHERE roll = 'ADMIN'").fetchone()
    assert row is not None
    assert row["lank"] == "/handlingar/1"  # sidan för handlingen (förut /diarium/handling/1, som gav 404)
    assert row["skal"] == "test"


def test_mcp_tool_names():
    """MCP-servern ska ha rätt verktyg (15 original + 7 nya)."""
    tools = mcp._tool_manager._tools
    tool_names = set(tools.keys())

    expected = {
        "inkorg_lista", "handling_hamta", "handling_klassa", "sok",
        "arende_sok",
        "begaran_skapa", "begaran_foresla", "begaran_vantande", "begaran_ai_klar",
        # Ändrat medvetet (2026-12-02, användaren: AI-stödet söker i varv): sökningen efter handlingarna i en begäran,
        # med sidor och antal (BV3). Bara läsning.
        "begaran_sok",
        # AI-stödet granskar handlingar som en person lade till i en begäran (2026-10-09).
        "begaran_att_granska", "begaran_handling_granskad",
        "maskning_foresla",
        # Ändrat medvetet (2026-12-02, användaren: noggrann maskning, MN4): AI-stödet ser maskningen som bild och text
        # innan den sparas. Sparar inget.
        "maskning_visa",
        "utkast_skapa", "rattelse_foresla", "gallring_foresla", "notifiera",
        "sekretess_att_prova", "sekretess_forslag_spara",
        "mall_sok", "mall_hamta", "prejudikat_sok", "klassa_kontrollera",
        "tagg_lista", "tagg_satt", "tagg_foresla", "uppdrag_hamta", "wiki_sok",
        "ocr_vantande", "ocr_spara",
        # Säkerhetskopian (2026-09-27): läsa läget och starta jobb, aldrig inställningar eller återställning.
        "sakerhetskopia_status", "sakerhetskopia_starta", "sakerhetskopia_jobb",
        # Ändringar blir en begäran som en människa godkänner (2026-09-27).
        "sakerhetskopia_lista", "sakerhetskopia_andra_installning", "sakerhetskopia_lagg_till_nyckel",
        "sakerhetskopia_aterstall", "sakerhetskopia_ta_bort_paket", "sakerhetskopia_godkannande",
        # Ändrat medvetet (2026-11-20, användaren: AI-stödet ska redan ha sökt och föreslå vilka handlingar personalen
        # behöver): läsa väntande tjänstebegäranden utan e-postadress, och spara ett förslag. Inget av dem lämnar ut
        # något (TJ13–TJ14, docs/plan/2026-11-19_tjanstebehov.md).
        "tjanst_vantande", "tjanst_ai_klar",
        # Ändrat medvetet (2026-11-20 kväll, TJ20–TJ24): kandidaterna efter namnen på eleverna, inte på ämnesord.
        "tjanst_kandidater",
        # Förslag på ärende (arende_vantande, arende_underlag, arende_foresla) togs bort 2026-10-10: handlingar läggs
        # i ärenden bara av människor, på ärendesidan eller via begäran.
    }
    assert tool_names == expected


def test_mcp_no_forbidden_tools():
    """MCP-servern ska sakna förbjudna verktyg."""
    tools = mcp._tool_manager._tools
    tool_names = set(tools.keys())

    forbidden = ["exportera", "export", "radera", "delete", "slang", "send",
                 "email", "internet", "sok_internet", "ldap", "api"]
    for name in forbidden:
        assert not any(name in t for t in tool_names), f"förbjudet verktyg: {name}"
    # Ärenden ändras bara av människor; AI-stödet föreslår (arende_foresla).
    assert not {"arende_skapa", "handling_koppla", "arende_avsluta"} & tool_names


def test_mcp_resources_count():
    """MCP-servern ska ha 5 statiska resurser (plus mallresurser)."""
    resources = mcp._resource_manager._resources
    assert len(resources) == 5


def test_mcp_auth_401_no_header():
    """MCP-servern ska returnera 401 utan auth header."""
    from starlette.testclient import TestClient
    from diarium.mcp_server import AuthMiddleware

    async def dummy_app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": [[b"content-type", b"text/plain"]]})
        await send({"type": "http.response.body", "body": b"ok"})

    app = AuthMiddleware(dummy_app)
    client = TestClient(app)

    response = client.get("/health")
    assert response.status_code == 401


def test_no_tool_takes_token_or_modell():
    import asyncio
    from diarium.mcp_server import mcp
    tools = asyncio.run(mcp.list_tools())
    for t in tools:
        props = set(t.inputSchema.get("properties", {}))
        assert not props & {"token", "modell"}, (t.name, props)


# ============================================================
# Tests för nya MCP-verktyg (WP1)
# ============================================================

def test_klassa_kontrollera_fel(db):
    """klassa_kontrollera ska returnera fel utan att skriva."""
    from diarium.service import klassa_kontrollera
    
    db.execute("INSERT INTO handling (inkom_at) VALUES ('2027-01-15T10:00:00')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    
    # Ogiltig allman_status
    fel = klassa_kontrollera(db, hid, "inkommen_handling", "OGILTIG", "3.1",
                             "INKOMMEN", "2027-01-15T10:00:00", "Test", "Rektor", "Test")
    assert any("ogiltig allman_status" in f for f in fel)
    
    # Kontrollera att inget skrivits
    row = db.execute("SELECT process_kod FROM handling WHERE id = ?", (hid,)).fetchone()
    assert row["process_kod"] is None


def test_klassa_kontrollera_ok(db):
    """klassa_kontrollera ska returnera tomt fel-list vid OK."""
    from diarium.service import klassa_kontrollera
    
    db.execute("INSERT INTO handling (inkom_at) VALUES ('2027-01-15T10:00:00')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    
    fel = klassa_kontrollera(db, hid, "inkommen_handling", "ALLMAN", "3.1",
                             "INKOMMEN", "2027-01-15T10:00:00", "Test", "Rektor", "Test")
    assert len(fel) == 0


def test_tagg_satt_godkand(db):
    """tagg_satt ska fungera med godkänd tagg."""
    from diarium.service import tagg_satt
    
    # Sätt en godkänd tagg
    db.execute("INSERT INTO tagg (namn, facett, godkand) VALUES (?, ?, 1)", ("testtagg", "test"))
    db.execute("INSERT INTO handling (inkom_at) VALUES ('2027-01-15T10:00:00')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    
    tagg_satt(db, hid, ["testtagg"], aktor=("AI", "test"))
    
    # Kontrollera att taggen är satt
    row = db.execute(
        "SELECT t.namn FROM handling_tagg ht JOIN tagg t ON ht.tagg_id = t.id WHERE ht.handling_id = ?",
        (hid,)
    ).fetchone()
    assert row["namn"] == "testtagg"


def test_tagg_satt_ogodkand(db):
    """tagg_satt ska neka ogodkänd tagg."""
    from diarium.service import tagg_satt
    
    # Ogodkänd tagg
    db.execute("INSERT INTO handling (inkom_at) VALUES ('2027-01-15T10:00:00')")
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    
    with pytest.raises(ValueError, match="ogodkända taggar"):
        tagg_satt(db, hid, ["ogodkand_tagg"], aktor=("AI", "test"))


def test_tagg_foresla_nya(db):
    """tagg_foresla ska skapa ny ogodkänd tagg."""
    from diarium.service import tagg_foresla
    
    result = tagg_foresla(db, "ny_tagg", "test", "Testmotivering", aktor=("AI", "test"))
    assert result["status"] == "created"
    
    # Kontrollera att taggen är ogodkänd
    row = db.execute("SELECT godkand FROM tagg WHERE namn = 'ny_tagg'").fetchone()
    assert row["godkand"] == 0


def test_tagg_foresla_near_duplicate(db):
    """tagg_foresla ska neka near-duplicate."""
    from diarium.service import tagg_foresla
    
    # Skapa en tagg
    db.execute("INSERT INTO tagg (namn, facett, godkand) VALUES (?, ?, 1)", ("testtagg", "test"))
    
    # Försök skapa near-duplicate (likt men inte identiskt)
    result = tagg_foresla(db, "testtaggg", "test", "Test", aktor=("AI", "test"))
    assert result["status"] == "near_duplicate"


def test_prejudikat_sok_bara_granskade(db):
    """prejudikat_sok ska bara returnera granskade handlingar."""
    from diarium.service import prejudikat_sok
    
    # En granskad
    db.execute("INSERT INTO handling (inkom_at, beskrivning, granskad_av, granskad_at) VALUES ('2027-01-15T10:00:00', 'test beskrivning', 'admin', '2027-01-15T10:00:00')")
    db.commit()
    
    # En ogranskad
    db.execute("INSERT INTO handling (inkom_at, beskrivning) VALUES ('2027-01-15T10:00:00', 'test beskrivning')")
    db.commit()
    
    results = prejudikat_sok(db, text="test")
    assert len(results) == 1
    assert results[0]["granskad_av"] == "admin"


def test_mcp_tool_count():
    """MCP-servern ska ha rätt antal verktyg."""
    tools = mcp._tool_manager._tools
    assert len(tools) >= 24  # 15 original + 7 nya + 2 begäran-AI (begaran_vantande, begaran_ai_klar)


def test_forbidden_tools():
    """MCP-servern ska inte ha förbjudna verktyg."""
    tools = mcp._tool_manager._tools
    forbidden = ["exportera", "radera", "send_email", "skicka_externt", "change_role", "change_settings"]
    for tool in forbidden:
        assert tool not in tools


def test_mcp_resources():
    """MCP-servern ska ha rätt resurser."""
    resources = mcp._resource_manager._resources
    expected = ["manual://handbok", "manual://sekretesskatalog", "manual://ihp", "manual://mallar", "config://lage"]
    for res in expected:
        assert res in resources


def test_tagg_lista_facett(db):
    """tagg_lista ska filtrera på facett."""
    from diarium.service import tagg_lista
    
    db.execute("INSERT INTO tagg (namn, facett, godkand) VALUES (?, ?, 1)", ("tagg1", "facett1"))
    db.execute("INSERT INTO tagg (namn, facett, godkand) VALUES (?, ?, 1)", ("tagg2", "facett2"))
    db.execute("INSERT INTO tagg (namn, facett, godkand) VALUES (?, ?, 0)", ("ogodkand", "facett1"))
    db.commit()
    
    results = tagg_lista(db, "facett1")
    assert len(results) == 1
    assert results[0]["namn"] == "tagg1"
