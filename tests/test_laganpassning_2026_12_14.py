"""Acceptanstester för laganpassning 2026-12-14 (K1–K7).

Plan: docs/plan/2026-12-14_laganpassning_styrelsebeslut.md
"""
import json
import os
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import KOD, env, logga_in, rader  # noqa: E402


def _csrf(client):
    return {"X-CSRF": client.cookies.get("csrf", "")}


def _ny_begaran_med_fil(client, db, kanal, onskad_form, sidor=12, sokande="Kalle Testsson", typ="UTLAMNANDE", lagrum=None, forbehall=""):
    """Skapa en handling med N sidor PDF, koppla till ny begäran och fatta beslut helt via HTTP."""
    import pymupdf
    from diarium.db import connect
    from diarium.intake import ingest
    from diarium.store import Store

    doc = pymupdf.open()
    for i in range(sidor):
        p = doc.new_page()
        p.insert_text((72, 72), f"Sida {i + 1} i testdokument utan namn.")
    pdf_bytes = doc.tobytes()
    doc.close()

    c = connect(db)
    try:
        store = Store(os.environ["DIARIUM_STORE"])
        hid = ingest(c, store, pdf_bytes, f"test_{kanal.lower()}.pdf", "application/pdf", kanal=kanal)
        c.execute("UPDATE handling SET beskrivning = 'Protokoll test', process_kod = '1.1', allman_status = 'ALLMAN', "
                  "granskad_av = 'Rita Registrator', granskad_at = '2027-02-01T10:00:00+01:00' WHERE id = ?", (hid,))
        from diarium import service as s
        bid, _ = s.begaran_skapa(c, text="Begär protokoll test.", kanal="MEJL", typ="TF",
                                 sokande=sokande, kontakt="sokande@example.se", onskad_form=onskad_form)
        s.begaran_lagg_till(c, bid, [hid])
        if lagrum:
            c.execute("UPDATE begaran_handling SET status = 'DELVIS', lagrum = ? WHERE begaran_id = ? AND handling_id = ?",
                      (lagrum[0], bid, hid))
        else:
            c.execute("UPDATE begaran_handling SET status = 'OFFENTLIG' WHERE begaran_id = ? AND handling_id = ?", (bid, hid))
        c.commit()
    finally:
        c.close()

    logga_in(client, "BESLUTSFATTARE")
    data = {
        "typ": typ,
        "motivering": "Prövad enligt lag.",
        "onskad_form": onskad_form,
        "andra_system": "1",
        "lagrum_varje_ruta": "1",
        "resten_lamnas_ut": "1",
        "step_up": KOD["BESLUTSFATTARE"][1],
    }
    if lagrum:
        data["lagrum"] = lagrum
    if forbehall:
        data["forbehall"] = forbehall
    r = client.post(f"/api/begaran/{bid}/beslut", data=data, headers=_csrf(client))
    assert r.status_code == 200, r.text
    return bid, r.json()


def test_k1_elektroniskt_utlamnande_gratis_men_skannat_och_papper_kostar(env):
    """K1: 2 § förordning (2026:1760) — digital handling via e-post är gratis (0 kr), papperskopia och skannat papper kostar."""
    client, db = env
    logga_in(client, "ADMIN")
    assert client.post("/api/installningar/statens-avgifter", headers=_csrf(client)).status_code == 200

    # 1. Redan digital fil (kanal MEJL, 12 sidor) utlämnad via EPOST -> 0 kr!
    bid_dig, res_dig = _ny_begaran_med_fil(client, db, kanal="MEJL", onskad_form="EPOST", sidor=12)
    assert res_dig["avgift_kr"] == 0.0, f"Digital fil via EPOST ska vara 0 kr, fick {res_dig}"

    # 2. Papperskopia (PAPPER, 12 sidor) -> 50 + 2*2 = 54 kr!
    bid_pap, res_pap = _ny_begaran_med_fil(client, db, kanal="MEJL", onskad_form="PAPPER", sidor=12)
    assert res_pap["avgift_kr"] == 54.0, f"PAPPER 12 sidor ska kosta 54 kr, fick {res_pap}"

    # 3. Skannad pappershandling (kanal SKANNER, 12 sidor) via EPOST -> 54 kr (överföring från papper till elektronisk form)!
    bid_skan, res_skan = _ny_begaran_med_fil(client, db, kanal="SKANNER", onskad_form="EPOST", sidor=12)
    assert res_skan["avgift_kr"] == 54.0, f"SKANNER 12 sidor via EPOST ska kosta 54 kr, fick {res_skan}"


