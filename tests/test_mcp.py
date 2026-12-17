"""Tests för MCP-server: verktyg, resurser, spärrar."""
import asyncio
import sqlite3

import pytest
from starlette.testclient import TestClient

from diarium.db import init_db
from diarium.mcp_server import AuthMiddleware, mcp
from diarium.service import (
    begaran_foresla,
    gallra,
    gallring_foresla,
    handling_hamta,
    inkorg_lista,
    klassa,
    klassa_kontrollera,
    maskning_foresla,
    notifiera,
    prejudikat_sok,
    sok,
    stockholm_now,
    tagg_foresla,
    tagg_lista,
    tagg_satt,
    utkast_skapa,
)


@pytest.fixture
def db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    init_db(conn)
    yield conn
    conn.close()


def test_inkorg_hamta_sekretesslogg_och_fts_sok(db):
    """inkorg_lista, handling_hamta (+ READ-logg vid sekretess) samt FTS5-sök (specialtecken, FORE_2027, gallrad, klassa)."""
    db.execute("INSERT INTO handling (inkom_at, avsandare) VALUES ('2027-01-15T10:00:00', 'Test')")
    hid1 = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    rows = inkorg_lista(db)
    assert len(rows) == 1 and rows[0]["inkom_at"] == "2027-01-15T10:00:00"
    h1 = handling_hamta(db, hid1)
    assert h1["avsandare"] == "Test" and isinstance(h1["filer"], list)

    # Sekretessmarkerad handling loggar READ.
    db.execute("INSERT INTO handling (inkom_at, sekretess_lagrum) VALUES ('2027-01-15T10:00:00', '[\"OSL 23:2\"]')")
    hid_sek = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    handling_hamta(db, hid_sek, aktor=("AI", "test"))
    assert db.execute("SELECT COUNT(*) FROM audit_logg WHERE atgard = 'READ'").fetchone()[0] == 1

    # FTS5: vanlig sökning, specialtecken, FORE_2027, exkluderar gallrad.
    for inkom, beskr, extra_c, extra_v in (
        ("2027-01-15T10:00:00", "exempel beskrivning", "", ()),
        ("2027-01-15T10:00:00", "a-b: (c)", "", ()),
        ("2026-12-31T23:59:00", "gamla handling", ", allman_status", ("FORE_2027",)),
        ("2027-01-15T10:00:00", "gallrad text", ", gallrad_at", ("2027-01-16T10:00:00",)),
    ):
        db.execute(f"INSERT INTO handling (inkom_at, beskrivning{extra_c}) VALUES (?, ?{', ?' * len(extra_v)})",
                   (inkom, beskr, *extra_v))
        hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]
        db.execute("INSERT INTO fts_handling(rowid, beskrivning) VALUES (?, ?)", (hid, beskr))
    db.commit()
    assert len(sok(db, "exempel")) == 1
    assert len(sok(db, "a-b: (c")) == 1
    r_gamla = sok(db, "gamla")
    assert len(r_gamla) == 1 and r_gamla[0]["fore_2027"] == 1
    assert len(sok(db, "gallrad")) == 0

    # Sök efter klassa och efter gallra.
    klassa(db, hid1, "inkommen_handling", "ALLMAN", "3.1", "INKOMMEN", "2027-01-15T10:00:00",
           "Test", "Rektor", "Unik ord i beskrivning")
    assert [r["id"] for r in sok(db, "unik")] == [hid1]

    db.execute("INSERT INTO handling (inkom_at, beskrivning, bevaras_till) VALUES ('2019-01-15T10:00:00', 'gallrbar uniktext', '2026-01-01')")
    hid_g = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    db.execute("INSERT INTO fts_handling(rowid, beskrivning) VALUES (?, ?)", (hid_g, "gallrbar uniktext"))
    db.execute("INSERT INTO beslut (arende_id, typ, beslutsfattare, beslutat_at) VALUES (1, 'GALLRING', 'admin', ?)",
               (stockholm_now().isoformat(),))
    bid_g = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    db.commit()
    gallra(db, [hid_g], bid_g)
    assert len(sok(db, "gallrbar")) == 0


