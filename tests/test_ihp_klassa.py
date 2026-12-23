"""Acceptanstester för komplett KlaSSa-IHP, inbyggda flöden, AI-klassning och Fråga AI (K1–K4,
docs/plan/2026-12-06_komplett_ihp_klassa.md, beslut av användaren 2026-12-06).
Följer AGENTS.md T1–T4: fulla HTTP-flöden, negativa rolltester och kontroll av vad användaren ser."""
import json
import os
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from anmal_hjalp import falsk_post, porten  # noqa: E402
from test_chatt import FalskModell, _chatta_pa, _klicka_ja, anrop, svar  # noqa: E402
from test_eht_anmal import ANMALAN  # noqa: E402
from test_ui_flows import env, logga_in, rader  # noqa: E402,F401

FOREMAL_TYP = "Omhändertagande av föremål och enklare ordningsåtgärder (5 kap. skollagen)"
BIFALL_TYP = "Begäran om allmän handling – bifall och rutinutlämnande"
AVSLAG_TYP = "Avslag, maskningsbeslut och överklaganden (begäran om allmän handling)"
GDPR_TYP = "Registerutdrag och begäranden enligt GDPR"
PUB_TYP = "Personuppgiftsbiträdesavtal (PUB) och dataskyddsavtal"


def _db(db):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    return c


def test_k1_nio_klassa_processer_kompletta_typer_och_uppsamling(env):
    """K1 + T3 + T4: 9 KlaSSa-processer i katalog, DB, JSON och UI; varje process har ändlig uppsamlingstyp;
    migrering av äldre 6-process-plan behåller signerade typer men ger default för 1.1/1.2/2.1."""
    from diarium import ihp, katalog

    client, db = env
    forvantade = ["1.1", "1.2", "2.1", "3.1", "3.2", "3.3", "3.4", "3.5", "9.9"]
    assert sorted(katalog.IHP) == forvantade

    c = _db(db)
    try:
        db_koder = [r[0] for r in c.execute("SELECT kod FROM process ORDER BY kod")]
        assert db_koder == forvantade

        mall = ihp._typer_mall()
        assert sorted(mall) == forvantade

        for kod, typer in mall.items():
            assert len(typer) >= 4, f"process {kod} ska ha minst 4 typer"
            namn_set = [t["namn"] for t in typer]
            assert len(namn_set) == len(set(namn_set)), f"dubblett i {kod}"
            for t in typer:
                assert t["namn"].strip()
                assert t["hantering"] in ihp.HANTERING
                bev = t["bevarande"]
                assert bev == "Bevaras" or (isinstance(bev, int) and bev >= 7), (kod, t)
            uppsamling = [t for t in typer if "övriga löpande" in t["namn"].lower() and isinstance(t["bevarande"], int)]
            assert uppsamling, f"process {kod} saknar ändlig uppsamlingstyp ('Övriga löpande …')"

        # Centrala saknade skoldomäner finns på rätt process med rätt gallring/bevarande.
        t32 = {t["namn"]: t for t in mall["3.2"]}
        assert t32[FOREMAL_TYP]["bevarande"] == 7
        assert t32["Grövre disciplinära åtgärder (skriftlig varning, omplacering, avstängning, 5 kap. skollagen)"]["bevarande"] == "Bevaras"
        assert t32["Klagomål och synpunkter – rutinmässiga (4 kap. 8 §)"]["bevarande"] == 7
        assert t32["Klagomål mot utbildningen – allvarliga eller principiella (4 kap. 8 §)"]["bevarande"] == "Bevaras"
        # Bevaras sedan 2026-12-23 (beslut av användaren, GR7): SKR:s gallringsråd 2, och krav på skadestånd i tio år.
        assert t32["Tillbuds- och olycksfallsrapporter i skola och fritidshem – enklare"]["bevarande"] == "Bevaras"
        assert "Tillbudsrapport i förskola" in t32

        t33 = {t["namn"]: t for t in mall["3.3"]}
        assert t33["Kränkande behandling och trakasserier – anmälan, utredning och åtgärder (6 kap. skollagen)"]["bevarande"] == "Bevaras"
        assert t33["Övriga löpande elevhälsohandlingar utan journalvärde"]["bevarande"] == 10

        t11 = {t["namn"]: t for t in mall["1.1"]}
        assert t11["Delegationsordning och delegationsbeslut"]["bevarande"] == "Bevaras"
        assert t11["Tillsynsärenden och tillsynsbeslut (Skolinspektionen m.fl.)"]["bevarande"] == "Bevaras"

        t12 = {t["namn"]: t for t in mall["1.2"]}
        assert t12[BIFALL_TYP]["bevarande"] == 7
        assert t12[AVSLAG_TYP]["bevarande"] == "Bevaras"
        assert t12[GDPR_TYP]["bevarande"] == 7
        assert t12[PUB_TYP]["bevarande"] == 10

        t21 = {t["namn"]: t for t in mall["2.1"]}
        assert any("brandskydd" in n.lower() and t["bevarande"] == 7 for n, t in t21.items())
        assert any("skolskjuts" in n.lower() and t["bevarande"] == 7 for n, t in t21.items())

        # Bakåtkompatibel migrering: en äldre signerad 6-processplan ger mallens typer för 1.1/1.2/2.1
        # utan att skriva över egna signerade typer på 3.1.
        gammal_plan = {
            "egen_plan": False, "egen_plan_ref": "",
            "uppgifter": {k: "Test" for k, _, _ in ihp.UPPGIFTER},
            "processer": [{
                "kod": "3.1", "namn": "Undervisning", "hantering": "REGISTRERAS", "bevarandetid_ar": 7,
                "typer": [{"namn": "Egen signerad typ", "hantering": "ORDNAD", "forvaring": "Diariet",
                           "sekretess": "", "personuppgifter": "NEJ", "bevarande": 9, "stod": "Eget beslut", "anmarkning": ""}],
            }],
            "rutiner": {},
        }
        with c:
            c.execute("DELETE FROM ihp_version")
            c.execute(
                "INSERT INTO ihp_version (skapad_at, skapad_av, kalla, status, plan_json) "
                "VALUES ('2026-10-01T10:00:00+02:00', 'Rita', 'MANNISKA', 'GALLER', ?)",
                (json.dumps(gammal_plan, ensure_ascii=False),),
            )
        assert [t["namn"] for t in ihp.typer(c, "3.1")] == ["Egen signerad typ"]
        assert any(t["namn"] == BIFALL_TYP for t in ihp.typer(c, "1.2"))
        assert any(t["namn"] == "Delegationsordning och delegationsbeslut" for t in ihp.typer(c, "1.1"))
        kompl = ihp._komplettera(json.loads(json.dumps(gammal_plan)))
        assert [p["kod"] for p in kompl["processer"]] == forvantade
        assert [t["namn"] for t in kompl["processer"][3]["typer"]] == ["Egen signerad typ"]
        with c:
            c.execute("DELETE FROM ihp_version")
    finally:
        c.close()

    # T4: ADMIN ser alla 9 processer på /installningar/ihp.
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/installningar/ihp").text, "html.parser")
    assert len(s.select("details.ihp-process")) == 9
    assert "1.1" in s.get_text() and "1.2" in s.get_text() and "2.1" in s.get_text()

    # T3: REVISOR får 403 på /installningar/ihp.
    logga_in(client, "REVISOR")
    assert client.get("/installningar/ihp").status_code == 403


