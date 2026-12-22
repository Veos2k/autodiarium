"""Idag (planering, rättelser, T3 för beslutsfattare), sekretessrad på handling/ärende, ärendetyper,
överväganden och migrering av avslutsanteckning.

Samlar tidigare test_idag_planering.py, test_rattelser_beslutsfattare.py, test_handling_sekretessrad.py,
test_avslut_anteckning.py och test_arende_typ.py."""
import json
import re
import sqlite3

from bs4 import BeautifulSoup

from diarium import formulera as fm
from diarium.service import ARENDE_TYPER, rattelse_foresla
from test_ai_forslag import _db
from test_arende_lagg_till import _h as _ah, _nytt_arende
from test_ui_flows import env, logga_in, rader  # noqa: F401


def test_idag_planering_rattelser_och_handling_sekretessrad(env):
    """Planeringstabell på Idag, rättelser utan rå JSON (T3 för beslutsfattare) och sekretessrad på handling/ärende."""
    client, db = env
    c = _db(db)
    hid_sek = c.execute("SELECT id FROM handling WHERE sekretess_lagrum LIKE '%OSL 23:2 st.2%' AND sekretess_ai_at IS NULL").fetchone()[0]
    hid_utan = c.execute("SELECT id FROM handling WHERE COALESCE(sekretess_lagrum, '[]') = '[]' AND sekretess_ai_at IS NULL").fetchone()[0]
    aid_sek = c.execute("SELECT arende_id FROM handling WHERE arende_id IS NOT NULL LIMIT 1").fetchone()[0]

    # 1. Tidigare test_handling_sekretessrad.py (före rättelseförslag): sekretessrad från intaget vs oprövad + ärendets knapp.
    logga_in(client, "ADMIN")
    rad1 = BeautifulSoup(client.get(f"/handlingar/{hid_sek}").text, "html.parser").select_one("#ai-sekretess")
    t1 = rad1.get_text(" ", strip=True)
    assert "vid intaget" in t1 and "OSL 23:2 st.2" in t1 and "när det har läst handlingen" not in t1
    assert rad1.button.get_text(strip=True) == "Pröva om (klassa och pröva sekretess)"
    rad2 = BeautifulSoup(client.get(f"/handlingar/{hid_utan}").text, "html.parser").select_one("#ai-sekretess")
    assert "när det har läst handlingen" in rad2.get_text(" ", strip=True) and rad2.button.get_text(strip=True) == "Pröva nu"

    knapp = lambda: "föreslå sekretess för ärendets" in client.get(f"/arenden/{aid_sek}").text  # noqa: E731
    c.execute("UPDATE handling SET sekretess_ai_at = NULL, sekretess_ai_begard_at = NULL, sekretess_lagrum = '[]' WHERE arende_id = ?", (aid_sek,))
    c.commit()
    assert knapp()
    c.execute("UPDATE handling SET sekretess_ai_at = '2026-10-11T08:00:00' WHERE arende_id = ?", (aid_sek,))
    c.commit()
    assert not knapp()

    # 2. ADMIN: Idag-planering och rättelser utan rå JSON.
    hid_gr = c.execute("SELECT id FROM handling WHERE granskad_av IS NOT NULL ORDER BY id LIMIT 1").fetchone()[0]
    with c:
        rattelse_foresla(c, hid_gr, "sekretess_lagrum", '["OSL 23:2 st.2", "OSL 25:1"]', "test", aktor=("AI", "AI"))
    c.close()
    s = BeautifulSoup(client.get("/").text, "html.parser")
    kort = s.select_one("details#planering")
    assert kort and kort.find("h2").get_text(strip=True) == "Kalendarium"
    rader_k = kort.select("#kalender-snart table tbody tr")
    assert 0 < len(rader_k) <= 8
    for tr in rader_k:
        nar = tr.select_one("td.planering-nar").get_text(" ", strip=True)
        assert re.search(r"(Försenat \d+ dagar?|Om \d+ dagar?|I dag) .*\d{4}-\d{2}-\d{2}", nar), nar
    saknas = [tr for tr in rader_k if "styrdokument ska finnas" in tr.get_text()]
    assert saknas and saknas[0].select("ul.planering-namn li")
    assert "saknas" in kort.select_one("#styrdokument-att-gora").get_text()
    # Ändrat medvetet (beslut av användaren 2026-12-21, docs/plan/2026-12-21_idag_flikar.md, IF6):
    # Rättelser att godkänna ligger nu som underkort (#rattelser-kort) direkt i flik 1 Ta emot (#fas-in).
    ratt_sec = s.select_one("#fas-in details#rattelser-kort")
    assert ratt_sec is not None
    ratt_text = ratt_sec.get_text(" ", strip=True)
    assert "OSL 23:2 st.2, OSL 25:1" in ratt_text and '["' not in ratt_text

    # 3. BESLUTSFATTARE (tidigare test_rattelser_beslutsfattare.py + planering T3): ser kalendarium men inga rättelser eller /installningar.
    logga_in(client, "BESLUTSFATTARE")
    s_b = BeautifulSoup(client.get("/").text, "html.parser")
    assert s_b.select("#planering #kalender-snart tbody tr") and not s_b.select_one("#styrdokument-att-gora")
    assert not s_b.select("#planering a[href^='/installningar']")
    assert not s_b.select_one("#rattelser-kort") and "Rättelser att godkänna" not in s_b.get_text()


