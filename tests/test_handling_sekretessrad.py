"""Sekretessraden på handlingssidan: när markeringen kom vid intaget ska den inte säga att AI-stödet
ska läsa handlingen först (användaren 2026-10-11)."""
import sqlite3

from bs4 import BeautifulSoup
from test_ui_flows import env, logga_in  # noqa: F401


def test_markering_fran_intaget_sags_som_den_ar(env):
    client, db = env
    c = sqlite3.connect(db)
    hid = c.execute("SELECT id FROM handling WHERE sekretess_lagrum LIKE '%OSL 23:2 st.2%' AND sekretess_ai_at IS NULL").fetchone()[0]
    utan = c.execute("SELECT id FROM handling WHERE COALESCE(sekretess_lagrum, '[]') = '[]' AND sekretess_ai_at IS NULL").fetchone()[0]
    logga_in(client, "ADMIN")
    rad = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser").select_one("#ai-sekretess")
    text = rad.get_text(" ", strip=True)
    assert "vid intaget" in text and "OSL 23:2 st.2" in text
    assert "när det har läst handlingen" not in text
    assert rad.button.get_text(strip=True) == "Pröva igen"
    # Utan markering: AI-stödet har inte prövat än, och det sägs.
    rad = BeautifulSoup(client.get(f"/handlingar/{utan}").text, "html.parser").select_one("#ai-sekretess")
    assert "när det har läst handlingen" in rad.get_text(" ", strip=True) and rad.button.get_text(strip=True) == "Pröva nu"
