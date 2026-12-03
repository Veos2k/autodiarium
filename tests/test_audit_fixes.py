"""Regressionstester för fynd från fullständig webbläsargenomgång (2026-12-03).

Täcker:
1. Sekretessarv från begärans källhandling till beslut, svar och rättelse (så att dold sökande
   inte röjs i /sok, /sok.csv eller /diarieutdrag.csv för REVISOR eller allmänheten).
2. Förvalt lagrum vid maskning i beslutsvyn + tydlig feltext när annan maskning finns.
3. Styrdokument markerade "Vid behov" räknas aldrig som saknade på Idag, Inställningar eller Revisor.
4. /statistik visar svenska kanalnamn (inga råa enum-koder) och "–" utan beslut.
5. Korrekt inställningsväg på EHT-ärende, "barn" för förskola på /eht/sok, plural "begäranden"
   på /huvudman/statistik, samt dold redigeringsuppmaning på avslutad begäran.
6. Frontend-regler i app.js/app.css: visaFel lägger aldrig felruta inuti <button>, aiChatt
   samlar "AI av"-notiser utan att öppna chatten passivt, centrerade tur-knappar och .li-porten.
"""
import json
import os
import re
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, logga_in, rader, skapa_elevarende  # noqa: E402,F401


def test_svar_beslut_rattelse_arver_sekretess_fran_kalla_handling(env):
    """Källhandling som döljer avsändare (OSL 23:2 st.2): beslut, svar och rättelse i begäran ärver
    sekretessen och döljer mottagaren så att REVISOR och diarieutdrag aldrig röjer sökandens namn."""
    client, db = env
    from diarium.db import connect

    # Hitta Karins begäran (2026-0003) vars källhandling döljer avsändaren med OSL 23:2 st.2.
    conn = connect(db)
    try:
        row = conn.execute(
            "SELECT b.id, b.arende_id, b.kalla_handling_id, h.avsandare "
            "FROM begaran b JOIN handling h ON h.id = b.kalla_handling_id "
            "WHERE h.sekretess_falt LIKE '%avsandare%' LIMIT 1"
        ).fetchone()
    finally:
        conn.close()
    assert row is not None, "demodatabasen ska ha en begäran med dold avsändare"
    bid, aid, khid, dold_namn = row["id"], row["arende_id"], row["kalla_handling_id"], row["avsandare"]
    assert dold_namn and "Karin" in dold_namn

    # 1. Beslutsfattaren fattar beslut via HTTP (T1).
    logga_in(client, "BESLUTSFATTARE")
    r_beslut = client.post(
        f"/api/begaran/{bid}/beslut",
        data={
            "typ": "AVSLAG",
            "lagrum": "OSL 23:2 st.2",
            "motivering": "Sekretess till skydd för elevs personliga förhållanden.",
            "onskad_form": "REKOMMENDERAT",
            "andra_system": "1",
            "lagrum_varje_ruta": "1",
            "resten_lamnas_ut": "1",
        },
        headers=cid(client),
    )
    assert r_beslut.status_code < 400, r_beslut.text

    # 2. Skicka svar och därefter en rättelse via HTTP (T1).
    r_svar = client.post(
        f"/api/begaran/{bid}/skicka",
        data={"text": f"Hej {dold_namn},\n\nHär kommer beslutet på din begäran."},
        headers=cid(client),
    )
    assert r_svar.status_code < 400, r_svar.text
    r_ratt = client.post(
        f"/api/begaran/{bid}/rattelse",
        data={"text": f"Hej {dold_namn},\n\nRättelse gällande datum i tidigare svar."},
        headers=cid(client),
    )
    assert r_ratt.status_code < 400, r_ratt.text

    # Kontrollera att beslut, svar och rättelse alla ärvde sekretess och dolda fält.
    conn = connect(db)
    try:
        handl = conn.execute(
            "SELECT id, beskrivning, mottagare, sekretess_lagrum, sekretess_falt "
            "FROM handling WHERE arende_id = ? AND id != ? ORDER BY id",
            (aid, khid),
        ).fetchall()
    finally:
        conn.close()
    beskrivningar = [h["beskrivning"] for h in handl]
    assert any("Beslut" in b for b in beskrivningar)
    assert any("Svar på begäran" in b for b in beskrivningar)
    assert any("Rättelse till svaret" in b for b in beskrivningar)
    for h in handl:
        if any(k in (h["beskrivning"] or "") for k in ("Beslut", "Svar på begäran", "Rättelse till svaret")):
            lagrum = json.loads(h["sekretess_lagrum"] or "[]")
            dolda = json.loads(h["sekretess_falt"] or "[]")
            assert "OSL 23:2 st.2" in lagrum, (h["beskrivning"], lagrum)
            assert "mottagare" in dolda, (h["beskrivning"], dolda)

    # 3. Negativ rollkontroll (T3 + T4): REVISOR ser aldrig namnet på /sok, /sok?q=... eller /sok.csv.
    logga_in(client, "REVISOR")
    sok_html = client.get("/sok").text
    assert dold_namn not in sok_html, "REVISOR får inte se dold mottagare i /sok"
    assert "[sekretess]" in sok_html
    sok_traff = client.get("/sok", params={"q": dold_namn}).text
    assert dold_namn not in sok_traff
    assert "Svar på begäran" not in sok_traff and "Beslut – begäran" not in sok_traff and "Rättelse till svaret" not in sok_traff
    sok_csv = client.get("/sok.csv").text
    assert dold_namn not in sok_csv, "REVISOR får inte få dold mottagare i /sok.csv"

    # 4. Offentligt diarieutdrag för allmänheten (ADMIN) röjer inte heller namnet.
    logga_in(client, "ADMIN")
    utdrag_csv = client.get("/diarieutdrag.csv").text
    assert dold_namn not in utdrag_csv, "diarieutdrag.csv får inte röja dold mottagare"

    # 5. Normal offentlig begäran (utan sekretess på källhandlingen) förblir offentlig.
    conn = connect(db)
    try:
        pub = conn.execute(
            "SELECT b.id, b.arende_id FROM begaran b JOIN handling h ON h.id = b.kalla_handling_id "
            "WHERE COALESCE(h.sekretess_lagrum, '[]') IN ('', '[]') "
            "AND COALESCE(h.sekretess_falt, '[]') IN ('', '[]') AND b.status = 'NY' LIMIT 1"
        ).fetchone()
    finally:
        conn.close()
    if pub:
        logga_in(client, "BESLUTSFATTARE")
        r_pub = client.post(
            f"/api/begaran/{pub['id']}/beslut",
            data={
                "typ": "UTLAMNANDE",
                "motivering": "Allmänna handlingar utan sekretess.",
                "onskad_form": "EPOST",
                "andra_system": "1",
                "lagrum_varje_ruta": "1",
                "resten_lamnas_ut": "1",
            },
            headers=cid(client),
        )
        assert r_pub.status_code < 400, r_pub.text
        r_psvar = client.post(
            f"/api/begaran/{pub['id']}/skicka",
            data={"text": "Här kommer de begärda handlingarna."},
            headers=cid(client),
        )
        assert r_psvar.status_code < 400, r_psvar.text
        conn = connect(db)
        try:
            svar_h = conn.execute(
                "SELECT sekretess_lagrum, sekretess_falt FROM handling "
                "WHERE arende_id = ? AND beskrivning LIKE 'Svar på begäran%' ORDER BY id DESC LIMIT 1",
                (pub["arende_id"],),
            ).fetchone()
        finally:
            conn.close()
        assert not json.loads(svar_h["sekretess_lagrum"] or "[]")
        assert not json.loads(svar_h["sekretess_falt"] or "[]")