def test_arende_typer_overvaganden_och_avslut_anteckning(env, monkeypatch):
    """Tidigare test_arende_typ.py och test_avslut_anteckning.py: typer i Skapa/Sök, överväganden och avslutsanteckning-migrering."""
    from diarium import db as dbmod
    from diarium.db import connect
    client, db = env

    # 1. Ärendetyper i Skapa, byte av typ, spärr på begäran, och Visa typ i Sök.
    logga_in(client, "ADMIN")
    h = {"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"}
    s = BeautifulSoup(client.get("/skapa").text, "html.parser")
    assert {o["value"] for o in s.select("#nytt-arende-typ option")} == set(ARENDE_TYPER)
    aid = client.post("/api/arenden", data={"rubrik": "Anmälan om kränkande behandling", "typ": "KRANKNING"}, headers=h).json()["id"]
    assert rader(db, f"SELECT typ FROM arende WHERE id = {aid}") == "KRANKNING"
    assert client.post("/api/arenden", data={"rubrik": "Test", "typ": "BEGARAN_TF"}, headers=h).status_code == 400
    assert "Kränkande behandling" in BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser").select_one("dl.uppgifter").get_text()
    # Ändrat medvetet (säkerhetsgranskningen pass 03): registratorn arbetar inte i ett elevärende (E4/E5) och kan inte
    # flytta det ut ur elevhälsans spärr genom att byta typ. Typbytet prövas i stället på ett vanligt ärende.
    assert client.post(f"/api/arenden/{aid}/uppgifter", data={"typ": "KLAGOMAL"}, headers=h).status_code == 403
    assert rader(db, f"SELECT typ FROM arende WHERE id = {aid}") == "KRANKNING"
    aid = client.post("/api/arenden", data={"rubrik": "Anmälan om kränkande behandling", "typ": "ARENDE"}, headers=h).json()["id"]
    assert client.post(f"/api/arenden/{aid}/uppgifter", data={"typ": "KLAGOMAL"}, headers=h).status_code == 200
    assert rader(db, f"SELECT typ FROM arende WHERE id = {aid}") == "KLAGOMAL"
    bid_ar = rader(db, "SELECT arende_id FROM begaran LIMIT 1")
    assert client.post(f"/api/arenden/{bid_ar}/uppgifter", data={"typ": "KLAGOMAL"}, headers=h).status_code == 400
    s_sok = BeautifulSoup(client.get("/sok?visa=arenden").text, "html.parser")
    rad = s_sok.select_one(".typval")
    namn = [a.contents[0].strip() for a in rad.select("a.chip")]
    assert rad.get_text().startswith("Visa typ:") and namn[:2] == ["Alla", "Allmän"] and "Begäran" in namn
    assert "Klagomål till huvudman" in namn and "Olycka och tillbud" not in namn
    s_kl = BeautifulSoup(client.get("/sok?visa=arenden&typ=KLAGOMAL").text, "html.parser")
    assert [a.get_text() for a in s_kl.select("table.arenden tbody tr:not(.fler-rad) td.beskrcell a")] == [
        "Anmälan om kränkande behandling"]
    assert client.get("/sok?visa=arenden&typ=arende").status_code == 200

    # 2. AI-överväganden på Beslut.
    logga_in(client, "BESLUTSFATTARE")
    hb = {"X-CSRF": client.cookies.get("csrf")}

    async def llm(prompt, system, schema, vanta=None):
        llm.prompt = prompt
        return {"text": "Uppgifterna rör en enskild elev."}
    monkeypatch.setattr(fm, "_llm", llm)
    bid = rader(db, "SELECT MIN(begaran_id) FROM begaran_handling")
    with sqlite3.connect(db) as c:
        c.execute("UPDATE begaran_handling SET status = 'OFFENTLIG' WHERE begaran_id = ?", (bid,))
    assert client.post(f"/api/begaran/{bid}/overvaganden", headers=hb).json() == {"text": None}
    with sqlite3.connect(db) as c:
        c.execute("UPDATE begaran_handling SET status = 'DELVIS', lagrum = 'OSL 23:2' WHERE begaran_id = ?", (bid,))
    assert client.post(f"/api/begaran/{bid}/overvaganden", headers=hb).json() == {"text": "Uppgifterna rör en enskild elev."}
    assert "lämnas ut med maskning" in llm.prompt and "OSL 23:2" in llm.prompt
    f = BeautifulSoup(client.get(f"/beslut/{bid}").text, "html.parser").select_one(f"#motivering{bid}")
    assert f and f["data-ai-forslag"] == f"/api/begaran/{bid}/overvaganden" and f["data-formulera"] == "overvaganden"

    # 3. Tidigare test_avslut_anteckning.py: gammal avslutsanteckning flyttas från audit_logg till arende.avslut_anteckning.
    logga_in(client, "ADMIN")
    aid_a1 = _nytt_arende(client)
    assert client.post(f"/api/arenden/{aid_a1}/avsluta", data={"anteckning": "Utrett och klart."}, headers=_ah(client)).status_code == 200
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE arende SET avslut_anteckning = NULL WHERE id = ?", (aid_a1,))
    efter = c.execute("SELECT efter FROM audit_logg WHERE tabell = 'arende' AND rad_id = ? AND efter LIKE '%AVSLUTAD%' "
                      "ORDER BY id DESC LIMIT 1", (str(aid_a1),)).fetchone()[0]
    assert json.loads(efter).get("motivering") == "Utrett och klart."
    c.close()
    dbmod._KLARA.clear()
    connect(db).close()
    c = sqlite3.connect(db)
    assert c.execute("SELECT avslut_anteckning FROM arende WHERE id = ?", (aid_a1,)).fetchone()[0] == "Utrett och klart."
    aid_a2 = _nytt_arende(client)
    with c:
        c.execute("UPDATE arende SET status = 'AVSLUTAD', avslut_anteckning = NULL WHERE id = ?", (aid_a2,))
    dbmod._KLARA.clear()
    connect(db).close()
    assert c.execute("SELECT avslut_anteckning FROM arende WHERE id = ?", (aid_a2,)).fetchone()[0] == ""
    c.close()
    assert "Utrett och klart." in client.get(f"/arenden/{aid_a1}").text


