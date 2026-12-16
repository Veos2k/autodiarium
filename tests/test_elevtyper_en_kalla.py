"""Elevärendetyperna ska bara finnas på ett ställe (fynd 4, 2026-12-16)."""
from diarium import service, soklista, bladdra


def test_nya_elevarendetyper_kommer_med_i_alla_gates(monkeypatch):
    monkeypatch.setattr(service, "ELEVARENDE_TYPER", tuple(service.ELEVARENDE_TYPER) + ("NY_ELEVTYP",))
    assert "'NY_ELEVTYP'" in service.elevarende_ids_sql()
    assert "'NY_ELEVTYP'" in soklista.inte_elev_sql()
    assert "'NY_ELEVTYP'" in bladdra._inte_elevarende()
