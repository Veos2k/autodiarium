"""Tester för P3-EXT-04 (revisor tillsyn), P3-EXT-06 (EHT-statistik -> plan_krankande) och P3-EXT-07 (maskerad förhandsgranskning i /granskning)."""
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401
from diarium import bladdra, eht_statistik
from diarium.db import connect


def test_revisor_tillsyn_kort_pa_startsida_och_verifiera(env):
    client, db = env
    logga_in(client, "REVISOR")

    r = client.get("/")
    assert r.status_code == 200
    soup = BeautifulSoup(r.text, "html.parser")
    kort = soup.find(id="revisor-tillsyn")
    assert kort is not None, "Regelefterlevnad & tillsyn-kortet saknas på revisorns startsida"
    text = kort.get_text(" ", strip=True)
    for ord_ in ("Regelefterlevnad och tillsyn", "Rader i hashkedjan", "Försenade begäranden",
                 "Redo för gallring", "Gällande styrdokument", "AI-beslut: 0"):
        assert ord_ in text, ord_

    # Efter verifiering av loggen ska kortet visa att kedjan är hel.
    r_ver = client.get("/logg/verifiera")
    assert r_ver.status_code == 200
    soup_v = BeautifulSoup(r_ver.text, "html.parser")
    kort_v = soup_v.find(id="revisor-tillsyn")
    assert kort_v is not None and "Hel" in kort_v.get_text(" ", strip=True)


def test_eht_statistik_kopplad_till_plan_krankande_utan_sma_klasser(env):
    client, db = env
    # Säkerställ att klassuppdelningar med < 5 ärenden inte exponeras i plan_krankande.
    c = sqlite3.connect(db)
    sma_klasser = [
        r[0]
        for r in c.execute(
            "SELECT COALESCE(pe.klass, d.enhet) AS kl, COUNT(DISTINCT d.arende_id) AS n "
            "FROM arende_deltagare d LEFT JOIN person pe ON pe.id = d.person_id "
            "WHERE d.roll = 'ELEV' AND COALESCE(pe.klass, d.enhet) IS NOT NULL "
            "GROUP BY kl HAVING n < 5"
        ).fetchall()
    ]
    c.close()

    # Rektorn (BESLUTSFATTARE) ser sammanfattningskortet på /installningar/styrdokument/plan_krankande + länk till /eht/statistik.
    logga_in(client, "BESLUTSFATTARE")
    r_plan = client.get("/installningar/styrdokument/plan_krankande")
    assert r_plan.status_code == 200, r_plan.text
    soup_p = BeautifulSoup(r_plan.text, "html.parser")
    kort = soup_p.find(id="eht-plan-underlag")
    assert kort is not None
    kort_text = kort.get_text(" ", strip=True)
    assert "Kränkningsärenden" in kort_text
    assert kort.find("a", href="/eht/statistik") is not None
    for kl in sma_klasser:
        assert f"{kl}:" not in kort_text, f"Liten klass {kl} ska inte brytas ut i plan_krankande"

    # På /eht/statistik finns länk till plan_krankande.
    r_st = client.get("/eht/statistik")
    assert r_st.status_code == 200
    assert BeautifulSoup(r_st.text, "html.parser").find("a", href="/installningar/styrdokument/plan_krankande") is not None

    # EHT på /eht/statistik får länk till den publika planen.
    logga_in(client, "EHT")
    r_eht = client.get("/eht/statistik")
    assert r_eht.status_code == 200
    assert BeautifulSoup(r_eht.text, "html.parser").find("a", href="/plan-mot-krankande-behandling") is not None

    # Direkt kontroll av tröskeln i plan_sammanfattning.
    conn = connect(db)
    try:
        sam = eht_statistik.plan_sammanfattning(conn, min_antal=5)
        assert all(n >= 5 for _, n in sam["klasser"])
        assert all(n >= 5 for _, n in sam["platser"])
        assert all(n >= 5 for _, n in sam["former"])
    finally:
        conn.close()


def test_granskning_inbaddad_maskerad_pdf_och_revisor_regler(env):
    client, db = env
    conn = connect(db)
    try:
        # Hitta en handling som har en publik eller maskerad PDF-fil i demodatabasen.
        pub_fid = None
        pub_hid = None
        for (hid,) in conn.execute(
            "SELECT id FROM handling WHERE gallrad_at IS NULL AND makulerad_at IS NULL ORDER BY id"
        ).fetchall():
            filer = bladdra.publika_filer(conn, hid)
            for f in filer:
                if bladdra.publik_pdf(conn, f["id"]):
                    pub_fid, pub_hid = f["id"], hid
                    break
            if pub_fid:
                break
        # Hitta också en rå sekretessmarkerad fil utan publik/maskerad version.
        hemlig_fid = conn.execute(
            "SELECT f.id FROM fil f JOIN handling h ON h.id = f.handling_id "
            "WHERE f.roll = 'ORIGINAL' AND h.sekretess_lagrum IS NOT NULL AND h.sekretess_lagrum != '[]' "
            "AND NOT EXISTS (SELECT 1 FROM fil m WHERE m.handling_id = h.id AND m.roll = 'MASKERAD') LIMIT 1"
        ).fetchone()
        hemlig_fid = hemlig_fid[0] if hemlig_fid else None
    finally:
        conn.close()

    assert pub_fid is not None, "Demodatabasen ska ha minst en publik/maskerad PDF-fil"

    logga_in(client, "REVISOR")
    # /granskning visar förhandsgranskningssektionen (#granskning-forhand).
    r_gr = client.get("/granskning?fran=2026-01-01&till=2026-12-31&antal=25&seed=7")
    assert r_gr.status_code == 200
    soup_g = BeautifulSoup(r_gr.text, "html.parser")
    assert soup_g.find(id="granskning-forhand") is not None

    # /granskning/sida/{pub_fid}/1.png ger PNG och loggar GRANSKNING READ.
    r_png = client.get(f"/granskning/sida/{pub_fid}/1.png?seed=7")
    assert r_png.status_code == 200, r_png.text
    assert r_png.headers.get("content-type", "").startswith("image/png")
    assert r_png.content[:8] == b"\x89PNG\r\n\x1a\n"

    # Råa /filer/{pub_fid}/sida/1.png är FORTFARANDE 403 för REVISOR (test_dokument_zoom.py-regeln).
    assert client.get(f"/filer/{pub_fid}/sida/1.png").status_code == 403

    # Omaskerad sekretessmarkerad fil får 403 även via /granskning/sida/.
    if hemlig_fid is not None:
        assert client.get(f"/granskning/sida/{hemlig_fid}/1.png").status_code == 403

    # Andra roller än REVISOR får 403 på /granskning/sida/.
    logga_in(client, "ADMIN")
    assert client.get(f"/granskning/sida/{pub_fid}/1.png").status_code == 403
