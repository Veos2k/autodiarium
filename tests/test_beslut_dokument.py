"""Gate (senior): beslutet byggs av mallarna i content/mallar. Rör inte filen – ändra produkten."""
import io
import re
import sqlite3
import zipfile

import pymupdf
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401

BF = {"Authorization": "Bearer beslutsfattare-token", "X-Step-Up": "beslutsfattare-token"}
ADM = {"Authorization": "Bearer admin-token"}
CHECK = {"andra_system": True, "lagrum_varje_ruta": True, "resten_lamnas_ut": True}


def beslutstext(client, bid, hdr):
    r = client.get(f"/api/beslut/{bid}/paket", headers=hdr)
    assert r.status_code == 200, r.text
    z = zipfile.ZipFile(io.BytesIO(r.content))
    return " ".join("".join(p.get_text() for p in pymupdf.open(stream=z.read("beslut.pdf"))).split())


def fatta(client, beg, typ, hdr, maskning_ids=(), fil_ids=(), lagrum=(), motivering=""):
    r = client.post(f"/api/begaran/{beg}/beslut", headers=hdr, json={
        "typ": typ, "fil_ids": list(fil_ids), "maskning_ids": list(maskning_ids), "lagrum": list(lagrum),
        "motivering": motivering, "checklista": CHECK})
    assert r.status_code == 200, r.text
    return r.json()["beslut_id"]


def filer(db, beg):
    c = sqlite3.connect(db)
    try:
        return [r[0] for r in c.execute("SELECT f.id FROM begaran_handling bh JOIN fil f ON f.handling_id = bh.handling_id "
                                        "WHERE bh.begaran_id = ? AND f.roll = 'ORIGINAL'", (beg,))]
    finally:
        c.close()


def inga_rester(t):
    assert "{{" not in t and "}}" not in t, "ofyllda variabler"
    assert not re.search(r"DELVIS_AVSLAG|UTLAMNANDE|PA_STALLET|\d{2}:\d{2}:\d{2}\.\d+|\dT\d", t), "råa koder eller ISO-tider"
    assert "id:" not in t and "variabler:" not in t and "nar_anvands" not in t, "mallens huvud ska inte med"


def test_delvis_avslag_23_2_st2_fran_mallen(env):
    client, db = env
    mid = rader(db, "SELECT id FROM maskning WHERE status = 'FORSLAG' ORDER BY id LIMIT 1")  # Ändrat medvetet (analysen 2026-11-02, 1.3, godkänd av användaren 2026-11-03): seeden har också en godkänd maskning utan begäran; här behövs begärans förslag.
    bid = fatta(client, 3, "DELVIS_AVSLAG", BF, [mid], filer(db, 3), ["OSL 23:2 st.2"],
                "Namnet på eleven kan skada eleven om det lämnas ut.")
    t = beslutstext(client, bid, BF)
    inga_rester(t)
    nr = rader(db, "SELECT a.arende_nr FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE b.id = 3")
    # Ändrat medvetet (granskning av användaren 2026-11-12): beslutet hänvisar till delegationsbeslutets diarienummer,
    # inte databasens id "(handling N)".
    deleg = rader(db, "SELECT h.lopnr FROM delegation d JOIN handling h ON h.id = d.handling_id WHERE d.status = 'GALLER'")
    for maste in ("Beslut om delvis utlämnande – 23 kap. 2 § andra stycket OSL", f"Beslut i ärende {nr}",
                  "Begäran inkom:", "utredningen om min dotter", "Utredning – kränkande behandling – åk 4B",
                  "rakt skaderekvisit", "Namnet på eleven kan skada eleven",
                  "Bo Beslutsfattare", f"med stöd av delegationsbeslut {deleg}",
                  "Så överklagar du", "Kammarrätten i Stockholm", "Exempelskolan AB", "Box 123, 123 45 Exempelstad",
                  "registrator@skolan.example"):
        assert maste in t, maste
    assert re.search(r"Lämnas inte ut \(maskerat\): .*sida 1.*OSL 23:2 st\.2|Lämnas inte ut \(maskerat\): .*OSL 23:2 st\.2.*sida 1", t)
    assert "Elsa" not in t


