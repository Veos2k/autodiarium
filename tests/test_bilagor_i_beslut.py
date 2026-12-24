"""Bilagorna i ett mejl prövas, maskas och lämnas ut som mejlet självt (användaren 2026-12-24).

Förut visade sidan Beslut bara mejlet. Utan maskning lämnades mejlfilen ut med bilagorna inuti, fast ingen hade sett dem.
Med maskning följde bilagorna inte med alls, och ingen sa det."""
import io
import json
import sqlite3
import zipfile
from email.message import EmailMessage

import pymupdf as fitz
from bs4 import BeautifulSoup

from test_begaran_ko import _beslut, _klient
from test_overklagande import _overklaga, _overklagande_pdf, _pdf_text, _beslutat, _form, _yttrande
from test_ui_flows import KOD, env, rader  # noqa: F401

BEGARAN = 1  # journalisten: offentliga handlingar


def _pdf(text):
    d = fitz.open()
    d.new_page().insert_text((72, 72), text)
    return d.tobytes()


def _mejl(text="Hej! Se bilagan.", bilagor=(("utlatande.pdf", _pdf("Utlatande om Elin Berg"), "attachment"),)):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Message-ID"] = "a@post.example", "skolan@post.example", "Utlåtande", f"<{abs(hash(text))}@x>"
    m.set_content(text)
    for namn, data, sort in bilagor:
        m.add_attachment(data, maintype="application", subtype="pdf", filename=namn, disposition=sort)
    return m.as_bytes()


def _i_begaran(db, data, bid=BEGARAN):
    """Mejlet finns i diariet och ligger i begäran. Svarar med handlingens id."""
    from diarium.api import get_db
    from diarium.intake import ingest
    from diarium.store import get_store
    conn = get_db()
    hid = ingest(conn, get_store(), data, "utlatande.eml", "application/eml", kanal="MEJL")
    conn.execute("UPDATE handling SET beskrivning = 'Utlåtande', allman_status = 'ALLMAN', granskad_av = 'Rita', granskad_at = '2026-10-01', sekretess_lagrum = '[]' WHERE id = ?", (hid,))
    conn.execute("INSERT INTO begaran_handling (begaran_id, handling_id, status, kalla) VALUES (?, ?, 'OFFENTLIG', 'AI')", (bid, hid))
    conn.commit()
    conn.close()
    return hid


def _paket(c, bid):
    r = c.get(f"/api/beslut/{bid}/paket")
    assert r.status_code == 200, r.text
    z = zipfile.ZipFile(io.BytesIO(r.content))
    return {n: z.read(n) for n in z.namelist()}


def _texter(paket):
    return {n: "".join(s.get_text() for s in fitz.open(stream=d, filetype="pdf")) for n, d in paket.items() if n.endswith(".pdf")}


def _ruta(c, fil_id, text):
    r = _form(c, "/api/maskning", {"fil_id": str(fil_id), "text": text, "lagrum": "OSL 23:2 st.2"})
    assert r.status_code == 200, r.text


