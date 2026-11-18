"""Gate: svensk ordlista och generation av lösenord (användarens regelverk 2026-10-12).

Ordlistan kommer från hermitdave/FrequencyWords (sv_50k, MIT) och är städad: gemener,
minst fem bokstäver, ett ord per stam, inga namn eller svordomar, inga ord som skiljer sig
åt med en bokstav. Sådana ord gör ett lösenord svårt att stava och lätt att förväxla.
"""
import math
import re
import sqlite3

import pytest
from bs4 import BeautifulSoup

from diarium import konto

FIL = "src/diarium/content/ordlista.txt"
NAMN = ["charlie", "david", "george", "michael", "peter", "james", "sarah", "thomas",
        "jimmy", "harry", "paris", "london", "jesus", "johnny", "steve", "henry"]
SKAM = ["jävla", "jävlar", "helvete", "fan", "satan", "knulla", "käft", "hallå", "hej"]


def _avstand(a, b):
    """Sant om orden skiljer sig åt med exakt en bokstav (insättning, borttagning eller byte)."""
    if abs(len(a) - len(b)) > 1 or a == b:
        return False
    if len(a) == len(b):
        return sum(1 for x, y in zip(a, b) if x != y) == 1
    s, l = sorted((a, b), key=len)
    i = 0
    while i < len(s) and s[i] == l[i]:
        i += 1
    return s[i:] == l[i + 1:]


def test_ordlistan_ar_svensk_och_stadad():
    """Minst 900 ord, gemener, minst fem bokstäver, sorterad, unika, inga namn, inga lika orden."""
    ord = [l for l in open(FIL, encoding="utf-8").read().split() if l]
    assert len(ord) >= 900, len(ord)
    assert ord == sorted(ord)
    assert len(set(ord)) == len(ord)
    for w in ord:
        assert re.fullmatch(r"[a-zåäö]{5,}", w), w
        assert w not in NAMN and w not in SKAM, w
    par = [(a, b) for i, a in enumerate(ord) for b in ord[i + 1:] if _avstand(a, b)]
    assert not par, par[:5]


def test_sex_ord_drade_var_for_sig():
    """Sex ord, bindestreck, varje ord dragen för sig. Antalet ord ger drygt 2^59 för sex ord."""
    ord = konto.ordlista()
    assert len(ord) >= 900
    entropi = 6 * math.log2(len(ord))
    assert entropi > 59, entropi
    w1 = konto.slumpa_losenord()
    w2 = konto.slumpa_losenord()
    assert len(w1.split("-")) == konto.ANTAL_ORD == 6
    assert all(val in ord for val in w1.split("-"))
    assert w1 != w2                                   # slump, inte räknat
    assert set(w2) <= set("".join(ord) + "-")         # bara listans bokstäver
    assert "import secrets" in open("src/diarium/konto.py", encoding="utf-8").read()


def test_losenordet_hamnar_inte_i_orden():
    """Saltat scrypt ur standardbiblioteket. Världen ser bara hash, och två likadorda lösenord
    får olika hash för att saltet är slumpat."""
    w = konto.slumpa_losenord()
    h1 = konto.losen_hash(w)
    h2 = konto.losen_hash(w)
    assert h1 != h2
    assert konto.stammer_losenord(w, h1)
    assert not konto.stammer_losenord(w + "x", h1)
    assert not konto.stammer_losenord("", h1)
    assert "scrypt$" in h1 and "bcrypt" not in h1 and "argon" not in h1
    assert w not in h1                                # klartext syns inte i hashen


def test_lank_kod_och_granser():
    """Länk 24 h, kod 30 min, tio försök per konto, tio nya länkar per dygn (användaren 2026-10-12)."""
    assert konto.LANK_TIMMAR == 24
    assert konto.KOD_MINUTER == 30
    assert konto.MAX_FORSOEK == 10
    assert konto.MAX_PER_DAG == 10
    lank = konto.ny_lank()
    kod = konto.ny_kod()
    assert re.fullmatch(r"[A-Za-z0-9_-]{20,}", lank)
    assert re.fullmatch(r"[0-9]{6}", kod)
    assert konto.varde_hash(kod) == konto.varde_hash(kod)
    assert kod not in konto.varde_hash(kod)           # värdet sparas bara som hash


# --- CLI: `diarium-konto` (användarens regelverk 2026-10-12) -------------------------------

def _db(tmp_path, monkeypatch):
    db = tmp_path / "d.db"
    monkeypatch.setenv("DIARIUM_DB", str(db))
    monkeypatch.delenv("DIARIUM_SMTP_HOST", raising=False)
    from diarium.db import connect, init_db
    conn = connect(str(db))
    init_db(conn)
    conn.close()
    return db


def _cli_lank(ut):
    rader = ut.splitlines()
    return rader[rader.index("Ingen e-postserver: länken visas här i stället (användaren 2026-10-12):") + 1]