def test_utlamnande_helt_av_registrator(env):
    client, db = env
    bid = fatta(client, 1, "UTLAMNANDE", ADM, fil_ids=filer(db, 1))
    t = beslutstext(client, bid, ADM)
    inga_rester(t)
    for maste in ("Beslut om utlämnande av allmän handling", "Protokoll – styrelsemöte januari",
                  "Kvalitetsrapport 2026", "Rita Registrator", "Delegationsordning 2027 p. 1",
                  "Ett beslut att lämna ut handlingar kan inte överklagas"):
        assert maste in t, maste


def test_flera_lagrum_ger_allman_mall_med_hela_lagrumstexten(env):
    client, db = env
    mid = rader(db, "SELECT id FROM maskning WHERE status = 'FORSLAG' ORDER BY id LIMIT 1")  # Ändrat medvetet (analysen 2026-11-02, 1.3, godkänd av användaren 2026-11-03): seeden har också en godkänd maskning utan begäran; här behövs begärans förslag.
    bid = fatta(client, 3, "DELVIS_AVSLAG", BF, [mid], filer(db, 3), ["OSL 23:2 st.2", "OSL 21:1"], "Två grunder.")
    t = beslutstext(client, bid, BF)
    inga_rester(t)
    assert "Beslut om delvis utlämnande av allmän handling" in t
    assert "23 kap. 2 § andra stycket offentlighets- och sekretesslagen" in t
    assert "21 kap. 1 § offentlighets- och sekretesslagen" in t


def test_saknade_uppgifter_syns_i_beslutet(env):
    client, db = env
    c = sqlite3.connect(db)
    c.execute("DELETE FROM installning WHERE nyckel = 'huvudman_postadress'")
    c.commit()
    c.close()
    mid = rader(db, "SELECT id FROM maskning WHERE status = 'FORSLAG' ORDER BY id LIMIT 1")  # Ändrat medvetet (analysen 2026-11-02, 1.3, godkänd av användaren 2026-11-03): seeden har också en godkänd maskning utan begäran; här behövs begärans förslag.
    bid = fatta(client, 3, "DELVIS_AVSLAG", BF, [mid], filer(db, 3), ["OSL 23:2 st.2"], "x")
    assert "[uppgift saknas: postadress – fyll i under Inställningar]" in beslutstext(client, bid, BF)


def test_admin_fyller_i_huvudmannens_uppgifter(env):
    client, db = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/installningar", follow_redirects=False).text, "html.parser")
    form = s.select_one("form[hx-post='/api/installningar/uppgifter']")
    assert form is not None
    for namn in ("huvudman_namn", "huvudman_postadress", "huvudman_epost"):
        f = form.find(attrs={"name": namn})
        assert f is not None and f.get("id") and s.find("label", attrs={"for": f["id"]}), namn
    assert form.find(attrs={"name": "huvudman_namn"}).get("value") == "Exempelskolan AB"
    fore = rader(db, "SELECT COUNT(*) FROM audit_logg")
    r = client.post("/api/installningar/uppgifter", headers={"X-CSRF": client.cookies.get("csrf")},
                    data={"huvudman_namn": "Nya Skolan AB", "huvudman_postadress": "Gatan 1, 111 11 Stad",
                          "huvudman_epost": "diarium@nya.example"})
    assert r.status_code < 400, r.text
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'huvudman_namn'") == "Nya Skolan AB"
    assert rader(db, "SELECT COUNT(*) FROM audit_logg") > fore
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    assert client.post("/api/installningar/uppgifter", headers={"X-CSRF": client.cookies.get("csrf")},
                       data={"huvudman_namn": "X"}).status_code == 403