def test_morgon_listor_roll_i_listor_och_udda_siffror(env):
    """EHT Väntar grupperat med sort, sökfält med placeholder, roller i användarlistor samt udda Unicode-siffror."""
    import os, re
    import pytest
    from diarium import backup, ihp
    from diarium.eht_mallar import uppgift_rad
    from test_elevarende_p0 import skapa_elevarende
    from test_ui_flows import rader

    # 1. uppgift_rad + sökfält i mallar + udda siffror i backup/ihp.
    assert uppgift_rad("Dokumentera vad som hände (rektorn har fått en notis)", "INFORMERA_REKTOR") == (
        "informera", "Dokumentera", "Dokumentera vad som hände", "Rektorn har fått en notis")
    assert uppgift_rad("Utred vad som har hänt: prata med eleven (6 kap. 10 a §)", "UTRED")[3] == "Prata med eleven (6 kap. 10 a §)"
    assert uppgift_rad("Ring föräldern", None) == ("annan", "Uppgift", "Ring föräldern", None)
    mallar = os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "templates")
    for f in os.listdir(mallar):
        for m in re.finditer(r'<input[^>]*type="search"[^>]*>', open(os.path.join(mallar, f), encoding="utf-8").read()):
            assert "placeholder=" in m.group(0), (f, m.group(0)[:80])
    assert 'input[type=search] { background: var(--surface) url("/static/sok.svg")' in open(
        os.path.join(mallar, "..", "static", "app.css"), encoding="utf-8").read()
    for udda in ("²", "³", "①"):
        with pytest.raises(ValueError):
            backup.validera("backup_dagar", udda)
        with pytest.raises(ValueError):
            ihp.tolka_formular({"p_1.1_bevarandetid": udda}, {"processer": [{"kod": "1.1"}]})

    # 2. Roller i listor + udda siffror i URL:er + EHT #vantar grupperat per ärende.
    client, db = env
    def _val(url, sel):
        el = BeautifulSoup(client.get(url).text, "html.parser").select_one(sel)
        assert el is not None, (url, sel)
        return {o.get_text(strip=True): o["value"] for o in el.select("option") if o.get("value")}

    logga_in(client, "ADMIN")
    for udda in ("²", "³", "①"):
        for url in (f"/sok?tagg={udda}", f"/skapa?nya={udda}&fanns={udda}", f"/handlingar/1?arende={udda}",
                    f"/handlingar/1?skapa=1&fran_arende={udda}"):
            assert client.get(url, headers={"Accept": "text/html"}).status_code < 500, (url, udda)

    bid = rader(db, "SELECT MIN(id) FROM begaran WHERE status = 'NY'")
    bo = rader(db, "SELECT id FROM anvandare WHERE namn = 'Bo Beslutsfattare'")
    val_b = _val(f"/begaran/{bid}", "#k-tilldela")
    bo_rad = [k for k in val_b if k.startswith("Bo Beslutsfattare")]
    assert bo_rad and bo_rad[0].startswith("Bo Beslutsfattare (beslutsfattare") and val_b[bo_rad[0]] == str(bo)
    aid_v = rader(db, "SELECT MIN(a.id) FROM arende a WHERE NOT EXISTS (SELECT 1 FROM begaran b WHERE b.arende_id = a.id) "
                      "AND COALESCE(a.typ, '') NOT IN ('KRANKNING', 'ELEVHALSA')")
    val_a = _val(f"/arenden/{aid_v}", "#ansv-tilldelad")
    assert "Bo Beslutsfattare (beslutsfattare)" in val_a and "Rita Registrator (registrator)" in val_a and not any("revisor" in k for k in val_a)

    logga_in(client, "EHT")
    val_e = _val("/eht", "#eht-sok-ansvarig")
    assert "Eva Elevhälsa (elevhälsoteamet)" in val_e and "Bo Beslutsfattare (beslutsfattare)" in val_e
    aid_kr = skapa_elevarende(client, "KRANKNING")
    grupp = BeautifulSoup(client.get("/eht").text, "html.parser").select_one(f'#vantar article.vantar-grupp[aria-labelledby="vg-{aid_kr}"]')
    assert grupp and grupp.select_one(f'h3 a[href="/eht/arenden/{aid_kr}"]') and "Kränkande behandling" in grupp.get_text()
    rader_u = grupp.select("li.vantar-uppgift")
    # Ändrat medvetet (D2, docs/plan/2026-12-22_granskning_design.md): bara det som går att göra nu står i listan. Utreda och
    # Följa upp väntar på det första steget och räknas under raden.
    assert [r.select_one(".sort-markering").get_text(strip=True) for r in rader_u] == ["Dokumentera"]
    assert re.fullmatch(r"\d steg kvar efter detta", grupp.select_one(".steg-kvar").get_text(strip=True))
    lank = rader_u[0].select_one("a.eht-titel")
    assert re.fullmatch(rf"/eht/arenden/{aid_kr}/uppgifter/\d+", lank["href"]) and lank.get_text(strip=True) == "Dokumentera vad som hände"
    assert "uppgifter klara" in grupp.select_one(".vantar-steg").get_text()


