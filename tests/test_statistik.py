"""Gate (junior): statistik export i alla format."""
from fastapi.testclient import TestClient

from test_ui_flows import env, logga_in, rader  # noqa: F401


def test_statistik_csv_export(env):
    """CSV-export funkar."""
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    r = client.get("/statistik/export?format=csv&skala=manad")
    assert r.status_code == 200
    assert "text/csv" in r.headers["content-type"]
    # Should have header row
    assert "Period;" in r.text


def test_statistik_json_export(env):
    """JSON-export funkar."""
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    r = client.get("/statistik/export?format=json&skala=manad")
    assert r.status_code == 200
    assert "application/json" in r.headers["content-type"]


def test_statistik_svg_export(env):
    """SVG-export funkar."""
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    r = client.get("/statistik/export?format=svg&skala=manad")
    assert r.status_code == 200
    assert "image/svg+xml" in r.headers["content-type"]
    assert "<svg" in r.text


def test_statistik_xlsx_export(env):
    """XLSX-export funkar."""
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    r = client.get("/statistik/export?format=xlsx&skala=manad")
    assert r.status_code == 200
    import zipfile
    import io
    assert zipfile.is_zipfile(io.BytesIO(r.content))


def test_statistik_png_export(env):
    """PNG-export funkar."""
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    r = client.get("/statistik/export?format=png&skala=manad")
    assert r.status_code == 200
    assert r.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_statistik_pdf_export(env):
    """PDF-export funkar."""
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    r = client.get("/statistik/export?format=pdf&skala=manad")
    assert r.status_code == 200
    # PDF starts with %PDF
    assert r.content[:4] == b"%PDF"


def test_statistik_pptx_export(env):
    """PPTX-export funkar."""
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    r = client.get("/statistik/export?format=pptx&skala=manad")
    assert r.status_code == 200
    import zipfile
    import io
    assert zipfile.is_zipfile(io.BytesIO(r.content))


def test_statistik_rollkontroll(env):
    """P2-IMP-03 (T2): ADMIN får nu öppna statistik; EHT och HUVUDMAN får 403."""
    client, db = env
    logga_in(client, "ADMIN")
    assert client.get("/statistik/export?format=csv").status_code == 200
    for roll in ("EHT", "HUVUDMAN"):
        logga_in(client, roll)
        assert client.get("/statistik/export?format=csv", follow_redirects=False).status_code in (303, 403)



def test_bucket(env):
    """bucket() ger rätt label för alla skalor och kantdatum."""
    from diarium.statistik import bucket
    # vecka: ISO-vecka på svenska, "v." och inte "W" (användaren 2026-10-25). 2026 har 53 ISO-veckor.
    assert bucket("2026-12-28", "vecka") == "2026 v. 53"
    assert bucket("2027-01-04", "vecka") == "2027 v. 1"
    assert bucket("2026-01-01", "vecka") == "2026 v. 1"
    # manad
    assert bucket("2026-03-15", "manad") == "2026-03"
    # kvartal
    assert bucket("2026-01-15", "kvartal") == "2026 K1"
    assert bucket("2026-04-15", "kvartal") == "2026 K2"
    assert bucket("2026-10-15", "kvartal") == "2026 K4"
    # lasar: 30 juni = slutet av föregående läsår, 1 juli = början av nytt
    assert bucket("2026-06-30", "lasar") == "2025/2026"
    assert bucket("2026-07-01", "lasar") == "2026/2027"
    # ar
    assert bucket("2026-07-15", "ar") == "2026"


def test_serie_fills_zero(env):
    """serie() fyller tomma buckets med 0."""
    from diarium.statistik import serie
    # Data: 2 handlingar i 2027-01, 0 i 2027-02, 1 i 2027-03
    rader = [
        {"datum": "2027-01-05", "value": 2},
        {"datum": "2027-03-10", "value": 1},
    ]
    s = serie(rader, "manad", "2027-01-01", "2027-03-31")
    assert len(s) == 3
    assert s[0] == ("2027-01", 2)
    assert s[1] == ("2027-02", 0)  # filled with zero
    assert s[2] == ("2027-03", 1)


def test_no_person_data(env):
    """Statistik visar inga personuppgifter (avsändare, beskrivning)."""
    client, db = env
    logga_in(client, "REVISOR")
    # Get page
    r = client.get("/statistik")
    assert r.status_code == 200
    page = r.text
    # Check CSV export
    r_csv = client.get("/statistik/export?format=csv&skala=manad")
    csv_text = r_csv.text
    # Check JSON export
    r_json = client.get("/statistik/export?format=json&skala=manad")
    json_text = r_json.text
    # Check PPTX export
    import zipfile, io
    from pptx import Presentation
    r_pptx = client.get("/statistik/export?format=pptx&skala=manad")
    prs = Presentation(io.BytesIO(r_pptx.content))
    pptx_text = ""
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                pptx_text += shape.text_frame.text + "\n"
    # Get some actual avsändare and beskrivning text from DB to check they are absent
    import sqlite3
    c = sqlite3.connect(db)
    avsandare = [row[0] for row in c.execute("SELECT avsandare FROM handling WHERE avsandare IS NOT NULL AND avsandare != '' LIMIT 5")]
    beskrivningar = [row[0] for row in c.execute("SELECT beskrivning FROM handling WHERE beskrivning IS NOT NULL AND beskrivning != '' LIMIT 5")]
    c.close()
    # None of the page exports should contain person data
    all_text = page + csv_text + json_text + pptx_text
    for a in avsandare:
        if a and len(a) >= 8:
            # Use a longer, more specific substring
            assert a[:8] not in all_text, f"Avsändare '{a}' finns i statistik"
    for b in beskrivningar:
        if b and len(b) >= 12:
            # Use a longer, more specific substring
            assert b[:12] not in all_text, f"Beskrivning '{b}' finns i statistik"


def test_numbers_match_db(env):
    """Statistiksiffror stämmer med direkt SQL."""
    client, db = env
    logga_in(client, "REVISOR")
    # Get JSON export
    r = client.get("/statistik/export?format=json&skala=manad")
    assert r.status_code == 200
    import json
    data = json.loads(r.text)
    # handlingar_per_period is {labels: [...], serier: [[name, [values]]]}
    # Ändrat medvetet (användaren 2026-11-02): JSON-filen har hela rapporten (alla delar på sidan); måtten står under
    # "matt". Förut stod bara måtten där, och data.get gav {} tyst om nyckeln saknades.
    hpp = data["matt"]["handlingar_per_period"]
    assert hpp["labels"] and [n for n, _ in hpp["serier"]] == ["Inkomna", "Upprättade"]
    labels = hpp.get("labels", [])
    serier = hpp.get("serier", [])
    # Sum the "Inkomna" series
    total_api = 0
    for serie in serier:
        if serie[0] == "Inkomna":
            total_api = sum(serie[1])
            break
    # Compare with DB total (API uses last 12 months from now)
    import sqlite3
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    STHLM = ZoneInfo("Europe/Stockholm")
    nu = datetime.now(STHLM)
    fran = (nu - timedelta(days=365)).strftime("%Y-%m-01")
    till = nu.strftime("%Y-%m-%d")
    c = sqlite3.connect(db)
    total_db = c.execute("SELECT COUNT(*) FROM handling WHERE riktning = 'INKOMMEN' AND "
                        "COALESCE(inkom_at, upprattad_at) >= ? AND "
                        "COALESCE(inkom_at, upprattad_at) <= ?", (fran, till)).fetchone()[0]
    c.close()
    assert total_api == total_db, f"API inkomna {total_api} != DB inkomna {total_db} for range {fran} to {till}"
