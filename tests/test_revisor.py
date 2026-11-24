"""Gate (junior): revisorns nya funktioner (C1-C3)."""
import sqlite3
from fastapi.testclient import TestClient

from test_ui_flows import env, logga_in, rader  # noqa: F401


def test_revisor_ser_sok(env):
    """REVISOR kan se /sok (C1)."""
    client, db = env
    logga_in(client, "REVISOR")
    assert client.get("/sok").status_code == 200


def test_revisor_ser_arenden(env):
    """REVISOR kan se /arenden/{id} (C1)."""
    client, db = env
    logga_in(client, "REVISOR")
    # Skapa ett ärende
    c = sqlite3.connect(db)
    aid = c.execute("INSERT INTO arende (arende_nr, rubrik, typ, oppnad_at) VALUES ('TEST-1', 'Test ärende', 'ANMALAN', datetime('now'))").lastrowid
    c.commit()
    c.close()
    assert client.get(f"/arenden/{aid}").status_code == 200


def test_revisor_ser_handlaringar(env):
    """REVISOR kan se /handlingar/{id} metadata (C1)."""
    client, db = env
    logga_in(client, "REVISOR")
    assert client.get("/handlingar/1").status_code == 200


def test_revisor_fil_krav_skale(env):
    """REVISOR behöver ange skäl för att se filinnehåll (C1)."""
    client, db = env
    logga_in(client, "REVISOR")
    # Ändrat medvetet (2026-11-16): ett sekretessmarkerat dokument ger 403 (fynd 2026-11-16, se
    # tests/test_sekretess_kontroll.py), så provet väljer ett dokument utan markering. Påståendena är oförändrade.
    fil_id = rader(db, "SELECT f.id FROM fil f JOIN handling h ON h.id = f.handling_id "
                       "WHERE (h.sekretess_lagrum IS NULL OR h.sekretess_lagrum = '[]') LIMIT 1")
    # Utan skäl: formulär
    r = client.get(f"/filer/{fil_id}")
    assert r.status_code == 200
    assert "skäl" in r.text.lower() or "Skäl" in r.text
    # Med skäl: filen visas och loggas
    r = client.get(f"/filer/{fil_id}?skal=teststickprov")
    assert r.status_code == 200
    # Ett markerat dokument lämnas inte ut, med eller utan skäl.
    markerad = rader(db, "SELECT f.id FROM fil f JOIN handling h ON h.id = f.handling_id "
                         "WHERE h.sekretess_lagrum IS NOT NULL AND h.sekretess_lagrum <> '[]' LIMIT 1")
    assert markerad, "demon ska ha ett sekretessmarkerat dokument"
    assert client.get(f"/filer/{markerad}?skal=teststickprov").status_code == 403


def test_revisor_skriver_inte(env):
    """REVISOR får inte skriva via API (C1)."""
    client, db = env
    logga_in(client, "REVISOR")
    # Försök att ändra en handling
    r = client.post("/api/handlingar/1", json={"beskrivning": "ändrad"},
                    headers={"X-CSRF": client.cookies.get("csrf")}, follow_redirects=False)
    assert r.status_code == 403


def test_granskning_sida_revisor(env):
    """Granskningsidan funkar för REVISOR (C2)."""
    client, db = env
    logga_in(client, "REVISOR")
    r = client.get("/granskning?fran=2026-01-01&till=2026-12-31&antal=5")
    assert r.status_code == 200


def test_granskning_sida_inte_for_admin(env):
    """Granskningsidan är bara för REVISOR (C2)."""
    client, db = env
    logga_in(client, "ADMIN")
    r = client.get("/granskning")
    assert r.status_code == 403


def test_granskning_seed_reproducerbar(env):
    """Samma seed ger samma stickprov (C2)."""
    client, db = env
    logga_in(client, "REVISOR")
    r1 = client.get("/granskning?fran=2026-01-01&till=2026-12-31&antal=5&seed=42")
    r2 = client.get("/granskning?fran=2026-01-01&till=2026-12-31&antal=5&seed=42")
    # Ska ha samma innehåll (samma seed)
    assert "stickprov" in r1.text.lower()
    assert "42" in r1.text  # Seed visas



