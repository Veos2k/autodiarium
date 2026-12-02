"""Begäran: sidan visar att AI-stödet söker och laddas om när det är klart (användaren 2026-10-08)."""
import sqlite3
from datetime import datetime, timezone

from test_ui_flows import env, logga_in, rader  # noqa: F401


def test_ai_lage_svarar_204_tills_ai_stodet_ar_klart(env):
    client, db = env
    logga_in(client, "ADMIN")
    r = client.post("/api/begaran", data={"text": "Protokollen från januari", "kanal": "BREV", "typ": "TF"},
                    headers={"X-CSRF": client.cookies.get("csrf", "")})
    bid = rader(db, "SELECT MAX(id) FROM begaran")
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE begaran SET ai_forslag_at = NULL, ai_fel = NULL WHERE id = ?", (bid,))
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('ai_puls', ?)",
                  (datetime.now(timezone.utc).isoformat(),))
    # Ändrat medvetet (beslut av användaren 2026-12-02, docs/plan/2026-12-02_ai_status_i_fraga_ai.md):
    # Begäran skickar sin AI-status till Fråga AI via data-ai-jobb och /api/ai/aktivitet i stället för en snurrande toppnotis.
    html = client.get(f"/begaran/{bid}").text
    assert "data-ai-jobb=" in html and f"begaran:{bid}" in html and "Du kan lämna sidan" in html
    assert client.get(f"/api/ai/aktivitet?bevaka=begaran:{bid}").json()["jobb"][0]["status"] == "pagar"
    r = client.get(f"/begaran/{bid}/ai-lage", headers={"HX-Request": "true"})
    assert r.status_code == 204
    with c:
        c.execute("UPDATE begaran SET ai_forslag_at = ?, ai_sokord = '[\"protokoll\"]' WHERE id = ?",
                  (datetime.now(timezone.utc).isoformat(), bid))
    c.close()
    assert client.get(f"/api/ai/aktivitet?bevaka=begaran:{bid}").json()["jobb"][0]["status"] == "klar"
    r = client.get(f"/begaran/{bid}/ai-lage", headers={"HX-Request": "true"})
    assert r.headers.get("HX-Refresh") == "true"
    html = client.get(f"/begaran/{bid}").text
    assert "AI-stödet sökte på" in html and "protokoll" in html and "Du kan lämna sidan" not in html


# --- AI-stödet avbröt: sidan säger det högst upp och ger en knapp som kör om (användaren 2026-10-20) ---

def _begaran(client, db, text, kanal="BREV", typ="TF"):
    r = client.post("/api/begaran", data={"text": text, "kanal": kanal, "typ": typ},
                    headers={"X-CSRF": client.cookies.get("csrf", "")})
    assert r.status_code in (200, 201), r.text
    return rader(db, f"SELECT MAX(id) FROM begaran")


def test_ai_ej_levererat_sags_hogst_upp_och_knappen_finns(env):
    client, db = env
    logga_in(client, "ADMIN")
    bid = _begaran(client, db, "Protokollen från januari")
    html = client.get(f"/begaran/{bid}").text
    assert "AI-stödet har inte sökt efter några handlingar" in html
    assert f'hx-post="/api/begaran/{bid}/ai-sok"' in html
    # Ska syns högst upp, inte bara där listan skulle ha varit.
    assert html.find("AI-stödet har inte sökt efter några handlingar") < html.find("Vad begär personen")


def test_ai_fel_sags_hogst_upp_och_namner_orsaken(env):
    client, db = env
    logga_in(client, "ADMIN")
    bid = _begaran(client, db, "Mötet den 3 mars")
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE begaran SET ai_fel = ? WHERE id = ?", ("AI-stödet fick inget svar från modellen", bid))
    c.close()
    html = client.get(f"/begaran/{bid}").text
    assert "AI-stödet avbröt undersökningen" in html
    assert "AI-stödet fick inget svar från modellen" in html
    assert f'hx-post="/api/begaran/{bid}/ai-sok"' in html


def test_knappen_rensar_resultat_sa_att_ai_stodet_tar_begaran_igen(env):
    client, db = env
    logga_in(client, "ADMIN")
    bid = _begaran(client, db, "Brevet från rektorn")
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE begaran SET ai_forslag_at = ?, ai_sokord = ?, ai_sokplatser = ? WHERE id = ?",
                  ("2026-10-20T10:00:00", '["brev"]', "diariets uppgifter", bid))
    c.close()
    assert "AI-stödet sökte" in client.get(f"/begaran/{bid}").text
    r = client.post(f"/api/begaran/{bid}/ai-sok", headers={"X-CSRF": client.cookies.get("csrf", "")})
    assert r.status_code == 200, r.text
    # Kön plockar begäran igen när ai_forslag_at är NULL (service.begaran_vantande).
    assert rader(db, f"SELECT ai_forslag_at IS NULL FROM begaran WHERE id = {bid}") == 1
    assert rader(db, f"SELECT ai_sokord FROM begaran WHERE id = {bid}") is None
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = 'begaran' AND rad_id = '{bid}' "
                     f"AND efter LIKE '%ai_soker_igen%'") == 1


def test_knappen_galler_inte_for_avslutad_begaran(env):
    client, db = env
    logga_in(client, "ADMIN")
    bid = _begaran(client, db, "Ärendet som redan är klart")
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE begaran SET status = 'BESLUTAD' WHERE id = ?", (bid,))
    c.close()
    r = client.post(f"/api/begaran/{bid}/ai-sok", headers={"X-CSRF": client.cookies.get("csrf", "")})
    assert r.status_code == 400 and "avslutad" in r.text


def test_knappen_kraver_rattighet(env):
    client, db = env
    logga_in(client, "REVISOR")
    bid = rader(db, "SELECT MIN(id) FROM begaran")
    r = client.post(f"/api/begaran/{bid}/ai-sok", headers={"X-CSRF": client.cookies.get("csrf", "")})
    assert r.status_code == 403
