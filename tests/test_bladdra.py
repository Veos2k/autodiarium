"""Inlämningsmappar, Bläddra och det öppna diariet (användaren 2026-10-10). Det öppna diariet visar bara det som är
säkert utan inloggning: granskat, allmänt, sekretessen prövad, och med markering bara en maskerad version."""
import os
import re
import sqlite3
import time

from fastapi.testclient import TestClient

from test_ui_flows import env, logga_in, rader  # noqa: F401

import sys  # noqa: E402
sys.path.insert(0, os.path.dirname(__file__))
from anmal_hjalp import porten  # noqa: E402


def _sql(db, sql, *par):
    c = sqlite3.connect(db)
    with c:
        c.execute(sql, par)
    c.close()


def _publik_handling(db):
    """En handling som är säker att visa: granskad, allmän, prövad, utan markering och utan begäran."""
    hid = rader(db, "SELECT MIN(h.id) FROM handling h WHERE h.id NOT IN (SELECT COALESCE(kalla_handling_id, 0) FROM "
                    "begaran) AND COALESCE(h.arende_id, 0) NOT IN (SELECT id FROM arende WHERE typ LIKE 'BEGARAN%') "
                    "AND EXISTS (SELECT 1 FROM fil f WHERE f.handling_id = h.id AND f.roll = 'ORIGINAL')")
    _sql(db, "UPDATE handling SET granskad_av = '1', granskad_at = '2027-01-01', allman_status = 'ALLMAN', "
             "sekretess_lagrum = NULL, sekretess_falt = NULL, sekretess_ai_at = '2027-01-01', gallrad_at = NULL, "
             "makulerad_at = NULL WHERE id = ?", hid)
    return hid


def _godkann_oppet(client, hid):
    """Registratorn läser kopiorna och godkänner dem, som på sidan (pass 03, punkt 10)."""
    from bs4 import BeautifulSoup
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get(f"/handlingar/{hid}/oppet-kopia").text, "html.parser")
    form = s.select_one("form#oppet-godkann")
    assert form, s.select_one("main").get_text(" ")[:400]
    r = client.post(form["hx-post"], data={"summa": form.select_one("input[name=summa]")["value"]},
                    headers={"X-CSRF": client.cookies.get("csrf")})
    assert r.status_code == 204, r.text


def test_en_fil_visas_forst_nar_registratorn_har_godkant_kopian(env):
    """Säkerhetsgranskningen pass 03, punkt 10: AI-stödet kan missa något som en sekretessregel skyddar. Därför visar det
    öppna diariet en fil först när registratorn har läst kopian. Ändras maskningen, gäller godkännandet inte längre."""
    from bs4 import BeautifulSoup
    client, db = env
    anonym = TestClient(client.app)
    logga_in(client, "ADMIN")
    h = {"X-CSRF": client.cookies.get("csrf")}
    assert client.post("/api/installningar/uppgifter", data={"portal": "pa"}, headers=h).status_code == 204
    hid = _publik_handling(db)
    fil = rader(db, "SELECT COALESCE((SELECT k.id FROM fil k WHERE k.harledd_fran = f.id AND k.roll = 'PDF'), f.id) "
                    f"FROM fil f WHERE f.handling_id = {hid} AND f.roll = 'ORIGINAL' ORDER BY f.id LIMIT 1")
    # Före godkännandet: handlingen syns, men inte filen.
    assert anonym.get(f"/oppet/handlingar/{hid}").status_code == 200
    assert "/oppet/filer/" not in anonym.get(f"/oppet/handlingar/{hid}").text
    assert anonym.get(f"/oppet/filer/{fil}").status_code == 404
    # Registratorn ser det på Idag och på handlingens sida, och kan läsa kopian.
    s = BeautifulSoup(client.get("/").text, "html.parser")
    assert s.select_one('#att-gora a[href*="/oppet-kopia"]'), s.select_one("#att-gora").get_text(" ")[:400]
    s = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    assert s.select_one("#oppet-vantar a")["href"] == f"/handlingar/{hid}/oppet-kopia"
    r = client.get(f"/handlingar/{hid}/oppet-kopia/{fil}")
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    summa = BeautifulSoup(client.get(f"/handlingar/{hid}/oppet-kopia").text, "html.parser").select_one(
        "form#oppet-godkann input[name=summa]")["value"]
    # Bara registratorn: inte revisorn, inte beslutsfattaren, inte allmänheten.
    for roll in ("REVISOR", "BESLUTSFATTARE"):
        logga_in(client, roll)
        assert client.get(f"/handlingar/{hid}/oppet-kopia").status_code == 403, roll
        assert client.get(f"/handlingar/{hid}/oppet-kopia/{fil}").status_code == 403, roll
        assert client.post(f"/api/handlingar/{hid}/oppet-kopia", data={"summa": summa},
                           headers={"X-CSRF": client.cookies.get("csrf")}).status_code == 403, roll
    assert anonym.get(f"/handlingar/{hid}/oppet-kopia/{fil}", follow_redirects=False).status_code in (302, 303, 401)
    _godkann_oppet(client, hid)
    assert f"/oppet/filer/{fil}" in anonym.get(f"/oppet/handlingar/{hid}").text
    assert anonym.get(f"/oppet/filer/{fil}").status_code == 200
    assert "Kopian är godkänd" in client.get(f"/handlingar/{hid}/oppet-kopia").text
    # Ändrat medvetet (användaren 2026-12-23, docs/plan/2026-12-23_oppet_diarium_maskning.md):
    # avsändaren styr inte längre vad som maskas. En ny ruta gör det: godkännandet gäller inte, och den gamla summan avvisas.
    assert _maska(client, fil).status_code == 200
    assert anonym.get(f"/oppet/filer/{fil}").status_code == 404
    r = client.post(f"/api/handlingar/{hid}/oppet-kopia", data={"summa": summa},
                    headers={"X-CSRF": client.cookies.get("csrf")})
    assert r.status_code == 409, r.text
    _godkann_oppet(client, hid)
    assert anonym.get(f"/oppet/filer/{fil}").status_code == 200