def test_begaran_maskning_utkast_gallring_och_notifiera(db):
    """begaran_foresla, maskning_foresla, utkast_skapa, gallring_foresla (nej/NULL/OK) och notifiera."""
    nu = stockholm_now().isoformat()
    db.execute("INSERT INTO begaran (mottagen_at, tidsmal_at) VALUES (?, ?)", (nu, nu))
    bid = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    begaran_foresla(db, bid, [{"status": "OFFENTLIG"}], aktor=("AI", "test"))
    for match, bed in (("ogiltig status", [{"status": "INVALID"}]),
                       ("lagrum", [{"status": "DELVIS"}]),
                       ("okänt lagrum", [{"status": "DELVIS", "lagrum": "FAKE"}])):
        with pytest.raises(ValueError, match=match):
            begaran_foresla(db, bid, bed, aktor=("AI", "test"))
    begaran_foresla(db, bid, [{"status": "DELVIS", "lagrum": "OSL 23:2", "motivering": "test"}], aktor=("AI", "test"))
    assert db.execute("SELECT status FROM begaran WHERE id = ?", (bid,)).fetchone()["status"] == "NY"

    db.execute("INSERT INTO fil (handling_id, sha256, skapad_at) VALUES (1, 'abc', '2027-01-01')")
    db.commit()
    with pytest.raises(ValueError, match="okänt lagrum"):
        maskning_foresla(db, 1, [{"lagrum": "FAKE"}], aktor=("AI", "test"))
    maskning_foresla(db, 1, [{"lagrum": "OSL 23:2", "sida": 1}], aktor=("AI", "test"))
    assert db.execute("SELECT status FROM maskning WHERE id = 1").fetchone()["status"] == "FORSLAG"

    utkast_skapa(db, "beslut", 1, "test text", aktor=("AI", "test"))
    assert db.execute("SELECT COUNT(*) FROM audit_logg WHERE tabell = 'utkast'").fetchone()[0] == 1

    # Gallringsförslag: framtid, NULL och OK.
    for inkom, bev, match in (("2027-01-15T10:00:00", "2035-01-01", "kan inte gallras"),
                              ("2027-01-15T10:00:00", None, "bevaras för evigt")):
        db.execute("INSERT INTO handling (inkom_at, bevaras_till) VALUES (?, ?)", (inkom, bev))
        hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]
        with pytest.raises(ValueError, match=match):
            gallring_foresla(db, [hid], aktor=("AI", "test"))
    db.execute("INSERT INTO handling (inkom_at, bevaras_till) VALUES ('2019-01-15T10:00:00', '2026-01-01')")
    hid_ok = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    db.commit()
    gallring_foresla(db, [hid_ok], aktor=("AI", "test"))
    assert db.execute("SELECT COUNT(*) FROM audit_logg WHERE tabell = 'gallringsforslag'").fetchone()[0] == 1

    with pytest.raises(ValueError, match="ogiltig roll"):
        notifiera(db, "OKAND", 1, "test", aktor=("AI", "test"))
    notifiera(db, "ADMIN", 1, "test", aktor=("AI", "test"))
    n = db.execute("SELECT * FROM notis WHERE roll = 'ADMIN'").fetchone()
    assert n is not None and n["lank"] == "/handlingar/1" and n["skal"] == "test"


def test_klassa_kontrollera_taggar_och_prejudikat(db):
    """WP1-verktyg: klassa_kontrollera (fel/ok), tagg_satt, tagg_foresla (+ near_duplicate), tagg_lista, prejudikat_sok."""
    db.execute("INSERT INTO handling (inkom_at) VALUES ('2027-01-15T10:00:00')")
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    fel = klassa_kontrollera(db, hid, "inkommen_handling", "OGILTIG", "3.1",
                             "INKOMMEN", "2027-01-15T10:00:00", "Test", "Rektor", "Test")
    assert any("ogiltig allman_status" in f for f in fel)
    assert db.execute("SELECT process_kod FROM handling WHERE id = ?", (hid,)).fetchone()["process_kod"] is None
    assert klassa_kontrollera(db, hid, "inkommen_handling", "ALLMAN", "3.1",
                              "INKOMMEN", "2027-01-15T10:00:00", "Test", "Rektor", "Test") == []

    db.execute("INSERT INTO tagg (namn, facett, godkand) VALUES ('testtagg', 'facett1', 1), ('tagg2', 'facett2', 1), ('ogodkand', 'facett1', 0)")
    db.commit()
    tagg_satt(db, hid, ["testtagg"], aktor=("AI", "test"))
    assert db.execute("SELECT t.namn FROM handling_tagg ht JOIN tagg t ON ht.tagg_id = t.id WHERE ht.handling_id = ?", (hid,)).fetchone()["namn"] == "testtagg"
    with pytest.raises(ValueError, match="ogodkända taggar"):
        tagg_satt(db, hid, ["ogodkand_tagg"], aktor=("AI", "test"))
    assert tagg_foresla(db, "ny_tagg", "test", "Testmotivering", aktor=("AI", "test"))["status"] == "created"
    assert db.execute("SELECT godkand FROM tagg WHERE namn = 'ny_tagg'").fetchone()["godkand"] == 0
    assert tagg_foresla(db, "testtaggg", "test", "Test", aktor=("AI", "test"))["status"] == "near_duplicate"
    res_f = tagg_lista(db, "facett1")
    assert len(res_f) == 1 and res_f[0]["namn"] == "testtagg"

    db.execute("INSERT INTO handling (inkom_at, beskrivning, granskad_av, granskad_at) VALUES ('2027-01-15T10:00:00', 'prejudikat text', 'admin', '2027-01-15T10:00:00')")
    db.execute("INSERT INTO handling (inkom_at, beskrivning) VALUES ('2027-01-15T10:00:00', 'prejudikat text')")
    db.commit()
    prej = prejudikat_sok(db, text="prejudikat")
    assert len(prej) == 1 and prej[0]["granskad_av"] == "admin"