def test_k2_anonymiserad_delegationsforteckning_for_styrelsen(env):
    """K2: /huvudman/delegationsbeslut listar avslag/delvis/förbehåll/avgift utan personuppgifter, åtkomlig för HUVUDMAN men inte EHT/anonym."""
    client, db = env
    # Skapa ett avslag (anmälningspliktigt) och ett helt utlämnande utan förbehåll (ej anmälningspliktigt).
    _ny_begaran_med_fil(client, db, kanal="MEJL", onskad_form="PAPPER", sidor=12,
                        sokande="Hemlig Sökande Persson", typ="AVSLAG", lagrum=["OSL 23:2 st.2"])
    _ny_begaran_med_fil(client, db, kanal="MEJL", onskad_form="EPOST", sidor=2,
                        sokande="Vanlig Utlamningsson", typ="UTLAMNANDE")

    # Negativ kontroll (T3): anonym & EHT nekas.
    client.cookies.clear()
    assert client.get("/huvudman/delegationsbeslut", follow_redirects=False).status_code in (302, 303, 401, 403)
    logga_in(client, "EHT")
    assert client.get("/huvudman/delegationsbeslut", follow_redirects=False).status_code in (302, 303, 403)

    # Positiv kontroll: HUVUDMAN, ADMIN, BESLUTSFATTARE och REVISOR ser sidan utan sökandenamn (både med och utan datumfilter).
    for roll in ("HUVUDMAN", "ADMIN", "BESLUTSFATTARE", "REVISOR"):
        logga_in(client, roll)
        r = client.get("/huvudman/delegationsbeslut")
        assert r.status_code == 200, (roll, r.status_code)
        text = r.text
        assert "OSL 23:2 st.2" in text and "Avslag" in text
        assert "Bo Beslutsfattare" in text, "Beslutsfattarens namn (inte användar-ID) ska visas"
        assert "6 kap. 3 § OSL" in text and "GDPR artikel 5.1 c" in text and "29 kap. 16 c § skollagen" in text
        assert "Hemlig Sökande Persson" not in text
        assert "sokande@example.se" not in text
        assert "Vanlig Utlamningsson" not in text
    r_filt = client.get("/huvudman/delegationsbeslut?fran=2020-01-01&till=2030-12-31")
    assert r_filt.status_code == 200 and "Avslag" in r_filt.text and "Rensa" in r_filt.text