def _maska(client, fil, **falt):
    """Rita en ruta i allmänhetens version, som på sidan Kopian i det öppna diariet."""
    data = {"fil_id": fil, "publik": "1", "lagrum": "OSL 23:2", "sida": 0, "x0": 10, "y0": 10, "x1": 60, "y1": 30, **falt}
    return client.post("/api/maskning", data=data, headers={"X-CSRF": client.cookies.get("csrf")})


def _oppet_form(client, hid, form_id):
    from bs4 import BeautifulSoup
    s = BeautifulSoup(client.get(f"/handlingar/{hid}/oppet-kopia").text, "html.parser")
    return s, s.select_one(f"form#{form_id}")


def _skicka(client, form):
    return client.post(form["hx-post"], data={"summa": form.select_one("input[name=summa]")["value"]},
                       headers={"X-CSRF": client.cookies.get("csrf")})


def _tre_som_vantar(client, db):
    """Tre handlingar med PDF som väntar på registratorn. Allt annat är ogranskat, så antalet är känt."""
    logga_in(client, "ADMIN")
    assert client.post("/api/installningar/uppgifter", data={"portal": "pa"},
                       headers={"X-CSRF": client.cookies.get("csrf")}).status_code == 204
    forsta = _publik_handling(db)
    _sql(db, "UPDATE handling SET granskad_av = NULL WHERE id != ?", forsta)
    from diarium import bladdra
    from diarium.api import get_db
    conn = get_db()
    try:
        kandidater = [r[0] for r in conn.execute(
            "SELECT h.id FROM handling h WHERE h.id != ? AND COALESCE(h.arende_id, 0) NOT IN (SELECT id FROM arende "
            "WHERE typ LIKE 'BEGARAN%') ORDER BY h.id", (forsta,))]
        ids = [forsta]
        for hid in kandidater:
            _sql(db, "UPDATE handling SET granskad_av = '1', allman_status = 'ALLMAN', sekretess_lagrum = NULL, "
                     "sekretess_falt = NULL, sekretess_ai_at = '2027-01-01', auto_godkand_at = NULL, gallrad_at = NULL, "
                     "makulerad_at = NULL WHERE id = ?", hid)
            if bladdra.att_godkanna(conn, hid):
                ids.append(hid)
            else:
                _sql(db, "UPDATE handling SET granskad_av = NULL WHERE id = ?", hid)
            if len(ids) == 3:
                break
        assert len(ids) == 3 and bladdra.att_godkanna(conn) == sorted(ids)
    finally:
        conn.close()
    return sorted(ids)