def test_lage_ruta_pagar_och_avslutat_for_alla_arenden(env, monkeypatch):
    """#arende-lage (role=status) visar Pågår eller Avslutat + datum på elevärende, diarieärende och huvudmanssida."""
    from diarium import agent
    from test_anonyma_elevarenden import _avslutat_elevarende, html
    from test_elevarende_p0 import rader as rader_p, skapa_elevarende
    from test_huvudman_ansvar import anmalt_arende

    async def ask_llm(prompt, system, schema, tank=False):
        return {"strangar": ["Kalle Kurator", "Elev A"]} if "strangar" in schema["properties"] else {}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)

    def _lage(s):
        ruta = s.select_one("main #arende-lage")
        assert ruta is not None and ruta.get("role") == "status"
        return ruta

    client, db = env
    logga_in(client, "ADMIN")
    aid_d = rader_p(db, "SELECT id FROM arende WHERE avslutad_at IS NULL AND typ = 'ARENDE' ORDER BY id LIMIT 1")
    r_d = _lage(html(client, f"/arenden/{aid_d}"))
    assert "pagar" in r_d["class"] and "Pågår" in r_d.get_text()

    logga_in(client, "EHT")
    oppet = skapa_elevarende(client)
    r_op = _lage(html(client, f"/eht/arenden/{oppet}"))
    assert "pagar" in r_op["class"] and "Pågår" in r_op.get_text() and "Avslutat" not in r_op.get_text()

    aid_av, _ = _avslutat_elevarende(client, db)
    # Ändrat medvetet (säkerhetsgranskningen pass 03, punkt 34): kopian syns först när rektorn har godkänt den.
    from conftest import godkann_anonym
    godkann_anonym(db, aid_av)
    datum = rader_p(db, "SELECT substr(avslutad_at, 1, 10) FROM arende WHERE id = ?", (aid_av,))
    for vag in (f"/eht/arenden/{aid_av}", f"/arenden/{aid_av}"):
        logga_in(client, "BESLUTSFATTARE")
        r_a = _lage(html(client, vag))
        assert "klar" in r_a["class"] and "Avslutat" in r_a.get_text() and datum in r_a.get_text(), vag
    for roll in ("HUVUDMAN", "REVISOR"):
        logga_in(client, roll)
        r_r = _lage(html(client, f"/elevarenden/{aid_av}"))
        assert "klar" in r_r["class"] and "Avslutat" in r_r.get_text() and datum in r_r.get_text(), roll

    _, rid = anmalt_arende(client, db)
    logga_in(client, "HUVUDMAN")
    r_h = _lage(html(client, f"/huvudman/{rid}"))
    assert "pagar" in r_h["class"] and "Pågår" in r_h.get_text()


