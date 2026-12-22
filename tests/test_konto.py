"""Gate: svensk ordlista, generation av lösenord, CLI diarium-konto, hela aktiveringsresan, 2FA och granskningen 2026-11-18."""
import math
import os
import re
import sqlite3
import sys
from datetime import timedelta

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from diarium import konto

FIL = "src/diarium/content/ordlista.txt"
NAMN = ["charlie", "david", "george", "michael", "peter", "james", "sarah", "thomas",
        "jimmy", "harry", "paris", "london", "jesus", "johnny", "steve", "henry"]
SKAM = ["jävla", "jävlar", "helvete", "fan", "satan", "knulla", "käft", "hallå", "hej"]


def _avstand(a, b):
    if abs(len(a) - len(b)) > 1 or a == b:
        return False
    if len(a) == len(b):
        return sum(1 for x, y in zip(a, b) if x != y) == 1
    s, l = sorted((a, b), key=len)
    i = 0
    while i < len(s) and s[i] == l[i]:
        i += 1
    return s[i:] == l[i + 1:]


def test_ordlista_slump_scrypt_lank_kod_och_https():
    """Svensk ordlista, 6 ord med secrets, saltat scrypt (inkl. SCRYPT_N_PRODUKTION=2**15), gränser och bara https."""
    ord_ = [l for l in open(FIL, encoding="utf-8").read().split() if l]
    assert len(ord_) >= 900 and ord_ == sorted(ord_) and len(set(ord_)) == len(ord_)
    for w in ord_:
        assert re.fullmatch(r"[a-zåäö]{5,}", w), w
        assert w not in NAMN and w not in SKAM, w
    assert not [(a, b) for i, a in enumerate(ord_) for b in ord_[i + 1:] if _avstand(a, b)]

    k_ord = konto.ordlista()
    assert len(k_ord) >= 900 and 6 * math.log2(len(k_ord)) > 59
    w1, w2 = konto.slumpa_losenord(), konto.slumpa_losenord()
    assert len(w1.split("-")) == konto.ANTAL_ORD == 6 and all(val in k_ord for val in w1.split("-"))
    assert w1 != w2 and set(w2) <= set("".join(k_ord) + "-")
    assert "import secrets" in open("src/diarium/konto.py", encoding="utf-8").read()

    assert konto.SCRYPT_N_PRODUKTION == 2**15
    gammal_n = konto.SCRYPT_N
    try:
        konto.SCRYPT_N = konto.SCRYPT_N_PRODUKTION
        h1 = konto.losen_hash(w1)
    finally:
        konto.SCRYPT_N = gammal_n
    h2 = konto.losen_hash(w1)
    assert h1 != h2 and f"scrypt${2**15}$" in h1 and w1 not in h1
    assert konto.stammer_losenord(w1, h1) and not konto.stammer_losenord(w1 + "x", h1) and not konto.stammer_losenord("", h1)
    assert "scrypt$" in h1 and "bcrypt" not in h1 and "argon" not in h1

    assert (konto.LANK_TIMMAR, konto.KOD_MINUTER, konto.MAX_FORSOEK, konto.MAX_PER_DAG) == (24, 30, 10, 10)
    lank, kod = konto.ny_lank(), konto.ny_kod()
    assert re.fullmatch(r"[A-Za-z0-9_-]{20,}", lank) and re.fullmatch(r"[0-9]{6}", kod)
    assert konto.varde_hash(kod) == konto.varde_hash(kod) and kod not in konto.varde_hash(kod)
    with pytest.raises(ValueError):
        konto.lank_url("x", "http://diarium.skola.se")
    assert konto.lank_url("x", "https://diarium.skola.se/").startswith("https://diarium.skola.se/aktivering/")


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