def test_bilagan_visas_maskas_och_lamnas_ut(env):
    c, db = env
    hid = _i_begaran(db, _mejl())
    bil = rader(db, f"SELECT id FROM fil WHERE handling_id = {hid} AND roll = 'BILAGA'")
    bo = _klient(c, "BESLUTSFATTARE")
    sida = BeautifulSoup(bo.get(f"/beslut/{BEGARAN}").text, "html.parser").select_one(f"#h{BEGARAN}-{hid}")
    assert sida.select_one(f'img[src^="/filer/{bil}/sida/"]'), "bilagans sidor syns"
    assert "utlatande.pdf" in sida.text
    assert sida.select_one(f'form.maska-form input[name=fil_id][value="{bil}"]'), "bilagan går att maska"

    _ruta(bo, bil, "Elin Berg")
    sida = BeautifulSoup(bo.get(f"/beslut/{BEGARAN}").text, "html.parser")
    ids = [i["value"] for i in sida.select("input[name=maskning_ids]")]
    assert len(ids) == 1, "rutan i bilagan ingår i beslutet"
    r = _beslut(bo, BEGARAN, "DELVIS_AVSLAG", ids, KOD["BESLUTSFATTARE"][1])
    assert r.status_code == 200, r.text
    paket = _paket(bo, r.json()["beslut_id"])
    assert not [n for n in paket if n.endswith(".eml")], "mejlfilen har bilagorna inuti och lämnas aldrig ut"
    alla = " ".join(v for n, v in _texter(paket).items() if n != "beslut.pdf")
    assert "Se bilagan" in alla and "Elin" not in alla
    maskad = [fitz.open(stream=paket[n], filetype="pdf")[0] for n, v in _texter(paket).items() if not v.strip()]
    assert len(maskad) == 1, "den maskade bilagan följer med som bild"
    pix = maskad[0].get_pixmap(colorspace=fitz.csGRAY)
    rad = [pix.pixel(x, 68)[0] for x in range(72, 200)]
    assert rad.count(0) > 30 and 255 in rad, "namnet är svart och resten av raden syns"
    besked = _texter(paket)["beslut.pdf"].replace("\n", " ")
    assert "med 1 bilaga" in besked and "bilaga 1, sida 1" in besked


def test_mejl_utan_maskning_lamnas_ut_som_pdf_med_bilagan(env):
    c, db = env
    hid = _i_begaran(db, _mejl())
    bo = _klient(c, "BESLUTSFATTARE")
    r = _beslut(bo, BEGARAN, "UTLAMNANDE", [], KOD["BESLUTSFATTARE"][1])
    assert r.status_code == 200, r.text
    paket = _paket(bo, r.json()["beslut_id"])
    assert not [n for n in paket if n.endswith(".eml")]
    alla = " ".join(_texter(paket).values())
    assert "Elin Berg" in alla and "Se bilagan" in alla
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    from diarium.overklagande import ar_helt_utlamnande
    beslut = conn.execute("SELECT * FROM beslut WHERE id = ?", (r.json()["beslut_id"],)).fetchone()
    assert ar_helt_utlamnande(conn, BEGARAN, beslut)
    fil_ids = json.loads(beslut["omfattning"])["fil_ids"]
    assert conn.execute(f"SELECT COUNT(*) FROM fil WHERE handling_id = ? AND id IN ({','.join('?' * len(fil_ids))})", (hid, *fil_ids)).fetchone()[0] == 2


def test_bilaga_som_mejlprogrammet_kallar_inline_kommer_med(env):
    """Apple Mail skickar en bifogad PDF som "inline"."""
    _, db = env
    hid = _i_begaran(db, _mejl(bilagor=[("intyg.pdf", _pdf("Intyg"), "inline")]))
    assert rader(db, f"SELECT ursprungsnamn FROM fil WHERE handling_id = {hid} AND roll = 'BILAGA'") == "intyg.pdf"


def test_overklagande_med_brevet_som_bilaga_foljer_med_till_kammarratten(env):
    c, db = env
    bid = _beslutat(c, db)
    mejl = _mejl("Mitt overklagande ar bifogat.", [("brev.pdf", _overklagande_pdf("Skalen star har"), "attachment")])
    r = _overklaga(_klient(c, "ADMIN"), bid, data=mejl, namn="overklagande.eml", mime="application/eml", kanal="MEJL")
    assert r.status_code == 200, r.text
    oid = r.json()["overklagande_id"]
    bo = _klient(c, "BESLUTSFATTARE")
    assert _yttrande(bo, oid).status_code == 200
    assert _form(bo, f"/api/overklaganden/{oid}/paket").status_code == 200
    text, _ = _pdf_text(db, rader(db, f"SELECT paket_handling_id FROM overklagande WHERE id = {oid}"))
    assert "Mitt overklagande ar bifogat" in text and "Skalen star har" in text


def test_ruta_i_en_bilaga_raknas_inte_som_ruta_i_mejlet():
    from diarium.overklagande import _ruta_i
    a = {"kalla_fil": 1, "sida": 0, "x0": 0, "y0": 0, "x1": 9, "y1": 9}
    assert _ruta_i(a, a) and not _ruta_i({**a, "kalla_fil": 2}, a)