def test_semesterlage_mitt_konto_att_gora_epostnotis_och_roller(env):
    """P2-EXT-01: semesterläge på /mitt-konto, banderoller, rektor_id, att_gora, epostnotis, ingen behörighetseskalering och rollspärrar (T3)."""
    import json
    from datetime import date, timedelta
    from diarium import epostnotis, guide, service
    from diarium.db import connect
    from test_ui_flows import rader

    client, db = env
    csrf = lambda: {"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"}
    rektor = rader(db, "SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' AND aktiv = 1 ORDER BY id LIMIT 1")
    admin = rader(db, "SELECT id FROM anvandare WHERE roll = 'ADMIN' AND aktiv = 1 ORDER BY id LIMIT 1")
    till = (date.today() + timedelta(days=7)).isoformat()

    # 1. Negativa roller (T3): REVISOR/HUVUDMAN får 403; BESLUTSFATTARE kan inte sätta för annan via admin-rutten.
    for roll in ("REVISOR", "HUVUDMAN"):
        logga_in(client, roll)
        assert client.post("/api/konto/franvaro", data={"franvarande_till": till, "ersattare_id": str(admin)}, headers=csrf()).status_code == 403
        assert client.post(f"/api/anvandare/{rektor}/franvaro", data={"franvarande_till": till, "ersattare_id": str(admin)}, headers=csrf()).status_code == 403
    logga_in(client, "BESLUTSFATTARE")
    assert client.post(f"/api/anvandare/{admin}/franvaro", data={"franvarande_till": till, "ersattare_id": str(rektor)}, headers=csrf()).status_code == 403

    # 2. Mitt konto + validering (förflutet datum, saknad ersättare, sig själv) + aktivera semesterläge + banderoller + logg utan namn.
    assert "Semesterläge och ställföreträdare" in client.get("/mitt-konto").text
    for data, falt in (({"franvarande_till": (date.today() - timedelta(days=1)).isoformat(), "ersattare_id": str(admin)}, "franvarande_till"),
                       ({"franvarande_till": till, "ersattare_id": ""}, "ersattare_id"),
                       ({"franvarande_till": till, "ersattare_id": str(rektor)}, "ersattare_id")):
        r_f = client.post("/api/konto/franvaro", data=data, headers=csrf())
        assert r_f.status_code == 400 and r_f.headers.get("X-Fel-Falt") == falt
    r_ok = client.post("/api/konto/franvaro", data={"franvarande_till": till, "ersattare_id": str(admin)}, headers=csrf())
    assert r_ok.status_code == 200 and r_ok.json()["franvarande_till"] == till and r_ok.json()["ersattare_id"] == admin
    b_bo = BeautifulSoup(client.get("/").text, "html.parser").find(id="semesterlage-banner").get_text(" ", strip=True)
    assert "Semesterläge är aktivt" in b_bo and "Rita Registrator" in b_bo

    logga_in(client, "ADMIN")
    b_ri = BeautifulSoup(client.get("/").text, "html.parser").find(id="semesterlage-banner").get_text(" ", strip=True)
    assert "ställföreträdare" in b_ri.lower() and "Bo Beslutsfattare" in b_ri
    rad_l = sqlite3.connect(db).execute("SELECT fore, efter FROM audit_logg WHERE tabell = 'anvandare' AND kanal = 'konto/franvaro' ORDER BY id DESC LIMIT 1").fetchone()
    assert rad_l and "Rita" not in (rad_l[1] or "") and "Bo" not in (rad_l[1] or "") and json.loads(rad_l[1])["ersattare_id"] == admin

    # 3. Tilldelat ärende & begäran + ingen behörighetseskalering + guide.att_gora + epostnotis.
    aid = client.post("/api/arenden", data={"rubrik": "Semestertest ärende"}, headers=csrf()).json()["id"]
    assert client.post(f"/api/arenden/{aid}/tilldela", data={"tilldelad_id": str(rektor)}, headers=csrf()).status_code in (200, 204)
    bid = rader(db, "SELECT b.id FROM begaran b JOIN begaran_handling bh ON bh.begaran_id = b.id "
                    "WHERE b.status = 'NY' AND (bh.status != 'OFFENTLIG' OR COALESCE(bh.lagrum, '') != '') LIMIT 1")
    assert client.post(f"/api/begaran/{bid}/kommentar", data={"tilldela": str(rektor)}, headers=csrf()).status_code == 200
    assert rader(db, f"SELECT far_besluta FROM anvandare WHERE id = {admin}") == 0
    assert client.post(f"/api/begaran/{bid}/beslut", data={"typ": "AVSLAG", "motivering": "Test", "andra_system": "1", "resten_lamnas_ut": "1"}, headers=csrf()).status_code == 403

    conn = connect(db)
    try:
        assert service.rektor_id(conn) == admin
        nu = service.stockholm_now()
        bo_u = dict(conn.execute("SELECT id, namn, epost, roll, far_besluta FROM anvandare WHERE id = ?", (rektor,)).fetchone())
        ri_u = dict(conn.execute("SELECT id, namn, epost, roll, far_besluta FROM anvandare WHERE id = ?", (admin,)).fetchone())
        assert guide.att_gora(conn, bo_u, nu) == []
        ri_p = guide.att_gora(conn, ri_u, nu)
        assert any(p["id"] == f"a{aid}" and "ställföreträdare" in p["text"].lower() for p in ri_p) and not any(p["url"].startswith("/eht/") for p in ri_p)
        with conn:
            conn.execute("UPDATE anvandare SET epost = 'bo@exempel.se', epost_ny = 1, epost_valt = 1 WHERE id = ?", (rektor,))
            conn.execute("UPDATE anvandare SET epost = 'rita@exempel.se', epost_ny = 1, epost_valt = 1 WHERE id = ?", (admin,))
            conn.execute("DELETE FROM epost_notis")
        skickade = []
        epostnotis.nya(conn, nu, lambda till_ep, amne, text: skickade.append((till_ep, amne, text)))
        assert "bo@exempel.se" not in {m[0] for m in skickade} and "rita@exempel.se" in {m[0] for m in skickade}
        assert all("Semestertest ärende" not in t for _, _, t in skickade)
    finally:
        conn.close()

    # 4. Stäng av semesterläget -> rektor_id återställs och banderollen försvinner. Bara systemadministratören ställer
    # in semesterläge åt någon annan (användaren 2026-12-09), så steget görs som systemadmin och inte som registratorn.
    logga_in(client, "SYSADMIN")
    r_av = client.post(f"/api/anvandare/{rektor}/franvaro", data={"franvarande_till": "", "ersattare_id": ""}, headers=csrf())
    assert r_av.status_code == 200 and r_av.json()["franvarande_till"] is None
    conn = connect(db)
    try:
        assert service.rektor_id(conn) == rektor
    finally:
        conn.close()
    assert BeautifulSoup(client.get("/").text, "html.parser").find(id="semesterlage-banner") is None


