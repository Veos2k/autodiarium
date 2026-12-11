"""Klagomål: originalets datum i vidarebefordrade mejl (D1–D5) och två sorters klagomål — skola vs huvudman (K7–K11).

Samlar tidigare test_klagomal_datum.py och test_klagomal_skola.py med 100 % bevarade kontroller.
Via HTTP (AGENTS.md T1, T3, T4)."""
import email.message
import email.utils
import os
import sqlite3
import sys
from datetime import date, datetime, timedelta, timezone

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401

pytestmark = pytest.mark.usefixtures("klagomal_ai")

NU = datetime.now(timezone.utc).replace(microsecond=0)
ORIGINAL = NU - timedelta(days=4)
MANAD = ["januari", "februari", "mars", "april", "maj", "juni", "juli", "augusti", "september", "oktober",
         "november", "december"]


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _byt(client, roll):
    client.cookies.clear()
    logga_in(client, roll)


def _mejl(text, fran="ordforande@skolan.example", amne="VB: Klagomål på undervisningen", bifoga=None, mid="<fwd-1@x>"):
    m = email.message.EmailMessage()
    m["From"], m["To"], m["Subject"] = fran, "arkiv@skolan.example", amne
    m["Date"] = email.utils.format_datetime(NU)
    m["Message-ID"] = mid
    m.set_content(text)
    if bifoga is not None:
        m.add_attachment(bifoga)
    return m.as_bytes()


def _outlook():
    o = ORIGINAL.astimezone()
    return (f"Hej, se nedan.\n\nFrån: Klagande <klagande@example.se>\n"
            f"Skickat: den {o.day} {MANAD[o.month - 1]} {o.year} {o:%H:%M}\n"
            f"Till: Ordförande <ordforande@skolan.example>\nÄmne: Klagomål på undervisningen\n\n"
            f"Jag vill klaga på undervisningen i hem- och konsumentkunskap.\n")


def _gmail():
    return ("FYI\n\n---------- Forwarded message ---------\nFrom: Klagande <klagande@example.se>\n"
            f"Date: {email.utils.format_datetime(ORIGINAL)}\nSubject: Klagomål\nTo: <ordforande@skolan.example>\n\n"
            "Jag vill klaga.\n")


def _ladda_upp(client, data, namn="klagomal.eml"):
    r = client.post("/api/upload", files={"file": (namn, data, "message/rfc822")}, headers=_h(client))
    assert r.status_code == 200, r.text
    return r.json()["handling_id"]


def _rad(db, sql, *p):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    try:
        return c.execute(sql, p).fetchone()
    finally:
        c.close()


def _dag(v):
    return datetime.fromisoformat(v).astimezone().date().isoformat()


def _klagomal_med_mejl(client, db, mid="<fwd-km@x>"):
    hid = _ladda_upp(client, _mejl(_outlook(), mid=mid))
    r = client.post("/api/arenden", data={"rubrik": "Klagomål på undervisningen", "typ": "KLAGOMAL"}, headers=_h(client))
    assert r.status_code == 200, r.text
    aid = r.json()["id"]
    nr = _rad(db, "SELECT arende_nr FROM arende WHERE id = ?", aid)[0]
    r = client.post(f"/api/handlingar/{hid}/arende", data={"arende_nr": nr}, headers=_h(client))
    assert r.status_code in (200, 303), r.text
    return aid, hid


