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
    html = client.get(f"/begaran/{bid}").text
    assert f'hx-get="/begaran/{bid}/ai-lage"' in html and "Du kan lämna sidan" in html
    r = client.get(f"/begaran/{bid}/ai-lage", headers={"HX-Request": "true"})
    assert r.status_code == 204
    with c:
        c.execute("UPDATE begaran SET ai_forslag_at = ?, ai_sokord = '[\"protokoll\"]' WHERE id = ?",
                  (datetime.now(timezone.utc).isoformat(), bid))
    c.close()
    r = client.get(f"/begaran/{bid}/ai-lage", headers={"HX-Request": "true"})
    assert r.headers.get("HX-Refresh") == "true"
    html = client.get(f"/begaran/{bid}").text
    assert "AI-stödet sökte på" in html and "protokoll" in html and "Du kan lämna sidan" not in html