def test_mcp_verktyg_forbjudna_och_resurser():
    """Exakt verktygslista, inga förbjudna verktyg och alla 5 statiska resurser."""
    tools = mcp._tool_manager._tools
    tool_names = set(tools.keys())
    expected = {
        "inkorg_lista", "handling_hamta", "handling_klassa", "sok", "arende_sok",
        "begaran_skapa", "begaran_foresla", "begaran_vantande", "begaran_ai_klar", "begaran_sok",
        "begaran_att_granska", "begaran_handling_granskad",
        "maskning_foresla", "maskning_visa",
        "utkast_skapa", "rattelse_foresla", "gallring_foresla", "notifiera",
        "sekretess_att_prova", "sekretess_forslag_spara",
        "mall_sok", "mall_hamta", "prejudikat_sok", "klassa_kontrollera",
        "tagg_lista", "tagg_satt", "tagg_foresla", "uppdrag_hamta", "wiki_sok",
        "ocr_vantande", "ocr_spara",
        "sakerhetskopia_status", "sakerhetskopia_starta", "sakerhetskopia_jobb",
        "sakerhetskopia_lista", "sakerhetskopia_andra_installning", "sakerhetskopia_lagg_till_nyckel",
        "sakerhetskopia_aterstall", "sakerhetskopia_ta_bort_paket", "sakerhetskopia_godkannande",
        "tjanst_vantande", "tjanst_ai_klar", "tjanst_kandidater",
    }
    assert tool_names == expected and len(tools) >= 24
    assert "klagomal_muntligt_yttrande" not in tool_names, "muntligt yttrande kräver Ja/Nej i appen"
    for name in ("exportera", "export", "radera", "delete", "slang", "send", "email", "internet", "sok_internet", "ldap", "api"):
        assert not any(name in t for t in tool_names), f"förbjudet verktyg: {name}"
    for tool in ("exportera", "radera", "send_email", "skicka_externt", "change_role", "change_settings"):
        assert tool not in tools
    assert not {"arende_skapa", "handling_koppla", "arende_avsluta"} & tool_names

    resources = mcp._resource_manager._resources
    assert len(resources) == 5
    for res in ("manual://handbok", "manual://sekretesskatalog", "manual://ihp", "manual://mallar", "config://lage"):
        assert res in resources


def test_mcp_auth_401_och_schema_utan_token_eller_modell():
    """AuthMiddleware ger 401 utan header och inget MCP-verktyg tar token eller modell."""
    async def dummy_app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": [[b"content-type", b"text/plain"]]})
        await send({"type": "http.response.body", "body": b"ok"})

    assert TestClient(AuthMiddleware(dummy_app)).get("/health").status_code == 401
    for t in asyncio.run(mcp.list_tools()):
        props = set(t.inputSchema.get("properties", {}))
        assert not props & {"token", "modell"}, (t.name, props)


def test_mcp_argument_frivilliga_falt_och_larm_null():
    """MCP-verktygens arg_model godtar null för alla frivilliga fält, inklusive larm=None i handling_klassa/klassa_kontrollera."""
    import inspect

    def _modell(namn):
        return mcp._tool_manager._tools[namn].fn_metadata.arg_model

    def _prov(f):
        t = str(f.annotation)
        return 1 if "int" in t else ([] if "list" in t else ({} if "dict" in t else (False if "bool" in t else "x")))

    for namn in ("handling_klassa", "klassa_kontrollera"):
        _modell(namn).model_validate({
            "id": 1, "avsikt": "inkommen_handling", "allman_status": "ALLMAN", "process_kod": "9.9",
            "riktning": "INKOMMEN", "datum": "2026-09-24", "avsandare": "A", "mottagare": "B",
            "beskrivning": "Test", "sekretess_lagrum": None, "sekretess_falt": None, "motivering": None, "larm": None,
        })
    for namn, verktyg in mcp._tool_manager._tools.items():
        for p in inspect.signature(verktyg.fn).parameters.values():
            if p.default is None:
                modell = _modell(namn)
                assert not modell.model_fields[p.name].is_required(), (namn, p.name)
                prov = {n: _prov(f) for n, f in modell.model_fields.items() if f.is_required()}
                prov[p.name] = None
                modell.model_validate(prov)
