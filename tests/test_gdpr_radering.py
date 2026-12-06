"""Acceptanstester för GDPR-radering (GR1–GR6, docs/plan/2026-12-06_gdpr_radering.md).

Följer T1–T4: hela flödet via HTTP, negativa roll- och /oppet-kontroller, och påståenden på vad användaren ser.
"""
import sqlite3

import pymupdf as fitz
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf", "")}


def _db(path):
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    return c


def _pdf(text):
    d = fitz.open()
    d.new_page().insert_text((72, 72), text)
    return d.tobytes()


def test_skapa_gdpr_radering_hela_flodet_med_epost(env, monkeypatch):
    """GR1–GR5: skapa begäran om radering på /skapa → syns på Idag → 1-klicks standardsvar med e-post → avslutas."""
    client, db_path = env
    logga_in(client, "ADMIN")

    # 1. /skapa visar typen Begäran om radering (GDPR) och de enkla intagsfälten
    skapa_sida = client.get("/skapa", follow_redirects=False)
    assert skapa_sida.status_code == 200
    soup_skapa = BeautifulSoup(skapa_sida.text, "html.parser")
    assert soup_skapa.select_one('select#nytt-arende-typ option[value="GDPR_RADERING"]')
    assert soup_skapa.select_one('[name="radering_kontakt"]')
    assert soup_skapa.select_one('[name="radering_vad"]')

    # 2. Skapa ärendet med tom rubrik (ska få standardrubrik) och personuppgifter i kontaktfältet
    r = client.post(
        "/api/arenden",
        data={
            "rubrik": "",
            "typ": "GDPR_RADERING",
            "radering_kanal": "MEJL",
            "radering_kontakt": "Kalle Testperson <kalle.test@example.se>",
            "radering_vad": "Alla betyg och anteckningar om mig",
        },
        headers=_h(client),
        follow_redirects=False,
    )
    assert r.status_code == 200, r.text
    aid = r.json()["id"]
    anr = r.json()["arende_nr"]
    assert r.headers.get("HX-Redirect") == f"/arenden/{aid}#gdpr-radering"

    # Kontrollera databas: tidsmål ~1 månad, tilldelad, och förfrågan registrerad som handling (1.2, 7 år, ingen PII i rubrik)
    with _db(db_path) as c:
        a = c.execute("SELECT * FROM arende WHERE id = ?", (aid,)).fetchone()
        assert a["typ"] == "GDPR_RADERING"
        assert a["rubrik"] == "Begäran om radering enligt GDPR"
        assert a["tidsmal_at"] is not None and len(a["tidsmal_at"]) == 10
        assert a["tilldelad_id"] is not None
        assert a["bevaras_till"] is not None  # aldrig "för alltid"
        hs = c.execute("SELECT * FROM handling WHERE arende_id = ? ORDER BY id", (aid,)).fetchall()
        assert len(hs) == 1
        in_h = hs[0]
        assert in_h["riktning"] == "INKOMMEN"
        assert in_h["allman_status"] == "ALLMAN"
        assert in_h["process_kod"] == "1.2"
        assert in_h["handlingstyp"] == "Registerutdrag och begäranden enligt GDPR"
        assert in_h["bevaras_till"] is not None
        assert in_h["granskad_av"] is not None
        assert "Kalle" not in (in_h["beskrivning"] or "")
        assert "OSL 21:7" in (in_h["sekretess_lagrum"] or "")
        assert "avsandare" in (in_h["sekretess_falt"] or "")

    # 3. Syns på Idag i både Väntar på dig och Allt som pågår
    idag = BeautifulSoup(client.get("/", follow_redirects=False).text, "html.parser")
    att_gora = idag.find(id="att-gora")
    assert att_gora and anr in att_gora.get_text()
    assert att_gora.select_one(f'a[href="/arenden/{aid}#gdpr-radering"]')
    pagaende = idag.find(id="pagaende")
    assert pagaende and anr in pagaende.get_text()

    # 4. Ärendesidan visar förifyllt standardsvar med lagstöd och utan olösta platshållare
    import diarium.epost as epost_mod
    skickade = []
    monkeypatch.setattr(epost_mod, "installd", lambda: True)
    monkeypatch.setattr(epost_mod, "skicka", lambda till, amne, text, avsandare=None: skickade.append((till, amne, text, avsandare)))

    sida = client.get(f"/arenden/{aid}", follow_redirects=False)
    assert sida.status_code == 200
    soup = BeautifulSoup(sida.text, "html.parser")
    kort = soup.find(id="gdpr-radering")
    assert kort is not None
    epost_input = kort.select_one('input[name="mottagare_epost"]')
    assert epost_input and epost_input.get("value") == "kalle.test@example.se"
    ta = kort.select_one('textarea[name="svar_text"]')
    assert ta is not None
    svar_utkast = ta.get_text()
    assert anr in svar_utkast
    assert "29 kap. 16 f § skollagen" in svar_utkast
    assert "17.3 b" in svar_utkast
    assert "17.3 d" in svar_utkast
    assert "Integritetsskyddsmyndigheten" in svar_utkast
    assert "rättslig prövning" in svar_utkast
    assert "Alla betyg och anteckningar om mig" in svar_utkast
    assert "{{" not in svar_utkast

    # 5. 1-klick: skicka svar, registrera PDF och avsluta ärendet
    r2 = client.post(
        f"/api/arenden/{aid}/gdpr-radering/besvara",
        data={
            "svar_text": svar_utkast,
            "mottagare_epost": "kalle.test@example.se",
            "skicka_epost": "1",
        },
        headers=_h(client),
        follow_redirects=False,
    )
    assert r2.status_code == 200, r2.text
    res = r2.json()
    assert res["epost_skickad"] is True
    assert res["arende_avslutat"] is True
    svar_hid = res["handling_id"]
    assert len(skickade) == 1
    assert skickade[0][0] == "kalle.test@example.se"
    assert anr in skickade[0][1]

    # Kontrollera att både förfrågan och svaret ligger i det avslutade ärendet, med 7-års gallring och 0 PII i audit_logg
    with _db(db_path) as c:
        a = c.execute("SELECT status, avslutad_at, bevaras_till FROM arende WHERE id = ?", (aid,)).fetchone()
        assert a["status"] == "AVSLUTAD"
        assert a["avslutad_at"] is not None
        assert a["bevaras_till"] is not None
        sh = c.execute("SELECT * FROM handling WHERE id = ?", (svar_hid,)).fetchone()
        assert sh["arende_id"] == aid
        assert sh["riktning"] == "UPPRATTAD"
        assert sh["allman_status"] == "ALLMAN"
        assert sh["process_kod"] == "1.2"
        assert sh["handlingstyp"] == "Registerutdrag och begäranden enligt GDPR"
        assert sh["bevaras_till"] is not None
        assert sh["granskad_av"] is not None
        assert "Kalle" not in (sh["beskrivning"] or "")
        assert "kalle.test@example.se" not in (sh["beskrivning"] or "")
        assert "mottagare" in (sh["sekretess_falt"] or "")
        fil = c.execute("SELECT id, mime FROM fil WHERE handling_id = ?", (svar_hid,)).fetchone()
        assert fil and fil["mime"] == "application/pdf"
        # Noll personuppgifter i revisionsloggen
        loggar = c.execute("SELECT fore, efter, orsak FROM audit_logg").fetchall()
        for row in loggar:
            for val in (row["fore"], row["efter"], row["orsak"]):
                assert "Kalle Testperson" not in (val or "")
                assert "kalle.test@example.se" not in (val or "")

    # 6. Ärendesidan visar nu sammanfattning med länk till svars-PDF:en som går att ladda ner
    klar_sida = client.get(f"/arenden/{aid}", follow_redirects=False)
    assert klar_sida.status_code == 200
    soup_klar = BeautifulSoup(klar_sida.text, "html.parser")
    kort_klar = soup_klar.find(id="gdpr-radering")
    assert kort_klar and not kort_klar.select_one("form")
    pdf_link = kort_klar.select_one('a[href^="/filer/"]')
    assert pdf_link is not None
    pdf_resp = client.get(pdf_link["href"], follow_redirects=False)
    assert pdf_resp.status_code == 200 and pdf_resp.content.startswith(b"%PDF")

    # 7. Försvunnen från Idag (Väntar på dig och Allt som pågår)
    idag2 = BeautifulSoup(client.get("/", follow_redirects=False).text, "html.parser")
    assert anr not in (idag2.find(id="att-gora").get_text() if idag2.find(id="att-gora") else "")
    assert anr not in (idag2.find(id="pagaende").get_text() if idag2.find(id="pagaende") else "")

    # 8. Att besvara igen ger 409
    r_dup = client.post(
        f"/api/arenden/{aid}/gdpr-radering/besvara",
        data={"svar_text": "Svar igen"},
        headers=_h(client),
        follow_redirects=False,
    )
    assert r_dup.status_code == 409