def test_konto_cli_skapar_och_aterstaller_samma_rad_utan_losenord(tmp_path, monkeypatch, capsys):
    """Spec 2 och 3: kommandot visar aldrig lösenordet, bara länken (utan e-postserver). Samma adress igen
    återställer samma rad: roll och id kvar, inloggningar avslutade, gamla lösenordet och länken döda."""
    db = _db(tmp_path, monkeypatch)
    from diarium.konto_cli import main
    assert main(["skapa", "rita@skola.se", "--namn", "Rita Registrator"]) == 0
    ut = capsys.readouterr().out
    lank1 = _cli_lank(ut)
    assert "Lösenord:" not in ut and "aldrig i e-post" in ut
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    anv = c.execute("SELECT * FROM anvandare").fetchone()
    assert anv["roll"] == "ADMIN" and anv["losen_hash"] is None and anv["aktiverad_at"] is None
    rad = c.execute("SELECT * FROM aktivering").fetchone()
    assert rad["gjord_for"] == "LOSEN" and rad["hash"] == konto.varde_hash(lank1) and lank1 not in rad["hash"]
    # Kontot är i bruk: ett lösenord och en inloggning. Sedan återställning med samma adress.
    with c:
        c.execute("UPDATE anvandare SET losen_hash = ?, aktiverad_at = '2027-01-01T00:00:00Z' WHERE id = 1",
                  (konto.losen_hash("gammalt-ord"),))
        c.execute("INSERT INTO session (id_hash, anvandare_id, skapad_at, senast_at) VALUES ('x', 1, "
                  "'2027-01-01T00:00:00Z', '2027-01-01T00:00:00Z')")
    assert main(["skapa", "Rita@Skola.se"]) == 0
    lank2 = _cli_lank(capsys.readouterr().out)
    assert c.execute("SELECT COUNT(*) FROM anvandare").fetchone()[0] == 1      # ingen dubblett
    anv = c.execute("SELECT * FROM anvandare").fetchone()
    assert anv["id"] == 1 and anv["roll"] == "ADMIN" and anv["namn"] == "Rita Registrator"
    assert anv["losen_hash"] is None and anv["aktiverad_at"] is None           # hela resan igen
    assert c.execute("SELECT COUNT(*) FROM session").fetchone()[0] == 0
    assert lank2 != lank1
    for row in c.execute("SELECT * FROM audit_logg"):
        assert lank1 not in str(row[:]) and lank2 not in str(row[:])


def test_konto_cli_har_ingen_ren_losenordsaterstallning(tmp_path, monkeypatch):
    """Spec 3 och 8: inget kommando som bara sätter ett lösenord."""
    _db(tmp_path, monkeypatch)
    from diarium.konto_cli import main
    for val in ("losenord", "verifiera-epost"):
        with pytest.raises(SystemExit):
            main([val, "a@skola.se"])


def test_konto_cli_nekar_nar_du_inte_far_rora_databasen(tmp_path, monkeypatch, capsys):
    """Kommandot kräver att du äger databasfilen eller är root (användaren 2026-10-12)."""
    db = _db(tmp_path, monkeypatch)
    from diarium.konto_cli import main
    monkeypatch.setattr("os.geteuid", lambda: 4242)
    assert main(["lista"]) == 1
    ut = capsys.readouterr().out
    assert "ägar" in ut and "root" in ut


# --- Webben: hela resan (spec 2, 8, 10, 11) ---------------------------------------------