def test_konto_cli_skapa_aterstall_och_sparrar(tmp_path, monkeypatch, capsys):
    """CLI diarium-konto: skapa/återställ samma rad utan lösenord, inga genvägskommandon och ägarspärr."""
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
    with c:
        c.execute("UPDATE anvandare SET losen_hash = ?, aktiverad_at = '2027-01-01T00:00:00Z' WHERE id = 1",
                  (konto.losen_hash("gammalt-ord"),))
        c.execute("INSERT INTO session (id_hash, anvandare_id, skapad_at, senast_at) VALUES ('x', 1, '2027-01-01T00:00:00Z', '2027-01-01T00:00:00Z')")
    assert main(["skapa", "Rita@Skola.se"]) == 0
    lank2 = _cli_lank(capsys.readouterr().out)
    assert c.execute("SELECT COUNT(*) FROM anvandare").fetchone()[0] == 1
    anv = c.execute("SELECT * FROM anvandare").fetchone()
    assert (anv["id"], anv["roll"], anv["namn"], anv["losen_hash"], anv["aktiverad_at"]) == (1, "ADMIN", "Rita Registrator", None, None)
    assert c.execute("SELECT COUNT(*) FROM session").fetchone()[0] == 0 and lank2 != lank1
    for row in c.execute("SELECT * FROM audit_logg"):
        assert lank1 not in str(row[:]) and lank2 not in str(row[:])
    c.close()

    for val in ("losenord", "verifiera-epost"):
        with pytest.raises(SystemExit):
            main([val, "a@skola.se"])
    monkeypatch.setattr("os.geteuid", lambda: 4242)
    assert main(["lista"]) == 1
    ut_e = capsys.readouterr().out
    assert "ägar" in ut_e and "root" in ut_e


_SEEDMALL = [None]


@pytest.fixture(autouse=True)
def _spara_seedmall(seedmall):
    _SEEDMALL[0] = seedmall


