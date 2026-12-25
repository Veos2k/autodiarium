"""Tester för Batch 1 från full QA-granskning 2026-12-25:
- P0-1: Registrerat jäv i klagomal.jav måste spärra HUVUDMAN från visning och alla ändringar.
- P1-1: 'Anmäl eget jäv' på /klagomal/{id} måste ha giltigt arende_id (inte /api/klagomal//sjalv-jav).
- P1-2: SYSADMIN i 'Visa som HUVUDMAN' måste kunna avsluta via POST /api/visa-som.
- P1-3: logg_utan_namn måste dölja delegation.personer och sökande/ombud i orsak.
- P1-4: skyddad_identitet / OSL 23:2 st.3 sätter automatiskt sekretess_falt=['avsandare'].
- P1-5: Porten spärrar elevadresser med +tagg, bindestreck/understreck, student-etikett och synkade elever i person-tabellen.
"""
import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401


def _csrf(client):
    return {"X-CSRF": client.cookies.get("csrf", "")}


def test_p0_1_och_p1_1_klagomal_jav_och_sjalv_jav_url(env):
    """P0-1 + P1-1: En jävig ledamot i klagomal.jav får varken se eller ändra klagomålet, och själv-jäv-knappen har rätt ID."""
    from diarium import klagomal, service

    client, db = env
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        aid = service.arende_skapa(conn, "Vikarier i årskurs 4", typ=klagomal.TYP, aktor=("ANVANDARE", "1"))
        klagomal.uppdatera(conn, aid, aktor=("ANVANDARE", "1"), vad="För många byten av vikarier.", kanal="E-post")
        hugo_namn = conn.execute("SELECT namn FROM anvandare WHERE roll = 'HUVUDMAN' LIMIT 1").fetchone()["namn"]
        conn.commit()
    finally:
        conn.close()

    # P1-1: Hugo (ännu inte jävig) ser sidan OCH formuläret för eget jäv har korrekt arende_id (inte //).
    logga_in(client, "HUVUDMAN")
    r_hugo = client.get(f"/klagomal/{aid}")
    assert r_hugo.status_code == 200
    assert f'hx-post="/api/klagomal/{aid}/sjalv-jav"' in r_hugo.text
    assert 'hx-post="/api/klagomal//sjalv-jav"' not in r_hugo.text

    # Rita registrerar jäv för Hugo via HTTP (klagomal.jav, inte huvudman_jav).
    logga_in(client, "ADMIN")
    r_jav = client.post(
        f"/api/klagomal/{aid}/jav",
        data={"namn": hugo_namn, "skal": "Hans barn går i klassen."},
        headers=_csrf(client),
    )
    assert r_jav.status_code == 200, r_jav.text

    # P0-1: Hugo ska INTE längre se innehållet på /klagomal/{aid}, INTE se den i listan /klagomal, och få 403 på alla ändringar.
    logga_in(client, "HUVUDMAN")
    r_visa = client.get(f"/klagomal/{aid}")
    assert r_visa.status_code == 200
    assert "För många byten av vikarier" not in r_visa.text
    assert "Ta bort" not in r_visa.text
    assert "jäv" in r_visa.text.lower()

    r_lista = client.get("/klagomal")
    assert r_lista.status_code == 200
    assert "Vikarier i årskurs 4" not in r_lista.text
    assert "Dolt (" in r_lista.text

    for url, data in (
        (f"/api/klagomal/{aid}/fraga", {"fraga": "Försök ställa fråga"}),
        (f"/api/klagomal/{aid}/handelse", {"text": "Försök lägga till händelse"}),
        (f"/api/klagomal/{aid}/steg", {"steg": "beslut", "beslut_typ": "INGA_BRISTER"}),
        (f"/api/klagomal/{aid}/jav/0/ta-bort", {}),
    ):
        r_mut = client.post(url, data=data, headers=_csrf(client))
        assert r_mut.status_code == 403, f"Jävig ledamot fick {r_mut.status_code} på {url}"


def test_p1_2_sysadmin_kan_avsluta_visa_som_huvudman(env):
    """P1-2: Sam (SYSADMIN) som går in i 'Visa som Hugo (HUVUDMAN)' måste kunna lämna läget utan 403."""
    client, db = env
    conn = sqlite3.connect(db)
    hugo_id = conn.execute("SELECT id FROM anvandare WHERE roll = 'HUVUDMAN' LIMIT 1").fetchone()[0]
    conn.close()

    logga_in(client, "SYSADMIN")
    r_enter = client.post("/api/visa-som", data={"anvandare_id": str(hugo_id)}, headers=_csrf(client))
    assert r_enter.status_code == 204

    # Under Visa som Hugo ska skrivningar fortfarande vara 403.
    r_write = client.post("/api/arenden", data={"rubrik": "Ska stoppas"}, headers=_csrf(client))
    assert r_write.status_code == 403

    # Men att avsluta Visa som (tomt anvandare_id) måste lyckas (204), inte ge 403!
    r_exit = client.post("/api/visa-som", data={"anvandare_id": ""}, headers=_csrf(client))
    assert r_exit.status_code == 204


