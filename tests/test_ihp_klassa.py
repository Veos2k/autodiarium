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
        assert t32["Tillbuds- och olycksfallsrapporter i skola och fritidshem – enklare"]["bevarande"] == 7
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

    c = _db(db)
    try:
        aid = c.execute("SELECT MAX(id) FROM arende WHERE typ = 'OMHANDERTAGANDE'").fetchone()[0]
        hs = c.execute(
            "SELECT id, process_kod, handlingstyp, bevaras_till, upprattad_at FROM handling WHERE arende_id = ? ORDER BY id",
            (aid,),
        ).fetchall()
        assert len(hs) == 2
        for h in hs:
            assert h["process_kod"] == "3.2"
            assert h["handlingstyp"] == FOREMAL_TYP
            assert h["bevaras_till"] is not None
            ar = int(h["upprattad_at"][:4])
            assert h["bevaras_till"].startswith(str(ar + 7))
        arende_bev = c.execute("SELECT bevaras_till FROM arende WHERE id = ?", (aid,)).fetchone()[0]
        assert arende_bev is not None and arende_bev == hs[0]["bevaras_till"]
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
