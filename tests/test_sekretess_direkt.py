"""Sekretessprövningen sker direkt vid intaget, samtidigt som AI-stödet fyller i uppgifterna. Att bara pröva under
arbetstiden (natten) är ett val i Inställningar. Handlingssidan visar tydligt att AI-stödet arbetar (användaren 2026-10-09)."""
from datetime import datetime, timezone

from bs4 import BeautifulSoup

from diarium import service as s
from diarium.guide import ai_lage
from test_sekretess_natt import _db
from test_ui_flows import env, logga_in  # noqa: F401


def _med_text(conn):
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT h.id FROM handling h JOIN fil f ON f.handling_id = h.id WHERE f.roll = 'ORIGINAL' "
        "AND COALESCE(f.extraherad_text, '') != '' AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL ORDER BY h.id")]


def test_direkt_ar_standard_och_nyast_forst(tmp_path, seedmall):
    conn = _db(tmp_path, seedmall)
    ids = _med_text(conn)
    conn.execute("UPDATE handling SET sekretess_ai_at = NULL, sekretess_ai_begard_at = NULL")
    dag = datetime(2027, 3, 1, 12)  # utanför arbetstiden
    assert s.sekretess_direkt(conn)
    assert s.sekretess_att_prova(conn, dag, max_antal=2) == sorted(ids, reverse=True)[:2]
    conn.execute("INSERT INTO installning (nyckel, varde) VALUES ('sekretess_tid', 'arbetstid')")
    assert not s.sekretess_direkt(conn) and s.sekretess_att_prova(conn, dag) == []


def test_egna_beslut_och_skannade_rutiner_provas_av_sig_sjalva(tmp_path, seedmall):
    """Användaren 2026-10-22: nio egna handlingar hade aldrig prövats. Beslut har filrollen BESLUT, och en skannad
    rutin har bara maskinläst text (OCR). Båda ska prövas direkt, som allt annat."""
    conn = _db(tmp_path, seedmall)
    conn.execute("UPDATE handling SET sekretess_ai_at = datetime('now'), sekretess_ai_begard_at = NULL")
    nya = []
    for roll in ("BESLUT", "OCR"):
        hid = conn.execute("INSERT INTO handling (riktning, allman_status, upprattad_at, beskrivning, granskad_av) "
                           "VALUES ('UPPRATTAD', 'ALLMAN', '2027-02-01', 'Eget', 'Rita')").lastrowid
        conn.execute("INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, extraherad_text, skapad_at) "
                     "VALUES (?, ?, 'application/pdf', 10, 'a.pdf', ?, 'Text i filen.', '2027-02-01')", (hid, "1" * 64, roll))
        nya.append(hid)
    assert sorted(s.sekretess_att_prova(conn, datetime(2027, 3, 1, 12))) == nya


def test_lage_visar_sekretessteget(tmp_path, seedmall):
    conn = _db(tmp_path, seedmall)
    hid = _med_text(conn)[-1]
    nu = datetime.now(timezone.utc).isoformat()
    conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('ai_puls', ?)", (nu,))
    conn.execute("UPDATE handling SET process_kod = COALESCE(process_kod, '1.1'), granskad_av = NULL, sekretess_ai_at = NULL, "
                 "sekretess_ai_begard_at = NULL WHERE id = ?", (hid,))
    assert conn.execute("SELECT MIN(skapad_at) FROM fil WHERE handling_id = ?", (hid,)).fetchone()[0] > nu[:10], "filen är ny"
    h = dict(conn.execute("SELECT * FROM handling WHERE id = ?", (hid,)).fetchone())
    lage = ai_lage(conn, h)
    assert lage["kod"] == "arbetar" and lage["steg"] == 2
    h["sekretess_ai_at"] = nu
    assert ai_lage(conn, h)["kod"] == "klar"
    # Nattläget: inget sekretessteg nu, så ingen snurra som väntar till natten.
    h["sekretess_ai_at"] = None
    conn.execute("INSERT INTO installning (nyckel, varde) VALUES ('sekretess_tid', 'arbetstid')")
    assert ai_lage(conn, h)["kod"] == "klar"


def test_installningen_sparas(env):
    client, db = env
    logga_in(client, "ADMIN")
    s_ = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert s_.select_one("#ai-arbetstid input[name=sekretess_tid][value=direkt][checked]")
    csrf = {"X-CSRF": client.cookies.get("csrf")}
    r = client.post("/api/installningar/uppgifter", data={"sekretess_tid": "arbetstid"}, headers=csrf)
    assert r.status_code in (200, 204)
    s_ = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert s_.select_one("#ai-arbetstid input[name=sekretess_tid][value=arbetstid][checked]")
    assert client.post("/api/installningar/uppgifter", data={"sekretess_tid": "x"}, headers=csrf).status_code == 400