def _webb(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCAL_LLM_URL", "http://127.0.0.1:9")
    monkeypatch.delenv("DIARIUM_SMTP_HOST", raising=False)
    import os
    import sys
    sys.path.insert(0, os.path.dirname(__file__))
    from seed_demo import seed
    from fastapi.testclient import TestClient
    db = seed(str(tmp_path))
    from diarium.api import app
    return TestClient(app), db


def _ny_anvandare(db, epost="vera@skola.se", roll="BESLUTSFATTARE"):
    from diarium.db import connect
    c = connect(db)
    c.row_factory = sqlite3.Row
    with c:
        cur = c.execute("INSERT INTO anvandare (namn, epost, roll) VALUES ('Vera Väktare', ?, ?)", (epost, roll))
        lank = konto.starta(c, cur.lastrowid, "SYSTEM")
    return c, cur.lastrowid, lank


def _kodsidan(r):
    """Inloggningen stannar vid koden: koden står på sidan när ingen e-postserver finns, ingen session."""
    return r.status_code == 200 and "Koden är" in r.text and "token" not in r.cookies


def test_webb_hela_resan_fran_lank_till_aktivt_konto(tmp_path, monkeypatch):
    client, db = _webb(tmp_path, monkeypatch)
    c, aid, lank = _ny_anvandare(db)
    # GET rör ingenting (e-postprogram provöppnar länkar)
    r = client.get(f"/aktivering/{lank}")
    assert r.status_code == 200 and "<form" in r.text and "<code>" not in r.text      # inget lösenord än
    assert r.headers["cache-control"] == "no-store" and r.headers["referrer-policy"] == "no-referrer"
    assert c.execute("SELECT forbrukad_at FROM aktivering WHERE id = 1 OR anvandare_id = ?", (aid,)).fetchone()[0] is None
    assert c.execute("SELECT losen_hash FROM anvandare WHERE id = ?", (aid,)).fetchone()[0] is None
    # POST = klicket: lösenordet visas en gång
    r = client.post(f"/aktivering/{lank}")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    from bs4 import BeautifulSoup
    losen = BeautifulSoup(r.text, "html.parser").find("code").text
    assert len(losen.split("-")) == 6
    assert client.post(f"/aktivering/{lank}").status_code == 410            # engångs
    for row in c.execute("SELECT * FROM audit_logg"):
        assert losen not in str(row[:]) and lank not in str(row[:])
    # Inloggning med e-post och lösenord. Kontot är inte klart: allt annat skickas till resan.
    assert client.post("/inlogg", data={"epost": "vera@skola.se", "losenord": "fel-ord"},
                       follow_redirects=False).status_code == 401
    r = client.post("/inlogg", data={"epost": "VERA@skola.se", "losenord": losen}, follow_redirects=False)
    # Ändrat medvetet (2026-11-16, användaren: första inloggningen efter aktiveringslänken slipper koden till samma
    # adress, eftersom klicket redan visade att adressen är personens). Kvar är reservadressen.
    assert r.status_code == 303 and r.headers["location"] == "/epost-verifiera"
    assert client.get("/", follow_redirects=False).headers["location"] == "/epost-verifiera"
    assert client.get("/api/idag").status_code == 403                # API:t är också stängt
    h = {"X-CSRF": client.cookies.get("csrf")}
    # Länken kom till inloggningsadressen: den är redan bekräftad, bara reservadressen är kvar (användaren 2026-10-15).
    assert c.execute("SELECT epost_verifierad_at FROM anvandare WHERE id = ?", (aid,)).fetchone()[0]
    sida = client.get("/epost-verifiera").text
    assert "reservadress" in sida and 'name="aterhall_epost"' in sida
    # Steg 2: återställningsadressen måste vara en annan
    assert client.post("/epost-verifiera/skicka", data={"vilken": "ATERHALL", "aterhall_epost": "Vera@Skola.se"},
                       headers=h).status_code == 400
    r = client.post("/epost-verifiera/skicka", data={"vilken": "ATERHALL", "aterhall_epost": "vera@hemma.se"}, headers=h)
    assert c.execute("SELECT aktiverad_at FROM anvandare WHERE id = ?", (aid,)).fetchone()[0] is None
    kod = re.search(r"Koden är <strong>(\d{6})", r.text).group(1)
    r = client.post("/epost-verifiera/kod", data={"vilken": "ATERHALL", "kod": kod}, headers=h, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert c.execute("SELECT aktiverad_at FROM anvandare WHERE id = ?", (aid,)).fetchone()[0]
    assert client.get("/", follow_redirects=False).status_code == 200
    # Nästa inloggning kräver mejlet igen: tvåfaktorn gäller som förut (användaren 2026-10-15).
    client.post("/loggut")
    r = client.post("/inlogg", data={"epost": "vera@skola.se", "losenord": losen}, follow_redirects=False)
    # Ingen e-postserver i provet: koden står på sidan. Inte inloggad.
    assert _kodsidan(r), (r.status_code, r.headers.get("location"))


def test_webb_tio_fel_koder_dodar_koden(tmp_path, monkeypatch):
    client, db = _webb(tmp_path, monkeypatch)
    c, aid, lank = _ny_anvandare(db)
    with c:
        anv = c.execute("SELECT * FROM anvandare WHERE id = ?", (aid,)).fetchone()
        kod = konto.skicka_verifiering(c, anv, "INLOGGNING")
    fel = "000000" if kod != "000000" else "111111"
    for _ in range(konto.MAX_FORSOEK):
        with c:
            assert not konto.prova_kod(c, aid, "INLOGGNING", fel)
    with c:
        assert not konto.prova_kod(c, aid, "INLOGGNING", kod)              # rätt kod, men låst
    assert c.execute("SELECT epost_verifierad_at FROM anvandare WHERE id = ?", (aid,)).fetchone()[0] is None


def test_webb_koden_visas_inte_med_e_postserver(tmp_path, monkeypatch):
    """Med e-postserver bevisar bara mejlet att adressen är din: koden får inte stå på sidan."""
    client, db = _webb(tmp_path, monkeypatch)
    c, aid, lank = _ny_anvandare(db)
    losen = None
    from bs4 import BeautifulSoup
    losen = BeautifulSoup(client.post(f"/aktivering/{lank}").text, "html.parser").find("code").text
    # Ändrat medvetet (2026-11-16, användaren: första inloggningen efter länken slipper koden): genvägen stängs här,
    # så att provet prövar det det ska pröva. Inget påstående är ändrat.
    with c:
        c.execute("UPDATE anvandare SET forsta_inlogg_utan_kod_till = NULL WHERE id = ?", (aid,))
    r = client.post("/inlogg", data={"epost": "vera@skola.se", "losenord": losen})
    client.post("/inlogg/kod", data={"kod": re.search(r"Koden är <strong>(\d{6})", r.text).group(1)})
    skickat = []
    monkeypatch.setenv("DIARIUM_SMTP_HOST", "smtp.example")
    monkeypatch.setattr("diarium.epost.skicka", lambda till, amne, text, **k: skickat.append((till, text)))
    r = client.post("/epost-verifiera/skicka", data={"vilken": "INLOGGNING"}, headers={"X-CSRF": client.cookies.get("csrf")})
    assert r.status_code == 200 and "Koden är:" not in r.text
    assert skickat and skickat[0][0] == "vera@skola.se"
    assert losen not in skickat[0][1] and "/aktivering/" in skickat[0][1]


def test_lank_ar_bara_https():
    with pytest.raises(ValueError):
        konto.lank_url("x", "http://diarium.skola.se")
    assert konto.lank_url("x", "https://diarium.skola.se/").startswith("https://diarium.skola.se/aktivering/")


def test_glomt_svarar_lika_och_ror_inte_administratorer(tmp_path, monkeypatch):
    client, db = _webb(tmp_path, monkeypatch)
    c, aid, _ = _ny_anvandare(db, "adam@skola.se", "ADMIN")
    fore = c.execute("SELECT COUNT(*) FROM aktivering").fetchone()[0]
    a = client.post("/glomt", data={"epost": "adam@skola.se"}).text
    b = client.post("/glomt", data={"epost": "finns.inte@skola.se"}).text
    assert a == b and c.execute("SELECT COUNT(*) FROM aktivering").fetchone()[0] == fore


def test_admin_aterhallning_behaller_raden_och_nekar_for_administratorer(tmp_path, monkeypatch):
    client, db = _webb(tmp_path, monkeypatch)
    from test_ui_flows import logga_in
    c, aid, _ = _ny_anvandare(db)
    _, admin_id, _ = _ny_anvandare(db, "adam@skola.se", "ADMIN")
    logga_in(client, "SYSADMIN")
    h = {"X-CSRF": client.cookies.get("csrf")}
    assert client.post(f"/api/anvandare/{aid}/aterhallning", headers=h).status_code == 409   # ingen e-postserver
    monkeypatch.setenv("DIARIUM_SMTP_HOST", "smtp.example")
    skickat = []
    monkeypatch.setattr("diarium.epost.skicka", lambda till, amne, text, **k: skickat.append(text))
    assert client.post(f"/api/anvandare/{admin_id}/aterhallning", headers=h).status_code == 403
    with c:
        c.execute("UPDATE anvandare SET aktiverad_at = '2027-01-01T00:00:00Z', losen_hash = 'x' WHERE id = ?", (aid,))
    r = client.post(f"/api/anvandare/{aid}/aterhallning", headers=h)
    assert r.status_code == 200, r.text
    anv = c.execute("SELECT * FROM anvandare WHERE id = ?", (aid,)).fetchone()
    assert anv["roll"] == "BESLUTSFATTARE" and anv["losen_hash"] is None and anv["aktiverad_at"] is None
    assert len(skickat) == 1 and "/aktivering/" in skickat[0]
    rad = c.execute("SELECT * FROM audit_logg WHERE atgard = 'ATERSTALLNING_START' ORDER BY id DESC").fetchone()
    assert rad is not None


def test_webben_lagger_till_en_person_med_e_post_och_lank(tmp_path, monkeypatch):
    """Lägg till användare: namn, e-post och roll. Länken går i mejlet, admin ser den aldrig (spec 8, 11)."""
    client, db = _webb(tmp_path, monkeypatch)
    from test_ui_flows import logga_in
    logga_in(client, "SYSADMIN")
    h = {"X-CSRF": client.cookies.get("csrf")}
    data = {"namn": "Vera Väktare", "epost": "Vera@Skola.se", "roll": "BESLUTSFATTARE"}
    assert client.post("/api/anvandare", data=data, headers=h).status_code == 409        # ingen e-postserver
    monkeypatch.setenv("DIARIUM_SMTP_HOST", "smtp.example")
    skickat = []
    monkeypatch.setattr("diarium.epost.skicka", lambda till, amne, text, **k: skickat.append((till, text)))
    r = client.post("/api/anvandare", data=data, headers=h)
    assert r.status_code < 300, r.text
    assert "/aktivering/" not in r.text
    assert len(skickat) == 1 and skickat[0][0] == "vera@skola.se" and "/aktivering/" in skickat[0][1]
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    anv = c.execute("SELECT * FROM anvandare WHERE epost = 'vera@skola.se'").fetchone()
    assert anv["roll"] == "BESLUTSFATTARE" and anv["losen_hash"] is None and anv["token_hash"] is None
    assert client.post("/api/anvandare", data=data, headers=h).status_code == 409        # samma adress igen
    sida = client.get("/installningar").text
    assert 'id="ny-kod"' not in sida and 'id="ny-epost"' in sida
    # Systemadminen får lägga till registratorer och fler systemadminer (användaren 2026-10-15).
    assert '<option value="ADMIN"' in sida and '<option value="SYSADMIN"' in sida
    for roll, adr in (("ADMIN", "rut@skola.se"), ("SYSADMIN", "sven@skola.se")):
        r = client.post("/api/anvandare", data={"namn": adr, "epost": adr, "roll": roll}, headers=h)
        assert r.status_code < 300, r.text
        assert c.execute("SELECT roll FROM anvandare WHERE epost = ?", (adr,)).fetchone()[0] == roll
    assert [t for t, _ in skickat[-2:]] == ["rut@skola.se", "sven@skola.se"]


def test_bara_systemadminen_lagger_till_anvandare(tmp_path, monkeypatch):
    """En registrator får inte lägga till någon, och allra minst en systemadmin."""
    client, db = _webb(tmp_path, monkeypatch)
    from test_ui_flows import logga_in
    logga_in(client, "ADMIN")
    monkeypatch.setenv("DIARIUM_SMTP_HOST", "smtp.example")
    monkeypatch.setattr("diarium.epost.skicka", lambda *a, **k: None)
    r = client.post("/api/anvandare", data={"namn": "X", "epost": "x@skola.se", "roll": "SYSADMIN"},
                    headers={"X-CSRF": client.cookies.get("csrf")})
    assert r.status_code == 403


def test_ta_bort_konto_helt_och_registrera_igen(tmp_path, monkeypatch):
    """Ta bort konto: adressen blir fri, händelsen står i loggen. Den som finns i loggen blir kvar som borttagen."""
    client, db = _webb(tmp_path, monkeypatch)
    from test_ui_flows import logga_in
    c, aid, _ = _ny_anvandare(db)                                   # har aldrig gjort något
    logga_in(client, "SYSADMIN")
    h = {"X-CSRF": client.cookies.get("csrf")}
    assert client.post(f"/api/anvandare/{aid}/ta-bort", headers=h).status_code < 300
    assert c.execute("SELECT COUNT(*) FROM anvandare WHERE id = ?", (aid,)).fetchone()[0] == 0
    assert c.execute("SELECT COUNT(*) FROM aktivering WHERE anvandare_id = ?", (aid,)).fetchone()[0] == 0
    rad = c.execute("SELECT * FROM audit_logg WHERE atgard = 'DELETE' AND tabell = 'anvandare' ORDER BY id DESC").fetchone()
    assert rad is not None and rad["rad_id"] == str(aid) and "vera@skola.se" in rad["fore"]
    c2, aid2, _ = _ny_anvandare(db)                                 # samma adress går att registrera igen
    assert aid2 != aid
    # Den som har gjort något finns i loggen: raden blir kvar, utan e-post och utan inloggning.
    from diarium.db import logg
    with c:
        logg(c, "ANVANDARE", "INLOGG", "anvandare", aid2, aktor_id=str(aid2))
    assert client.post(f"/api/anvandare/{aid2}/ta-bort", headers=h).status_code < 300
    anv = c.execute("SELECT * FROM anvandare WHERE id = ?", (aid2,)).fetchone()
    assert anv["aktiv"] == 0 and anv["epost"] is None and anv["losen_hash"] is None and "(borttagen)" in anv["namn"]
    _ny_anvandare(db)                                               # och adressen är fri
    sjalv = c.execute("SELECT id FROM anvandare WHERE roll = 'SYSADMIN'").fetchone()[0]
    assert client.post(f"/api/anvandare/{sjalv}/ta-bort", headers=h).status_code == 400


def test_glomt_skickar_bara_en_lank_och_nollstaller_inget(tmp_path, monkeypatch):
    """Glömt lösenordet får inte låsa ute någon: inget ändras förrän länken används (användaren 2026-10-15).
    Länken går till inloggningsadressen och till den bekräftade reservadressen."""
    client, db = _webb(tmp_path, monkeypatch)
    c, aid, lank = _ny_anvandare(db)
    with c:
        konto.visa_losenord(c, konto.hitta_lank(c, lank))
        c.execute("UPDATE anvandare SET aterhall_epost = 'vera@hemma.se', aterhall_verifierad_at = '2027-01-01T00:00:00Z',"
                  " aktiverad_at = '2027-01-01T00:00:00Z' WHERE id = ?", (aid,))
        c.execute("INSERT INTO session (id_hash, anvandare_id, skapad_at, senast_at) VALUES ('s', ?, "
                  "'2027-01-01T00:00:00Z', '2027-01-01T00:00:00Z')", (aid,))
    fore = c.execute("SELECT losen_hash, aktiverad_at FROM anvandare WHERE id = ?", (aid,)).fetchone()
    monkeypatch.setenv("DIARIUM_SMTP_HOST", "smtp.example")
    skickat = []
    monkeypatch.setattr("diarium.epost.skicka", lambda till, amne, text, **k: skickat.append((till, amne, text)))
    assert client.post("/glomt", data={"epost": "vera@skola.se"}).status_code == 200
    assert sorted(t for t, _, _ in skickat) == ["vera@hemma.se", "vera@skola.se"]
    assert tuple(c.execute("SELECT losen_hash, aktiverad_at FROM anvandare WHERE id = ?", (aid,)).fetchone()) == tuple(fore)
    assert c.execute("SELECT COUNT(*) FROM session WHERE anvandare_id = ?", (aid,)).fetchone()[0] == 1
    ny = re.search(r"/aktivering/(\S+)", skickat[0][2]).group(1)
    assert "lösenord" in skickat[0][1].lower() and "Hälsningar" in skickat[0][2]
    r = client.post(f"/aktivering/{ny}")                                      # först nu byts lösenordet
    assert r.status_code == 200 and "<code>" in r.text
    assert c.execute("SELECT losen_hash FROM anvandare WHERE id = ?", (aid,)).fetchone()[0] != fore[0]
    assert c.execute("SELECT COUNT(*) FROM session WHERE anvandare_id = ?", (aid,)).fetchone()[0] == 0
    assert c.execute("SELECT aktiverad_at FROM anvandare WHERE id = ?", (aid,)).fetchone()[0]   # kontot är fortfarande klart


def test_tvafaktor_varje_inloggning_kraver_mejlet(tmp_path, monkeypatch):
    """Rätt lösenord räcker inte. Ett mejl med kod och länk går till inloggningsadressen, och först koden eller
    länken – i samma webbläsare – loggar in (IMY:s rekommendation, användaren 2026-10-15)."""
    from fastapi.testclient import TestClient
    client, db = _webb(tmp_path, monkeypatch)
    c, aid, lank = _ny_anvandare(db)
    with c:
        losen = konto.visa_losenord(c, konto.hitta_lank(c, lank))
    monkeypatch.setenv("DIARIUM_SMTP_HOST", "smtp.example")
    skickat = []
    monkeypatch.setattr("diarium.epost.skicka", lambda till, amne, text, **k: skickat.append((till, amne, text)))
    # Ändrat medvetet (2026-11-16): genvägen förbi koden stängs här, så att provet prövar tvåfaktorn som förut.
    with c:
        c.execute("UPDATE anvandare SET forsta_inlogg_utan_kod_till = NULL WHERE id = ?", (aid,))
    r = client.post("/inlogg", data={"epost": "vera@skola.se", "losenord": losen}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/inlogg/kod" and "token" not in r.cookies
    # Länken öppnas från Gmail, ett annat webbställe: kakan måste vara lax, annars blir det en inloggningsloop.
    kaka = next(h for h in r.headers.get_list("set-cookie") if h.startswith("inlogg2="))
    assert "samesite=lax" in kaka.lower() and "httponly" in kaka.lower()
    assert len(skickat) == 1 and skickat[0][0] == "vera@skola.se"
    kod = re.search(r"kod är: (\d{6})", skickat[0][2]).group(1)
    assert kod in skickat[0][1] and losen not in skickat[0][2]
    sida = client.get("/inlogg/kod").text
    assert 'name="kod"' in sida and kod not in sida                      # koden står bara i mejlet
    assert client.post("/inlogg/kod", data={"kod": "000000" if kod != "000000" else "111111"},
                       follow_redirects=False).status_code == 401
    r = client.post("/inlogg/kod", data={"kod": kod}, follow_redirects=False)
    assert r.status_code == 303 and r.cookies.get("token")
    assert client.post("/inlogg/kod", data={"kod": kod}, follow_redirects=False).status_code == 410   # engångs
    for row in c.execute("SELECT * FROM audit_logg"):
        assert kod not in str(row[:]) and losen not in str(row[:])
    # Länken: bara i webbläsaren där lösenordet skrevs.
    client.cookies.clear()
    client.post("/inlogg", data={"epost": "vera@skola.se", "losenord": losen}, follow_redirects=False)
    varde = re.search(r"/inlogg/lank/(\S+)", skickat[-1][2]).group(1)
    from diarium.api import app
    annan = TestClient(app)
    assert annan.get(f"/inlogg/lank/{varde}").status_code == 200                       # GET gör ingenting
    r = annan.post(f"/inlogg/lank/{varde}", follow_redirects=False)
    assert r.status_code == 410 and "token" not in r.cookies                           # annan webbläsare: nej
    r = client.post(f"/inlogg/lank/{varde}", follow_redirects=False)
    assert r.status_code == 303 and r.cookies.get("token")


def test_mejlet_som_inte_gar_ger_besked_och_lasser_inte_databasen(tmp_path, monkeypatch):
    """Mejlet skickas efter transaktionen, i en tråd. Går det inte får personen veta det (användaren 2026-10-15)."""
    client, db = _webb(tmp_path, monkeypatch)
    c, aid, lank = _ny_anvandare(db)
    with c:
        losen = konto.visa_losenord(c, konto.hitta_lank(c, lank))
    monkeypatch.setenv("DIARIUM_SMTP_HOST", "smtp.example")
    las = []

    def trasig(till, amne, text, **k):
        # Under sändningen ska databasen gå att skriva till: transaktionen är redan klar.
        k = sqlite3.connect(db, timeout=0.1)
        k.execute("BEGIN IMMEDIATE"); k.rollback(); k.close()
        las.append(True)
        raise OSError("ingen förbindelse")
    monkeypatch.setattr("diarium.epost.skicka", trasig)
    # Genvägen förbi koden stängs, så att provet prövar det det ska pröva: mejlet som inte går iväg.
    with c:
        c.execute("UPDATE anvandare SET forsta_inlogg_utan_kod_till = NULL WHERE id = ?", (aid,))
    r = client.post("/inlogg", data={"epost": "vera@skola.se", "losenord": losen}, follow_redirects=False)
    assert r.status_code == 502 and "kunde inte skickas" in r.text and las


def test_demoknappen_loggar_inte_in_riktiga_konton(tmp_path, monkeypatch):
    """I demon finns knappar för snabbinloggning. Ett konto med e-post får ingen knapp och ingen genväg."""
    client, db = _webb(tmp_path, monkeypatch)
    monkeypatch.setenv("DIARIUM_DEMO", "1")
    c, aid, _ = _ny_anvandare(db)
    assert "Vera" not in client.get("/inlogg").text
    assert client.post("/inlogg/demo", data={"anvandare_id": str(aid)}, follow_redirects=False).status_code == 400

def test_forsta_inloggningen_efter_lanken_hoppar_over_koden(tmp_path, monkeypatch):
    """Användaren 2026-11-16 (A): den som just har klickat på länken i mejlet har visat att adressen är hens.
    Första inloggningen behöver därför ingen kod till samma adress. Bara en gång, bara i 30 minuter."""
    client, db = _webb(tmp_path, monkeypatch)
    c, aid, lank = _ny_anvandare(db)
    losen = BeautifulSoup(client.post(f"/aktivering/{lank}").text, "html.parser").find("code").text
    r = client.post("/inlogg", data={"epost": "vera@skola.se", "losenord": losen}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/epost-verifiera", r.text[:200]
    assert client.get("/epost-verifiera").status_code == 200
    # Sesionen finns: personen är inloggad, och möts av reservadressen.
    assert client.cookies.get("token")
    rader = [r[0] for r in c.execute("SELECT atgard FROM audit_logg")]
    assert "INLOGG_UTAN_KOD" in rader


def test_koden_hoppas_bara_over_en_gang(tmp_path, monkeypatch):
    client, db = _webb(tmp_path, monkeypatch)
    c, aid, lank = _ny_anvandare(db)
    losen = BeautifulSoup(client.post(f"/aktivering/{lank}").text, "html.parser").find("code").text
    assert client.post("/inlogg", data={"epost": "vera@skola.se", "losenord": losen},
                       follow_redirects=False).status_code == 303
    client.post("/loggut")
    # Andra inloggningen: koden krävs igen (kakan/token är borta och flaggan förbrukad).
    r = client.post("/inlogg", data={"epost": "vera@skola.se", "losenord": losen}, follow_redirects=False)
    assert _kodsidan(r), (r.status_code, r.headers.get("location"))
    assert c.execute("SELECT forsta_inlogg_utan_kod_till FROM anvandare WHERE id = ?", (aid,)).fetchone()[0] is None


def test_flaggan_galler_inte_efter_trettio_minuter(tmp_path, monkeypatch):
    client, db = _webb(tmp_path, monkeypatch)
    c, aid, lank = _ny_anvandare(db)
    losen = BeautifulSoup(client.post(f"/aktivering/{lank}").text, "html.parser").find("code").text
    with c:
        c.execute("UPDATE anvandare SET forsta_inlogg_utan_kod_till = '2020-01-01T00:00:00+00:00' WHERE id = ?", (aid,))
    r = client.post("/inlogg", data={"epost": "vera@skola.se", "losenord": losen}, follow_redirects=False)
    assert _kodsidan(r), (r.status_code, r.headers.get("location"))


def test_en_aterstallningslank_ger_inte_hopp_over_koden(tmp_path, monkeypatch):
    """Bara ett konto som inte är klart än. En återställningslänk till ett färdigt konto ger ingen genväg."""
    client, db = _webb(tmp_path, monkeypatch)
    c, aid, lank = _ny_anvandare(db)
    with c:
        c.execute("UPDATE anvandare SET epost_verifierad_at = '2026-01-01', aterhall_epost = 'vera@hemma.se',"
                  " aterhall_verifierad_at = '2026-01-01', aktiverad_at = '2026-01-01' WHERE id = ?", (aid,))
    from diarium import konto as k
    with c:
        ny = k.glomt_lank(c, aid)   # personen har glömt lösenordet: kontot är redan klart
    losen = BeautifulSoup(client.post(f"/aktivering/{ny}").text, "html.parser").find("code").text
    assert c.execute("SELECT forsta_inlogg_utan_kod_till FROM anvandare WHERE id = ?", (aid,)).fetchone()[0] is None
    r = client.post("/inlogg", data={"epost": "vera@skola.se", "losenord": losen}, follow_redirects=False)
    assert _kodsidan(r), (r.status_code, r.headers.get("location"))


def test_fel_losenord_forbrukar_inte_genvagen(tmp_path, monkeypatch):
    client, db = _webb(tmp_path, monkeypatch)
    c, aid, lank = _ny_anvandare(db)
    losen = BeautifulSoup(client.post(f"/aktivering/{lank}").text, "html.parser").find("code").text
    assert client.post("/inlogg", data={"epost": "vera@skola.se", "losenord": "fel-fel-fel"},
                       follow_redirects=False).status_code == 401
    r = client.post("/inlogg", data={"epost": "vera@skola.se", "losenord": losen}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/epost-verifiera"



# --- Granskningen 2026-11-18: gamla länkar och genvägen förbi koden -------------------------------------------


def test_aterstallning_gor_gamla_lankar_ogiltiga(tmp_path, monkeypatch):
    """Granskningen 2026-11-18 (F1): en glömt-länk går också till reservadressen. Efter "Återställ konto" fick den
    som hade en sådan gammal länk ett lösenord och en inloggning utan kod, och kunde sedan sätta en egen
    reservadress. Återställningen ska göra alla gamla länkar ogiltiga."""
    from test_ui_flows import logga_in
    client, db = _webb(tmp_path, monkeypatch)
    c, aid, lank = _ny_anvandare(db)
    # Ett färdigt konto med bekräftad reservadress (samma läge som efter hela resan i provet ovan).
    with c:
        c.execute("UPDATE anvandare SET epost_verifierad_at = '2026-01-01T00:00:00Z', aterhall_epost = 'vera@hemma.se',"
                  " aterhall_verifierad_at = '2026-01-01T00:00:00Z', aktiverad_at = '2026-01-01T00:00:00Z',"
                  " losen_hash = 'x' WHERE id = ?", (aid,))
    monkeypatch.setenv("DIARIUM_SMTP_HOST", "smtp.example")
    skickat = []
    monkeypatch.setattr("diarium.epost.skicka", lambda till, amne, text, **k: skickat.append((till, text)))
    client.post("/glomt", data={"epost": "vera@skola.se"})
    till_reserv = [t for a, t in skickat if a == "vera@hemma.se"]
    assert till_reserv, "glömt-länken går också till reservadressen"
    gammal = re.search(r"/aktivering/(\S+)", till_reserv[0]).group(1)
    logga_in(client, "SYSADMIN")
    r = client.post(f"/api/anvandare/{aid}/aterhallning", headers={"X-CSRF": client.cookies.get("csrf")})
    assert r.status_code == 200, r.text
    ny = re.search(r"/aktivering/(\S+)", skickat[-1][1]).group(1)
    client.cookies.clear()
    r = client.post(f"/aktivering/{gammal}")
    assert r.status_code == 410 and BeautifulSoup(r.text, "html.parser").find("code") is None
    assert c.execute("SELECT forsta_inlogg_utan_kod_till FROM anvandare WHERE id = ?", (aid,)).fetchone()[0] is None
    # Den nya länken från återställningen fungerar, och ger den avsedda genvägen (plan: konto_spec).
    losen = BeautifulSoup(client.post(f"/aktivering/{ny}").text, "html.parser").find("code").text
    monkeypatch.delenv("DIARIUM_SMTP_HOST")
    r = client.post("/inlogg", data={"epost": "vera@skola.se", "losenord": losen}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/epost-verifiera"


def test_bara_en_lank_ger_ett_losenord(tmp_path, monkeypatch):
    """Granskningen 2026-11-18 (F3): när en länk har gett ett nytt lösenord gäller inte kontots andra öppna länkar.
    Annars ger varje länk en ny genväg förbi koden."""
    client, db = _webb(tmp_path, monkeypatch)
    c, aid, lank = _ny_anvandare(db)
    with c:
        andra = konto.glomt_lank(c, aid)           # samma funktion som POST /glomt
    assert BeautifulSoup(client.post(f"/aktivering/{lank}").text, "html.parser").find("code")
    r = client.post(f"/aktivering/{andra}")
    assert r.status_code == 410 and BeautifulSoup(r.text, "html.parser").find("code") is None


def test_avstangning_tar_bort_genvagen(tmp_path, monkeypatch):
    """Granskningen 2026-11-18 (F4): stängs kontot av och aktiveras igen inom 30 minuter krävs koden."""
    from test_ui_flows import logga_in
    client, db = _webb(tmp_path, monkeypatch)
    c, aid, lank = _ny_anvandare(db)
    losen = BeautifulSoup(client.post(f"/aktivering/{lank}").text, "html.parser").find("code").text
    logga_in(client, "SYSADMIN")
    h = {"X-CSRF": client.cookies.get("csrf")}
    assert client.post(f"/api/anvandare/{aid}/inaktivera", headers=h).status_code == 200
    assert client.post(f"/api/anvandare/{aid}/aktivera", headers=h).status_code == 200
    client.cookies.clear()
    r = client.post("/inlogg", data={"epost": "vera@skola.se", "losenord": losen}, follow_redirects=False)
    assert _kodsidan(r), (r.status_code, r.headers.get("location"))


def test_genvagen_galler_i_trettio_minuter(tmp_path, monkeypatch):
    """Granskningen 2026-11-18 (F8): fönstret är 30 minuter, inte längre."""
    from datetime import timedelta
    client, db = _webb(tmp_path, monkeypatch)
    c, aid, lank = _ny_anvandare(db)
    fore = konto.nu()
    client.post(f"/aktivering/{lank}")
    till = c.execute("SELECT forsta_inlogg_utan_kod_till FROM anvandare WHERE id = ?", (aid,)).fetchone()[0]
    assert konto.st_format(fore + timedelta(minutes=29)) <= till <= konto.st_format(konto.nu() + timedelta(minutes=30))
    kaka = client.cookies.get("forsta_inlogg")
    assert kaka
    assert konto.ta_forsta_inlogg(c, aid, kaka, nu_=fore + timedelta(minutes=31)) is False
    assert konto.ta_forsta_inlogg(c, aid, "fel-kaka", nu_=fore + timedelta(minutes=29)) is False
    assert konto.ta_forsta_inlogg(c, aid, kaka, nu_=fore + timedelta(minutes=29)) is True
    assert konto.ta_forsta_inlogg(c, aid, kaka, nu_=fore + timedelta(minutes=29)) is False     # en gång


def test_genvagen_galler_bara_i_webblasaren_som_klickade(tmp_path, monkeypatch):
    """Användaren 2026-11-18: den som ser lösenordet på skärmen och loggar in från en annan dator får koden som vanligt.
    Bara webbläsaren som klickade på länken slipper koden (kakan forsta_inlogg)."""
    from fastapi.testclient import TestClient
    from diarium.api import app
    client, db = _webb(tmp_path, monkeypatch)
    c, aid, lank = _ny_anvandare(db)
    r = client.post(f"/aktivering/{lank}")
    losen = BeautifulSoup(r.text, "html.parser").find("code").text
    kaka = next(h for h in r.headers.get_list("set-cookie") if h.startswith("forsta_inlogg="))
    assert "httponly" in kaka.lower() and "path=/inlogg" in kaka.lower() and "samesite=lax" in kaka.lower()
    assert client.cookies.get("forsta_inlogg") not in str(c.execute("SELECT * FROM anvandare WHERE id = ?", (aid,)).fetchone()[:])
    annan = TestClient(app)
    r = annan.post("/inlogg", data={"epost": "vera@skola.se", "losenord": losen}, follow_redirects=False)
    assert _kodsidan(r), (r.status_code, r.headers.get("location"))
    # Samma webbläsare som klickade: genvägen gäller fortfarande (den andra datorns försök förbrukade den inte).
    r = client.post("/inlogg", data={"epost": "vera@skola.se", "losenord": losen}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/epost-verifiera"