def test_lanken_med_flera_kopior_visar_alla(env):
    """Användaren 2026-12-23: Idag sa "Läs 9 kopior", men länken gick till en enda handling och sidan sa inget
    om de andra. Antalet i länken och antalet i listan ska vara samma, och från en kopia går det att nå nästa."""
    from bs4 import BeautifulSoup
    client, db = env
    ids = _tre_som_vantar(client, db)
    a = BeautifulSoup(client.get("/").text, "html.parser").select_one('#att-gora a[href*="/oppet-kopia"]')
    assert "Läs 3 kopior" in a.get_text(" ", strip=True)
    s = BeautifulSoup(client.get(a["href"]).text, "html.parser")
    assert [x["href"] for x in s.select("#oppet-kopior a[href]")] == [f"/handlingar/{i}/oppet-kopia" for i in ids]
    # Efter ett beslut om den första leder sidan vidare till nästa, och listan har två kvar.
    _, form = _oppet_form(client, ids[0], "oppet-godkann")
    assert _skicka(client, form).status_code == 204
    s, _ = _oppet_form(client, ids[0], "oppet-godkann")
    assert s.select_one("a#oppet-nasta")["href"] == f"/handlingar/{ids[1]}/oppet-kopia"
    assert "2 kopior kvar" in s.select_one("#oppet-kvar").get_text(" ", strip=True)
    s = BeautifulSoup(client.get(a["href"]).text, "html.parser")
    assert len(s.select("#oppet-kopior a[href]")) == 2
    for roll in ("REVISOR", "BESLUTSFATTARE"):
        logga_in(client, roll)
        assert client.get("/handlingar/oppet-kopia").status_code == 403, roll


def test_registratorn_kan_valja_att_inte_visa_filen(env):
    """Användaren 2026-12-23: en kopia som inte ska visas gick inte att få bort, så den låg kvar på Idag för alltid.
    "Visa inte filen" tar bort den ur kön, allmänheten ser den inte, och valet går att ändra."""
    from bs4 import BeautifulSoup
    client, db = env
    ids = _tre_som_vantar(client, db)
    hid, anonym = ids[0], TestClient(client.app)
    _, form = _oppet_form(client, hid, "oppet-neka")
    assert _skicka(client, form).status_code == 204
    s, _ = _oppet_form(client, hid, "oppet-neka")
    assert "Filen visas inte i det öppna diariet" in s.select_one("#oppet-nekad").get_text(" ", strip=True)
    a = BeautifulSoup(client.get("/").text, "html.parser").select_one('#att-gora a[href*="/oppet-kopia"]')
    assert "Läs 2 kopior" in a.get_text(" ", strip=True)
    # Handlingen står kvar i det öppna diariet, men utan fil.
    sida = anonym.get(f"/oppet/handlingar/{hid}")
    assert sida.status_code == 200 and "/oppet/filer/" not in sida.text
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = 'handling' AND rad_id = '{hid}' "
                     "AND efter LIKE '%publik_nej%'") == 1
    # Valet syns på handlingens sida, och registratorn kan ändra sig: godkänn, och ta sedan tillbaka godkännandet.
    s = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    assert s.select_one("#oppet-nekad a")["href"] == f"/handlingar/{hid}/oppet-kopia"
    _godkann_oppet(client, hid)
    assert "/oppet/filer/" in anonym.get(f"/oppet/handlingar/{hid}").text
    _, form = _oppet_form(client, hid, "oppet-neka")
    gammal = form.select_one("input[name=summa]")["value"]
    assert _skicka(client, form).status_code == 204
    assert "/oppet/filer/" not in anonym.get(f"/oppet/handlingar/{hid}").text
    # Ändras det som skulle visas, gäller valet inte längre: registratorn får läsa den nya kopian.
    # Ändrat medvetet (användaren 2026-12-23, docs/plan/2026-12-23_oppet_diarium_maskning.md): det är rutorna som avgör, inte avsändaren.
    from diarium import bladdra
    from diarium.api import get_db
    conn = get_db()
    try:
        assert _maska(client, bladdra.publika_filer(conn, hid)[0]["id"]).status_code == 200
        assert bladdra.att_godkanna(conn, hid) == [hid]
    finally:
        conn.close()
    csrf = {"X-CSRF": client.cookies.get("csrf")}
    assert client.post(f"/api/handlingar/{hid}/oppet-kopia/neka", data={"summa": gammal}, headers=csrf).status_code == 409
    for roll in ("REVISOR", "BESLUTSFATTARE"):
        logga_in(client, roll)
        assert client.post(f"/api/handlingar/{hid}/oppet-kopia/neka", data={"summa": gammal},
                           headers={"X-CSRF": client.cookies.get("csrf")}).status_code == 403, roll


