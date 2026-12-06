"""Sista kontrollen av genomgången 2026-12-05 (beslut: docs/plan/2026-12-05_genomgang_fel.md, G49)."""
from bs4 import BeautifulSoup

from test_backup_jobb import _kor, _mapp
from test_ui_flows import env, logga_in  # noqa: F401


def test_g49_kopians_namn_sager_att_tiden_ar_utc(env, tmp_path):
    """rut-sam-V7: kopians namn har tiden i UTC, sidan visar svensk tid. Den som letar upp filen på disken ska förstå
    varför det skiljer en eller två timmar."""
    client, db = env
    _mapp(db, tmp_path, backup_skicka="0")
    namn = _kor(db, "KOPIA")["resultat"]["kopia"]
    logga_in(client, "SYSADMIN")
    s = BeautifulSoup(client.get("/sakerhetskopia").text, "html.parser")
    rad = next(sm for sm in s.find_all("small") if namn in sm.get_text())
    assert "UTC" in rad.get_text(), rad