def _skapa_skola(client, typ="KLAGOMAL_SKOLA", omrade="MALTIDER", rubrik="Klagomål på maten i matsalen"):
    r = client.post("/api/arenden", data={"rubrik": rubrik, "typ": typ, "omrade": omrade}, headers=_h(client))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_originalets_datum_i_vidarebefordrade_mejl(env):
    """D1–D2: Outlook/Gmail citerat huvud, bifogat mejl, vanligt mejl, oläsligt/okänd avsändare och för gammalt datum."""
    client, db = env
    # Ändrat medvetet (säkerhetsgranskningen pass 03, punkt 17): bara en användare med avsändarens adress gör
    # originalets datum säkert. Samma domän som mottagaren räcker inte längre, så registratorn har adressen.
    c = sqlite3.connect(db)
    c.execute("UPDATE anvandare SET epost = 'ordforande@skolan.example' WHERE roll = 'ADMIN'")
    c.commit()
    c.close()
    logga_in(client, "ADMIN")
    orig_dag = ORIGINAL.astimezone().date().isoformat()
    nu_dag = NU.astimezone().date().isoformat()

    # Outlook svenska + Gmail engelska.
    for i, text in enumerate((_outlook(), _gmail()), 1):
        hid = _ladda_upp(client, _mejl(text, mid=f"<fwd-c-{i}@x>"))
        h = _rad(db, "SELECT inkom_at, datum_osaker FROM handling WHERE id = ?", hid)
        assert _dag(h["inkom_at"]) == orig_dag and h["datum_osaker"] == 0
        s = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
        assert s.select_one("#f-datum")["value"].startswith(orig_dag)

    # Bifogat mejl.
    inre = email.message.EmailMessage()
    inre["From"], inre["To"], inre["Subject"] = "klagande@example.se", "ordforande@skolan.example", "Klagomål"
    inre["Date"] = email.utils.format_datetime(ORIGINAL)
    inre.set_content("Jag vill klaga.")
    hid_bif = _ladda_upp(client, _mejl("Se bifogat mejl.", bifoga=inre, mid="<fwd-bif@x>"))
    h = _rad(db, "SELECT inkom_at, datum_osaker FROM handling WHERE id = ?", hid_bif)
    assert _dag(h["inkom_at"]) == orig_dag and h["datum_osaker"] == 0

    # Vanligt mejl behåller sitt datum.
    hid_van = _ladda_upp(client, _mejl("Jag vill klaga på undervisningen.", fran="klagande@example.se",
                                       amne="Klagomål", mid="<fwd-van@x>"))
    h = _rad(db, "SELECT inkom_at, datum_osaker FROM handling WHERE id = ?", hid_van)
    assert _dag(h["inkom_at"]) == nu_dag and h["datum_osaker"] == 0

    # Oläsligt datum och okänd avsändare ger osäkert datum.
    utan = "Se nedan.\n\nFrån: Klagande <klagande@example.se>\nSkickat: i förrgår på morgonen\n\nJag vill klaga.\n"
    hid_ol = _ladda_upp(client, _mejl(utan, mid="<fwd-2@x>"))
    h = _rad(db, "SELECT inkom_at, datum_osaker FROM handling WHERE id = ?", hid_ol)
    assert h["datum_osaker"] == 1 and _dag(h["inkom_at"]) == nu_dag
    assert "osäkert datum" in BeautifulSoup(client.get(f"/handlingar/{hid_ol}").text, "html.parser").get_text(" ")
    hid_ok = _ladda_upp(client, _mejl(_outlook(), fran="nagon@gmail.example", mid="<fwd-3@x>"))
    h2 = _rad(db, "SELECT inkom_at, datum_osaker FROM handling WHERE id = ?", hid_ok)
    assert h2["datum_osaker"] == 1 and _dag(h2["inkom_at"]) == orig_dag
    # Samma domän som mottagaren, men ingen användare: avsändaren kan ha skrivit både From och To (punkt 17).
    hid_dom = _ladda_upp(client, _mejl(_outlook(), fran="vem-som-helst@skolan.example", mid="<fwd-dom@x>"))
    h_dom = _rad(db, "SELECT inkom_at, datum_osaker FROM handling WHERE id = ?", hid_dom)
    assert h_dom["datum_osaker"] == 1 and _dag(h_dom["inkom_at"]) == orig_dag
    assert "osäkert datum" in BeautifulSoup(client.get(f"/handlingar/{hid_dom}").text, "html.parser").get_text(" ")

    # Mer än ett år gammalt originaldatum godtas inte.
    gammal = _gmail().replace(email.utils.format_datetime(ORIGINAL),
                              email.utils.format_datetime(NU - timedelta(days=400)))
    hid_g = _ladda_upp(client, _mejl(gammal, mid="<fwd-4@x>"))
    h3 = _rad(db, "SELECT inkom_at, datum_osaker FROM handling WHERE id = ?", hid_g)
    assert _dag(h3["inkom_at"]) == nu_dag and h3["datum_osaker"] == 1