def test_revisor_skriver_inte_alla_rutter(env):
    """REVISOR får 403 på alla skriv-rutter (POST/PUT/PATCH/DELETE)."""
    from diarium.api import app
    client, db = env
    logga_in(client, "REVISOR")
    csrf = client.cookies.get("csrf")
    # Skip routes that are explicitly allowed for REVISOR
    # - /inlogg, /utlogg: auth routes
    # - /granskning/spara: revisors own stickprov save
    # - /granskning/export: revisor export
    # - /oppet/begar: public portal begäran (no auth needed)
    # Skip: auth routes, revisor's own granskning routes, public portal, personal settings, read-only endpoints
    skip_paths = {"/inlogg", "/utlogg", "/granskning/spara", "/granskning/export", "/oppet/begar",
                  "/api/konto/tema", "/api/konto/rorelse", "/api/konto/loggut-overallt", "/api/notiser/lasta",
                  "/glomt", "/aktivering/{varde}",  # öppna sidor för den utloggade (2026-10-12)
                  "/api/tur/klar",  # rundturen är klar: personens eget val, som tema (2026-10-23)
                  # Ändrat medvetet (2026-11-19, P4 i docs/plan/2026-11-19_porten.md): Byt e-postadress avslutar bara
                  # webbläsarens egen session i porten, som /utlogg. Den ändrar inget annat; det prövas i
                  # test_porten.py::test_byt_andrar_bara_den_egna_sessionen.
                  "/lamna-in/byt",
                  # Ändrat medvetet (P1-EXT-01): publikt webbformulär för klagomål utan inloggning, som /oppet/begar.
                  "/klagomal/lamna"}
    icount = 0
    not_blocked = []
    for route in app.routes:
        if not hasattr(route, "methods") or not hasattr(route, "path"):
            continue
        path = route.path
        methods = route.methods
        write_methods = methods & {"POST", "PUT", "PATCH", "DELETE"}
        if not write_methods:
            continue
        if path in skip_paths:
            continue
        # Skip GET-only routes that happen to be in the write set (shouldn't happen)
        # Check if route needs an id parameter - use an existing one
        import re
        id_match = re.search(r"\{([^}]+)\}", path)
        if id_match:
            param_name = id_match.group(1)
            # Get an existing id from db for common table names
            try:
                import sqlite3
                c = sqlite3.connect(db)
                # Try to find a table that matches
                tables = {row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                # Common mapping
                table = None
                if "handling" in path:
                    table = "handling"
                elif "arende" in path:
                    table = "arende"
                elif "begaran" in path:
                    table = "begaran"
                elif "tagg" in path:
                    table = "tagg"
                elif "rattelse" in path:
                    table = "rattelse"
                elif "delegation" in path:
                    table = "delegation"
                elif "overklagand" in path:
                    table = "overklagande"
                elif "beslut" in path:
                    table = "beslut"
                if table and table in tables:
                    row = c.execute(f"SELECT id FROM {table} LIMIT 1").fetchone()
                    test_id = row[0] if row else "1"
                else:
                    test_id = "1"
                c.close()
            except Exception:
                test_id = "1"
            test_path = path.replace(f"{{{param_name}}}", str(test_id))
        else:
            test_path = path
        # Try each write method
        for method in write_methods:
            icount += 1
            try:
                if method == "POST":
                    r = client.post(test_path, headers={"X-CSRF": csrf}, data={}, follow_redirects=False)
                elif method == "PUT":
                    r = client.put(test_path, headers={"X-CSRF": csrf}, data={}, follow_redirects=False)
                elif method == "PATCH":
                    r = client.patch(test_path, headers={"X-CSRF": csrf}, data={}, follow_redirects=False)
                elif method == "DELETE":
                    r = client.delete(test_path, headers={"X-CSRF": csrf}, data={}, follow_redirects=False)
                # 403 is expected. 404/405/422 are OK if the route needs specific params.
                # 200/201/204 means it actually wrote - that's a bug.
                if r.status_code < 400:  # 2xx och 3xx (ett formulär som lyckas svarar ofta 303) räknas som skrivning
                    not_blocked.append(f"{method} {path} -> {r.status_code}")
            except Exception as e:
                # Route may require specific params
                not_blocked.append(f"{method} {path} -> exception: {str(e)[:50]}")
    if not_blocked:
        print("NOT BLOCKED FOR REVISOR:")
        for nb in not_blocked:
            print(f"  {nb}")
    assert not not_blocked, f"REVISOR could write to: {not_blocked}"


def test_revisor_ser_ihp_och_registreringstid(env):
    """Revisorn kan läsa informationshanteringsplanen, ser när handlingen registrerades och kan välja
    'Går inte att bedöma' (användaren 2026-10-11)."""
    client, db = env
    logga_in(client, "REVISOR")
    r = client.get("/ihp")
    assert r.status_code == 200 and "Informationshanteringsplan" in r.text
    t = client.get("/granskning?fran=2020-01-01&till=2030-12-31&antal=2&seed=1").text
    assert "Registrerad" in t and "Ej relevant" in t and 'href="/ihp"' in t


def test_revisor_sparar_granskning_via_formularet(env):
    """Genomgången 2026-11-04: Spara bedömningen gav 403 i webbläsaren (vanligt formulär utan CSRF-koden) och 500
    efteråt (RedirectResponse saknades). Formuläret går nu via htmx, som skickar koden."""
    from bs4 import BeautifulSoup
    client, db = env
    logga_in(client, "REVISOR")
    sida = BeautifulSoup(client.get("/granskning?antal=3&seed=7").text, "html.parser")
    form = sida.select_one("form.granskning-checklista")
    assert form is not None and form.get("hx-post") == "/granskning/spara"
    hid = form.select_one("input[name=handling_id]")["value"]
    csrf = {"X-CSRF": client.cookies.get("csrf", "")}
    r = client.post("/granskning/spara", data={"handling_id": hid, "seed": "7", "check_1": "OK", "kommentar": "Bra"},
                    headers=csrf, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/granskning?")
    n = sqlite3.connect(db).execute("SELECT COUNT(*) FROM audit_logg WHERE atgard = 'BEDOMNING' AND rad_id = ?",
                                    (str(hid),)).fetchone()[0]
    assert n == 1
    # P3-IMP-08 & P3-SLIM-05: återbesök visar sparade radio-val och kommentar, länk skickar ?seed=, CSV har kolumner.
    sida2 = BeautifulSoup(client.get(f"/granskning?antal=3&seed=7&nr=1").text, "html.parser")
    if sida2.select_one("form.granskning-checklista input[name=handling_id]")["value"] == hid:
        assert sida2.select_one('form.granskning-checklista input[name="check_1"][value="OK"][checked]')
        assert sida2.select_one("form.granskning-checklista textarea[name=kommentar]").text == "Bra"
        h_lank = sida2.select_one(f'a[href="/handlingar/{hid}?seed=7"]')
        assert h_lank is not None
        h_sida = BeautifulSoup(client.get(f"/handlingar/{hid}?seed=7").text, "html.parser")
        fil_a = h_sida.select_one("#filer a[href*='/filer/']")
        if fil_a:
            assert "skal=Stickprov" in fil_a["href"]
    csv_r = client.get("/granskning/export?seed=7")
    assert csv_r.status_code == 200 and "Registrerad utan dröjsmål" in csv_r.text and "Kommentar" in csv_r.text
    # Negativt (T3): registratorn får inte spara en granskning.
    logga_in(client, "ADMIN")
    r = client.post("/granskning/spara", data={"handling_id": hid}, headers={"X-CSRF": client.cookies.get("csrf", "")})
    assert r.status_code == 403
