"""Inga sökord i det som går till personen (användaren 2026-11-14: "keep the names out of the answer").
Sökorden är ofta en elevs namn. De står kvar på sidan för den som arbetar med begäran."""
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401
from diarium.service import utan_sokord


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def test_utan_sokord_tar_bort_bara_sokorden():
    assert utan_sokord("diariet, både uppgifterna och dokumentens text (sökord: anders)") == \
        "diariet, både uppgifterna och dokumentens text"
    assert utan_sokord("diariet (uppgifterna om handlingarna och texten i dem, sökord: Mikael Andersson, 7b)") == \
        "diariet (uppgifterna om handlingarna och texten i dem)"
    assert utan_sokord("Vi har sökt i e-posten, Sökord: Kalle 8a. Vi hittade inget.") == \
        "Vi har sökt i e-posten. Vi hittade inget."
    assert utan_sokord("Hej Anders Berg,") == "Hej Anders Berg,"
    assert utan_sokord(None) is None


def test_svaret_till_personen_har_inga_sokord_hela_vagen(env):
    """Över HTTP (T1): en äldre notering med sökord, och sökord som någon skriver själv, kommer inte med i svaret,
    varken i det som sparas, i det som visas för att skickas eller i förslaget på sidan."""
    client, db = env
    c = sqlite3.connect(db)
    bid = c.execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_GDPR' "
                    "AND b.status = 'NY' AND NOT EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id) "
                    "ORDER BY b.id").fetchone()[0]
    c.execute("UPDATE begaran SET kontroll_notering = ?, ai_sokord = ? WHERE id = ?",
              ("diariet, både uppgifterna och dokumentens text (sökord: Kalle Elevsson)", '["Kalle Elevsson"]', bid))
    c.commit()
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    falt = s.find(attrs={"name": "sokta"})
    assert falt is not None and "Kalle" not in (falt.get("value") or falt.get_text()), "förslaget har inga sökord"
    svar = s.find("textarea", attrs={"name": "svar"})
    assert svar is not None and "Kalle" not in svar.get_text()
    r = client.post(f"/api/begaran/{bid}/inga-handlingar",
                    data={"sokta": "e-posten (sökord: Kalle Elevsson)", "svar": "Vi har sökt i e-posten (sökord: Kalle Elevsson)."},
                    headers=_h(client))
    assert r.status_code == 200, r.text
    r = client.post(f"/api/begaran/{bid}/skicka", data={"text": "Vi har sökt i e-posten, sökord: Kalle Elevsson."},
                    headers=_h(client))
    assert r.status_code == 200, r.text
    hid = c.execute("SELECT svar_handling_id FROM begaran WHERE id = ?", (bid,)).fetchone()[0]
    sparat = c.execute("SELECT extraherad_text FROM fil WHERE handling_id = ?", (hid,)).fetchone()[0]
    assert "Kalle" not in sparat and "sökord" not in sparat.lower()
    sida = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    panel = sida.select_one("#skicka-sjalv textarea")
    assert panel is not None and "Kalle" not in panel.get_text()
    # Sökorden finns kvar för den som arbetar med begäran (de står på sidan), men inte i texten till personen.
    assert "Kalle" in (c.execute("SELECT ai_sokord FROM begaran WHERE id = ?", (bid,)).fetchone()[0] or "")