def test_klagomal_datum_koppling_andring_validering_och_roller(env):
    """D3–D5: klagomålet får originalets datum/kanal, 400 på framtida/fel datum, roller T3, manuell ändring står kvar, handbok."""
    client, db = env
    logga_in(client, "ADMIN")
    orig_dag = ORIGINAL.astimezone().date().isoformat()
    aid, _ = _klagomal_med_mejl(client, db)
    k = _rad(db, "SELECT inkom_at, kanal FROM klagomal WHERE arende_id = ?", aid)
    assert _dag(k["inkom_at"]) == orig_dag and k["kanal"] == "E-post"
    falt = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser").select_one("#k-inkom")
    assert falt is not None and falt.get("value") == orig_dag

    # Datum i framtiden och ogiltigt format ger 400.
    for fel_dag in ((date.today() + timedelta(days=1)).isoformat(), "igår"):
        r = client.post(f"/api/klagomal/{aid}/falt", data={"inkom_at": fel_dag}, headers=_h(client))
        assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "inkom_at", r.text

    # T3: HUVUDMAN och REVISOR ändrar inte datumet; HUVUDMAN ser inte fältet och har avsnittet i handboken (D5).
    fore = _rad(db, "SELECT inkom_at FROM klagomal WHERE arende_id = ?", aid)[0]
    for roll in ("HUVUDMAN", "REVISOR"):
        _byt(client, roll)
        assert client.post(f"/api/klagomal/{aid}/falt", data={"inkom_at": date.today().isoformat()},
                           headers=_h(client)).status_code == 403
        assert _rad(db, "SELECT inkom_at FROM klagomal WHERE arende_id = ?", aid)[0] == fore
        if roll == "HUVUDMAN":
            assert BeautifulSoup(client.get(f"/klagomal/{aid}").text, "html.parser").select_one("#k-inkom") is None
            hb = BeautifulSoup(client.get("/hjalp/handbok/huvudman").text, "html.parser").get_text(" ")
            assert "Kom ett klagomål direkt till dig?" in hb and "vidarebefordra" in hb.lower() and "samma dag" in hb

    # D4: registratorn sätter datumet för hand; ett tidigare mejl som kopplas senare ändrar det inte.
    _byt(client, "ADMIN")
    dag = (date.today() - timedelta(days=2)).isoformat()
    assert client.post(f"/api/klagomal/{aid}/falt", data={"inkom_at": dag}, headers=_h(client)).status_code == 200
    assert (_rad(db, "SELECT inkom_at FROM klagomal WHERE arende_id = ?", aid)[0] or "")[:10] == dag
    nr = _rad(db, "SELECT arende_nr FROM arende WHERE id = ?", aid)[0]
    hid2 = _ladda_upp(client, _mejl(_gmail().replace(email.utils.format_datetime(ORIGINAL),
                                                     email.utils.format_datetime(NU - timedelta(days=9))),
                                    mid="<fwd-5@x>"))
    assert client.post(f"/api/handlingar/{hid2}/arende", data={"arende_nr": nr},
                       headers=_h(client)).status_code in (200, 303)
    assert (_rad(db, "SELECT inkom_at FROM klagomal WHERE arende_id = ?", aid)[0] or "")[:10] == dag
    assert BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser").select_one("#k-inkom").get("value") == dag
    rad = _rad(db, "SELECT efter FROM audit_logg WHERE tabell = 'klagomal' AND rad_id = ? AND efter LIKE '%inkom_at%' "
                   "ORDER BY id DESC", str(aid))
    assert rad and dag in rad[0] and "Registrator" not in rad[0]