def test_k2_foremal_och_begaran_satter_process_typ_och_bevarandetid(env, monkeypatch):
    """K2 (T1, T4): Omhändertaget föremål via HTTP får 3.2 + 7-årig handlingstyp och 7-årigt ärende;
    beslut i begäran får 1.2 + rätt handlingstyp efter bifall / delvis avslag / GDPR."""
    from diarium import foremal

    client, db = env
    foremal._SENASTE.clear()
    falsk_post(monkeypatch)
    porten(client, ANMALAN["epost"])

    c = _db(db)
    elev = c.execute(
        "SELECT id, namn, klass FROM person WHERE aktiv = 1 AND typ = 'ELEV' AND COALESCE(skydd, 0) = 0 ORDER BY id LIMIT 1"
    ).fetchone()
    c.close()

    r = client.post(
        "/lamna-in/foremal",
        data={
            "person_id": str(elev["id"]),
            "foremal": "E-cigarett",
            "beskrivning": "Omhändertog en e-cigarett i korridoren efter rasten enligt 5 kap. 22 §.",
            "grund": "STORANDE",
            "aterlamnande": "VARDNADSHAVARE",
            "ai_rubrik": "Omhändertagande av e-cigarett – åk 8A",
            "ai_text": "Personal omhändertog en e-cigarett i korridoren efter rasten.",
        },
        files=[("filer", ("foto.png", b"\x89PNG\r\n\x1a\n" + b"0" * 32, "image/png"))],
    )
    assert r.status_code == 200, r.text

    from diarium import service

    c = _db(db)
    try:
        aid = c.execute("SELECT MAX(id) FROM arende WHERE typ = 'OMHANDERTAGANDE'").fetchone()[0]
        hs = c.execute(
            "SELECT id, process_kod, handlingstyp, bevaras_till, upprattad_at FROM handling WHERE arende_id = ? ORDER BY id",
            (aid,),
        ).fetchall()
        assert len(hs) == 2
        inkorg_ids = {r["id"] for r in service.inkorg_lista(c)}
        # K5 (2026-12-06): före AI-klassning ligger båda i inkorg_lista() med process_kod NULL;
        # när AI klassar dem till 3.2 + FOREMAL_TYP får både handlingar och ärende 7-årsdatum.
        for h in hs:
            assert h["process_kod"] is None and h["id"] in inkorg_ids
            service.klassa(
                c, h["id"], "inkommen_handling", "ALLMAN", "3.2", "UPPRATTAD", h["upprattad_at"],
                "", "", "AI-rubrik", handlingstyp=FOREMAL_TYP, aktor=("AI", "AI"),
            )
            efter = c.execute(
                "SELECT process_kod, handlingstyp, bevaras_till, upprattad_at FROM handling WHERE id = ?",
                (h["id"],),
            ).fetchone()
            assert efter["process_kod"] == "3.2"
            assert efter["handlingstyp"] == FOREMAL_TYP
            assert efter["bevaras_till"] is not None
            ar = int(efter["upprattad_at"][:4])
            assert efter["bevaras_till"].startswith(str(ar + 7))
        arende_bev = c.execute("SELECT bevaras_till FROM arende WHERE id = ?", (aid,)).fetchone()[0]
        pdf_bev = c.execute("SELECT bevaras_till FROM handling WHERE id = ?", (hs[0]["id"],)).fetchone()[0]
        assert arende_bev is not None and arende_bev == pdf_bev
        pdf_hid = hs[0]["id"]
    finally:
        c.close()

    # T4: Registratorn ser rätt process, vald handlingstyp och ändligt gallringsdatum på handlingssidan.
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get(f"/handlingar/{pdf_hid}").text, "html.parser")
    vald_typ = s.select_one("#f-typ option[selected]")
    assert vald_typ is not None and vald_typ["value"] == FOREMAL_TYP
    assert "Bevaras för alltid" not in s.get_text()

    # K2 på utlämnandebeslut (bifall -> 7 år, avslag -> Bevaras, GDPR -> 7 år).
    from diarium import service
    from diarium.store import get_store

    c = _db(db)
    try:
        store = get_store()
        bo = dict(c.execute("SELECT * FROM anvandare WHERE roll = 'BESLUTSFATTARE' LIMIT 1").fetchone())
        bo["kan_besluta"] = True
        c.execute("UPDATE anvandare SET far_besluta = 1 WHERE id = ?", (bo["id"],))
        fil_rad = c.execute(
            "SELECT f.id, h.id AS hid FROM fil f JOIN handling h ON h.id = f.handling_id "
            "WHERE f.roll = 'ORIGINAL' AND h.allman_status = 'ALLMAN' AND (h.sekretess_lagrum IS NULL OR h.sekretess_lagrum = '[]') "
            "ORDER BY f.id LIMIT 1"
        ).fetchone()
        c.commit()

        def _beslut_handling(beg_id, typ_b, lagrum_b, motivering_b):
            service.begaran_lagg_till(c, beg_id, [fil_rad["hid"]], aktor=("ANVANDARE", "1"))
            with c:
                bid, _ = service.beslut_fatta(
                    c, store, beg_id, typ_b, [] if typ_b == "AVSLAG" else [fil_rad["id"]], [],
                    lagrum_b, motivering_b, bo,
                    body={"checklista": {"andra_system": True, "lagrum_varje_ruta": True, "resten_lamnas_ut": True}},
                )
            return c.execute(
                "SELECT h.process_kod, h.handlingstyp, h.bevaras_till FROM beslut bs "
                "JOIN fil f ON f.id = bs.dokument_fil_id JOIN handling h ON h.id = f.handling_id "
                "WHERE bs.id = ?",
                (bid,),
            ).fetchone()

        # 1) Fullt bifall -> 1.2 + BIFALL_TYP (7 år)
        b_bifall, _ = service.begaran_skapa(c, "Vill se skolans schema", "MEJL", typ="TF", aktor=("ANVANDARE", "1"))
        h_bif = _beslut_handling(b_bifall, "UTLAMNANDE", [], "Inga hinder.")
        assert h_bif["process_kod"] == "1.2"
        assert h_bif["handlingstyp"] == BIFALL_TYP
        assert h_bif["bevaras_till"] is not None

        # 2) Avslag -> 1.2 + AVSLAG_TYP (Bevaras -> None)
        b_avslag, _ = service.begaran_skapa(c, "Vill se hemlig utredning", "MEJL", typ="TF", aktor=("ANVANDARE", "1"))
        h_avs = _beslut_handling(b_avslag, "AVSLAG", ["OSL 23:2 st.2"], "Sekretess för enskild elev.")
        assert h_avs["process_kod"] == "1.2"
        assert h_avs["handlingstyp"] == AVSLAG_TYP
        assert h_avs["bevaras_till"] is None

        # 3) GDPR -> 1.2 + GDPR_TYP (7 år)
        b_gdpr, _ = service.begaran_skapa(c, "Begär registerutdrag", "MEJL", typ="GDPR", aktor=("ANVANDARE", "1"))
        h_g = _beslut_handling(b_gdpr, "UTLAMNANDE", [], "Registerutdrag bifogas.")
        assert h_g["process_kod"] == "1.2"
        assert h_g["handlingstyp"] == GDPR_TYP
        assert h_g["bevaras_till"] is not None
    finally:
        c.close()