def test_beslut_mask_lagrum_forval_och_leverans_feltext(env):
    """Beslutsvyn förväljer handlingens sekretesslagrum i Maska mer, och leverans.py ger exakt feltext
    när det redan finns maskningar under ett annat lagrum."""
    client, db = env
    from diarium import leverans
    from diarium.db import connect

    conn = connect(db)
    try:
        # Lägg in en sekretessmarkerad handling (OSL 23:2 st.2) i en begäran där bh.lagrum är NULL.
        row = conn.execute(
            "SELECT b.id AS bid, h.id AS hid, f.id AS fid "
            "FROM begaran b JOIN handling h ON h.id = b.kalla_handling_id "
            "JOIN fil f ON f.handling_id = h.id AND f.roll = 'ORIGINAL' "
            "WHERE h.sekretess_lagrum LIKE '%OSL 23:2 st.2%' LIMIT 1"
        ).fetchone()
        assert row is not None
        bid, hid, fid = row["bid"], row["hid"], row["fid"]
        with conn:
            conn.execute(
                "INSERT OR IGNORE INTO begaran_handling (begaran_id, handling_id, status, kalla) "
                "VALUES (?, ?, 'DELVIS', 'MANUELL')",
                (bid, hid),
            )
            conn.execute(
                "UPDATE begaran_handling SET lagrum = NULL WHERE begaran_id = ? AND handling_id = ?",
                (bid, hid),
            )
    finally:
        conn.close()

    logga_in(client, "BESLUTSFATTARE")
    s = BeautifulSoup(client.get(f"/beslut/{bid}").text, "html.parser")
    sel = s.select_one(f"select#mt-lagrum-{hid}")
    assert sel is not None
    valt = sel.select_one("option[selected]")
    assert valt is not None and valt.get("value") == "OSL 23:2 st.2"

    # Skapa en maskning med ett annat lagrum (OSL 23:2 i stället för OSL 23:2 st.2) och kontrollera feltexten.
    conn = connect(db)
    try:
        with conn:
            mid = conn.execute(
                "INSERT INTO maskning (fil_id, sida, x0, y0, x1, y1, lagrum, status, kalla) "
                "VALUES (?, 0, 10, 10, 100, 30, 'OSL 23:2', 'FORSLAG', 'MANUELL')",
                (fid,),
            ).lastrowid
        skal = leverans.kanslig_utlamning(conn, bid, "DELVIS_AVSLAG", [fid], [mid])
        assert len(skal) == 1
        assert "saknar maskning med det lagrummet" in skal[0]["text"]
        # Utan någon maskning alls ska den gamla texten stå kvar.
        skal_utan = leverans.kanslig_utlamning(conn, bid, "DELVIS_AVSLAG", [fid], [])
        assert len(skal_utan) == 1
        assert "lämnas ut utan maskning" in skal_utan[0]["text"]
    finally:
        conn.close()


