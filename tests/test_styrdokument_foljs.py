"""Systemet följer styrdokumenten (genomgången 2026-11-04): det som mallarna i content/dokument säger att diariet gör
ska diariet också göra. Via HTTP (AGENTS.md T1), med fel roll där det finns en (T3)."""
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401
from test_styrdokument import _h
from test_styrdokument_publicering import _registrera


def _avgift_notis(client):
    s = BeautifulSoup(client.get("/installningar").text, "html.parser")
    n = s.select_one("#avgifter #avgift-beslut")
    return n.get_text(" ", strip=True) if n else ""


def test_andrade_avgifter_kraver_ett_nytt_beslut(env):
    """beslut_avgifter: "Beloppen i punkt 1 kommer från inställningarna i diariet när beslutet skrevs ut. Ändras
    beloppen i diariet, ska styrelsen fatta ett nytt beslut." Inställningar säger nu om beloppen stämmer med beslutet."""
    client, db = env
    logga_in(client, "ADMIN")
    assert "inte fastställt" in _avgift_notis(client)
    import sqlite3
    fore = sqlite3.connect(db).execute("SELECT varde FROM installning WHERE nyckel = 'avgift_kopia_kr_per_sida'").fetchone()[0]
    _registrera(client, "beslut_avgifter")
    assert _avgift_notis(client).startswith("Beloppen är de som står i")
    r = client.post("/api/installningar/uppgifter", data={"avgift_kopia_kr_per_sida": str(int(fore) + 1)}, headers=_h(client))
    assert r.status_code < 400, r.text[:300]
    text = _avgift_notis(client)
    assert "inte de som står i" in text and "nytt beslut" in text
    # Tillbaka till beloppen i beslutet: notisen säger att de stämmer igen.
    client.post("/api/installningar/uppgifter", data={"avgift_kopia_kr_per_sida": fore}, headers=_h(client))
    assert _avgift_notis(client).startswith("Beloppen är de som står i")
