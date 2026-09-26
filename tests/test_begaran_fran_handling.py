"""Gate (senior): när AI-stödet gör en begäran av ett inkommet mejl tar begäran uppgifterna från mejlet.

- Tiden räknas från när mejlet kom in, inte från när AI-stödet hann läsa det.
- Kanalen blir e-post, och svaret går till avsändarens adress.
- Mejlets From och To sparas redan när det kommer in.
"""
import os
import sqlite3
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))

MEJL = (b"From: Lisa Holm <lisa.holm@example.se>\r\nTo: arkiv@skolan.example\r\n"
        b"Subject: Begaran om handlingar\r\nDate: Thu, 24 Sep 2026 09:12:00 +0200\r\n"
        b"Content-Type: text/plain; charset=utf-8\r\n\r\nJag vill ta del av klagomalet om skolskjutsen.\r\n")


def test_ai_begaran_far_mejlets_uppgifter(tmp_path):
    from diarium.db import connect
    from diarium.intake import ingest
    from diarium.service import begaran_skapa
    from diarium.store import Store
    c = connect(str(tmp_path / "d.db"))
    c.row_factory = sqlite3.Row
    hid = ingest(c, Store(str(tmp_path / "obj")), MEJL, "begaran.eml", "application/eml")
    h = c.execute("SELECT avsandare, mottagare, kanal FROM handling WHERE id = ?", (hid,)).fetchone()
    assert "lisa.holm@example.se" in h["avsandare"] and "arkiv@skolan.example" in h["mottagare"]
    # AI-stödet skriver om avsändaren till bara förnamnet. Adressen ska ändå hittas.
    c.execute("UPDATE handling SET avsandare = 'Lisa Holm <lisa.holm@example.se>' WHERE id = ?", (hid,))
    nu = datetime.fromisoformat("2026-09-26T20:00:00+02:00")
    bid, _ = begaran_skapa(c, kalla_handling_id=hid, text="Begäran", kanal="AUTO", typ="TF", aktor=("AI", "AI"), now=nu)
    b = c.execute("SELECT * FROM begaran WHERE id = ?", (bid,)).fetchone()
    assert b["mottagen_at"].startswith("2026-09-24T09:12"), b["mottagen_at"]
    assert b["kanal"] == "MEJL"
    assert b["sokande_kontakt"] == "lisa.holm@example.se" and b["sokande"] == "Lisa Holm"
    assert b["onskad_form"] == "EPOST"
    assert datetime.fromisoformat(b["tidsmal_at"]) < nu, "mejlet kom för två dagar sedan, så svaret är redan sent"


def test_idag_visar_gdpr(tmp_path):
    import seed_demo
    from diarium.db import connect
    from diarium.guide import att_gora
    c = connect(seed_demo.seed(str(tmp_path / "demo")))
    c.row_factory = sqlite3.Row
    rita = dict(c.execute("SELECT * FROM anvandare WHERE roll = 'ADMIN'").fetchone())
    texter = [p["text"] for p in att_gora(c, rita)]
    assert any("2026-0002 (GDPR)" in t for t in texter), texter