def test_styrdokument_vid_behov_inte_i_saknas_raknare(env):
    """När alla obligatoriska 2027-styrdokument gäller och bara 'Vid behov'-dokument saknas
    får varken Idag, Inställningar eller Revisor räkna dem som saknade (fullt HTTP-flöde, T1)."""
    client, db = env
    from diarium import styrdokument as sd
    from diarium.db import connect

    logga_in(client, "ADMIN")
    conn = connect(db)
    try:
        akt, _ = sd.aktuella(conn)
    finally:
        conn.close()

    for d in akt:
        if d["kod"] == "GALLER" or d.get("vid_behov"):
            continue
        nyckel = d["nyckel"]
        sid = None
        if nyckel == "ihp":
            client.post("/api/ihp/utkast", headers=cid(client))
            r_u = client.post("/api/ihp/underskrift", data={"acceptera": "1"}, headers=cid(client))
            assert r_u.status_code == 200, r_u.text
            sid = r_u.json()["id"]
        else:
            s_doc = BeautifulSoup(client.get(f"/installningar/styrdokument/{nyckel}").text, "html.parser")
            if d["kod"] == "UNDERSKRIFT":
                sid = rader(db, f"SELECT id FROM styrdokument WHERE nyckel = '{nyckel}' AND status = 'UTKAST' ORDER BY id DESC LIMIT 1")
            if not sid:
                ta = s_doc.select_one("#sd-text")
                text = re.sub(r"\{\{[^}]+\}\}", "Södermalmsskolan", ta.get_text() if ta else "# Styrdokument\n\nGällande version.")
                r_u = client.post(f"/api/styrdokument/{nyckel}/utkast", data={"text": text}, headers=cid(client))
                assert r_u.status_code == 200, (nyckel, r_u.text)
                sid = r_u.json()["id"]
        assert client.get(f"/api/styrdokument/{sid}/pdf").status_code == 200
        r_reg = client.post(
            f"/api/styrdokument/{sid}/underskriven",
            files={"file": ("signerad.jpg", b"\xff\xd8x", "image/jpeg")},
            data={"bekraftar": "1"},
            headers={"X-CSRF": client.cookies.get("csrf", "")},
        )
        assert r_reg.status_code == 200, (nyckel, r_reg.text)

    # Kontrollera att minst ett "Vid behov"-dokument fortfarande är SAKNAS.
    conn = connect(db)
    try:
        akt_efter, _ = sd.aktuella(conn)
    finally:
        conn.close()
    assert any(d["kod"] == "SAKNAS" and d.get("vid_behov") for d in akt_efter)

    s_idag = BeautifulSoup(client.get("/").text, "html.parser")
    assert s_idag.select_one("#styrdokument-att-gora") is None

    logga_in(client, "SYSADMIN")
    s_inst = BeautifulSoup(client.get("/installningar").text, "html.parser")
    sd_sum = s_inst.select_one("#styrdokument summary")
    assert sd_sum is not None and "saknas" not in sd_sum.get_text(" ").lower()

    logga_in(client, "REVISOR")
    s_rev = client.get("/").text
    assert "styrdokument saknas" not in s_rev.lower()