def test_k3_ai_klassning_uppsamlingstyp_och_processregler(env):
    """K3: AI-prompten styr mot uppsamlingstyp för rutinhandlingar; PROCESS_REGLER och klassning.md pekar på 1.2 och 3.2."""
    from pathlib import Path
    from diarium import agent, katalog, service

    _, db = env
    prompt = agent.bygg_systemprompt("H", "{}", "")
    assert "övriga löpande" in prompt.lower()

    regler = " ".join(katalog.PROCESS_REGLER)
    assert "1.2" in regler and "9.9" not in regler
    assert "3.2" in regler

    klassning_md = (Path(__file__).resolve().parent.parent / "src/diarium/content/uppdrag/klassning.md").read_text(encoding="utf-8")
    assert "1.2" in klassning_md and "hör till 9.9" not in klassning_md

    c = _db(db)
    try:
        c.execute("INSERT INTO handling (riktning, inkom_at) VALUES ('INKOMMEN', '2027-03-15T09:00:00+01:00')")
        hid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
        c.commit()
        service.klassa(
            c, hid, "inkommen_handling", "ALLMAN", "3.2", "INKOMMEN", "2027-03-15T09:00:00+01:00",
            "Vårdnadshavare", "Skolan", "Fråga om rutiner på rastgården",
            handlingstyp="Övriga löpande verksamhetshandlingar",
        )
        rad = c.execute("SELECT handlingstyp, bevaras_till FROM handling WHERE id = ?", (hid,)).fetchone()
        assert rad["handlingstyp"] == "Övriga löpande verksamhetshandlingar"
        assert rad["bevaras_till"] == "2034-03-15"
    finally:
        c.close()


