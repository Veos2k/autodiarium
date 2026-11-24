"""Revisorn och den maskerade versionen av ett dokument (RV2, docs/plan/2026-11-02_ux_genomgang_alla_roller.md).
Hela vägen genom HTTP: registratorn maskar, rektorn beslutar, revisorn öppnar filen (granskningen 2026-11-18)."""
import os

from test_api import db_path, client, admin_headers, besluts_stepup_headers  # noqa: F401

from diarium.db import connect

REVISOR = {"Authorization": "Bearer testrevisor"}


def _maskerat_beslut(client, sekretess_utlamnas):
    import pymupdf
    from diarium.intake import ingest
    from diarium.store import get_store
    from diarium.service import klassa, maskning_foresla
    store = get_store()
    conn = connect(os.environ["DIARIUM_DB"])
    doc = pymupdf.open()
    sida = doc.new_page()
    sida.insert_text((100, 100), "Elsa Andersson 3B", fontsize=12)
    sida.insert_text((100, 300), "Diagnos: utredd av BUP", fontsize=12)
    pdf = doc.tobytes()
    doc.close()
    hid = ingest(conn, store, pdf, "Utredning Elsa A.pdf", "application/pdf")
    klassa(conn, hid, "inkommen_handling", "ALLMAN", "3.1", "INKOMMEN", "2027-01-15T10:00:00", "Avsändare", "Rektor",
           "Utredning", ["OSL 23:2"], ["avsandare"])
    fid = conn.execute("SELECT id FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'", (hid,)).fetchone()["id"]
    maskning_foresla(conn, fid, [{"sida": 0, "x0": 95, "y0": 85, "x1": 400, "y1": 105, "lagrum": "OSL 23:2"},
                                 {"sida": 0, "x0": 95, "y0": 285, "x1": 400, "y1": 305, "lagrum": "OSL 23:2"}],
                     aktor=("AI", "test"))
    mid = [r["id"] for r in conn.execute("SELECT id FROM maskning WHERE fil_id = ? ORDER BY id", (fid,))]
    for m in mid:
        assert client.post(f"/api/maskningar/{m}/godkann", headers=besluts_stepup_headers()).status_code == 200
    beg = client.post("/api/begaran", headers=admin_headers(), json={"text": "Begäran", "kanal": "TELEFON"}).json()
    assert client.post(f"/api/begaran/{beg['id']}/handlingar", headers=admin_headers(),
                       data={"handling_ids": [hid]}).status_code == 200
    data = {"typ": "DELVIS_AVSLAG", "fil_ids": [fid], "maskning_ids": mid, "lagrum": ["OSL 23:2"],
            "motivering": "Uppgifterna om eleven omfattas av sekretess.", "onskad_form": "HAMTAS",
            "onskad_form_vald": True,
            "checklista": {"andra_system": True, "lagrum_varje_ruta": True, "resten_lamnas_ut": True}}
    data["sekretess_utlamnas"] = "1" if sekretess_utlamnas else "nej"
    r = client.post(f"/api/begaran/{beg['id']}/beslut", headers=besluts_stepup_headers(), json=data)
    assert r.status_code == 200, r.text[:300]
    conn.close()
    return hid, fid


def test_revisorn_far_den_maskerade_versionen_inte_originalet(client):
    import pymupdf
    hid, fid = _maskerat_beslut(client, sekretess_utlamnas=False)
    r = client.get(f"/filer/{fid}?skal=stickprov", headers=REVISOR)
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/pdf")
    text = pymupdf.open(stream=r.content)[0].get_text()
    assert "Elsa Andersson" not in text and "BUP" not in text
    assert "Elsa" not in r.headers.get("content-disposition", "")    # filnamnet kan ha ett namn
    sida = client.get(f"/handlingar/{hid}", headers=REVISOR).text
    assert "Utredning Elsa" not in sida and "Maskerad version" in sida
    # Registratorn får originalet som förut.
    r = client.get(f"/filer/{fid}", headers=admin_headers())
    assert r.status_code == 200 and "Elsa Andersson" in pymupdf.open(stream=r.content)[0].get_text()


def test_revisorn_far_inte_en_version_maskerad_for_en_part(client):
    """En maskerad version till en vårdnadshavare kan ha kvar elevens uppgifter: sekretessen lämnades ut till hen.
    Den är inte maskerad för andra, och revisorn får den inte. Samma regel som portalen (bladdra.publika_maskade)."""
    from bs4 import BeautifulSoup
    hid, fid = _maskerat_beslut(client, sekretess_utlamnas=True)
    assert client.get(f"/filer/{fid}?skal=stickprov", headers=REVISOR).status_code == 403
    filer_del = BeautifulSoup(client.get(f"/handlingar/{hid}", headers=REVISOR).text, "html.parser").find(id="filer")
    assert not filer_del.select("a"), "partsmaskerad version ska inte visas som klickbar länk för revisorn"
