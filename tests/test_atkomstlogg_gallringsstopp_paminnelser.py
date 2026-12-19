"""Tester för fullständig åtkomstloggning (AL1–AL4), gallringsstopp / legal hold (GS1–GS6)
och riktade lagkravspåminnelser för DPIA, PUB och kommunens arkivmyndighet (PM1–PM3).

Plan: docs/plan/2026-12-08_atkomstlogg_gallringsstopp_paminnelser.md (beslut av användaren 2026-12-08).
"""
import json
import sqlite3
from datetime import date

import pymupdf as fitz
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf", "")}


def _conn(db):
    from diarium.db import connect
    return connect(db)


def _pdf(text="Protokoll för test"):
    d = fitz.open()
    d.new_page().insert_text((72, 72), text)
    d.new_page().insert_text((72, 72), "Sida två")
    return d.tobytes()


def _gammal_handling(db, beskrivning="Äldre handling för gallringstest", arende_id=None):
    c = _conn(db)
    try:
        with c:
            hid = c.execute(
                "INSERT INTO handling (arende_id, riktning, allman_status, inkom_at, kanal, beskrivning, "
                "granskad_av, granskad_at, bevaras_till) "
                "VALUES (?, 'INKOMMEN', 'ALLMAN', '2016-01-10T10:00:00+01:00', 'MEJL', ?, 'Rita', '2016-01-10', '2024-01-10')",
                (arende_id, beskrivning),
            ).lastrowid
        return hid
    finally:
        c.close()


def _styrelsens_gallringsbeslut(db):
    from diarium import styrdokument
    c = _conn(db)
    try:
        styrdokument.forbered(c)
        if not styrdokument.gallande(c, "beslut_gallring"):
            with c:
                c.execute(
                    "INSERT INTO styrdokument (nyckel, status, text_md, skapad_at, registrerad_at) "
                    "VALUES ('beslut_gallring', 'GALLER', '# Beslut om gallring', '2026-01-01', '2026-01-01')"
                )
    finally:
        c.close()


# --- AL1–AL4: Fullständig åtkomstloggning (READ) ------------------------------------------------------------------

def test_al1_eht_elevarende_och_uppgift_loggar_read_utan_personnamn(env):
    """AL2: Läsning av /eht/arenden/{id} och /eht/arenden/{id}/uppgifter/{uid} loggas i audit_logg med obruten kedja."""
    from diarium.db import verifiera_kedja
    client, db = env
    logga_in(client, "EHT")
    # Skapa ett elevärende med deltagare och fasta uppgifter via HTTP (T1).
    r_a = client.post(
        "/api/arenden",
        data={"rubrik": "Kränkning på skolgården", "typ": "KRANKNING", "allvar": "Allvarlig kränkning"},
        headers=_h(client),
    )
    assert r_a.status_code == 200, r_a.text
    aid = r_a.json()["id"]
    r_d = client.post(
        f"/api/arenden/{aid}/deltagare",
        data={"roll": "ELEV", "namn": "Astrid Almlöf", "enhet": "5A"},
        headers=_h(client),
    )
    assert r_d.status_code == 200, r_d.text
    c = _conn(db)
    uid = c.execute("SELECT id FROM arende_uppgift WHERE arende_id = ? ORDER BY id LIMIT 1", (aid,)).fetchone()[0]
    eht_id = str(c.execute("SELECT id FROM anvandare WHERE roll = 'EHT' ORDER BY id LIMIT 1").fetchone()[0])
    c.close()

    assert client.get(f"/eht/arenden/{aid}").status_code == 200
    assert client.get(f"/eht/arenden/{aid}/uppgifter/{uid}").status_code == 200

    c = _conn(db)
    try:
        r_a = c.execute(
            "SELECT * FROM audit_logg WHERE atgard = 'READ' AND tabell = 'arende' AND rad_id = ? "
            "AND aktor_id = ? AND kanal = 'EHT'", (str(aid), eht_id)
        ).fetchall()
        r_u = c.execute(
            "SELECT * FROM audit_logg WHERE atgard = 'READ' AND tabell = 'arende_uppgift' AND rad_id = ? "
            "AND aktor_id = ? AND kanal = 'EHT'", (str(uid), eht_id)
        ).fetchall()
        assert len(r_a) >= 1, "visningen av elevärendet ska loggas som READ"
        assert len(r_u) >= 1, "visningen av uppgiftsformuläret ska loggas som READ"
        # Inga elevnamn i nya READ-rader.
        for rad in list(r_a) + list(r_u):
            text = f"{rad['fore'] or ''} {rad['efter'] or ''} {rad['orsak'] or ''}"
            assert "Astrid" not in text and "Almlöf" not in text, text
        ok, brott = verifiera_kedja(c)
        assert ok, brott
    finally:
        c.close()