def test_k4_fraga_ai_ser_ihp_typer_kan_andra_handlingstyp_och_forvaxlar_inte_taggar(env, monkeypatch):
    """K4 (T1, T3, T4): Fråga AI får processens verkliga IHP-typer + chatt.md förbjuder tagg-förväxling;
    andra_handling kan ändra både process_kod och handlingstyp (inkl. ny bevaras_till), och ogiltig typ nekas."""
    from diarium import chatt

    client, db = env
    c = _db(db)
    try:
        c.execute(
            "INSERT INTO handling (riktning, allman_status, kanal, upprattad_at, beskrivning, process_kod, handlingstyp, bevaras_till) "
            "VALUES ('UPPRATTAD', 'ALLMAN', 'PERSONALPORTAL', '2027-04-10T10:00:00+02:00', 'Omhändertagande – test', '3.1', NULL, NULL)"
        )
        hid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
        c.commit()
        ht = chatt.handling_text(c, hid)
        assert "handlingstyp" in ht and "bevaras_till" in ht
    finally:
        c.close()

    logga_in(client, "ADMIN")

    # 1) Systemprompten i chatten innehåller IHP-typerna och förbudet mot att förväxla taggar med bevarandetid.
    modell = FalskModell(
        anrop("andra_handling", process_kod="3.2", handlingstyp=FOREMAL_TYP),
        svar("Jag föreslår 3.2 och rätt typ av handling."),
    )
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = _chatta_pa(client, "Byt till rätt process och typ", f"/handlingar/{hid}")
    assert r.status_code == 200, r.text
    sys_msg = modell.sett[0]["messages"][0]["content"]
    assert FOREMAL_TYP in sys_msg, "chatten måste se IHP-handlingstyperna"
    assert "taggar" in sys_msg.lower() and "bevarandetid" in sys_msg.lower()

    # Inget ändras före Ja; frågan visar både process och typ av handling.
    fraga = BeautifulSoup(r.text, "html.parser").select_one("form.chatt-bekrafta").get_text(" ", strip=True)
    assert "3.2" in fraga and FOREMAL_TYP in fraga
    assert rader(db, f"SELECT process_kod FROM handling WHERE id = {hid}") == "3.1"

    # Klicka Ja -> sparar både process_kod, handlingstyp och räknar om bevaras_till till 7 år!
    ja = _klicka_ja(client, r.text)
    assert ja.status_code == 200, ja.text
    assert rader(db, f"SELECT process_kod FROM handling WHERE id = {hid}") == "3.2"
    assert rader(db, f"SELECT handlingstyp FROM handling WHERE id = {hid}") == FOREMAL_TYP
    assert rader(db, f"SELECT bevaras_till FROM handling WHERE id = {hid}") == "2034-04-10"

    # 2) Negativt test: påhittad handlingstyp eller typ ur fel process ger fel och ingen Ja-knapp.
    modell_fel = FalskModell(
        anrop("andra_handling", process_kod="3.2", handlingstyp="Rapport"),
        svar("Den typen finns inte i 3.2."),
    )
    monkeypatch.setattr(chatt, "anropa_llm", modell_fel)
    r_fel = _chatta_pa(client, "Sätt typ Rapport", f"/handlingar/{hid}")
    assert BeautifulSoup(r_fel.text, "html.parser").select_one("form.chatt-bekrafta") is None
    assert "fel" in json.loads(modell_fel.verktygssvar()[0])

    # 3) T3: BESLUTSFATTARE får 403 på chatt-andring.
    logga_in(client, "BESLUTSFATTARE")
    r_403 = client.post(
        f"/api/handlingar/{hid}/chatt-andring",
        headers={"X-CSRF": client.cookies.get("csrf")},
        data={"andringar": json.dumps({"handlingstyp": FOREMAL_TYP}), "fore": "{}"},
    )
    assert r_403.status_code == 403