def test_gdpr_radering_fran_inkommen_handling_utan_smtp(env, monkeypatch):
    """GR2–GR3: starta GDPR_RADERING från inkommen handling på /handlingar/{id}, registrera svar manuellt utan SMTP."""
    client, db_path = env
    logga_in(client, "ADMIN")

    # Registrera en inkommen handling via HTTP och sätt avsändare
    up = client.post(
        "/api/skapa/filer",
        data={"riktning": "INKOMMEN", "kanal": "MEJL"},
        files=[("filer", ("radera.pdf", _pdf("Hej, vänligen radera alla mina personuppgifter enligt GDPR."), "application/pdf"))],
        headers=_h(client),
        follow_redirects=False,
    )
    assert up.status_code == 200, up.text
    hid = up.json()["nya"][0]
    upd = client.post(
        f"/api/handlingar/{hid}",
        data={"beskrivning": "Inkommen begäran om radering", "avsandare": "Nils Sökande <nils.sok@example.se>"},
        headers=_h(client),
        follow_redirects=False,
    )
    assert upd.status_code == 200, upd.text

    # /handlingar/{id} visar valet Begäran om radering (GDPR) under Starta nytt ärende
    hsida = client.get(f"/handlingar/{hid}", follow_redirects=False)
    assert hsida.status_code == 200
    assert BeautifulSoup(hsida.text, "html.parser").select_one('#starta-arende option[value="GDPR_RADERING"]')

    # Starta ärendet direkt från handlingen
    r = client.post(
        "/api/arenden",
        data={"handling_id": str(hid), "rubrik": "Begäran om radering enligt GDPR", "typ": "GDPR_RADERING"},
        headers=_h(client),
        follow_redirects=False,
    )
    assert r.status_code == 200, r.text
    aid = r.json()["id"]
    assert r.headers.get("HX-Redirect") == f"/arenden/{aid}#gdpr-radering"

    # Handlingen ska nu ligga i ärendet med process 1.2 + handlingstyp + 7-årstid (aldrig för alltid)
    with _db(db_path) as c:
        h = c.execute("SELECT arende_id, process_kod, handlingstyp, bevaras_till FROM handling WHERE id = ?", (hid,)).fetchone()
        assert h["arende_id"] == aid
        assert h["process_kod"] == "1.2"
        assert h["handlingstyp"] == "Registerutdrag och begäranden enligt GDPR"
        assert h["bevaras_till"] is not None

    # Utan SMTP inställd: mottagare förifylld ur avsändare, men registreras som PDF för manuell sändning
    import diarium.epost as epost_mod
    monkeypatch.setattr(epost_mod, "installd", lambda: False)

    sida = client.get(f"/arenden/{aid}", follow_redirects=False)
    soup = BeautifulSoup(sida.text, "html.parser")
    kort = soup.find(id="gdpr-radering")
    assert kort is not None
    assert kort.select_one('input[name="mottagare_epost"]').get("value") == "nils.sok@example.se"
    svar_text = kort.select_one('textarea[name="svar_text"]').get_text()

    r2 = client.post(
        f"/api/arenden/{aid}/gdpr-radering/besvara",
        data={"svar_text": svar_text, "mottagare_epost": "nils.sok@example.se", "skicka_epost": "0"},
        headers=_h(client),
        follow_redirects=False,
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["epost_skickad"] is False
    assert r2.json()["arende_avslutat"] is True
    assert "skicka" in (r2.headers.get("X-Klart") or "").lower() or "registrerat" in (r2.headers.get("X-Klart") or "").lower()


def test_gdpr_radering_roller_validering_och_oppet(env):
    """T3: REVISOR/EHT nekas, 400 med X-Fel-Falt vid fel indata, 409 fel ärendetyp, 404 okänt, dolt på /oppet."""
    client, db_path = env
    logga_in(client, "ADMIN")

    # Skapa ett GDPR_RADERING-ärende och ett vanligt ARENDE
    r_gdpr = client.post(
        "/api/arenden",
        data={
            "rubrik": "Begäran om radering",
            "typ": "GDPR_RADERING",
            "radering_kontakt": "Hemlig Person <hemlig@example.se>",
            "radering_vad": "Alla mina handlingar",
        },
        headers=_h(client),
        follow_redirects=False,
    )
    assert r_gdpr.status_code == 200
    aid = r_gdpr.json()["id"]
    anr = r_gdpr.json()["arende_nr"]

    r_vanlig = client.post(
        "/api/arenden",
        data={"rubrik": "Vanligt ärende för test", "typ": "ARENDE"},
        headers=_h(client),
        follow_redirects=False,
    )
    assert r_vanlig.status_code == 200
    vanlig_id = r_vanlig.json()["id"]

    # Validering: tomt svar -> 400 + X-Fel-Falt
    r_tom = client.post(
        f"/api/arenden/{aid}/gdpr-radering/besvara",
        data={"svar_text": "   "},
        headers=_h(client),
        follow_redirects=False,
    )
    assert r_tom.status_code == 400
    assert r_tom.headers.get("X-Fel-Falt") == "svar_text"

    # Validering: skicka_epost=1 utan giltig e-post -> 400 + X-Fel-Falt
    r_ep = client.post(
        f"/api/arenden/{aid}/gdpr-radering/besvara",
        data={"svar_text": "Svarstext här.", "mottagare_epost": "inte-en-epost", "skicka_epost": "1"},
        headers=_h(client),
        follow_redirects=False,
    )
    assert r_ep.status_code == 400
    assert r_ep.headers.get("X-Fel-Falt") == "mottagare_epost"

    # Fel ärendetyp -> 409; okänt ärende -> 404
    assert client.post(
        f"/api/arenden/{vanlig_id}/gdpr-radering/besvara",
        data={"svar_text": "Svarstext här."},
        headers=_h(client),
        follow_redirects=False,
    ).status_code == 409
    assert client.post(
        "/api/arenden/999999/gdpr-radering/besvara",
        data={"svar_text": "Svarstext här."},
        headers=_h(client),
        follow_redirects=False,
    ).status_code == 404

    # REVISOR: läser ärendet men ser inget svarsformulär och får 403 på POST
    client.cookies.clear()
    logga_in(client, "REVISOR")
    rev_sida = client.get(f"/arenden/{aid}", follow_redirects=False)
    assert rev_sida.status_code == 200
    assert not BeautifulSoup(rev_sida.text, "html.parser").select_one("#gdpr-radering form")
    assert client.post(
        f"/api/arenden/{aid}/gdpr-radering/besvara",
        data={"svar_text": "Försök från revisor"},
        headers=_h(client),
        follow_redirects=False,
    ).status_code == 403

    # EHT: får varken skapa GDPR_RADERING eller besvara det (403)
    client.cookies.clear()
    logga_in(client, "EHT")
    assert client.post(
        "/api/arenden",
        data={"rubrik": "EHT försöker", "typ": "GDPR_RADERING"},
        headers=_h(client),
        follow_redirects=False,
    ).status_code == 403
    assert client.post(
        f"/api/arenden/{aid}/gdpr-radering/besvara",
        data={"svar_text": "Försök från EHT"},
        headers=_h(client),
        follow_redirects=False,
    ).status_code == 403

    # Publikt /oppet: varken förfrågan, svar eller kontaktuppgifter läcker
    with _db(db_path) as c:
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('portal', 'pa')")
        c.commit()
    client.cookies.clear()
    oppet = client.get("/oppet", follow_redirects=False)
    assert oppet.status_code == 200
    assert "Hemlig Person" not in oppet.text
    assert "hemlig@example.se" not in oppet.text
    assert anr not in oppet.text
    oppet_a = client.get(f"/oppet/arenden/{aid}", follow_redirects=False)
    assert oppet_a.status_code == 404 or ("Hemlig Person" not in oppet_a.text and "hemlig@example.se" not in oppet_a.text)


def test_gdpr_radering_smtp_fel_rullar_tillbaka(env, monkeypatch):
    """Om e-postservern misslyckas sparas inget halvklart svar och ärendet förblir öppet."""
    client, db_path = env
    logga_in(client, "ADMIN")

    r = client.post(
        "/api/arenden",
        data={
            "rubrik": "Begäran om radering",
            "typ": "GDPR_RADERING",
            "radering_kontakt": "fel@example.se",
            "radering_vad": "Mina uppgifter",
        },
        headers=_h(client),
        follow_redirects=False,
    )
    assert r.status_code == 200
    aid = r.json()["id"]

    import diarium.epost as epost_mod
    monkeypatch.setattr(epost_mod, "installd", lambda: True)

    def _trasig(till, amne, text, avsandare=None):
        raise OSError("SMTP tillfälligt nere")

    monkeypatch.setattr(epost_mod, "skicka", _trasig)

    r2 = client.post(
        f"/api/arenden/{aid}/gdpr-radering/besvara",
        data={"svar_text": "Standardsvar.", "mottagare_epost": "fel@example.se", "skicka_epost": "1"},
        headers=_h(client),
        follow_redirects=False,
    )
    assert r2.status_code == 502

    with _db(db_path) as c:
        a = c.execute("SELECT status FROM arende WHERE id = ?", (aid,)).fetchone()
        assert a["status"] == "OPPEN"
        antal = c.execute("SELECT COUNT(*) FROM handling WHERE arende_id = ?", (aid,)).fetchone()[0]
        assert antal == 1  # bara förfrågan, inget halvregistrerat svar