def test_al2_handling_arende_begaran_api_och_forhandsvisning_loggar_read_med_dedup(env):
    """AL3–AL4: /handlingar/{id}, /arenden/{id}, /begaran/{id}, /api/arenden/{id} och /filer/{id}/sida/{n}.png loggas."""
    from diarium.db import verifiera_kedja
    client, db = env
    logga_in(client, "ADMIN")
    # Skapa en 2-sidig PDF-handling via HTTP (T1).
    r_up = client.post(
        "/api/skapa/filer",
        data={"riktning": "INKOMMEN"},
        files=[("filer", ("flersidig.pdf", _pdf(), "application/pdf"))],
        headers=_h(client),
    )
    assert r_up.status_code == 200, r_up.text
    hid = r_up.json()["nya"][0]
    fid = rader(db, f"SELECT id FROM fil WHERE handling_id = {hid} AND mime = 'application/pdf' ORDER BY id LIMIT 1")
    aid = rader(db, "SELECT id FROM arende WHERE typ NOT IN ('KRANKNING', 'ELEVHALSA', 'FRANVARO') ORDER BY id LIMIT 1")
    bid = rader(db, "SELECT id FROM begaran ORDER BY id LIMIT 1")
    admin_id = str(rader(db, "SELECT id FROM anvandare WHERE roll = 'ADMIN' ORDER BY id LIMIT 1"))

    assert client.get(f"/handlingar/{hid}").status_code == 200
    assert client.get(f"/arenden/{aid}").status_code == 200
    assert client.get(f"/api/arenden/{aid}").status_code == 200
    assert client.get(f"/begaran/{bid}").status_code == 200
    # Två sidor i samma förhandsvisning ska bara ge en (1) READ-rad inom dedup-fönstret.
    assert client.get(f"/filer/{fid}/sida/1.png").status_code == 200
    assert client.get(f"/filer/{fid}/sida/2.png").status_code == 200

    c = _conn(db)
    try:
        assert c.execute(
            "SELECT COUNT(*) FROM audit_logg WHERE atgard = 'READ' AND tabell = 'handling' AND rad_id = ? AND aktor_id = ?",
            (str(hid), admin_id),
        ).fetchone()[0] >= 1
        assert c.execute(
            "SELECT COUNT(*) FROM audit_logg WHERE atgard = 'READ' AND tabell = 'arende' AND rad_id = ? AND aktor_id = ? AND kanal = 'WEBB'",
            (str(aid), admin_id),
        ).fetchone()[0] >= 1
        assert c.execute(
            "SELECT COUNT(*) FROM audit_logg WHERE atgard = 'READ' AND tabell = 'arende' AND rad_id = ? AND aktor_id = ? AND kanal = 'API'",
            (str(aid), admin_id),
        ).fetchone()[0] >= 1
        assert c.execute(
            "SELECT COUNT(*) FROM audit_logg WHERE atgard = 'READ' AND tabell = 'begaran' AND rad_id = ? AND aktor_id = ?",
            (str(bid), admin_id),
        ).fetchone()[0] >= 1
        n_sida = c.execute(
            "SELECT COUNT(*) FROM audit_logg WHERE atgard = 'READ' AND tabell = 'fil' AND rad_id = ? AND aktor_id = ? AND kanal = 'forhandsvisning'",
            (str(fid), admin_id),
        ).fetchone()[0]
        assert n_sida == 1, f"flersidig förhandsvisning ska dedubbleras till 1 READ-rad, fick {n_sida}"
        ok, brott = verifiera_kedja(c)
        assert ok, brott
    finally:
        c.close()

    # Negativt (T3): REVISOR som nekas /filer/{fid}/sida/1.png får 403 och ska inte ge en READ-rad för filen.
    logga_in(client, "REVISOR")
    rev_id = str(rader(db, "SELECT id FROM anvandare WHERE roll = 'REVISOR' ORDER BY id LIMIT 1"))
    assert client.get(f"/filer/{fid}/sida/1.png").status_code == 403
    assert rader(
        db,
        f"SELECT COUNT(*) FROM audit_logg WHERE atgard = 'READ' AND tabell = 'fil' AND rad_id = '{fid}' AND aktor_id = '{rev_id}'",
    ) == 0


