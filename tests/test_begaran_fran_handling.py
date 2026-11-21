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
    nu = datetime.fromisoformat("2026-09-29T20:00:00+02:00")  # tisdag: gränsen 2 arbetsdagar har gått ut
    bid, _ = begaran_skapa(c, kalla_handling_id=hid, text="Begäran", kanal="AUTO", typ="TF", aktor=("AI", "AI"), now=nu)
    b = c.execute("SELECT * FROM begaran WHERE id = ?", (bid,)).fetchone()
    assert b["mottagen_at"].startswith("2026-09-24T09:12"), b["mottagen_at"]
    assert b["kanal"] == "MEJL"
    assert b["sokande_kontakt"] == "lisa.holm@example.se" and b["sokande"] == "Lisa Holm"
    assert b["onskad_form"] == "EPOST"
    assert datetime.fromisoformat(b["tidsmal_at"]) < nu, "mejlet kom för tre arbetsdagar sedan, så svaret är redan sent"
    assert b["tilldelad_id"] is None, "ingen registrator finns, så ingen blir ansvarig"


def test_brev_med_datum_fran_skapa(tmp_path):
    """Ett brev som registrerades i Skapa med datumet då det kom in (utan klockslag och tidszon): tiden för svaret
    räknas från den dagen, inte från när begäran registrerades."""
    from diarium.db import connect
    from diarium.service import begaran_skapa
    c = connect(str(tmp_path / "d.db"))
    c.row_factory = sqlite3.Row
    hid = c.execute("INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning) "
                    "VALUES ('INKOMMEN', 'ALLMAN', 'BREV', '2026-09-24T12:00:00', '')").lastrowid
    nu = datetime.fromisoformat("2026-09-29T20:00:00+02:00")  # tisdag: gränsen 2 arbetsdagar har gått ut
    bid, _ = begaran_skapa(c, kalla_handling_id=hid, text="Begäran", kanal="BREV", typ="TF", now=nu)
    b = c.execute("SELECT mottagen_at, tidsmal_at FROM begaran WHERE id = ?", (bid,)).fetchone()
    assert b["mottagen_at"].startswith("2026-09-24T12:00"), b["mottagen_at"]
    assert datetime.fromisoformat(b["tidsmal_at"]) < nu


def test_ai_begaran_far_ensam_registrator_som_ansvarig(tmp_path, seedmall):
    import seed_demo
    from diarium.db import connect
    from diarium.service import begaran_skapa
    c = connect(seed_demo.seed_kopia(str(tmp_path / "demo"), seedmall))
    c.row_factory = sqlite3.Row
    rita = c.execute("SELECT id FROM anvandare WHERE roll = 'ADMIN'").fetchone()[0]
    hid = c.execute("SELECT MAX(id) FROM handling").fetchone()[0]
    bid, _ = begaran_skapa(c, kalla_handling_id=hid, text="Begäran", kanal="AUTO", typ="TF", aktor=("AI", "AI"))
    assert c.execute("SELECT tilldelad_id FROM begaran WHERE id = ?", (bid,)).fetchone()[0] == rita
    # En människa som registrerar väljer själv.
    bid, _ = begaran_skapa(c, text="Begäran per telefon", kanal="TELEFON", typ="TF", aktor=("ANVANDARE", "2"))
    assert c.execute("SELECT tilldelad_id FROM begaran WHERE id = ?", (bid,)).fetchone()[0] is None


def test_idag_visar_gdpr(tmp_path, seedmall):
    import seed_demo
    from diarium.db import connect
    from diarium.guide import att_gora
    c = connect(seed_demo.seed_kopia(str(tmp_path / "demo"), seedmall))
    c.row_factory = sqlite3.Row
    rita = dict(c.execute("SELECT * FROM anvandare WHERE roll = 'ADMIN'").fetchone())
    texter = [p["text"] for p in att_gora(c, rita)]
    assert any("2026-0002 (GDPR)" in t for t in texter), texter


def test_ansvarig_utan_ratt_att_besluta_ser_begaran(tmp_path, seedmall):
    """Rita lämnar över en begäran till Eva, som inte har rätt att besluta. Eva ska ändå se den på Idag."""
    import seed_demo
    from diarium.db import connect
    from diarium.guide import att_gora
    c = connect(seed_demo.seed_kopia(str(tmp_path / "demo"), seedmall))
    c.row_factory = sqlite3.Row
    c.execute("INSERT INTO anvandare (namn, roll, token_hash, far_besluta) VALUES ('Eva Rektor', 'BESLUTSFATTARE', 'x', 0)")
    eva = dict(c.execute("SELECT * FROM anvandare WHERE namn = 'Eva Rektor'").fetchone())
    bid = c.execute("SELECT MIN(b.id) FROM begaran b WHERE b.status = 'NY' AND EXISTS "
                    "(SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id)").fetchone()[0]
    c.execute("UPDATE begaran SET tilldelad_id = ? WHERE id = ?", (eva["id"], bid))
    punkter = att_gora(c, eva)
    # Ändrat medvetet (beslut av användaren 2026-11-12, regel M2/M3 i docs/plan/2026-11-12_rektorn_bara_nar_det_behovs.md): listan är helt offentlig, så Eva lämnar ut den själv; hon behöver ingen delegation för det.
    assert any(p["url"] == f"/beslut/{bid}" and "allt är offentligt" in p["text"] for p in punkter), punkter
    # Med sekretess i listan behöver hon lämna över (texten från förut).
    c.execute("UPDATE begaran_handling SET status = 'SEKRETESS', lagrum = 'OSL 23:2' WHERE begaran_id = ?", (bid,))
    punkter = att_gora(c, eva)
    assert any(p["url"].startswith(f"/begaran/{bid}") and "inte rätt att besluta" in p["text"] for p in punkter), punkter