def test_k5_foremal_och_klagomal_gar_till_ai_klassaren_och_skyddar_sekretessgolv(env, monkeypatch):
    """K5 (T1, T4): Omhändertagande och klagomål (webb + Personalingång) får inte hårdkodad process ('1.4'/'3.2')
    som smiter förbi inkorg_lista(); de köas till AI-klassaren och klassa() behåller alltid sekretessgolv,
    dolda fält, neutral portalrubrik och ALLMAN-status."""
    from diarium import foremal, klagomal_rutter, service

    client, db = env
    foremal._SENASTE.clear()
    klagomal_rutter._KLAGOMAL_SENASTE.clear()
    klagomal_rutter._PERSONAL_KLAGOMAL_SENASTE.clear()
    falsk_post(monkeypatch)
    porten(client, ANMALAN["epost"])

    c = _db(db)
    elev = c.execute(
        "SELECT id, namn, klass FROM person WHERE aktiv = 1 AND typ = 'ELEV' AND COALESCE(skydd, 0) = 0 ORDER BY id LIMIT 1"
    ).fetchone()
    c.close()

    # 1) Omhändertaget föremål + bilaga -> båda hamnar i inkorg_lista() med process_kod NULL.
    r_f = client.post(
        "/lamna-in/foremal",
        data={
            "person_id": str(elev["id"]),
            "foremal": "Vape",
            "beskrivning": "Omhändertog en vape i korridoren efter rasten enligt 5 kap. 22 §.",
            "grund": "STORANDE",
            "aterlamnande": "VARDNADSHAVARE",
            "ai_rubrik": "Omhändertagande av vape – åk 8A",
            "ai_text": "Personal omhändertog en vape i korridoren efter rasten.",
        },
        files=[("filer", ("bild.png", b"\x89PNG\r\n\x1a\n" + b"1" * 32, "image/png"))],
    )
    assert r_f.status_code == 200, r_f.text

    # 2) Publikt webbklagomål (förskola med avsändare) -> INTE ogiltig '1.4', utan process_kod NULL i inkorg_lista().
    r_kw = client.post(
        "/klagomal/lamna",
        data={
            "steg1": "PRATAT",
            "mottagare": "HUVUDMAN",
            "enhet": "Förskolan Solen",
            "omrade": "STOD",
            "text": "Vi har inte fått återkoppling om stödet på avdelningen trots flera mejl.",
            "namn": "Klara Kvast",
            "kontakt": "klara@example.se",
            "webbplats": "",
        },
    )
    assert r_kw.status_code == 200, r_kw.text

    # 3) Personalingångens klagomål + bilaga -> INTE '1.4', utan process_kod NULL i inkorg_lista().
    r_kp = client.post(
        "/lamna-in/klagomal",
        data={
            "mottagare": "SKOLA",
            "enhet": "Grundskola",
            "omrade": "LOKALER",
            "text": "Skåpen i korridoren utanför bildsalen har trasiga lås sedan förra veckan.",
        },
        files=[("filer", ("skada.png", b"\x89PNG\r\n\x1a\n" + b"2" * 32, "image/png"))],
    )
    assert r_kp.status_code == 200, r_kp.text

    c = _db(db)
    try:
        assert c.execute("SELECT COUNT(*) FROM handling WHERE process_kod = '1.4'").fetchone()[0] == 0
        inkorg_ids = {r["id"] for r in service.inkorg_lista(c)}

        # Kontrollera föremålshandlingarna i kön + AI-klassning med skyddat sekretessgolv & neutral rubrik.
        aid_f = c.execute("SELECT MAX(id) FROM arende WHERE typ = 'OMHANDERTAGANDE'").fetchone()[0]
        hs_f = c.execute("SELECT id, process_kod, beskrivning, sekretess_lagrum FROM handling WHERE arende_id = ? ORDER BY id", (aid_f,)).fetchall()
        assert len(hs_f) == 2
        for h in hs_f:
            assert h["process_kod"] is None
            assert h["id"] in inkorg_ids
            # Sätt 2027-datum på den första för att även verifiera att ALLMAN behålls (inte sänks till EJ_ALLMAN).
            c.execute("UPDATE handling SET upprattad_at = '2027-05-01T10:00:00+02:00' WHERE id = ?", (h["id"],))
            c.commit()
            service.klassa(
                c, h["id"], "inkommen_handling", "EJ_ALLMAN", "3.2", "INKOMMEN", "2027-05-01T10:00:00+02:00",
                "Okänd", "Skolan", "AI-påhittad rubrik som inte får skriva över portalrubriken",
                sekretess_lagrum=[], sekretess_falt=[], handlingstyp=FOREMAL_TYP, aktor=("AI", "AI"),
            )
            efter = c.execute("SELECT * FROM handling WHERE id = ?", (h["id"],)).fetchone()
            assert efter["process_kod"] == "3.2"
            assert efter["handlingstyp"] == FOREMAL_TYP
            assert efter["bevaras_till"] is not None
            assert efter["allman_status"] == "ALLMAN", "inskickad portalhandling får inte sänkas till EJ_ALLMAN"
            assert efter["riktning"] == "UPPRATTAD"
            assert efter["beskrivning"] == h["beskrivning"], "verifierad PII-fri portalrubrik får inte skrivas över"
            assert "OSL 23:2 st.2" in json.loads(efter["sekretess_lagrum"] or "[]"), "sekretessgolvet måste behållas"

        # Kontrollera webbklagomål: process_kod NULL -> klassas till 3.2 med 7 år, behåller OSL 23:1 + dold avsandare!
        h_kw = c.execute(
            "SELECT id, process_kod, beskrivning, sekretess_lagrum, sekretess_falt FROM handling "
            "WHERE kanal = 'WEBB' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        assert h_kw["process_kod"] is None and h_kw["id"] in inkorg_ids
        service.klassa(
            c, h_kw["id"], "inkommen_handling", "ALLMAN", "3.2", "INKOMMEN", "2027-05-01T10:00:00+02:00",
            "Klara Kvast", "Skolan", "AI-rubrik med namn Klara",
            sekretess_lagrum=[], sekretess_falt=[],
            handlingstyp="Klagomål och synpunkter – rutinmässiga (4 kap. 8 §)", aktor=("AI", "AI"),
        )
        kw_efter = c.execute("SELECT * FROM handling WHERE id = ?", (h_kw["id"],)).fetchone()
        assert kw_efter["process_kod"] == "3.2" and kw_efter["bevaras_till"] is not None
        assert kw_efter["beskrivning"] == h_kw["beskrivning"]
        assert "OSL 23:1" in json.loads(kw_efter["sekretess_lagrum"] or "[]")
        assert "avsandare" in json.loads(kw_efter["sekretess_falt"] or "[]")
        assert h_kw["id"] not in {r["id"] for r in service.inkorg_lista(c)}

        # Kontrollera portalklagomål + bilaga i inkorg_lista().
        aid_kp = c.execute("SELECT MAX(id) FROM arende WHERE typ = 'KLAGOMAL_SKOLA'").fetchone()[0]
        hs_kp = c.execute("SELECT id, process_kod FROM handling WHERE arende_id = ? ORDER BY id", (aid_kp,)).fetchall()
        assert len(hs_kp) == 2
        for h in hs_kp:
            assert h["process_kod"] is None and h["id"] in inkorg_ids
    finally:
        c.close()


def test_k5_k6_arv_och_anteckning_med_process_koas_till_ai_klassaren(env):
    """K5 + K6: EHT-formulär (arv_fran_arendet, G38) och tjänsteanteckning med förvald process behåller sin
    process direkt men får ai_vantar = 1 så de köas till inkorg_lista() och guide.ai_ko()."""
    from test_eht_formular import INFORMERA, nytt_krankningsarende, skicka, uppgift
    from diarium import guide, service

    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "INFORMERA_REKTOR")
    assert skicka(client, aid, uid, INFORMERA).status_code in (200, 204)
    hid_eht = json.loads(rader(db, f"SELECT data FROM arende_uppgift WHERE id = {int(uid)}"))["handling_id"]

    logga_in(client, "ADMIN")
    r_ant = client.post(
        "/api/skapa/anteckning",
        data={
            "typ": "TELEFON", "rubrik": "Samtal om skolskjuts", "med_vem": "vårdnadshavare",
            "text": "Fråga om busstider för höstterminen.", "datum": "2026-05-02", "process_kod": "2.1",
        },
        headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")},
        follow_redirects=False,
    )
    assert r_ant.status_code == 200, r_ant.text
    hid_ant = r_ant.json()["handling_id"]

    c = _db(db)
    try:
        # Båda har process_kod satt direkt, men ai_vantar = 1 -> båda finns i inkorg_lista() och ai_ko()!
        assert c.execute("SELECT process_kod, ai_vantar FROM handling WHERE id = ?", (hid_eht,)).fetchone()[:] == ("3.3", 1)
        assert c.execute("SELECT process_kod, ai_vantar FROM handling WHERE id = ?", (hid_ant,)).fetchone()[:] == ("2.1", 1)
        inkorg_ids = {r["id"] for r in service.inkorg_lista(c)}
        assert hid_eht in inkorg_ids and hid_ant in inkorg_ids
        ko = guide.ai_ko(c)
        assert ko is not None and ko["antal"] >= 2

        # AI klassar anteckningen -> respekterar människans process 2.1, sätter handlingstyp + 7-årsdatum och nollar ai_vantar.
        skolskjuts_typ = "Skolskjuts och skolmåltider (ansökningar, specialkost och drift)"
        service.klassa(
            c, hid_ant, "inkommen_handling", "ALLMAN", "9.9", "INKOMMEN", "2026-05-02",
            "", "", "AI rubrik", handlingstyp=skolskjuts_typ, aktor=("AI", "AI"),
        )
        ant = c.execute("SELECT process_kod, handlingstyp, bevaras_till, ai_vantar FROM handling WHERE id = ?", (hid_ant,)).fetchone()
        assert ant["process_kod"] == "2.1"
        assert ant["handlingstyp"] == skolskjuts_typ
        assert ant["bevaras_till"] == "2033-05-02"
        assert ant["ai_vantar"] == 0
        assert hid_ant not in {r["id"] for r in service.inkorg_lista(c)}

        # AI klassar EHT-formuläret -> sätter handlingstyp, nollar ai_vantar och auto-godkänner (eht_formular_handling).
        krank_typ = "Kränkande behandling och trakasserier – anmälan, utredning och åtgärder (6 kap. skollagen)"
        service.klassa(
            c, hid_eht, "inkommen_handling", "ALLMAN", "3.3", "UPPRATTAD", "2027-05-02",
            "", "", "AI rubrik", handlingstyp=krank_typ, aktor=("AI", "AI"),
        )
        eht_h = c.execute("SELECT handlingstyp, ai_vantar, granskad_av FROM handling WHERE id = ?", (hid_eht,)).fetchone()
        assert eht_h["handlingstyp"] == krank_typ
        assert eht_h["ai_vantar"] == 0
        assert eht_h["granskad_av"] == "AI-stödet (automatiskt)"
    finally:
        c.close()