def test_p1_3_logg_utan_namn_tvattar_personer_och_sokande_i_orsak(env):
    """P1-3: Exporttvätten döljer delegation.personer samt oregistrerade sökande/ombud i orsak."""
    from diarium import service

    client, db = env
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        bid, _ = service.begaran_skapa(conn, "Begäran om handlingar", sokande="Lars Vikström",
                                       aktor=("ANVANDARE", "1"), kanal="MEJL")
        conn.execute("UPDATE begaran SET ombud_namn = 'Ebba Stål', ombud_foretrader = 'Marie Nyqvist' WHERE id = ?", (bid,))
        conn.commit()
        rensa = service.logg_utan_namn(conn)
        rad = rensa({
            "aktor_typ": "ANVANDARE",
            "efter": json.dumps({"personer": ["Bo Beslutsfattare"], "ombud_namn": "Ebba Stål"}, ensure_ascii=False),
            "orsak": "Avser Lars Vikström och Ebba Stål samt Marie Nyqvist",
        })
        assert "Bo Beslutsfattare" not in rad["efter"]
        assert "Ebba Stål" not in rad["efter"]
        assert "Lars Vikström" not in rad["orsak"]
        assert "Ebba Stål" not in rad["orsak"]
        assert "Marie Nyqvist" not in rad["orsak"]
    finally:
        conn.close()


def test_p1_4_skyddad_identitet_doljer_avsandare_automatiskt(env):
    """P1-4: När AI sätter larm skyddad_identitet eller OSL 23:2 st.3 på inkommen handling döljs avsändaren automatiskt."""
    from diarium import service
    from diarium.intake import ingest
    from diarium.api import get_store

    client, db = env
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        hid = ingest(conn, get_store(), b"Hej, jag har besoksforbud och skyddad folkbokforing.", "skydd.txt",
                     "text/plain", aktor=("AI", "test"), kanal="MEJL")
        service.klassa(
            conn, hid,
            avsikt="klassning",
            allman_status="ALLMAN",
            process_kod="3.3",
            riktning="INKOMMEN",
            datum="2026-12-25T10:00:00+01:00",
            avsandare="Helena Wikander <helena@post.example>",
            mottagare=None,
            beskrivning="Meddelande om skyddade uppgifter",
            sekretess_lagrum=["OSL 23:2 st.3"],
            sekretess_falt=[],  # AI glömde avsandare!
            larm="skyddad_identitet",
            aktor=("AI", "test"),
        )
        rad = conn.execute("SELECT sekretess_falt FROM handling WHERE id = ?", (hid,)).fetchone()
        falt = json.loads(rad["sekretess_falt"] or "[]")
        assert "avsandare" in falt

        # Samma regel i sekretess_forslag_spara när AI föreslår OSL 23:2 st.3 / OSL 21:3 på ogranskad handling.
        hid2 = ingest(conn, get_store(), b"Skyddade personuppgifter for elev.", "skydd2.txt",
                      "text/plain", aktor=("AI", "test"), kanal="MEJL")
        conn.execute("UPDATE handling SET riktning = 'INKOMMEN', avsandare = 'Hemlig Person <h@post.example>' WHERE id = ?",
                     (hid2,))
        conn.commit()
        service.sekretess_forslag_spara(conn, hid2, ["OSL 21:3"], [], "Skyddade uppgifter", aktor=("AI", "test"))
        rad2 = conn.execute("SELECT sekretess_falt FROM handling WHERE id = ?", (hid2,)).fetchone()
        assert "avsandare" in json.loads(rad2["sekretess_falt"] or "[]")
    finally:
        conn.close()


def test_p1_5_porten_sparrar_plusadress_student_och_synkad_elev(env):
    """P1-5: Porten spärrar +tagg, bindestreck/understreck, student-etikett och synkade elever i person-tabellen, men släpper in personal."""
    from diarium import porten

    client, db = env
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('eht_anmal_doman', 'exempelskolan.se')")
        conn.execute(
            "INSERT INTO person (typ, namn, epost, aktiv) VALUES ('ELEV', 'Kalle Kula', '26kalle.kula@exempelskolan.se', 1)"
        )
        conn.execute(
            "INSERT INTO person (typ, namn, epost, aktiv) VALUES ('ELEV', 'Anna Berg', 'anna.berg.elev@exempelskolan.se', 1)"
        )
        conn.execute(
            "INSERT INTO person (typ, namn, epost, aktiv) VALUES ('PERSONAL', 'Eva Elevhälsa', 'elevhalsa@exempelskolan.se', 1)"
        )
        conn.commit()

        # Alla dessa elevmönster ska stoppas med vänligt elevsvar!
        for sparrad in (
            "elev+1@exempelskolan.se",
            "elev26@exempelskolan.se",
            "26elev@exempelskolan.se",
            "anna.elev+test@exempelskolan.se",
            "elev.anna+foo@exempelskolan.se",
            "anna_elev@exempelskolan.se",
            "anna-elev@exempelskolan.se",
            "student@exempelskolan.se",
            "anna.student+1@exempelskolan.se",
            "anna@student.exempelskolan.se",
            "26kalle.kula@exempelskolan.se",
            "26kalle.kula+alias@exempelskolan.se",
            "26.kalle.kula@exempelskolan.se",
            "anna.berg.el.ev@exempelskolan.se",       # Google-punkttrick mot synkad elev
            "annabergelev+x@exempelskolan.se",        # Google-punkt+tagg mot synkad elev
        ):
            _, fel = porten.prova(conn, sparrad)
            assert fel is not None and "personal" in fel.lower(), f"Borde spärras: {sparrad}"

        # Legitim personal — inkl. rafael.everton@ ("el.ev" över punkt!), relevant@, elevhalsa@ — ska ALDRIG falskblockeras!
        for tillaten in (
            "rafael.everton@exempelskolan.se",
            "relevant.person@exempelskolan.se",
            "elevhalsa@exempelskolan.se",
            "elevkoordinator@exempelskolan.se",
            "elevassistent@exempelskolan.se",
            "lisa.larare@exempelskolan.se",
        ):
            _, fel = porten.prova(conn, tillaten)
            assert fel is None, f"Personal borde tillåtas: {tillaten} ({fel})"
    finally:
        conn.close()