def _ny_pdf(db, rader_, skannad=False):
    """En inkommen PDF som är granskad, allmän och prövad. skannad: sidan är en bild utan text."""
    import pymupdf
    from diarium.db import connect
    from diarium.intake import ingest
    from diarium.store import get_store
    d = pymupdf.open()
    p = d.new_page()
    for i, rad in enumerate(rader_):
        p.insert_text((50, 80 + 30 * i), rad, fontsize=12)
    if skannad:
        s = pymupdf.open()
        s.new_page().insert_image(pymupdf.Rect(0, 0, 595, 842), stream=p.get_pixmap(dpi=100).tobytes("png"))
        d = s
    data = d.tobytes()
    conn = connect(db)
    try:
        hid = ingest(conn, get_store(), data, "brev.pdf", "application/pdf")
    finally:
        conn.close()
    _sql(db, "UPDATE handling SET granskad_av = '1', granskad_at = '2027-01-01', auto_godkand_at = NULL, beskrivning = "
             "'Brev till skolan', allman_status = 'ALLMAN', sekretess_lagrum = NULL, sekretess_falt = NULL, "
             "sekretess_ai_at = '2027-01-01' WHERE id = ?", hid)
    return hid, data


def _portalens_filer(anonym, hid):
    r = anonym.get(f"/oppet/handlingar/{hid}")
    return [anonym.get(f"/oppet/filer/{f}").content for f in re.findall(r"/oppet/filer/(\d+)", r.text)]


def _portal_pa(client):
    logga_in(client, "ADMIN")
    assert client.post("/api/installningar/uppgifter", data={"portal": "pa"},
                       headers={"X-CSRF": client.cookies.get("csrf")}).status_code == 204


def test_inget_maskas_utan_en_sekretessregel(env):
    """Användaren 2026-12-23: företagsnamn, personal, e-post och raderna Från/Till var svarta. Allt är offentligt om inte
    en sekretessregel gäller (ÖD1), så filen visas som den är. Det gäller också en skannad sida (ÖD5)."""
    client, db = env
    _portal_pa(client)
    anonym = TestClient(client.app)
    for skannad in (False, True):
        hid, data = _ny_pdf(db, ["Från: Karin Ek <karin@bygg.example>", "Till: rektor@skolan.example", "Bygg AB, 070-123 45 67"],
                            skannad)
        _godkann_oppet(client, hid)
        filer = _portalens_filer(anonym, hid)
        assert len(filer) == 1, skannad
        assert "Allmänheten kan läsa den" in client.get(f"/handlingar/{hid}/oppet-kopia").text
        if not skannad:
            assert filer == [data], "filen är inte ändrad"
    # Är det öppna diariet avstängt säger sidan det, och inte att allmänheten kan läsa kopian.
    assert client.post("/api/installningar/uppgifter", data={"portal": "av"},
                       headers={"X-CSRF": client.cookies.get("csrf")}).status_code == 204
    sida = client.get(f"/handlingar/{hid}/oppet-kopia").text
    assert "Allmänheten kan läsa den" not in sida and "avstängt i inställningarna" in sida