# --- GS1–GS6: Gallringsstopp / legal hold -------------------------------------------------------------------------

def test_gs1_manuellt_gallringsstopp_pa_handling_och_arende_via_http(env):
    """GS1–GS6: Sätt/häv gallringsstopp på handling och ärende via HTTP, syns på /handlingar, /arenden och /gallring, stoppar gallring."""
    client, db = env
    _styrelsens_gallringsbeslut(db)
    c = _conn(db)
    with c:
        c.execute("UPDATE anvandare SET far_besluta = 1 WHERE roll IN ('ADMIN', 'BESLUTSFATTARE')")
    c.close()

    logga_in(client, "ADMIN")
    # Skapa ett vanligt ärende via HTTP (T1) och lägg en gallringsmogen handling i det + en fri handling.
    r_a = client.post("/api/arenden", data={"rubrik": "Avtalstvist med leverantör", "typ": "ARENDE"}, headers=_h(client))
    assert r_a.status_code == 200, r_a.text
    aid = r_a.json()["id"]
    hid_fri = _gammal_handling(db, "Fri äldre handling")
    hid_i_arende = _gammal_handling(db, "Handling i ärende med tvist", arende_id=aid)

    # Före stopp syns båda under Kan gallras nu.
    s0 = BeautifulSoup(client.get("/gallring").text, "html.parser")
    kan0 = {a["href"] for a in s0.select("#kan-gallras a")}
    assert f"/handlingar/{hid_fri}" in kan0 and f"/handlingar/{hid_i_arende}" in kan0

    # Validering: för kort skäl eller ogiltig typ ger 400 + X-Fel-Falt.
    r_bad = client.post(
        f"/api/handlingar/{hid_fri}/gallringsstopp",
        data={"typ": "TVIST", "skal": "hej"},
        headers=_h(client),
    )
    assert r_bad.status_code == 400 and r_bad.headers.get("x-fel-falt") == "skal"
    r_bad_typ = client.post(
        f"/api/handlingar/{hid_fri}/gallringsstopp",
        data={"typ": "OGILTIG", "skal": "Pågående tvist i tingsrätten"},
        headers=_h(client),
    )
    assert r_bad_typ.status_code == 400 and r_bad_typ.headers.get("x-fel-falt") == "typ"

    # Sätt gallringsstopp på den fria handlingen via HTTP.
    r_h = client.post(
        f"/api/handlingar/{hid_fri}/gallringsstopp",
        data={"typ": "TVIST", "skal": "Pågående tvist om faktura, mål T 1234-26"},
        headers=_h(client),
    )
    assert r_h.status_code == 204, r_h.text

    # Sätt gallringsstopp på hela ärendet via HTTP.
    r_as = client.post(
        f"/api/arenden/{aid}/gallringsstopp",
        data={"typ": "TILLSYN", "skal": "Skolinspektionen granskar ärendet, dnr SI 2026-99"},
        headers=_h(client),
    )
    assert r_as.status_code == 204, r_as.text

    # T4: Både handlingssidan, ärendesidan och /gallring visar stoppet tydligt för användaren.
    sh = BeautifulSoup(client.get(f"/handlingar/{hid_fri}").text, "html.parser")
    assert sh.select_one("#gallringsstopp-notis") is not None
    assert "Tvist" in sh.select_one("#gallringsstopp-notis").get_text()
    sa_h = BeautifulSoup(client.get(f"/handlingar/{hid_i_arende}").text, "html.parser")
    assert sa_h.select_one("#gallringsstopp-notis") is not None
    sa = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    assert sa.select_one("#arende-gallringsstopp") is not None

    # /gallring: varken hid_fri eller hid_i_arende får gallras; båda visas under #stoppade-gallring.
    sg = BeautifulSoup(client.get("/gallring").text, "html.parser")
    kan1 = {a["href"] for a in sg.select("#kan-gallras a")}
    assert f"/handlingar/{hid_fri}" not in kan1 and f"/handlingar/{hid_i_arende}" not in kan1
    stopp = sg.select_one("#stoppade-gallring")
    assert stopp is not None
    stopp_lankar = {a["href"] for a in stopp.select("a")}
    assert f"/handlingar/{hid_fri}" in stopp_lankar and f"/handlingar/{hid_i_arende}" in stopp_lankar

    # Direkt POST /api/gallring och direkt service.gallra() vägrar gallra stoppade handlingar.
    assert client.post("/api/gallring", data={"handling_id": str(hid_fri), "bekraftar": "1"}, headers=_h(client)).status_code == 400
    assert client.post("/api/gallring", data={"handling_id": str(hid_i_arende), "bekraftar": "1"}, headers=_h(client)).status_code == 400
    from diarium.service import gallra
    c = _conn(db)
    try:
        with c:
            bid = c.execute(
                "INSERT INTO beslut (typ, omfattning, lagrum, motivering, beslutsfattare, beslutat_at) "
                "VALUES ('GALLRING', '[]', '10 §', 'test', '1', '2026-12-08')"
            ).lastrowid
        try:
            gallra(c, [hid_fri], bid)
            raise AssertionError("service.gallra ska vägra handling med gallringsstopp")
        except ValueError as e:
            assert "gallringsstopp" in str(e).lower()
        try:
            gallra(c, [hid_i_arende], bid)
            raise AssertionError("service.gallra ska vägra handling i ärende med gallringsstopp")
        except ValueError as e:
            assert "gallringsstopp" in str(e).lower()
    finally:
        c.close()

    # Gallringsstopp döljer INTE handlingen från /sok (till skillnad från GDPR art. 18).
    assert f"/handlingar/{hid_fri}" in client.get("/sok?q=Fri").text

    # Negativt (T3): REVISOR, EHT och HUVUDMAN får inte sätta eller häva gallringsstopp.
    for roll in ("REVISOR", "EHT", "HUVUDMAN"):
        logga_in(client, roll)
        assert client.post(
            f"/api/handlingar/{hid_fri}/gallringsstopp", data={"upphor": "1"}, headers=_h(client), follow_redirects=False
        ).status_code in (303, 403), roll
        assert client.post(
            f"/api/arenden/{aid}/gallringsstopp", data={"upphor": "1"}, headers=_h(client), follow_redirects=False
        ).status_code in (303, 403), roll

    # Häv båda gallringsstoppen via HTTP -> båda återkommer i #kan-gallras.
    logga_in(client, "BESLUTSFATTARE")
    assert client.post(f"/api/handlingar/{hid_fri}/gallringsstopp", data={"upphor": "1"}, headers=_h(client)).status_code == 204
    assert client.post(f"/api/arenden/{aid}/gallringsstopp", data={"upphor": "1"}, headers=_h(client)).status_code == 204
    sg2 = BeautifulSoup(client.get("/gallring").text, "html.parser")
    kan2 = {a["href"] for a in sg2.select("#kan-gallras a")}
    assert f"/handlingar/{hid_fri}" in kan2 and f"/handlingar/{hid_i_arende}" in kan2