def test_k3_och_k4_betalsatt_sarskilt_avgiftsbeslut_och_overklagande_till_skatteverket(env):
    """K3 + K4: valfritt betalsätt i avgift_rad, särskilt beslut om avgift (4 § 2026:1760) och överklagande till Skatteverket."""
    client, db = env
    logga_in(client, "ADMIN")
    assert client.post("/api/installningar/statens-avgifter", headers=_csrf(client)).status_code == 200
    r_bet = client.post("/api/installningar/uppgifter",
                        data={"betalsatt_avgift": "Betalas mot faktura inom 30 dagar."},
                        headers=_csrf(client))
    assert r_bet.status_code == 204, r_bet.text

    from diarium.db import connect
    from diarium.service import avgift_rad
    c = connect(db)
    try:
        rad = avgift_rad(c, 54.0, "2027-0001")
        assert "54,00 kr" in rad and "faktura inom 30 dagar" in rad, rad
    finally:
        c.close()

    # Begäran med papperskopia 12 sidor -> 54 kr
    bid, _ = _ny_begaran_med_fil(client, db, kanal="MEJL", onskad_form="PAPPER", sidor=12)

    # Negativ kontroll (T3): registrator utan beslutsrätt får 403 på avgiftsbeslut
    logga_in(client, "ADMIN")
    r_403 = client.post(f"/api/begaran/{bid}/avgiftsbeslut", data={"motivering": "Fastställd taxa."}, headers=_csrf(client))
    assert r_403.status_code == 403, r_403.status_code

    # Positiv kontroll: beslutsfattare ser formuläret på /begaran/{bid} och skapar särskilt beslut om avgift
    logga_in(client, "BESLUTSFATTARE")
    s_beg = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    assert s_beg.select_one(f"form[hx-post='/api/begaran/{bid}/avgiftsbeslut']"), "Avgiftsbeslut-formulär saknas på begäransidan"
    r_avg = client.post(f"/api/begaran/{bid}/avgiftsbeslut",
                        data={"motivering": "12 sidor enligt avgiftsförordningen.", "step_up": KOD["BESLUTSFATTARE"][1]},
                        headers=_csrf(client))
    assert r_avg.status_code == 200, r_avg.text
    avg_beslut_id = r_avg.json()["beslut_id"]
    assert rader(db, f"SELECT typ FROM beslut WHERE id = {avg_beslut_id}") == "AVGIFT"

    # Beslutet om avgift syns i styrelsens delegationsförteckning (K2)
    logga_in(client, "HUVUDMAN")
    assert "Avgiftsbeslut" in client.get("/huvudman/delegationsbeslut").text

    # Överklagande av AVGIFT-beslut går till Skatteverket (inte Kammarrätten)!
    from diarium import overklagande
    from diarium.store import Store
    from datetime import date
    c = connect(db)
    try:
        rita = dict(c.execute("SELECT * FROM anvandare WHERE roll = 'ADMIN' LIMIT 1").fetchone())
        idag = date.today().isoformat()
        ov_id, _ = overklagande.registrera(
            c, Store(os.environ["DIARIUM_STORE"]), bid, rita,
            b"%PDF-1.4\n%%EOF\n", "overklagande_avgift.pdf", "application/pdf", idag, idag
        )
        ov = overklagande.hamta(c, ov_id)
        assert ov["kammarratt"] == "Skatteverket", ov
    finally:
        c.close()


def test_k5_och_k6_extern_delegation_och_nya_styrdokument(env):
    """K5: registrera redan underskrivet delegationsbeslut direkt. K6: policy_offentlighet & riktlinje_personal i styrdokument."""
    client, db = env
    logga_in(client, "SYSADMIN")
    s_inst = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert s_inst.select_one("form[hx-post='/api/delegation/fardigt']"), "Extern delegationsuppladdning saknas i Inställningar"

    bo_id = rader(db, "SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' LIMIT 1")
    r_del = client.post(
        "/api/delegation/fardigt",
        data={"person_ids": str(bo_id), "galler_fran": "", "bekraftar": "1"},
        files={"file": ("delegationsordning.pdf", b"%PDF-1.4\n%%EOF\n", "application/pdf")},
        headers=_csrf(client),
    )
    assert r_del.status_code == 200, r_del.text

    # Negativ kontroll (T3): REVISOR får 403
    logga_in(client, "REVISOR")
    r_rev = client.post(
        "/api/delegation/fardigt",
        data={"person_ids": str(bo_id), "bekraftar": "1"},
        files={"file": ("deleg.pdf", b"%PDF-1.4\n%%EOF\n", "application/pdf")},
        headers=_csrf(client),
    )
    assert r_rev.status_code == 403

    # K6: policy_offentlighet och riktlinje_personal finns i /installningar/styrdokument och kan laddas upp som färdiga dokument
    logga_in(client, "ADMIN")
    ov_html = client.get("/installningar/styrdokument").text
    assert "/installningar/styrdokument/policy_offentlighet" in ov_html
    assert "/installningar/styrdokument/riktlinje_personal" in ov_html
    for nyckel in ("policy_offentlighet", "riktlinje_personal"):
        r_up = client.post(
            f"/api/styrdokument/{nyckel}/fardigt",
            data={"bekraftar": "1"},
            files={"file": (f"{nyckel}.pdf", b"%PDF-1.4\n%%EOF\n", "application/pdf")},
            headers=_csrf(client),
        )
        assert r_up.status_code == 200, (nyckel, r_up.text)