def test_sekretessmarkerad_handling_maskas_av_registratorn_och_godkanns(env):
    """ÖD3 och ÖD4: en sekretessmarkerad handling syns i det öppna diariet först när den har maskningsrutor och
    registratorn har godkänt kopian. Resten av sidan är kvar."""
    import pymupdf
    from bs4 import BeautifulSoup
    client, db = env
    _portal_pa(client)
    anonym = TestClient(client.app)
    hid, _ = _ny_pdf(db, ["Elsa Andersson har dyslexi.", "Offerten kom från Bygg AB."])
    _sql(db, "UPDATE handling SET sekretess_lagrum = '[\"OSL 23:2\"]' WHERE id = ?", hid)
    # Utan rutor går kopian inte att godkänna, men det går att maska på sidan.
    s, form = _oppet_form(client, hid, "oppet-godkann")
    assert form is None and "saknar maskerad version" in s.select_one("#oppet-hinder").get_text(" ")
    fil = s.select_one(".maska-form input[name=fil_id]")["value"]
    assert client.get(f"/handlingar/{hid}/oppet-kopia/{fil}").status_code == 404
    assert s.select_one(".maska-form option[selected]")["value"] == "OSL 23:2"
    assert _maska(client, fil, text="Elsa Andersson har dyslexi", sida="").status_code == 200
    # Maskad men inte läst: allmänheten ser varken handlingen eller filen.
    assert anonym.get(f"/oppet/handlingar/{hid}").status_code == 404
    assert anonym.get(f"/oppet/filer/{fil}").status_code == 404
    _godkann_oppet(client, hid)
    ut, = _portalens_filer(anonym, hid)
    doc = pymupdf.open(stream=ut)
    assert "Elsa" not in "".join(p.get_text() for p in doc)
    svart = lambda y: min(doc[0].get_pixmap(clip=pymupdf.Rect(52, y - 8, 180, y), colorspace=pymupdf.csGRAY).samples)  # noqa: E731
    ljus = lambda y: max(doc[0].get_pixmap(clip=pymupdf.Rect(52, y - 8, 180, y), colorspace=pymupdf.csGRAY).samples)  # noqa: E731
    assert svart(80) < 60 and ljus(110) > 200, "namnet är täckt, raden om företaget är kvar"
    # Tas rutan bort är handlingen omaskad igen, och då visas ingenting.
    s = BeautifulSoup(client.get(f"/handlingar/{hid}/oppet-kopia").text, "html.parser")
    bort = s.select_one('form[hx-post$="/ta-bort"]')["hx-post"]
    for roll in ("REVISOR", "EHT"):
        logga_in(client, roll)
        assert client.post(bort, headers={"X-CSRF": client.cookies.get("csrf")}).status_code == 403, roll
        assert _maska(client, fil).status_code == 403, roll
    logga_in(client, "ADMIN")
    assert client.post(bort, headers={"X-CSRF": client.cookies.get("csrf")}).status_code == 200
    assert anonym.get(f"/oppet/handlingar/{hid}").status_code == 404
    assert anonym.get(f"/oppet/filer/{fil}").status_code == 404


def test_allmanhetens_rutor_kommer_inte_med_i_en_begaran(env):
    """ÖD6: vid en begäran prövas handlingen på nytt. Allmänhetens rutor syns inte där och går inte att besluta om."""
    client, db = env
    _portal_pa(client)
    hid, _ = _ny_pdf(db, ["Elsa Andersson har dyslexi."])
    fil = rader(db, f"SELECT id FROM fil WHERE handling_id = {hid} AND roll = 'ORIGINAL'")
    assert _maska(client, fil).status_code == 200
    mid = rader(db, f"SELECT id FROM maskning WHERE fil_id = {fil}")
    h = {"X-CSRF": client.cookies.get("csrf")}
    bid = client.post("/api/begaran", json={"text": "Brevet", "kanal": "TELEFON"}, headers=h).json()["id"]
    assert client.post(f"/api/begaran/{bid}/handlingar", data={"handling_ids": [hid]}, headers=h).status_code == 200
    assert _maska(client, fil, publik="").status_code == 200
    eget = rader(db, f"SELECT id FROM maskning WHERE fil_id = {fil} AND publik = 0")
    sida = client.get(f"/beslut/{bid}").text
    assert f"/api/maskning/{eget}/" in sida and f"/api/maskning/{mid}/" not in sida
    logga_in(client, "BESLUTSFATTARE")
    r = client.post(f"/api/begaran/{bid}/beslut", headers={"X-CSRF": client.cookies.get("csrf")}, json={
        "typ": "DELVIS_AVSLAG", "fil_ids": [fil], "maskning_ids": [mid], "lagrum": ["OSL 23:2"], "motivering": "Prövad.",
        "onskad_form": "HAMTAS", "onskad_form_vald": True, "sekretess_utlamnas": "nej",
        "checklista": {"andra_system": True, "lagrum_varje_ruta": True, "resten_lamnas_ut": True}})
    assert (r.status_code, r.headers.get("X-Fel-Falt")) == (400, "maskning_ids"), r.text


def test_samma_ruta_laggs_inte_till_igen_nar_handlingen_provas_om(env):
    """En ny sekretessprövning ger inga dubbla rutor, och en ruta som registratorn har tagit bort kommer inte tillbaka."""
    from diarium.db import connect
    from diarium.service import maskning_foresla
    from diarium.store import get_store
    client, db = env
    logga_in(client, "ADMIN")
    hid, _ = _ny_pdf(db, ["Elsa Andersson har dyslexi."])
    fil = rader(db, f"SELECT id FROM fil WHERE handling_id = {hid} AND roll = 'ORIGINAL'")
    conn = connect(db)
    try:
        def foresla():
            maskning_foresla(conn, fil, [{"text": "dyslexi", "lagrum": "OSL 23:2"}], store=get_store(), publik=True)
            return [tuple(r) for r in conn.execute("SELECT id, status FROM maskning WHERE fil_id = ?", (fil,))]
        (mid, _), = foresla()
        assert foresla() == [(mid, "FORSLAG")]
        assert client.post(f"/api/maskning/{mid}/ta-bort", headers={"X-CSRF": client.cookies.get("csrf")}).status_code == 200
        assert foresla() == [(mid, "BORTTAGEN")]
    finally:
        conn.close()