def test_klagomal_till_skolan_flode_omrade_lyft_och_handbocker(env):
    """Tidigare test_klagomal_skola.py (K7–K11): två namn, skola-klagomål till rektor, fel område, lyft, statistik, handböcker."""
    client, db = env
    logga_in(client, "ADMIN")

    # K7, K8: två namn och vägledning på /skapa + handboken för admin.
    s = BeautifulSoup(client.get("/skapa").text, "html.parser")
    val = [o.get_text(strip=True) for o in s.select("#nytt-arende-typ option")]
    assert "Klagomål till huvudman" in val and "Klagomål till skolan" in val and "Klagomål" not in val, val
    rad = s.select_one("#nytt-arende-klagomal")
    assert rad and "maten" in rad.get_text() and "rektorn" in rad.get_text()
    assert [o["value"] for o in s.select("#nytt-arende-omrade option") if o.get("value")][:2] == ["UNDERVISNING", "BEMOTANDE"]
    t_admin = BeautifulSoup(client.get("/hjalp/handbok/admin").text, "html.parser").get_text(" ")
    assert "Klagomål till skolan" in t_admin and "Klagomål till huvudman" in t_admin

    # Fel område ger 400.
    r_fel = client.post("/api/arenden", data={"rubrik": "Klagomål på skolan", "typ": "KLAGOMAL_SKOLA", "omrade": "PARKERING"},
                        headers=_h(client))
    assert r_fel.status_code == 400 and r_fel.headers.get("X-Fel-Falt") == "omrade"

    # K7, K9: klagomål till skolan går till rektorn (inte styrelsen).
    aid1 = _skapa_skola(client)
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    a = c.execute("SELECT * FROM arende WHERE id = ?", (aid1,)).fetchone()
    rektor = c.execute("SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' AND aktiv = 1 ORDER BY id").fetchone()[0]
    uppg = [dict(r) for r in c.execute("SELECT text, ansvarig, mall FROM arende_uppgift WHERE arende_id = ? ORDER BY id", (aid1,))]
    finns = c.execute("SELECT 1 FROM klagomal WHERE arende_id = ?", (aid1,)).fetchone()
    nr1 = a["arende_nr"]
    c.close()
    assert a["typ"] == "KLAGOMAL_SKOLA" and a["omrade"] == "MALTIDER" and a["tilldelad_id"] == rektor
    assert [u["mall"] for u in uppg] == ["SKOLA_BEKRAFTA", "SKOLA_SVARA"] and all(u["ansvarig"] == rektor for u in uppg)
    assert finns is None
    sida1 = BeautifulSoup(client.get(f"/arenden/{aid1}").text, "html.parser")
    assert "Klagomål till skolan" in sida1.get_text(" ") and sida1.find(id="klagomal") is None

    # K11: ändra område + fel område 400.
    aid3 = _skapa_skola(client, omrade="")
    r_omr = client.post(f"/api/arenden/{aid3}/uppgifter", data={"rubrik": "Klagomål på maten i matsalen",
                                                                "typ": "KLAGOMAL_SKOLA", "omrade": "MALTIDER"}, headers=_h(client))
    assert r_omr.status_code == 200 and "omrade" in r_omr.json()["andrade_falt"]
    r_omr_fel = client.post(f"/api/arenden/{aid3}/uppgifter", data={"rubrik": "Klagomål på maten i matsalen",
                                                                    "typ": "KLAGOMAL_SKOLA", "omrade": "FEL"}, headers=_h(client))
    assert r_omr_fel.status_code == 400 and r_omr_fel.headers.get("X-Fel-Falt") == "omrade"

    # K10: skapa ärende för lyft till huvudmannen.
    aid2 = _skapa_skola(client, omrade="UNDERVISNING", rubrik="Klagomål på undervisningen i matematik")
    _byt(client, "BESLUTSFATTARE")
    assert "Bekräfta till den som klagade" in BeautifulSoup(client.get("/").text, "html.parser").find(id="att-gora").get_text(" ")
    assert BeautifulSoup(client.get(f"/arenden/{aid2}").text, "html.parser").select_one("#a-omrade option[selected]")["value"] == "UNDERVISNING"
    assert client.post(f"/api/arenden/{aid2}/uppgifter", data={"rubrik": "Klagomål på undervisningen i matematik",
                                                               "typ": "KLAGOMAL", "omrade": "UNDERVISNING"}, headers=_h(client)).status_code == 200
    assert _rad(db, "SELECT 1 FROM klagomal WHERE arende_id = ?", aid2)

    # HUVUDMAN: ser INTE skola-klagomålet, ser lyfta aid2, ser antal i statistiken utan rubrik, och handboken.
    _byt(client, "HUVUDMAN")
    for sida_ in ("/klagomal", "/huvudman", "/huvudman/sok?q=maten"):
        r = client.get(sida_)
        assert r.status_code == 200 and nr1 not in r.text and "maten i matsalen" not in r.text, sida_
    assert client.get(f"/klagomal/{aid1}").status_code == 404
    assert client.get(f"/klagomal/{aid2}").status_code == 200
    stat = BeautifulSoup(client.get("/huvudman/statistik").text, "html.parser")
    rad_m = next(tr for tr in stat.select("#klagomal-omrade tbody tr") if tr.th.get_text(strip=True) == "Måltider")
    assert int(rad_m.find_all("td")[1].get_text(strip=True)) >= 1
    assert "maten i matsalen" not in stat.get_text(" ")
    assert "Klagomål till skolan" in BeautifulSoup(client.get("/hjalp/handbok/huvudman").text, "html.parser").get_text(" ")


def test_klagomal_publik_rubrik():
    """Klagomålet till skolan har samma skydd som klagomålet till huvudmannen (OSL 23:2)."""
    from diarium.bladdra import publik_rubrik
    assert publik_rubrik("KLAGOMAL_SKOLA", "Klagomål från en förälder") == "Klagomål till skolan"
    assert publik_rubrik("KLAGOMAL", "Klagomål från en förälder") == "Klagomål till huvudman"