def test_gs2_automatiskt_gallringsstopp_vid_overklagande_och_oppen_tillsyn(env):
    """GS2: Pågående överklagande (även efter expedierad begäran) och öppet TILLSYN-ärende stoppar gallring automatiskt."""
    from diarium.gallring import kandidater
    from diarium.service import gallra
    client, db = env
    logga_in(client, "ADMIN")

    # 1. Öppet TILLSYN-ärende skapat via HTTP (T1).
    r_t = client.post("/api/arenden", data={"rubrik": "Skolinspektionen tillsyn 2026", "typ": "TILLSYN"}, headers=_h(client))
    assert r_t.status_code == 200, r_t.text
    tid = r_t.json()["id"]
    hid_tillsyn = _gammal_handling(db, "Underlag i pågående tillsyn", arende_id=tid)

    # 2. Expedierad begäran med pågående överklagande (status OVERLAMNAD).
    hid_ov = _gammal_handling(db, "Begärd handling under överklagande")
    c = _conn(db)
    try:
        with c:
            b_aid = c.execute(
                "INSERT INTO arende (arende_nr, rubrik, typ, status, oppnad_at) VALUES ('2026-9901', 'Begäran', 'BEGARAN_TF', 'AVSLUTAD', '2026-10-01')"
            ).lastrowid
            bid = c.execute(
                "INSERT INTO begaran (arende_id, mottagen_at, kanal, begaran_text, tidsmal_at, status, expedierad_at) "
                "VALUES (?, '2026-10-01', 'MEJL', 'Begäran', '2026-10-03', 'EXPEDIERAD', '2026-10-02')",
                (b_aid,),
            ).lastrowid
            c.execute("INSERT INTO begaran_handling (begaran_id, handling_id, status) VALUES (?, ?, 'MASKERAD')", (bid, hid_ov))
            bes_id = c.execute(
                "INSERT INTO beslut (arende_id, typ, omfattning, lagrum, motivering, beslutsfattare, beslutat_at) "
                "VALUES (?, 'DELVIS_AVSLAG', '{}', 'OSL 23:2', 'skäl', '1', '2026-10-02')",
                (b_aid,),
            ).lastrowid
            ov_aid = c.execute(
                "INSERT INTO arende (arende_nr, rubrik, typ, status, oppnad_at) VALUES ('2026-9902', 'Överklagande', 'OVERKLAGANDE', 'OPPEN', '2026-10-10')"
            ).lastrowid
            ov_id = c.execute(
                "INSERT INTO overklagande (begaran_id, beslut_id, arende_id, inkom_at, fick_del_at, status, skapad_at) "
                "VALUES (?, ?, ?, '2026-10-10', '2026-10-03', 'OVERLAMNAD', '2026-10-10')",
                (bid, bes_id, ov_aid),
            ).lastrowid
            gall_bes_id = c.execute(
                "INSERT INTO beslut (typ, omfattning, lagrum, motivering, beslutsfattare, beslutat_at) "
                "VALUES ('GALLRING', '[]', '10 §', 'test', '1', '2026-12-08')"
            ).lastrowid

        kand_ids = {h["id"] for h in kandidater(c)}
        assert hid_tillsyn not in kand_ids, "öppet TILLSYN-ärende ska stoppa gallring"
        assert hid_ov not in kand_ids, "pågående överklagande ska stoppa gallring även när begäran är EXPEDIERAD"

        for hid_block, ord_ in ((hid_tillsyn, "tillsyn"), (hid_ov, "överklagande")):
            try:
                gallra(c, [hid_block], gall_bes_id)
                raise AssertionError(f"service.gallra ska vägra handling blockerad av {ord_}")
            except ValueError as e:
                assert ord_ in str(e).lower(), str(e)

        # När tillsynsärendet avslutas och överklagandet avslås blir handlingarna gallringsbara igen.
        with c:
            c.execute("UPDATE arende SET status = 'AVSLUTAD', avslutad_at = '2026-12-08' WHERE id = ?", (tid,))
            c.execute("UPDATE overklagande SET status = 'AVGJORD', dom_utfall = 'AVSLOGS', dom_at = '2026-12-01' WHERE id = ?", (ov_id,))
        kand_efter = {h["id"] for h in kandidater(c)}
        assert hid_tillsyn in kand_efter and hid_ov in kand_efter
    finally:
        c.close()


