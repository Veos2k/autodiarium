"""Bygg demon: en påhittad skola med exempel för alla arbetsflöden (docs/plan/2026-12-24_ny_demo.md).

    uv run --with time-machine python demo/skapa.py <katalog>

Katalogen får d.db, obj/, testfiler/ och TESTA.md. Den får inte ha en databas. DEMO_AI_URL: språkmodellen (standard
http://127.0.0.1:8080); några få steg i klagomålen kräver den."""
import hashlib
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

HAR = Path(__file__).resolve().parent
sys.path[:0] = [str(HAR), str(HAR.parent / "tests")]


def grund(katalog):
    """Tom databas med skolans inställningar och kontona."""
    from motor import KONTON
    from skolan import INSTALLNINGAR
    from diarium.db import connect, init_db
    conn = connect(os.environ["DIARIUM_DB"])
    init_db(conn)
    from diarium.service import STATENS_AVGIFTER
    token = os.environ.get("DIARIUM_MCP_TOKEN", "demo-mcp-token")
    with conn:
        conn.executemany("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)",
                         [*STATENS_AVGIFTER.items(), *INSTALLNINGAR.items(), ("mcp_token", hashlib.sha256(token.encode()).hexdigest())])
        for vem, (namn, roll, kod) in KONTON.items():
            conn.execute("INSERT INTO anvandare (namn, roll, token_hash, aktiv, uppdrag, tur_klar_at) VALUES (?, ?, ?, 1, ?, ?)",
                         (namn, roll, hashlib.sha256(kod.encode()).hexdigest(),
                          {"Hugo": "Ordförande", "Lena": "Ledamot, ansvarig för regelefterlevnad"}.get(vem), datetime.now().isoformat()))
    conn.close()


def testfiler(katalog):
    import dokument
    from handlingar import TESTFILER
    from motor import NU
    mapp = Path(katalog) / "testfiler"
    mapp.mkdir(exist_ok=True)
    for namn, gor, _ in TESTFILER:
        data = gor() if gor else dokument.eml(
            "Kent Lundgren <kent.lundgren@post.example>", "Olivers betyg", "Hej!\n\nOliver Lundgren i 9A ska söka till gymnasiet i en annan "
            "kommun. Kan ni skicka hans terminsbetyg? Blanketten är bifogad.\n\nKent Lundgren", NU, "registrator@asmyran.example",
            [("blankett.pdf", dokument.pdf("# Begäran om betygskopia\n\nElev: Oliver Lundgren, 9A\n\nVårdnadshavare: Kent Lundgren"))])
        (mapp / namn).write_bytes(data)


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    katalog = os.path.abspath(sys.argv[1])
    if os.path.exists(os.path.join(katalog, "d.db")):
        sys.exit(f"{katalog}/d.db finns redan. Välj en tom mapp.")
    os.makedirs(katalog, exist_ok=True)
    os.environ.update(DIARIUM_DB=os.path.join(katalog, "d.db"), DIARIUM_STORE=os.path.join(katalog, "obj"), DIARIUM_DEMO="1",
                      DIARIUM_HTTPS="0")
    import handlingar
    import motor
    import time_machine
    for modul in ("floden_grund", "floden_begaran", "floden_elever", "floden_ovrigt"):
        __import__(modul)
    start = datetime.combine(motor.arbetsdag(75), datetime.min.time(), motor.SE) + timedelta(hours=7)
    with time_machine.travel(start, tick=True):
        grund(katalog)
        d = motor.Demo(katalog)
    fel = motor.kor(d, stanna="--fortsatt" not in sys.argv)
    d.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    testfiler(katalog)
    guide = (HAR / "TESTA.md").read_text()
    for k, v in {**d.v, "url": os.environ.get("DEMO_URL", "http://127.0.0.1:8099"),
                 "testfiler": "\n".join(f"| `{n}` | {vad} |" for n, _, vad in handlingar.TESTFILER)}.items():
        guide = guide.replace("{" + str(k) + "}", str(v))
    (Path(katalog) / "TESTA.md").write_text(guide)
    print(f"{len(motor.STEG)} händelser, {d.rad('SELECT COUNT(*) FROM handling')} handlingar, "
          f"{d.rad('SELECT COUNT(*) FROM arende')} ärenden, {d.rad('SELECT COUNT(*) FROM begaran')} begäranden i {katalog}")
    for f in fel:
        print("FEL", f)
    return bool(fel)


if __name__ == "__main__":
    sys.exit(main())