def _webb(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCAL_LLM_URL", "http://127.0.0.1:9")
    monkeypatch.delenv("DIARIUM_SMTP_HOST", raising=False)
    # Koden visas i sidan bara i demon utan e-postserver (säkerhetsgranskningen pass 03); testerna läser den där.
    monkeypatch.setenv("DIARIUM_DEMO", "1")
    monkeypatch.setenv("DIARIUM_DEMO_SYSADMIN", "1")  # demo på den egna datorn
    sys.path.insert(0, os.path.dirname(__file__))
    from seed_demo import seed, seed_kopia
    db = seed_kopia(str(tmp_path), _SEEDMALL[0]) if _SEEDMALL[0] else seed(str(tmp_path))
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
    return r.status_code == 200 and "Koden är" in r.text and "token" not in r.cookies


def test_webb_hela_resan_tio_fel_koder_smtp_och_demoknapp(tmp_path, monkeypatch):
    """Hela resan länk -> lösenord -> reservadress -> 2FA, tio fel koder låser, SMTP döljer koden och demoknapp spärrad."""
    client, db = _webb(tmp_path, monkeypatch)
    c, aid, lank = _ny_anvandare(db)

    # 1. GET rör inget; POST visar lösenord en gång; första inloggningen hoppar koden och går till reservadress.
    r = client.get(f"/aktivering/{lank}")
    assert r.status_code == 200 and "<form" in r.text and "<code>" not in r.text
    assert r.headers["cache-control"] == "no-store" and r.headers["referrer-policy"] == "no-referrer"
    assert c.execute("SELECT forbrukad_at FROM aktivering WHERE anvandare_id = ?", (aid,)).fetchone()[0] is None
    assert c.execute("SELECT losen_hash FROM anvandare WHERE id = ?", (aid,)).fetchone()[0] is None

    r = client.post(f"/aktivering/{lank}")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    losen = BeautifulSoup(r.text, "html.parser").find("code").text
    assert len(losen.split("-")) == 6
    assert client.post(f"/aktivering/{lank}").status_code == 410
    for row in c.execute("SELECT * FROM audit_logg"):
        assert losen not in str(row[:]) and lank not in str(row[:])

    assert client.post("/inlogg", data={"epost": "vera@skola.se", "losenord": "fel-ord"}, follow_redirects=False).status_code == 401
    r = client.post("/inlogg", data={"epost": "VERA@skola.se", "losenord": losen}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/epost-verifiera"
    assert client.get("/", follow_redirects=False).headers["location"] == "/epost-verifiera"
    assert client.get("/api/idag").status_code == 403
    h = {"X-CSRF": client.cookies.get("csrf")}
    assert c.execute("SELECT epost_verifierad_at FROM anvandare WHERE id = ?", (aid,)).fetchone()[0]
    sida = client.get("/epost-verifiera").text
    assert "reservadress" in sida and 'name="aterhall_epost"' in sida
    assert client.post("/epost-verifiera/skicka", data={"vilken": "ATERHALL", "aterhall_epost": "Vera@Skola.se"}, headers=h).status_code == 400
    r = client.post("/epost-verifiera/skicka", data={"vilken": "ATERHALL", "aterhall_epost": "vera@hemma.se"}, headers=h)
    assert c.execute("SELECT aktiverad_at FROM anvandare WHERE id = ?", (aid,)).fetchone()[0] is None
    kod = re.search(r"Koden är <strong>(\d{6})", r.text).group(1)
    r = client.post("/epost-verifiera/kod", data={"vilken": "ATERHALL", "kod": kod}, headers=h, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/" and c.execute("SELECT aktiverad_at FROM anvandare WHERE id = ?", (aid,)).fetchone()[0]
    assert client.get("/", follow_redirects=False).status_code == 200

    # Nästa inloggning kräver kod; demoknapp loggar inte in konto med e-post.
    client.post("/loggut")
    assert _kodsidan(client.post("/inlogg", data={"epost": "vera@skola.se", "losenord": losen}, follow_redirects=False))
    monkeypatch.setenv("DIARIUM_DEMO", "1")
    monkeypatch.setenv("DIARIUM_DEMO_SYSADMIN", "1")  # demo på den egna datorn
    assert "Vera" not in client.get("/inlogg").text
    assert client.post("/inlogg/demo", data={"anvandare_id": str(aid)}, follow_redirects=False).status_code == 400

    # 2. Tio fel koder dödar koden (på nytt konto).
    _, aid2, lank2 = _ny_anvandare(db, "vera2@skola.se")
    with c:
        kod2 = konto.skicka_verifiering(c, c.execute("SELECT * FROM anvandare WHERE id = ?", (aid2,)).fetchone(), "INLOGGNING")
    fel = "000000" if kod2 != "000000" else "111111"
    for _ in range(konto.MAX_FORSOEK):
        with c:
            assert not konto.prova_kod(c, aid2, "INLOGGNING", fel)
    with c:
        assert not konto.prova_kod(c, aid2, "INLOGGNING", kod2)
    assert c.execute("SELECT epost_verifierad_at FROM anvandare WHERE id = ?", (aid2,)).fetchone()[0] is None

    # 3. Med e-postserver visas inte koden på sidan.
    client.cookies.clear()
    losen2 = BeautifulSoup(client.post(f"/aktivering/{lank2}").text, "html.parser").find("code").text
    with c:
        c.execute("UPDATE anvandare SET forsta_inlogg_utan_kod_till = NULL WHERE id = ?", (aid2,))
    r_in = client.post("/inlogg", data={"epost": "vera2@skola.se", "losenord": losen2})
    client.post("/inlogg/kod", data={"kod": re.search(r"Koden är <strong>(\d{6})", r_in.text).group(1)})
    skickat = []
    monkeypatch.setenv("DIARIUM_SMTP_HOST", "smtp.example")
    monkeypatch.setattr("diarium.epost.skicka", lambda till, amne, text, **k: skickat.append((till, text)))
    r_sk = client.post("/epost-verifiera/skicka", data={"vilken": "INLOGGNING"}, headers={"X-CSRF": client.cookies.get("csrf")})
    assert r_sk.status_code == 200 and "Koden är:" not in r_sk.text
    assert skickat and skickat[0][0] == "vera2@skola.se" and losen2 not in skickat[0][1] and "/aktivering/" in skickat[0][1]
    c.close()


def test_glomt_och_admin_hantering_av_anvandare(tmp_path, monkeypatch):
    """Glömt svarar lika och nollställer inget före klick; SYSADMIN lägger till, återställer och tar bort konton (T3)."""
    from diarium.db import logg
    from test_ui_flows import logga_in
    client, db = _webb(tmp_path, monkeypatch)
    c, aid, lank = _ny_anvandare(db)
    _, admin_id, _ = _ny_anvandare(db, "adam@skola.se", "ADMIN")

    # 1. Glömt svarar lika för ADMIN och okänd adress, rör inga administratörer.
    fore = c.execute("SELECT COUNT(*) FROM aktivering").fetchone()[0]
    assert client.post("/glomt", data={"epost": "adam@skola.se"}).text == client.post("/glomt", data={"epost": "finns.inte@skola.se"}).text
    assert c.execute("SELECT COUNT(*) FROM aktivering").fetchone()[0] == fore

    # 2. Glömt för vanligt konto skickar till båda adresserna utan att nollställa förrän länken används.
    with c:
        konto.visa_losenord(c, konto.hitta_lank(c, lank))
        c.execute("UPDATE anvandare SET aterhall_epost = 'vera@hemma.se', aterhall_verifierad_at = '2027-01-01T00:00:00Z', "
                  "aktiverad_at = '2027-01-01T00:00:00Z' WHERE id = ?", (aid,))
        c.execute("INSERT INTO session (id_hash, anvandare_id, skapad_at, senast_at) VALUES ('s', ?, '2027-01-01T00:00:00Z', '2027-01-01T00:00:00Z')", (aid,))
    fore_row = tuple(c.execute("SELECT losen_hash, aktiverad_at FROM anvandare WHERE id = ?", (aid,)).fetchone())
    monkeypatch.setenv("DIARIUM_SMTP_HOST", "smtp.example")
    skickat = []
    monkeypatch.setattr("diarium.epost.skicka", lambda till, amne, text, **k: skickat.append((till, amne, text)))
    assert client.post("/glomt", data={"epost": "vera@skola.se"}).status_code == 200
    assert sorted(t for t, _, _ in skickat) == ["vera@hemma.se", "vera@skola.se"]
    assert tuple(c.execute("SELECT losen_hash, aktiverad_at FROM anvandare WHERE id = ?", (aid,)).fetchone()) == fore_row
    assert c.execute("SELECT COUNT(*) FROM session WHERE anvandare_id = ?", (aid,)).fetchone()[0] == 1
    ny = re.search(r"/aktivering/(\S+)", skickat[0][2]).group(1)
    assert "lösenord" in skickat[0][1].lower() and "Hälsningar" in skickat[0][2]
    assert "<code>" in client.post(f"/aktivering/{ny}").text
    assert c.execute("SELECT losen_hash FROM anvandare WHERE id = ?", (aid,)).fetchone()[0] != fore_row[0]
    assert c.execute("SELECT COUNT(*) FROM session WHERE anvandare_id = ?", (aid,)).fetchone()[0] == 0
    assert c.execute("SELECT aktiverad_at FROM anvandare WHERE id = ?", (aid,)).fetchone()[0]

    # 3. ADMIN (inte SYSADMIN) får inte lägga till användare (T3).
    logga_in(client, "ADMIN")
    assert client.post("/api/anvandare", data={"namn": "X", "epost": "x@skola.se", "roll": "SYSADMIN"},
                       headers={"X-CSRF": client.cookies.get("csrf")}).status_code == 403

    # 4. SYSADMIN: återställning (409 utan SMTP, 403 på ADMIN, 200 på vanlig) + skapa nya konton + ta bort.
    logga_in(client, "SYSADMIN")
    h = {"X-CSRF": client.cookies.get("csrf")}
    monkeypatch.delenv("DIARIUM_SMTP_HOST")
    assert client.post(f"/api/anvandare/{aid}/aterhallning", headers=h).status_code == 409
    assert client.post("/api/anvandare", data={"namn": "Ny", "epost": "ny@skola.se", "roll": "BESLUTSFATTARE"}, headers=h).status_code == 409
    monkeypatch.setenv("DIARIUM_SMTP_HOST", "smtp.example")
    skickat.clear()
    assert client.post(f"/api/anvandare/{admin_id}/aterhallning", headers=h).status_code == 403
    assert client.post(f"/api/anvandare/{aid}/aterhallning", headers=h).status_code == 200
    anv = c.execute("SELECT * FROM anvandare WHERE id = ?", (aid,)).fetchone()
    assert (anv["roll"], anv["losen_hash"], anv["aktiverad_at"]) == ("BESLUTSFATTARE", None, None)
    assert len(skickat) == 1 and "/aktivering/" in skickat[0][2]
    assert c.execute("SELECT * FROM audit_logg WHERE atgard = 'ATERSTALLNING_START' ORDER BY id DESC").fetchone() is not None

    skickat.clear()
    data = {"namn": "Ny Person", "epost": "Ny@Skola.se", "roll": "BESLUTSFATTARE"}
    r_ny = client.post("/api/anvandare", data=data, headers=h)
    assert r_ny.status_code < 300 and "/aktivering/" not in r_ny.text
    assert len(skickat) == 1 and skickat[0][0] == "ny@skola.se" and "/aktivering/" in skickat[0][2]
    anv_ny = c.execute("SELECT * FROM anvandare WHERE epost = 'ny@skola.se'").fetchone()
    assert anv_ny["roll"] == "BESLUTSFATTARE" and anv_ny["losen_hash"] is None and anv_ny["token_hash"] is None
    assert client.post("/api/anvandare", data=data, headers=h).status_code == 409
    sida = client.get("/installningar").text
    assert 'id="ny-kod"' not in sida and 'id="ny-epost"' in sida and '<option value="ADMIN"' in sida and '<option value="SYSADMIN"' in sida
    for roll, adr in (("ADMIN", "rut@skola.se"), ("SYSADMIN", "sven@skola.se")):
        assert client.post("/api/anvandare", data={"namn": adr, "epost": adr, "roll": roll}, headers=h).status_code < 300
        assert c.execute("SELECT roll FROM anvandare WHERE epost = ?", (adr,)).fetchone()[0] == roll
    assert [t for t, _, _ in skickat[-2:]] == ["rut@skola.se", "sven@skola.se"]

    # Ta bort konto: oanvänt tas bort helt, använt avidentifieras och adressen blir fri; ej sig själv.
    _, aid_t1, _ = _ny_anvandare(db, "bort@skola.se")
    assert client.post(f"/api/anvandare/{aid_t1}/ta-bort", headers=h).status_code < 300
    assert c.execute("SELECT COUNT(*) FROM anvandare WHERE id = ?", (aid_t1,)).fetchone()[0] == 0
    assert c.execute("SELECT COUNT(*) FROM aktivering WHERE anvandare_id = ?", (aid_t1,)).fetchone()[0] == 0
    rad = c.execute("SELECT * FROM audit_logg WHERE atgard = 'DELETE' AND tabell = 'anvandare' ORDER BY id DESC").fetchone()
    assert rad is not None and rad["rad_id"] == str(aid_t1) and "bort@skola.se" in rad["fore"]
    _, aid_t2, _ = _ny_anvandare(db, "bort@skola.se")
    assert aid_t2 != aid_t1
    with c:
        logg(c, "ANVANDARE", "INLOGG", "anvandare", aid_t2, aktor_id=str(aid_t2))
    assert client.post(f"/api/anvandare/{aid_t2}/ta-bort", headers=h).status_code < 300
    anv2 = c.execute("SELECT * FROM anvandare WHERE id = ?", (aid_t2,)).fetchone()
    assert anv2["aktiv"] == 0 and anv2["epost"] is None and anv2["losen_hash"] is None and "(borttagen)" in anv2["namn"]
    _ny_anvandare(db, "bort@skola.se")
    sjalv = c.execute("SELECT id FROM anvandare WHERE roll = 'SYSADMIN'").fetchone()[0]
    assert client.post(f"/api/anvandare/{sjalv}/ta-bort", headers=h).status_code == 400
    c.close()


def test_tvafaktor_och_trasig_epost(tmp_path, monkeypatch):
    """2FA vid varje inloggning (kod, engångs, lax-kaka, länk bara i samma webbläsare) och trasig SMTP låser inte DB."""
    from diarium.api import app
    client, db = _webb(tmp_path, monkeypatch)
    c, aid, lank = _ny_anvandare(db)
    with c:
        losen = konto.visa_losenord(c, konto.hitta_lank(c, lank))
        c.execute("UPDATE anvandare SET forsta_inlogg_utan_kod_till = NULL WHERE id = ?", (aid,))
    monkeypatch.setenv("DIARIUM_SMTP_HOST", "smtp.example")
    skickat = []
    monkeypatch.setattr("diarium.epost.skicka", lambda till, amne, text, **k: skickat.append((till, amne, text)))

    r = client.post("/inlogg", data={"epost": "vera@skola.se", "losenord": losen}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/inlogg/kod" and "token" not in r.cookies
    kaka = next(h for h in r.headers.get_list("set-cookie") if h.startswith("inlogg2="))
    assert "samesite=lax" in kaka.lower() and "httponly" in kaka.lower()
    kod = re.search(r"kod är: (\d{6})", skickat[0][2]).group(1)
    assert len(skickat) == 1 and skickat[0][0] == "vera@skola.se" and kod in skickat[0][1] and losen not in skickat[0][2]
    sida = client.get("/inlogg/kod").text
    assert 'name="kod"' in sida and kod not in sida
    assert client.post("/inlogg/kod", data={"kod": "000000" if kod != "000000" else "111111"}, follow_redirects=False).status_code == 401
    r_ok = client.post("/inlogg/kod", data={"kod": kod}, follow_redirects=False)
    assert r_ok.status_code == 303 and r_ok.cookies.get("token")
    assert client.post("/inlogg/kod", data={"kod": kod}, follow_redirects=False).status_code == 410
    for row in c.execute("SELECT * FROM audit_logg"):
        assert kod not in str(row[:]) and losen not in str(row[:])

    client.cookies.clear()
    client.post("/inlogg", data={"epost": "vera@skola.se", "losenord": losen}, follow_redirects=False)
    varde = re.search(r"/inlogg/lank/(\S+)", skickat[-1][2]).group(1)
    annan = TestClient(app)
    assert annan.get(f"/inlogg/lank/{varde}").status_code == 200
    r_ann = annan.post(f"/inlogg/lank/{varde}", follow_redirects=False)
    assert r_ann.status_code == 410 and "token" not in r_ann.cookies
    assert client.post(f"/inlogg/lank/{varde}", follow_redirects=False).cookies.get("token")

    # Trasig e-post ger 502 utan att låsa databasen.
    client.cookies.clear()
    las = []
    def trasig(till, amne, text, **k):
        k_db = sqlite3.connect(db, timeout=0.1)
        k_db.execute("BEGIN IMMEDIATE"); k_db.rollback(); k_db.close()
        las.append(True)
        raise OSError("ingen förbindelse")
    monkeypatch.setattr("diarium.epost.skicka", trasig)
    r_fel = client.post("/inlogg", data={"epost": "vera@skola.se", "losenord": losen}, follow_redirects=False)
    assert r_fel.status_code == 502 and "kunde inte skickas" in r_fel.text and las
    c.close()


def test_forsta_inloggning_genvag_alla_regler(tmp_path, monkeypatch):
    """Första inloggningen efter aktiveringslänk: engångs, fel lösenord förbrukar ej, 30 min gräns och ej för färdiga konton."""
    client, db = _webb(tmp_path, monkeypatch)

    # 1. Fel lösenord förbrukar inte genvägen; lyckad första inloggning hoppar koden och loggar INLOGG_UTAN_KOD; andra kräver kod.
    c, aid1, lank1 = _ny_anvandare(db, "g1@skola.se")
    losen1 = BeautifulSoup(client.post(f"/aktivering/{lank1}").text, "html.parser").find("code").text
    assert client.post("/inlogg", data={"epost": "g1@skola.se", "losenord": "fel-fel-fel"}, follow_redirects=False).status_code == 401
    r1 = client.post("/inlogg", data={"epost": "g1@skola.se", "losenord": losen1}, follow_redirects=False)
    assert r1.status_code == 303 and r1.headers["location"] == "/epost-verifiera" and client.cookies.get("token")
    assert client.get("/epost-verifiera").status_code == 200
    assert "INLOGG_UTAN_KOD" in [r[0] for r in c.execute("SELECT atgard FROM audit_logg")]
    client.post("/loggut")
    assert _kodsidan(client.post("/inlogg", data={"epost": "g1@skola.se", "losenord": losen1}, follow_redirects=False))
    assert c.execute("SELECT forsta_inlogg_utan_kod_till FROM anvandare WHERE id = ?", (aid1,)).fetchone()[0] is None

    # 2. Utgången flagga (>30 min) kräver kod.
    client.cookies.clear()
    _, aid2, lank2 = _ny_anvandare(db, "g2@skola.se")
    losen2 = BeautifulSoup(client.post(f"/aktivering/{lank2}").text, "html.parser").find("code").text
    with c:
        c.execute("UPDATE anvandare SET forsta_inlogg_utan_kod_till = '2020-01-01T00:00:00+00:00' WHERE id = ?", (aid2,))
    assert _kodsidan(client.post("/inlogg", data={"epost": "g2@skola.se", "losenord": losen2}, follow_redirects=False))

    # 3. Återställningslänk till färdigt konto ger ingen genväg.
    client.cookies.clear()
    _, aid3, _ = _ny_anvandare(db, "g3@skola.se")
    with c:
        c.execute("UPDATE anvandare SET epost_verifierad_at = '2026-01-01', aterhall_epost = 'g3@hemma.se', "
                  "aterhall_verifierad_at = '2026-01-01', aktiverad_at = '2026-01-01' WHERE id = ?", (aid3,))
        ny = konto.glomt_lank(c, aid3)
    losen3 = BeautifulSoup(client.post(f"/aktivering/{ny}").text, "html.parser").find("code").text
    assert c.execute("SELECT forsta_inlogg_utan_kod_till FROM anvandare WHERE id = ?", (aid3,)).fetchone()[0] is None
    assert _kodsidan(client.post("/inlogg", data={"epost": "g3@skola.se", "losenord": losen3}, follow_redirects=False))
    c.close()


def test_granskning_2026_11_18_gamla_lankar_avstangning_tid_och_webblasare(tmp_path, monkeypatch):
    """F1 (återställning dödar gamla länkar), F3 (bara en länk ger lösenord), F4 (avstängning tar bort genväg), F8 (30 min & samma webbläsare)."""
    from diarium.api import app
    from test_ui_flows import logga_in
    client, db = _webb(tmp_path, monkeypatch)

    # F1: återställning gör gamla glömt-länkar ogiltiga, men nya länken fungerar med genväg.
    c, aid1, _ = _ny_anvandare(db, "f1@skola.se")
    with c:
        c.execute("UPDATE anvandare SET epost_verifierad_at = '2026-01-01T00:00:00Z', aterhall_epost = 'f1@hemma.se', "
                  "aterhall_verifierad_at = '2026-01-01T00:00:00Z', aktiverad_at = '2026-01-01T00:00:00Z', losen_hash = 'x' WHERE id = ?", (aid1,))
    monkeypatch.setenv("DIARIUM_SMTP_HOST", "smtp.example")
    skickat = []
    monkeypatch.setattr("diarium.epost.skicka", lambda till, amne, text, **k: skickat.append((till, text)))
    client.post("/glomt", data={"epost": "f1@skola.se"})
    till_reserv = [t for a, t in skickat if a == "f1@hemma.se"]
    assert till_reserv
    gammal = re.search(r"/aktivering/(\S+)", till_reserv[0]).group(1)
    logga_in(client, "SYSADMIN")
    assert client.post(f"/api/anvandare/{aid1}/aterhallning", headers={"X-CSRF": client.cookies.get("csrf")}).status_code == 200
    ny = re.search(r"/aktivering/(\S+)", skickat[-1][1]).group(1)
    client.cookies.clear()
    r_g = client.post(f"/aktivering/{gammal}")
    assert r_g.status_code == 410 and BeautifulSoup(r_g.text, "html.parser").find("code") is None
    assert c.execute("SELECT forsta_inlogg_utan_kod_till FROM anvandare WHERE id = ?", (aid1,)).fetchone()[0] is None
    losen1 = BeautifulSoup(client.post(f"/aktivering/{ny}").text, "html.parser").find("code").text
    monkeypatch.delenv("DIARIUM_SMTP_HOST")
    r_in1 = client.post("/inlogg", data={"epost": "f1@skola.se", "losenord": losen1}, follow_redirects=False)
    assert r_in1.status_code == 303 and r_in1.headers["location"] == "/epost-verifiera"

    # F3: när en länk har gett ett lösenord gäller inte andra öppna länkar.
    client.cookies.clear()
    _, aid3, lank3 = _ny_anvandare(db, "f3@skola.se")
    with c:
        andra = konto.glomt_lank(c, aid3)
    assert BeautifulSoup(client.post(f"/aktivering/{lank3}").text, "html.parser").find("code")
    r_a = client.post(f"/aktivering/{andra}")
    assert r_a.status_code == 410 and BeautifulSoup(r_a.text, "html.parser").find("code") is None

    # F4: avstängning + återaktivering tar bort genvägen.
    client.cookies.clear()
    _, aid4, lank4 = _ny_anvandare(db, "f4@skola.se")
    losen4 = BeautifulSoup(client.post(f"/aktivering/{lank4}").text, "html.parser").find("code").text
    logga_in(client, "SYSADMIN")
    h = {"X-CSRF": client.cookies.get("csrf")}
    assert client.post(f"/api/anvandare/{aid4}/inaktivera", headers=h).status_code == 200
    assert client.post(f"/api/anvandare/{aid4}/aktivera", headers=h).status_code == 200
    client.cookies.clear()
    assert _kodsidan(client.post("/inlogg", data={"epost": "f4@skola.se", "losenord": losen4}, follow_redirects=False))

    # F8: exakt 30 min fönster + kaka forsta_inlogg bunden till webbläsaren som klickade.
    client.cookies.clear()
    _, aid8, lank8 = _ny_anvandare(db, "f8@skola.se")
    fore = konto.nu()
    r8 = client.post(f"/aktivering/{lank8}")
    losen8 = BeautifulSoup(r8.text, "html.parser").find("code").text
    till = c.execute("SELECT forsta_inlogg_utan_kod_till FROM anvandare WHERE id = ?", (aid8,)).fetchone()[0]
    assert konto.st_format(fore + timedelta(minutes=29)) <= till <= konto.st_format(konto.nu() + timedelta(minutes=30))
    kaka_hdr = next(h_ for h_ in r8.headers.get_list("set-cookie") if h_.startswith("forsta_inlogg="))
    assert "httponly" in kaka_hdr.lower() and "path=/inlogg" in kaka_hdr.lower() and "samesite=lax" in kaka_hdr.lower()
    kaka = client.cookies.get("forsta_inlogg")
    assert kaka and kaka not in str(c.execute("SELECT * FROM anvandare WHERE id = ?", (aid8,)).fetchone()[:])
    annan = TestClient(app)
    assert _kodsidan(annan.post("/inlogg", data={"epost": "f8@skola.se", "losenord": losen8}, follow_redirects=False))
    assert konto.ta_forsta_inlogg(c, aid8, kaka, nu_=fore + timedelta(minutes=31)) is False
    assert konto.ta_forsta_inlogg(c, aid8, "fel-kaka", nu_=fore + timedelta(minutes=29)) is False
    # Samma webbläsare kan fortfarande använda genvägen en gång via HTTP, men inte en andra gång via ta_forsta_inlogg.
    r_ok8 = client.post("/inlogg", data={"epost": "f8@skola.se", "losenord": losen8}, follow_redirects=False)
    assert r_ok8.status_code == 303 and r_ok8.headers["location"] == "/epost-verifiera"
    assert konto.ta_forsta_inlogg(c, aid8, kaka, nu_=fore + timedelta(minutes=29)) is False
    c.close()
