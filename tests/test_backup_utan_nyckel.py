"""Utan krypteringsnyckel erbjuds ingen krypterad export, och felet är begripligt (nattestet 2026-10-03)."""
import pytest
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def test_utan_nyckel_ingen_kryssruta(env, monkeypatch):
    monkeypatch.delenv("DIARIUM_BACKUP_MOTTAGARE", raising=False)
    monkeypatch.delenv("DIARIUM_BACKUP_LOSENFIL", raising=False)
    client, _db = env
    logga_in(client, "SYSADMIN")
    s = BeautifulSoup(client.get("/sakerhetskopia").text, "html.parser")
    assert s.select_one("input#krypterad") is None
    assert "ingen krypteringsnyckel är inställd" in s.get_text()


def test_med_nyckel_kryssruta(env, monkeypatch):
    monkeypatch.setenv("DIARIUM_BACKUP_LOSENFIL", "/finns/inte")
    client, _db = env
    logga_in(client, "SYSADMIN")
    s = BeautifulSoup(client.get("/sakerhetskopia").text, "html.parser")
    assert s.select_one("input#krypterad[checked]") is not None


def test_felet_namnger_inga_miljovariabler(tmp_path, monkeypatch):
    from diarium import export
    monkeypatch.delenv("DIARIUM_BACKUP_MOTTAGARE", raising=False)
    monkeypatch.delenv("DIARIUM_BACKUP_LOSENFIL", raising=False)
    with pytest.raises(OSError) as fel:
        export.exportera(str(tmp_path / "d.db"), None, str(tmp_path), krypterad=True)
    assert "DIARIUM_" not in str(fel.value) and "krypteringsnyckel" in str(fel.value)
