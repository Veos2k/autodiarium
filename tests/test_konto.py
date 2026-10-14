"""Gate: svensk ordlista och generation av lösenord (användarens regelverk 2026-10-12).

Ordlistan kommer från hermitdave/FrequencyWords (sv_50k, MIT) och är städad: gemener,
minst fem bokstäver, ett ord per stam, inga namn eller svordomar, inga ord som skiljer sig
åt med en bokstav. Sådana ord gör ett lösenord svårt att stava och lätt att förväxla.
"""
import math
import re
import sqlite3

import pytest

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


def test_konto_cli_skapar_konto_och_visar_losenord_en_gang(tmp_path, monkeypatch, capsys):
    """Lösenordet visas en gång på skärmen. I databasen står bara hash, aldrig klartext."""
    db = _db(tmp_path, monkeypatch)
    from diarium.konto_cli import main
    assert main(["skapa", "rita@skola.se", "--namn", "Rita Registrator"]) == 0
    ut = capsys.readouterr().out
    password = [row.split(": ")[1] for row in ut.splitlines() if row.startswith("Lösenord")][0]
    assert len(password.split("-")) == 6
    assert all(val in konto.ordlista() for val in password.split("-"))
    assert password in ut                                    # visas en gång på skärmen
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    anv = c.execute("SELECT * FROM anvandare WHERE lower(epost) = 'rita@skola.se'").fetchone()
    assert anv["namn"] == "Rita Registrator" and anv["roll"] == "ADMIN"
    assert anv["losen_hash"].startswith("scrypt$") and password not in anv["losen_hash"]
    assert not anv["epost_verifierad_at"] and not anv["aterhall_verifierad_at"]
    assert "båda e-postadresserna är verifierade" in ut            # inte klart förrän båda är verifierade
    # samma adress igen: inget nytt konto, inget nytt lösenord
    assert main(["skapa", "rita@skola.se", "--namn", "Rita Registrator"]) == 0
    assert "finns redan" in capsys.readouterr().out
    assert c.execute("SELECT COUNT(*) FROM anvandare").fetchone()[0] == 1


def test_konto_cli_nytt_losenord_loggar_och_avslutar_inloggningar(tmp_path, monkeypatch, capsys):
    """Nytt lösenord: gamla hash byts, alla inloggningar avslutas, loggen nämner varken lösenord eller kod."""
    db = _db(tmp_path, monkeypatch)
    from diarium.konto_cli import main
    assert main(["skapa", "bo@skola.se", "--namn", "Bo Beslutsfattare"]) == 0
    gammalt = [row.split(": ")[1] for row in capsys.readouterr().out.splitlines() if row.startswith("Lösenord")][0]
    c = sqlite3.connect(db)
    with c:
        c.execute("INSERT INTO session (id_hash, anvandare_id, skapad_at, senast_at) VALUES ('x', 1, '2027-01-01T00:00:00Z', '2027-01-01T00:00:00Z')")
    assert main(["losenord", "bo@skola.se"]) == 0
    ut = capsys.readouterr().out
    nytt = [row.split(": ")[1] for row in ut.splitlines() if row.startswith("Nytt lösenord")][0]
    assert nytt != gammalt and len(nytt.split("-")) == 6
    assert "avslutade" in ut and "båda e-postadresserna" in ut
    c.row_factory = sqlite3.Row
    assert c.execute("SELECT COUNT(*) FROM session").fetchone()[0] == 0        # gamla inloggningen är borta
    hash_nu = c.execute("SELECT losen_hash FROM anvandare WHERE id = 1").fetchone()[0]
    from diarium import konto
    assert konto.stammer_losenord(nytt, hash_nu) and not konto.stammer_losenord(gammalt, hash_nu)
    sist = c.execute("SELECT atgard, orsak FROM audit_logg ORDER BY id DESC LIMIT 1").fetchone()
    assert sist["atgard"] == "UPDATE" and "lösenord" in sist["orsak"].lower()
    for row in c.execute("SELECT * FROM audit_logg"):
        rad = str(row[:])
        assert nytt not in rad and gammalt not in rad, "lösenordet höra inte synas i loggen"


def test_konto_cli_nekar_nar_du_inte_far_rora_databasen(tmp_path, monkeypatch, capsys):
    """Kommandot kräver att du äger databasfilen eller är root (användaren 2026-10-12)."""
    db = _db(tmp_path, monkeypatch)
    from diarium.konto_cli import main
    monkeypatch.setattr("os.geteuid", lambda: 4242)
    assert main(["lista"]) == 1
    ut = capsys.readouterr().out
    assert "ägar" in ut and "root" in ut


def test_konto_cli_lank_och_epost_utan_losenord(tmp_path, monkeypatch, capsys):
    """Länken i e-posten, aldrig lösenordet. Utan e-postserver visas länken på skärmen."""
    db = _db(tmp_path, monkeypatch)
    from diarium.konto_cli import main
    assert main(["skapa", "rut@skola.se", "--namn", "Rut Revisor"]) == 0
    capsys.readouterr()
    assert main(["verifiera-epost", "rut@skola.se"]) == 0
    ut = capsys.readouterr().out
    assert "Ingen e-postserver" in ut
    rader = ut.splitlines()
    lank = rader[rader.index("Ingen e-postserver: länken visas här i stället (användaren 2026-10-12):") + 1]
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    rad = c.execute("SELECT * FROM aktivering ORDER BY id DESC LIMIT 1").fetchone()
    assert rad is not None and rad["typ"] == "LANK" and rad["foresl_at"] and not rad["forbrukad_at"]
    assert konto.varde_hash(lank) == rad["hash"] and lank not in rad["hash"]
    assert konto.ar_aktuell(rad) and konto.stammar_varde(rad, lank)
    for row in c.execute("SELECT * FROM audit_logg"):
        assert lank not in str(row[:])