# --- PM1–PM3: Riktade påminnelser (DPIA, PUB, kommunens arkivmyndighet) -------------------------------------------

def test_pm1_pub_paminnelse_bara_nar_externt_bitrade_finns_och_arkivmyndighet_kan_klarmarkeras(env, monkeypatch):
    """PM2–PM3: PUB-påminnelse syns bara när molnkopia/e-post är inställt och PUB saknas; arkivmyndighet kan bockas av."""
    from diarium import kalendarium
    client, db = env
    monkeypatch.delenv("IMAP_HOST", raising=False)
    c = _conn(db)
    try:
        # Stäng av extern e-post & molnkopia -> ingen PUB-påminnelse ska skapas.
        with c:
            c.execute("DELETE FROM installning WHERE nyckel IN ('smtp_host', 'backup_moln', 'arkivmyndighet_kontaktad')")
            c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('huvudman_kommuner', 'Exempelkommun')")
        titlar_utan = [h["titel"] for h in kalendarium.handelser(c, idag=date(2026, 12, 8))]
        assert not any("personuppgiftsbiträdesavtal" in t.lower() or "pub" in t.lower() for t in titlar_utan), titlar_utan
        # Samråd med kommunens arkivmyndighet finns med och nämner Exempelkommun i beskrivningen.
        ark = [h for h in kalendarium.handelser(c, idag=date(2026, 12, 8)) if "arkivmyndighet" in h["titel"].lower()]
        assert len(ark) == 1 and "Exempelkommun" in ark[0]["text"], ark

        # Konfigurera molnkopia -> nu dyker PUB-påminnelsen upp!
        with c:
            c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('backup_moln', 'gdrive-krypterad:diarium')")
        pub = [h for h in kalendarium.handelser(c, idag=date(2026, 12, 8)) if "personuppgiftsbiträdesavtal" in h["titel"].lower()]
        assert len(pub) == 1 and pub[0]["lank"] == "/installningar/styrdokument/personuppgiftsbitradesavtal", pub
    finally:
        c.close()

    # T1 & T4: På /kalendarium ser ADMIN kortet #arkivmyndighet och kan markera samrådet som klart med notering.
    logga_in(client, "ADMIN")
    s1 = BeautifulSoup(client.get("/kalendarium").text, "html.parser")
    kort = s1.select_one("#arkivmyndighet")
    assert kort is not None and "Exempelkommun" in kort.get_text()
    assert kort.select_one("form[hx-post='/api/kalendarium/arkivmyndighet']") is not None

    # Negativt (T3): BESLUTSFATTARE och REVISOR får 403 på POST /api/kalendarium/arkivmyndighet.
    for roll in ("BESLUTSFATTARE", "REVISOR"):
        logga_in(client, roll)
        assert client.post(
            "/api/kalendarium/arkivmyndighet", data={"klar": "1", "notering": "test"}, headers=_h(client)
        ).status_code == 403, roll

    # ADMIN markerar samrådet som klart -> försvinner ur kalendariets kommande händelser men visas som Klart på /kalendarium.
    logga_in(client, "ADMIN")
    r_ok = client.post(
        "/api/kalendarium/arkivmyndighet",
        data={"klar": "1", "notering": "Kontaktat kommunarkivet, svar sparat i e-post"},
        headers=_h(client),
    )
    assert r_ok.status_code == 200, r_ok.text
    c = _conn(db)
    try:
        ark_efter = [h for h in kalendarium.handelser(c, idag=date(2026, 12, 8)) if "arkivmyndighet" in h["titel"].lower()]
        assert not ark_efter, "klarmarkerat samråd ska inte längre ligga som öppen påminnelse"
    finally:
        c.close()
    s2 = BeautifulSoup(client.get("/kalendarium").text, "html.parser")
    assert "Klart" in s2.select_one("#arkivmyndighet").get_text()
    assert "svar sparat i e-post" in s2.select_one("#arkivmyndighet").get_text()

    # Kan ångras (klar=0) -> påminnelsen kommer tillbaka.
    assert client.post("/api/kalendarium/arkivmyndighet", data={"klar": "0"}, headers=_h(client)).status_code == 200
    c = _conn(db)
    try:
        assert any("arkivmyndighet" in h["titel"].lower() for h in kalendarium.handelser(c, idag=date(2026, 12, 8)))
    finally:
        c.close()