def test_oppet_diarium_visar_bara_det_som_ar_sakert(env):
    client, db = env
    anonym = TestClient(client.app)
    assert anonym.get("/oppet").status_code == 404, "av som standard"
    logga_in(client, "ADMIN")
    h = {"X-CSRF": client.cookies.get("csrf")}
    assert client.post("/api/installningar/uppgifter", data={"portal": "pa"}, headers=h).status_code == 204
    hid = _publik_handling(db)
    r = anonym.get(f"/oppet/handlingar/{hid}")
    assert r.status_code == 200 and "Avsändare och mottagare visas inte" in r.text
    assert rader(db, f"SELECT avsandare FROM handling WHERE id = {hid}") not in r.text.split("<main")[1] \
        if rader(db, f"SELECT avsandare FROM handling WHERE id = {hid}") else True
    sida = anonym.get("/oppet")
    assert sida.status_code == 200 and '>Idag</a>' not in sida.text, "Idag finns inte i det öppna diariet"
    # Ett klick på en öppen process fäller ihop den.
    kod = rader(db, f"SELECT process_kod FROM handling WHERE id = {hid}")
    if kod:
        oppen = anonym.get(f"/oppet?process={kod}").text
        assert f'href="/oppet" aria-expanded="true"' in oppen
    # Originalet (till exempel ett mejl) visas aldrig, bara en PDF som portalen släpper fram.
    orig = rader(db, f"SELECT id FROM fil WHERE handling_id = {hid} AND roll = 'ORIGINAL' AND mime != 'application/pdf'")
    if orig:
        assert anonym.get(f"/oppet/filer/{orig}").status_code == 404
    # Inte prövad, sekretessmarkerad utan maskerad version, inte granskad eller inte allmän: syns inte.
    for sql in ("sekretess_ai_at = NULL", "sekretess_lagrum = '[\"OSL 23:2\"]'", "granskad_av = NULL",
                "allman_status = 'EJ_ALLMAN'", "makulerad_at = '2027-01-02'"):
        hid2 = _publik_handling(db)
        _sql(db, f"UPDATE handling SET {sql} WHERE id = ?", hid2)
        assert anonym.get(f"/oppet/handlingar/{hid2}").status_code == 404, sql
    # En begäran visas aldrig, inte heller när den är granskad.
    kalla = rader(db, "SELECT kalla_handling_id FROM begaran WHERE kalla_handling_id IS NOT NULL LIMIT 1")
    if kalla:
        _sql(db, "UPDATE handling SET granskad_av = '1', allman_status = 'ALLMAN', sekretess_lagrum = NULL, "
                 "sekretess_falt = NULL, sekretess_ai_at = '2027-01-01' WHERE id = ?", kalla)
        assert anonym.get(f"/oppet/handlingar/{kalla}").status_code == 404
    # Av igen: allt försvinner.
    assert client.post("/api/installningar/uppgifter", data={"portal": "av"}, headers=h).status_code == 204
    assert anonym.get(f"/oppet/handlingar/{hid}").status_code == 404


def test_maskerad_version_ur_ett_tf_beslut(env, tmp_path):
    client, db = env
    from diarium import bladdra
    from diarium.db import connect
    conn = connect(db)
    for b in conn.execute("SELECT b.omfattning, a.typ FROM beslut b JOIN arende a ON a.id = b.arende_id"):
        pass
    maskade = bladdra.publika_maskade(conn)
    # Varje maskerad fil i portalen kommer från ett beslut där sekretessen inte lämnades ut till sökanden.
    import json
    for hid, filer in maskade.items():
        for fid in filer:
            assert conn.execute("SELECT roll FROM fil WHERE id = ?", (fid,)).fetchone()[0] == "MASKERAD"
            om = [json.loads(r[0]) for r in conn.execute(
                "SELECT b.omfattning FROM beslut b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_TF'")]
            assert any(fid in o.get("fil_ids", []) and not o.get("sekretess_utlamnas") for o in om)
    conn.close()