def test_k7_arlig_statusrad_och_migrering_av_ogiltig_14(env, monkeypatch):
    """K7 (T4): handling.html och Fråga AI säger 'AI:ns förslag' bara när AI-klassaren faktiskt har klassat
    handlingen — aldrig på grund av hårdkodad/ärvd process_kod. Historisk '1.4' migreras bort."""
    from diarium import chatt, foremal, service
    from diarium.db import init_db

    client, db = env
    foremal._SENASTE.clear()
    falsk_post(monkeypatch)
    porten(client, ANMALAN["epost"])

    c = _db(db)
    elev = c.execute(
        "SELECT id FROM person WHERE aktiv = 1 AND typ = 'ELEV' AND COALESCE(skydd, 0) = 0 ORDER BY id LIMIT 1"
    ).fetchone()
    c.close()

    r = client.post(
        "/lamna-in/foremal",
        data={
            "person_id": str(elev["id"]),
            "foremal": "Snus",
            "beskrivning": "Omhändertog snus under lektionen i sal 12 efter tillsägelse.",
            "grund": "STORANDE",
            "aterlamnande": "VARDNADSHAVARE",
            "ai_rubrik": "Omhändertagande av snus – åk 8A",
            "ai_text": "Personal omhändertog snus under lektionen i sal 12.",
        },
    )
    assert r.status_code == 200, r.text
    aid = rader(db, "SELECT MAX(id) FROM arende WHERE typ = 'OMHANDERTAGANDE'")
    hid = rader(db, f"SELECT MIN(id) FROM handling WHERE arende_id = {int(aid)}")

    # Före AI-klassning: aldrig "AI:ns förslag – ingen människa har godkänt än" (inte heller i Fråga AI!).
    logga_in(client, "ADMIN")
    html_fore = client.get(f"/handlingar/{hid}").text
    assert "AI:ns förslag – ingen människa har godkänt än" not in html_fore
    c = _db(db)
    try:
        ht_fore = json.loads(chatt.handling_text(c, hid))
        assert "AI:ns förslag" not in ht_fore["uppgifterna_ar"]

        # Efter AI-klassning: nu ska "AI:ns förslag" visas ärligt!
        service.klassa(
            c, hid, "inkommen_handling", "ALLMAN", "3.2", "UPPRATTAD", "2027-05-03T10:00:00+02:00",
            "", "", "Ignoreras", handlingstyp=FOREMAL_TYP, aktor=("AI", "AI"),
        )
        ht_efter = json.loads(chatt.handling_text(c, hid))
        assert "AI:ns förslag" in ht_efter["uppgifterna_ar"]
    finally:
        c.close()

    html_efter = client.get(f"/handlingar/{hid}").text
    assert "AI:ns förslag – ingen människa har godkänt än" in html_efter

    # Migrering av historisk ogiltig '1.4': ogranskad -> process_kod NULL + ai_vantar 1, granskad -> 3.2.
    c = _db(db)
    try:
        with c:
            c.execute(
                "INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning, process_kod) "
                "VALUES ('INKOMMEN', 'ALLMAN', 'WEBB', '2027-05-01T10:00:00+02:00', 'Gammalt ogranskat 1.4', '1.4')"
            )
            h_og = c.execute("SELECT last_insert_rowid()").fetchone()[0]
            c.execute(
                "INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning, process_kod, granskad_av) "
                "VALUES ('INKOMMEN', 'ALLMAN', 'WEBB', '2027-05-01T10:00:00+02:00', 'Gammalt granskat 1.4', '1.4', 'Rita')"
            )
            h_gr = c.execute("SELECT last_insert_rowid()").fetchone()[0]
        init_db(c)
        assert c.execute("SELECT process_kod, ai_vantar FROM handling WHERE id = ?", (h_og,)).fetchone()[:] == (None, 1)
        assert c.execute("SELECT process_kod FROM handling WHERE id = ?", (h_gr,)).fetchone()[0] == "3.2"
    finally:
        c.close()


