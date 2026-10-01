"""Gate (senior): AI:n anger TEXT att maska; servern hittar rutorna i PDF:en. Rör inte filen."""
import pymupdf
import pytest

from diarium import service as s
from diarium.db import connect, init_db
from diarium.intake import ingest
from diarium.redact import apply_redactions
from diarium.store import Store


@pytest.fixture
def miljo(tmp_path):
    conn = connect(str(tmp_path / "d.db"))
    init_db(conn)
    store = Store(str(tmp_path / "obj"))
    pdf = pymupdf.open()
    p1 = pdf.new_page()
    p1.insert_text((72, 100), "Utredning. Elevens namn: Elsa Svensson, åk 4B.", fontsize=11)
    p2 = pdf.new_page()
    p2.insert_text((72, 200), "Samtal med Elsa Svensson och vårdnadshavare.", fontsize=11)
    p2.insert_text((72, 300), "Rektor beslutar om åtgärder.", fontsize=11)
    hid = ingest(conn, store, pdf.tobytes(), "utredning.pdf", "application/pdf", aktor=("ANVANDARE", "1"))
    fil = conn.execute("SELECT id, sha256 FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'", (hid,)).fetchone()
    return conn, store, fil["id"], fil["sha256"]


def rutor(conn, fil_id):
    return [dict(r) for r in conn.execute(
        "SELECT sida, x0, y0, x1, y1, lagrum FROM maskning WHERE fil_id = ? ORDER BY sida, y0", (fil_id,))]


def test_text_ger_en_ruta_per_traff_pa_alla_sidor(miljo):
    conn, store, fid, _ = miljo
    s.maskning_foresla(conn, fid, [{"text": "Elsa Svensson", "lagrum": "OSL 23:2"}], store=store)
    r = rutor(conn, fid)
    assert [x["sida"] for x in r] == [0, 1], "sida räknas från 0, som i redact.py"
    assert all(x["lagrum"] == "OSL 23:2" for x in r)
    assert 90 < r[0]["y1"] < 110 and r[0]["x0"] > 72, "rutan ligger på namnet, inte på raden före"


def test_text_pa_angiven_sida(miljo):
    conn, store, fid, _ = miljo
    s.maskning_foresla(conn, fid, [{"text": "Elsa Svensson", "sida": 1, "lagrum": "OSL 23:2"}], store=store)
    assert [x["sida"] for x in rutor(conn, fid)] == [1]


def test_text_som_inte_finns_ger_fel_och_inget_sparas(miljo):
    conn, store, fid, _ = miljo
    with pytest.raises(ValueError, match="hittades inte"):
        s.maskning_foresla(conn, fid, [{"text": "Elsa Svensson", "lagrum": "OSL 23:2"},
                                       {"text": "Kalle Anka", "lagrum": "OSL 23:2"}], store=store)
    assert rutor(conn, fid) == []


def test_maskning_fran_text_tar_bort_namnet(miljo):
    conn, store, fid, sha = miljo
    s.maskning_foresla(conn, fid, [{"text": "Elsa Svensson", "lagrum": "OSL 23:2"}], store=store)
    ut = apply_redactions(store.read(sha), rutor(conn, fid))
    assert b"Elsa" not in ut
    doc = pymupdf.open(stream=ut)
    assert len(doc) == 2 and not "".join(p.get_text() for p in doc).strip(), "rastrerad, ingen text kvar"


def test_koordinater_fungerar_fortfarande(miljo):
    conn, store, fid, _ = miljo
    s.maskning_foresla(conn, fid, [{"sida": 0, "x0": 70, "y0": 280, "x1": 300, "y1": 305, "lagrum": "OSL 23:2"}])
    assert len(rutor(conn, fid)) == 1


def test_mcp_verktyget_beskriver_text():
    from diarium import mcp_server
    import inspect
    doc = inspect.getdoc(mcp_server.tool_maskning_foresla) or ""
    assert "text" in doc and "sida" in doc


def test_ruta_som_nuddar_raden_ovanfor_ger_inget_falskt_larm():
    """Användarens fel 2026-10-01: "text kvar under maskning sida 0" när en ruta nuddade raden ovanför eller nedanför.
    Raderna runt rutan syns och ska synas. Bara det som ligger i rutan tas bort."""
    import pymupdf
    from diarium.redact import apply_redactions
    d = pymupdf.open()
    p = d.new_page()
    for i, rad in enumerate(["Skolinspektionen har tagit emot", "ett klagomål om Elias Lindström", "Vårdnadshavaren anser att"]):
        p.insert_text((60, 210 + i * 14), rad, fontsize=11)
    namn = p.search_for("Elias Lindström")[0]
    ruta = pymupdf.Rect(namn.x0, namn.y0 - 3, namn.x1, namn.y1 + 3)  # större än raden: nuddar raderna runt
    assert "tagit" in p.get_textbox(ruta) or "anser" in p.get_textbox(ruta), "testet ska nudda en annan rad"
    ut = apply_redactions(d.tobytes(), [{"sida": 0, "x0": ruta.x0, "y0": ruta.y0, "x1": ruta.x1, "y1": ruta.y1, "lagrum": "OSL 23:2 st.2"}])
    assert ut.startswith(b"%PDF")