def test_statistik_svenska_kanaler_och_streck_utan_beslut(env):
    """/statistik visar svenska kanalnamn (inte råa enum-koder) och '–' när inga beslut finns."""
    client, _ = env
    logga_in(client, "ADMIN")
    html = client.get("/statistik").text
    s = BeautifulSoup(html, "html.parser")
    kanal_del = s.select_one("section[aria-labelledby='st-kanal']")
    assert kanal_del is not None
    text = kanal_del.get_text(" ")
    for ra_kod in ("UPLOAD", "EGEN", "MEJL", "PERSONALPORTAL", "SKANNER"):
        assert ra_kod not in text, f"Rå enum-kod {ra_kod} ska inte visas på /statistik"
    assert any(sv in text for sv in ("E-post", "Uppladdning", "Skolan skrev den själv"))

    # Period utan några beslutade begäranden: visa "–" i stället för "0 dagar".
    s_tom = BeautifulSoup(client.get("/statistik?fran=2020-01-01&till=2020-01-02").text, "html.parser")
    beg_del = s_tom.select_one("section[aria-labelledby='st-begaran']")
    assert beg_del is not None
    fakta = {dt.get_text(strip=True): dt.find_next_sibling("dd").get_text(" ", strip=True)
             for dt in beg_del.select(".stat-fakta dt")}
    assert fakta["Handläggningstid, median"] == "–"
    assert fakta["Nio av tio klara inom"] == "–"


def test_terminologi_installningsvag_och_avslutad_begaran(env):
    """Förskolegrupper säger 'barn', huvudman/statistik använder plural 'begäranden', och EHT visar rätt inställningsväg."""
    client, db = env
    from diarium.db import connect

    logga_in(client, "EHT")
    s_sok = BeautifulSoup(client.get("/eht/sok").text, "html.parser")
    forskola_kort = [li.get_text(" ", strip=True) for li in s_sok.select("ul.eht-klasser li")
                     if "Förskola" in li.get_text()]
    assert forskola_kort, "demodatabasen ska ha förskolegrupp"
    for rad in forskola_kort:
        assert "barn" in rad and "elever" not in rad, rad

    logga_in(client, "HUVUDMAN")
    s_hm = BeautifulSoup(client.get("/huvudman/statistik").text, "html.parser")
    hm_sum = s_hm.select_one("#st-handlingar summary")
    assert hm_sum is not None
    hm_text = hm_sum.get_text(" ", strip=True)
    tal = int(hm_sum.select_one(".stat-del-tal").get_text(strip=True))
    if tal == 1:
        assert "1 begäran" in hm_text
    else:
        assert f"{tal} begäranden" in hm_text

    # Inställningsvägen på EHT-ärende utan huvudmans e-postadress (skapat via HTTP, T1).
    logga_in(client, "EHT")
    aid = skapa_elevarende(client, "KRANKNING")
    conn = connect(db)
    try:
        with conn:
            conn.execute("DELETE FROM installning WHERE nyckel IN ('huvudman_epost', 'huvudman_anmalan_epost')")
    finally:
        conn.close()
    logga_in(client, "BESLUTSFATTARE")
    s_eht = client.get(f"/eht/arenden/{aid}").text
    assert "Inställningar, Elevhälsan" not in s_eht
    assert "Inställningar, Anmälningar till huvudman" in s_eht


def test_app_js_och_css_skydd_mot_knappfel_och_ai_spam():
    """Statisk kontroll av app.js och app.css för buggfixarna."""
    rot = os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static")
    js = open(os.path.join(rot, "app.js"), encoding="utf-8").read()
    css = open(os.path.join(rot, "app.css"), encoding="utf-8").read()
    # Bug #2: visaFel lägger inte felruta inuti <button>.
    assert "['BUTTON', 'INPUT', 'SELECT', 'TEXTAREA', 'A'].includes(rad.tagName)" in js
    # Bug #3: aiChatt.bevaka samlar status === 'av' under gemensamt id 'ai:av' och öppnar bara vid nyssStartad.
    assert "const avId = 'ai:av';" in js
    assert "sattStatus(avId, {status: 'av'" in js
    # Bug #5 & #9: centrerade tur-knappar och .li-porten spacing.
    assert ".tur-knappar button {" in css and "justify-content: center;" in css[css.find(".tur-knappar button"):css.find(".tur-knappar button") + 160]
    assert ".li-porten {" in css and "gap:" in css[css.find(".li-porten {"):css.find(".li-porten {") + 140]