def test_k8_ingen_motsagelsefull_status_och_aldre_portalrader_koas_direkt(env):
    """K8 (användaren 2026-12-06):
    1) Äldre ogranskade portal-/webbhandlingar utan AI-klassning (t.ex. före K5 med process 3.1 och handlingstyp NULL)
       köas automatiskt till AI-klassaren vid init_db().
    2) En ogranskad handling som har ai_sakerhet från sekretessprövning men inte AI-klassning visar aldrig den
       motsägelsefulla kombinationen 'Inte granskad än' + 'AI-stödets säkerhet vid intaget'.
    3) Automatisk sekretessprövning (sekretess_att_prova) väntar tills steg 1 (AI-klassning) har kört."""
    from datetime import datetime
    from diarium import service
    from diarium.db import init_db

    client, db = env
    c = _db(db)
    try:
        # 1) Simulera en för-K5-handling från Personalingången (process 3.1, ingen typ, bara sekretess_natt körd).
        with c:
            c.execute(
                "INSERT INTO handling (riktning, allman_status, kanal, upprattad_at, beskrivning, process_kod, "
                "handlingstyp, ai_sakerhet, ai_sakerhet_skal, sekretess_lagrum, sekretess_ai_at) "
                "VALUES ('UPPRATTAD', 'ALLMAN', 'PERSONALPORTAL', '2026-12-06T17:22:00+01:00', "
                "'Omhändertagande av e-cigarett – åk 8A', '3.1', NULL, 'GUL', "
                "'[\"Sekretessprövningen föreslår en markering (OSL 23:2 st.2).\"]', '[\"OSL 23:2 st.2\"]', "
                "'2026-12-06T17:22:56+01:00')"
            )
            h_gammal = c.execute("SELECT last_insert_rowid()").fetchone()[0]

            # 2) En annan ogranskad handling utan AI-klassning (t.ex. från annat håll med bara sekretessbedömning).
            c.execute(
                "INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning, process_kod, "
                "handlingstyp, ai_sakerhet, ai_sakerhet_skal, sekretess_lagrum, sekretess_ai_at) "
                "VALUES ('INKOMMEN', 'ALLMAN', 'MEJL', '2027-03-01T10:00:00+01:00', "
                "'Test utan AI-klassning', '3.2', 'Övriga löpande verksamhetshandlingar', 'GUL', "
                "'[\"Sekretessprövningen föreslår en markering.\"]', '[\"OSL 23:2 st.2\"]', '2027-03-01T10:01:00+01:00')"
            )
            h_sekr_bara = c.execute("SELECT last_insert_rowid()").fetchone()[0]

            # 3) En helt ny ogranskad handling som väntar på AI-klassning (process_kod NULL) med text i fil.
            c.execute(
                "INSERT INTO handling (riktning, allman_status, kanal, upprattad_at, beskrivning, process_kod) "
                "VALUES ('UPPRATTAD', 'ALLMAN', 'PERSONALPORTAL', '2027-03-02T10:00:00+01:00', 'Ny väntande', NULL)"
            )
            h_ny = c.execute("SELECT last_insert_rowid()").fetchone()[0]
            c.execute(
                "INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, extraherad_text, skapad_at) "
                "VALUES (?, ?, 'application/pdf', 20, 'ny.pdf', 'ORIGINAL', 'Text i ny handling.', '2027-03-02T10:00:00+01:00')",
                (h_ny, "a" * 64),
            )

        # Sekretessprövningen (automatisk) ska inte springa före steg 1 (AI-klassning) på h_ny.
        att_prova = service.sekretess_att_prova(c, datetime(2027, 3, 2, 12))
        assert h_ny not in att_prova

        # Simulera uppgradering från för-K8-databas -> init_db() ska automatiskt köa h_gammal till AI-klassaren!
        with c:
            c.execute("DELETE FROM installning WHERE nyckel = 'k8_portal_ko_v1'")
        init_db(c)
        assert c.execute("SELECT process_kod, ai_vantar FROM handling WHERE id = ?", (h_gammal,)).fetchone()[:] == (None, 1)
        assert h_gammal in {r["id"] for r in service.inkorg_lista(c)}
    finally:
        c.close()

    # UI på h_sekr_bara: aldrig motsägelsefullt "Inte granskad än" ihop med "AI-stödets säkerhet vid intaget".
    logga_in(client, "ADMIN")
    html = client.get(f"/handlingar/{h_sekr_bara}").text
    assert "Inte granskad än" not in html
    assert "AI-stödets säkerhet vid intaget" not in html
    assert "Inte godkänd av registrator än" in html
    assert "AI-stödets sekretessbedömning" in html