def test_bladdra_kraver_inloggning_och_visar_tradet(env):
    client, db = env
    assert TestClient(client.app).get("/bladdra", follow_redirects=False).status_code in (302, 303, 401)
    logga_in(client, "ADMIN")
    hid = _publik_handling(db)
    kod, ar = rader(db, f"SELECT process_kod FROM handling WHERE id = {hid}"), \
        rader(db, f"SELECT substr(COALESCE(inkom_at, upprattad_at), 1, 4) FROM handling WHERE id = {hid}")
    r = client.get("/bladdra")
    assert r.status_code == 200 and "Bläddra i diariet" in r.text
    if kod and ar:
        r = client.get(f"/bladdra?process={kod}&ar={ar}")
        assert f'href="/handlingar/{hid}"' in r.text


def test_inlamningsmappar(env, tmp_path_factory, monkeypatch):
    client, db = env
    logga_in(client, "ADMIN")
    h = {"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"}
    assert client.post("/api/installningar/inlamningsmappar", data={"sokvag": "/srv/in", "typ": "EGEN"},
                       headers=h).status_code == 403, "en mapp på servern är systemadminens sak"
    client.cookies.clear()
    logga_in(client, "SYSADMIN")
    h = {"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"}
    monkeypatch.setenv("DIARIUM_DB", db)
    # Inte i diariets egen mapp (där databasen ligger).
    assert client.post("/api/installningar/inlamningsmappar", data={"sokvag": os.path.dirname(db) + "/in", "typ": "EGEN"},
                       headers=h).status_code == 400
    mapp = tmp_path_factory.mktemp("skola") / "inlamning"
    mapp.mkdir()
    r = client.post("/api/installningar/inlamningsmappar", data={"sokvag": "/etc", "typ": "SKANNER"}, headers=h)
    assert r.status_code == 400
    assert client.post("/api/installningar/inlamningsmappar", data={"sokvag": "relativ/mapp", "typ": "EGEN"},
                       headers=h).status_code == 400
    assert client.post("/api/installningar/inlamningsmappar", data={"sokvag": str(mapp), "typ": "EGEN"},
                       headers=h).status_code == 201
    assert client.post("/api/installningar/inlamningsmappar", data={"sokvag": str(mapp), "typ": "EGEN"},
                       headers=h).status_code == 400, "redan i listan"
    assert str(mapp) in client.get("/installningar").text
    # diarium-watch hämtar allt, utom filer som skrivs just nu, och registrerar inte samma fil två gånger.
    gammal = time.time() - 60
    for namn, data in (("anteckning.txt", b"Tjanstanteckning om ett samtal."), ("kopia.txt", b"Tjanstanteckning om ett samtal."),
                       ("~$las.docx", b"x"), ("halvfardig.part", b"x")):
        (mapp / namn).write_bytes(data)
        os.utime(mapp / namn, (gammal, gammal))
    fore = rader(db, "SELECT COUNT(*) FROM handling")
    from diarium import watch
    watch.poll_mappar()
    assert rader(db, "SELECT COUNT(*) FROM handling") == fore + 1
    assert rader(db, "SELECT kanal FROM handling ORDER BY id DESC LIMIT 1") == "EGEN"
    assert sorted(os.listdir(mapp / "hamtat")) == ["anteckning.txt", "kopia.txt"]
    assert (mapp / "~$las.docx").exists() and (mapp / "halvfardig.part").exists()
    assert '"antal": 1' in rader(db, "SELECT varde FROM installning WHERE nyckel = 'inlamningsmappar_lage'")
    # hamtat/ töms efter en vecka (användaren 2026-10-19).
    gammal = time.time() - 8 * 86400
    os.utime(mapp / "hamtat" / "kopia.txt", (gammal, gammal))
    assert watch.rensa_klara(str(mapp / "hamtat")) == 1
    assert client.post("/api/installningar/inlamningsmappar/ta-bort", data={"sokvag": str(mapp)},
                       headers=h).status_code == 204
    assert str(mapp) not in client.get("/installningar").text.split('id="inlamningsmappar"')[1].split("</details>")[0]