def test_begaran_som_ar_beslutad_men_inte_skickad_haller_kvar_handlingen(env):
    """En begäran är öppen tills svaret är skickat: BESLUTAD (beslutet fattat, inte expedierat) ger gallringshinder
    precis som NY. Först EXPEDIERAD släpper hindret (granskning 2026-12-09; förut räknades bara NY)."""
    from diarium.service import gallringshinder
    client, db = env
    hid = _gammal_handling(db, "Handling som är begärd")
    c = _conn(db)
    try:
        bid = c.execute("SELECT id FROM begaran ORDER BY id LIMIT 1").fetchone()[0]
        with c:
            c.execute("INSERT INTO begaran_handling (begaran_id, handling_id) VALUES (?, ?)", (bid, hid))
        for status, hinder in (("NY", True), ("BESLUTAD", True), ("EXPEDIERAD", False)):
            with c:
                c.execute("UPDATE begaran SET status = ? WHERE id = ?", (status, bid))
            assert bool(gallringshinder(c, hid)) is hinder, status
    finally:
        c.close()



def test_dpia_kortet_sager_vad_som_saknas_och_oversynen_foljer_artikel_35_11(env):
    """Användaren 2026-12-09 (punkt 5): "Saknas" var otydligt: ingen bedömning alls, eller ingen underskriven kopia?
    Kortet säger nu vad som gäller i varje läge, och den årliga påminnelsen nämner när lagen kräver översyn."""
    from diarium import kalendarium
    client, db = env
    logga_in(client, "ADMIN")
    kort = BeautifulSoup(client.get("/kalendarium").text, "html.parser").select_one("#arkivmyndighet").get_text(" ", strip=True)
    assert "Ingen konsekvensbedömning är registrerad i diariet" in kort, kort
    assert "underskriven" in kort and "ladda upp" in kort.lower(), kort

    r = client.post("/api/styrdokument/konsekvensbedomning/utkast", data={"text": "Konsekvensbedömning, test."}, headers=_h(client))
    assert r.status_code == 200, r.text
    kort = BeautifulSoup(client.get("/kalendarium").text, "html.parser").select_one("#arkivmyndighet").get_text(" ", strip=True)
    assert "väntar på underskrift" in kort and "gäller först" in kort, kort
    assert "Ingen konsekvensbedömning" not in kort

    d = fitz.open()
    d.new_page().insert_text((50, 80), "Underskrivet")
    png = d[0].get_pixmap().tobytes("png")
    r = client.post(f"/api/styrdokument/{r.json()['id']}/underskriven", data={"bekraftar": "1"},
                    files={"file": ("dpia.png", png, "image/png")}, headers=_h(client))
    assert r.status_code == 200, r.text
    sida = BeautifulSoup(client.get("/kalendarium").text, "html.parser")
    assert "Konsekvensbedömning (DPIA" not in (sida.select_one("#arkivmyndighet") or sida).get_text(), "gäller: inget att göra"
    c = _conn(db)
    try:
        over = [h for h in kalendarium.handelser(c) if h["titel"].startswith("Se över: Konsekvensbedömning")]
    finally:
        c.close()
    assert len(over) == 1 and "artikel 35.11" in over[0]["text"] and "ny AI-modell" in over[0]["text"], over