def test_k7_kommunala_gallringsfrister_under_7_ar_och_skr_bevaras(env):
    """K7: Kommunala gallringsfrister < 7 år i fastställd IHP respekteras i berakna_bevaras_till och gallra; utan kommunstöd gäller 7-årsspärren."""
    client, db = env
    from diarium import ihp, service as s, styrdokument as sd
    from diarium.db import connect
    from diarium.store import Store

    c = connect(db)
    try:
        # 1. Generella SKR/GDPR-typer i ihp_handlingstyper.json ska nu ha Bevaras
        d = "2027-03-01T10:00:00+01:00"
        assert s.berakna_bevaras_till(c, "1.1", d, "Föredragningslistor och kallelser") is None
        assert s.berakna_bevaras_till(c, "1.2", d, "Personuppgiftsincidenter – mindre och interna loggar") is None

        # 2. Fastställ en IHP med en kommunal gallringsfrist på 2 år (t.ex. enligt kommunens gallringsbeslut)
        rita = dict(c.execute("SELECT * FROM anvandare WHERE roll = 'ADMIN' LIMIT 1").fetchone())
        u = ihp.utkast(c, user=rita)
        plan = json.loads(u["plan_json"])
        for p in plan["processer"]:
            if p["kod"] == "1.2":
                for t in p["typer"]:
                    if "Registerutdrag" in t["namn"]:
                        t["bevarande"] = 1
                        t["stod"] = "Kommunens gallringsbeslut 2024/123 (1 år)"
        ihp.spara_utkast(c, plan, rita)
        u = ihp.utkast(c, user=rita)
        sid = sd.skapa_utkast(c, "ihp", ihp.som_markdown(plan, u), rita, ref_id=u["id"])
        sd.registrera(c, Store(os.environ["DIARIUM_STORE"]), sid, b"\xff\xd8signed", "ihp.jpg", "image/jpeg", rita, bekraftar=True)

        # Med kommunalt gallringsbeslut ska 1 år gälla (inte klampas till 7 år!)
        assert s.berakna_bevaras_till(c, "1.2", d, "Registerutdrag och begäranden enligt GDPR") == "2028-03-01"

        # En 2 år gammal sådan handling blockeras INTE av _yngre_an_sju_ar
        hid = c.execute(
            "INSERT INTO handling (riktning, allman_status, inkom_at, beskrivning, process_kod, handlingstyp, bevaras_till) "
            "VALUES ('INKOMMEN', 'ALLMAN', '2024-01-10T10:00:00+01:00', 'Registerutdrag', '1.2', "
            "'Registerutdrag och begäranden enligt GDPR', '2025-01-10')"
        ).lastrowid
        c.commit()
        assert not s._yngre_an_sju_ar(c, hid), "Handling med godkänt kommunalt gallringsbeslut (1 år) ska inte blockeras av 7-årsspärren"

        # En 2 år gammal handling UTAN kommunalt stöd (< 7 år) blockeras fortfarande av 7-årsspärren!
        hid2 = c.execute(
            "INSERT INTO handling (riktning, allman_status, inkom_at, beskrivning, process_kod, handlingstyp, bevaras_till) "
            "VALUES ('INKOMMEN', 'ALLMAN', '2024-01-10T10:00:00+01:00', 'Faktura', '3.5', "
            "'Leverantörsfakturor och kvitton', '2025-01-10')"
        ).lastrowid
        c.commit()
        assert s._yngre_an_sju_ar(c, hid2), "Handling utan kommunalt gallringsbeslut ska fortfarande skyddas av 7-årsspärren"
    finally:
        c.close()
