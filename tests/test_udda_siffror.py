"""Tecken som "²" räknas som siffror av str.isdigit() men går inte att göra till tal med int().
Diariet ska svara med ett vanligt fel eller strunta i värdet, aldrig med serverfel (2026-10-07)."""
import pytest

from test_ui_flows import env, logga_in  # noqa: F401

UDDA = ["²", "³", "①"]


@pytest.mark.parametrize("udda", UDDA)
def test_sidor_med_udda_siffror_i_adressen_ger_inte_serverfel(env, udda):
    client, _db = env
    logga_in(client, "ADMIN")
    for url in (f"/sok?tagg={udda}", f"/skapa?nya={udda}&fanns={udda}", f"/handlingar/1?arende={udda}",
                f"/handlingar/1?skapa=1&fran_arende={udda}"):
        r = client.get(url, headers={"Accept": "text/html"})
        assert r.status_code < 500, (url, r.status_code)


@pytest.mark.parametrize("udda", UDDA)
def test_installningar_med_udda_siffror_ger_ett_vanligt_fel(udda):
    from diarium import backup
    with pytest.raises(ValueError):
        backup.validera("backup_dagar", udda)


@pytest.mark.parametrize("udda", UDDA)
def test_bevarandetid_med_udda_siffror_ger_ett_vanligt_fel(udda):
    from diarium import ihp
    with pytest.raises(ValueError):
        ihp.tolka_formular({"p_1.1_bevarandetid": udda}, {"processer": [{"kod": "1.1"}]})
