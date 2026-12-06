"""Statistik: format, behörighet, datumbuckets, integritet och överensstämmelse med SQL."""
import io
import json
import sqlite3
import zipfile
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from pptx import Presentation

from test_ui_flows import env, logga_in, rader  # noqa: F401


def test_bucket_och_serie_fyller_tomma_perioder():
    """bucket() ger rätt label för alla skalor och serie() fyller tomma buckets med 0 (rena enhetstest utan env)."""
    from diarium.statistik import bucket, serie
    assert bucket("2026-12-28", "vecka") == "2026 v. 53"
    assert bucket("2027-01-04", "vecka") == "2027 v. 1"
    assert bucket("2026-01-01", "vecka") == "2026 v. 1"
    assert bucket("2026-03-15", "manad") == "2026-03"
    assert bucket("2026-01-15", "kvartal") == "2026 K1"
    assert bucket("2026-04-15", "kvartal") == "2026 K2"
    assert bucket("2026-10-15", "kvartal") == "2026 K4"
    assert bucket("2026-06-30", "lasar") == "2025/2026"
    assert bucket("2026-07-01", "lasar") == "2026/2027"
    assert bucket("2026-07-15", "ar") == "2026"

    s = serie([{"datum": "2027-01-05", "value": 2}, {"datum": "2027-03-10", "value": 1}], "manad", "2027-01-01", "2027-03-31")
    assert s == [("2027-01", 2), ("2027-02", 0), ("2027-03", 1)]


def test_statistik_exporter_och_rollkontroll(env):
    """Alla 7 exportformat fungerar för beslutsfattare/ADMIN; EHT och HUVUDMAN får 403 (P2-IMP-03, T3)."""
    client, _ = env
    logga_in(client, "BESLUTSFATTARE")

    r_csv = client.get("/statistik/export?format=csv&skala=manad")
    assert r_csv.status_code == 200 and "text/csv" in r_csv.headers["content-type"] and "Period;" in r_csv.text

    r_json = client.get("/statistik/export?format=json&skala=manad")
    assert r_json.status_code == 200 and "application/json" in r_json.headers["content-type"]

    r_svg = client.get("/statistik/export?format=svg&skala=manad")
    assert r_svg.status_code == 200 and "image/svg+xml" in r_svg.headers["content-type"] and "<svg" in r_svg.text

    r_xlsx = client.get("/statistik/export?format=xlsx&skala=manad")
    assert r_xlsx.status_code == 200 and zipfile.is_zipfile(io.BytesIO(r_xlsx.content))

    r_png = client.get("/statistik/export?format=png&skala=manad")
    assert r_png.status_code == 200 and r_png.content[:8] == b"\x89PNG\r\n\x1a\n"

    r_pdf = client.get("/statistik/export?format=pdf&skala=manad")
    assert r_pdf.status_code == 200 and r_pdf.content[:4] == b"%PDF"

    r_pptx = client.get("/statistik/export?format=pptx&skala=manad")
    assert r_pptx.status_code == 200 and zipfile.is_zipfile(io.BytesIO(r_pptx.content))

    logga_in(client, "ADMIN")
    assert client.get("/statistik/export?format=csv").status_code == 200
    for roll in ("EHT", "HUVUDMAN"):
        logga_in(client, roll)
        assert client.get("/statistik/export?format=csv", follow_redirects=False).status_code in (303, 403)


def test_inga_personuppgifter_och_siffror_stammer_med_db(env):
    """Statistik och exporter saknar avsändare/beskrivningar och siffrorna matchar direkt SQL."""
    client, db = env
    logga_in(client, "REVISOR")
    r = client.get("/statistik")
    assert r.status_code == 200
    csv_text = client.get("/statistik/export?format=csv&skala=manad").text
    r_json = client.get("/statistik/export?format=json&skala=manad")
    assert r_json.status_code == 200
    json_text = r_json.text
    r_pptx = client.get("/statistik/export?format=pptx&skala=manad")
    prs = Presentation(io.BytesIO(r_pptx.content))
    pptx_text = "\n".join(sh.text_frame.text for sl in prs.slides for sh in sl.shapes if sh.has_text_frame)

    c = sqlite3.connect(db)
    avsandare = [row[0] for row in c.execute("SELECT avsandare FROM handling WHERE avsandare IS NOT NULL AND avsandare != '' LIMIT 5")]
    beskrivningar = [row[0] for row in c.execute("SELECT beskrivning FROM handling WHERE beskrivning IS NOT NULL AND beskrivning != '' LIMIT 5")]
    all_text = r.text + csv_text + json_text + pptx_text
    for a in avsandare:
        if a and len(a) >= 8:
            assert a[:8] not in all_text, f"Avsändare '{a}' finns i statistik"
    for b in beskrivningar:
        if b and len(b) >= 12:
            assert b[:12] not in all_text, f"Beskrivning '{b}' finns i statistik"

    data = json.loads(json_text)
    hpp = data["matt"]["handlingar_per_period"]
    assert hpp["labels"] and [n for n, _ in hpp["serier"]] == ["Inkomna", "Upprättade"]
    total_api = next(sum(vals) for name, vals in hpp["serier"] if name == "Inkomna")
    nu = datetime.now(ZoneInfo("Europe/Stockholm"))
    fran = (nu - timedelta(days=365)).strftime("%Y-%m-01")
    till = nu.strftime("%Y-%m-%d")
    total_db = c.execute(
        "SELECT COUNT(*) FROM handling WHERE riktning = 'INKOMMEN' AND "
        "COALESCE(inkom_at, upprattad_at) >= ? AND COALESCE(inkom_at, upprattad_at) <= ?",
        (fran, till),
    ).fetchone()[0]
    c.close()
    assert total_api == total_db, f"API inkomna {total_api} != DB inkomna {total_db} for range {fran} to {till}"