def test_bara_systemadmin_staller_in_semesterlage_at_nagon_annan(env):
    """Användaren 2026-12-09: semesterläge åt en kollega ställs bara in av systemadministratören, både på sidan och via
    API:t. Registratorn ställer bara in sitt eget (/api/konto/franvaro)."""
    from datetime import date, timedelta
    from test_ui_flows import rader

    client, db = env
    csrf = lambda: {"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"}
    rektor = rader(db, "SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' AND aktiv = 1 ORDER BY id LIMIT 1")
    admin = rader(db, "SELECT id FROM anvandare WHERE roll = 'ADMIN' AND aktiv = 1 ORDER BY id LIMIT 1")
    data = {"franvarande_till": (date.today() + timedelta(days=7)).isoformat(), "ersattare_id": str(admin)}

    logga_in(client, "ADMIN")
    assert client.post(f"/api/anvandare/{rektor}/franvaro", data=data, headers=csrf()).status_code == 403
    assert client.post("/api/anvandare/franvaro", data={**data, "anvandare_id": str(rektor)}, headers=csrf()).status_code == 403
    assert BeautifulSoup(client.get("/installningar").text, "html.parser").find(id="anvandare-franvaro") is None

    logga_in(client, "SYSADMIN")
    assert BeautifulSoup(client.get("/installningar").text, "html.parser").find(id="anvandare-franvaro") is not None
    r = client.post("/api/anvandare/franvaro", data={**data, "anvandare_id": str(rektor)}, headers=csrf())
    assert r.status_code == 200 and r.json()["franvarande_till"] == data["franvarande_till"]
    assert client.post(f"/api/anvandare/{rektor}/franvaro", data={"franvarande_till": "", "ersattare_id": ""},
                       headers=csrf()).json()["franvarande_till"] is None