def test_portalens_sida_saknar_avsandaren_och_begaran_fran_portalen(env, monkeypatch):
    """Portalens sida visar inte avsändaren, och den som är inloggad kan begära ut handlingen därifrån (användaren
    2026-10-10). Ändrat medvetet (användaren 2026-12-23, docs/plan/2026-12-23_oppet_diarium_maskning.md):
    filen svärtas inte längre för namn, e-post, telefon och personnummer. Det provas i
    test_inget_maskas_utan_en_sekretessregel."""
    import sqlite3
    import pymupdf
    from diarium import bladdra
    client, db = env
    c = sqlite3.connect(db)
    c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('portal', 'pa')")
    c.commit()
    from fastapi.testclient import TestClient
    from diarium.api import app
    anonym = TestClient(app)
    c.row_factory = sqlite3.Row
    hid = _publik_handling(db)
    c.execute("UPDATE handling SET avsandare = 'Lina Berg <lina.b@example.se>' WHERE id = ?", (hid,))
    c.commit()
    # Ändrat medvetet (säkerhetsgranskningen pass 03, punkt 10): filen visas först när registratorn har godkänt kopian.
    _godkann_oppet(client, hid)
    sida = anonym.get(f"/oppet/handlingar/{hid}").text
    assert "lina" not in sida.lower()
    fil = re.search(r'/oppet/filer/(\d+)', sida).group(1)
    r = anonym.get(f"/oppet/filer/{fil}")
    assert r.status_code == 200 and "handling-" in r.headers["content-disposition"]
    # Portalen söker inte i dokumentens text: en träff skulle visa att namnet står i en handling.
    assert f"/oppet/handlingar/{hid}" not in anonym.get("/oppet?q=lina.b").text

    # Begär handlingen. Ändrat medvetet (beslut av användaren 2026-12-10, I1): förut utan inloggning; nu bara för
    # inloggade och personal bakom porten.
    assert anonym.get(f"/oppet/begar?handling={hid}").status_code == 403
    porten(anonym)
    form = anonym.get(f"/oppet/begar?handling={hid}").text
    assert "Begär att få ta del av handlingar" in form and 'name="handling"' in form
    fel = anonym.post("/oppet/begar", data={"text": "Jag vill ha handlingen", "onskad_form": "EPOST", "kontakt": ""})
    assert fel.status_code == 400 and "e-postadress" in fel.text
    robot = anonym.post("/oppet/begar", data={"text": "Jag vill ha handlingen", "onskad_form": "PA_STALLET",
                                              "webbplats": "http://spam.example"})
    assert robot.status_code == 400
    ok = anonym.post("/oppet/begar", data={"text": "Jag vill ha handlingen i sin helhet", "onskad_form": "EPOST",
                                           "kontakt": "anna@example.se", "handling": str(hid)})
    assert ok.status_code == 200 and "ärendenummer" in ok.text
    b = c.execute("SELECT id, kanal, sokande_kontakt, onskad_form FROM begaran ORDER BY id DESC LIMIT 1").fetchone()
    assert tuple(b)[1:] == ("WEBB", "anna@example.se", "EPOST")
    assert c.execute("SELECT handling_id FROM begaran_handling WHERE begaran_id = ?", (b["id"],)).fetchone()[0] == hid
    # Portalen avstängd: /oppet stängs men /oppet/begar är fortsatt tillgängligt utan förifyllning (P1-IMP-03).
    c.execute("UPDATE installning SET varde = 'av' WHERE nyckel = 'portal'")
    c.commit()
    assert anonym.get("/oppet").status_code == 404
    assert anonym.get(f"/oppet/begar?handling={hid}").status_code == 200
    r_av = anonym.get(f"/oppet/begar?handling={hid}")
    assert 'name="handling"' not in r_av.text and "Jag vill ta del av handling" not in r_av.text


def test_oppna_sidor_har_egen_meny(env):
    """Utan inloggning: ingen Idag, och menyn går mellan Öppet diarium, Lagwiki och Hjälp. Lagwikin är öppen
    (användaren 2026-10-10). Ändrat medvetet (beslut av användaren 2026-11-23): Autodiarium-loggan och namnet
    länkar alltid till huvudsidan (/), även på öppna sidor."""
    client, db = env
    anonym = TestClient(client.app)
    _sql(db, "INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('portal', 'pa')")
    for sida in ("/oppet", "/hjalp", "/wiki"):
        r = anonym.get(sida, follow_redirects=False)
        assert r.status_code == 200, sida
        huvud = r.text.split("<main")[0]
        assert 'class="marke" href="/"' in huvud and ">Idag</a>" not in huvud, sida
        for lank in ('href="/oppet"', 'href="/wiki"', 'href="/hjalp"'):
            assert lank in huvud, (sida, lank)
    wikisida = re.search(r'href="(/wiki/[^"#?]+)"', anonym.get("/wiki").text).group(1)
    assert anonym.get(wikisida, follow_redirects=False).status_code == 200
    _sql(db, "UPDATE installning SET varde = 'av' WHERE nyckel = 'portal'")
    assert 'href="/oppet"' not in anonym.get("/hjalp").text.split("<main")[0]
