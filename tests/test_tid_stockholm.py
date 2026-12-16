"""Datum ska jämföras i svensk tid, inte i serverns tidszon (fynd 5, 2026-12-16)."""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from diarium import service


class _Rad(dict):
    pass


class _Res:
    def fetchone(self):
        return {"id": 1, "namn": "Eva Ersättare", "roll": "ADMIN", "aktiv": 1}


class _Conn:
    def execute(self, sql, params=()):
        assert "anvandare" in sql
        return _Res()


def test_chattens_semesterdatum_anvander_stockholmstid(monkeypatch):
    from diarium import chatt_installningar
    idag = date.today()
    imorgon_plus = idag + timedelta(days=5)
    nu_sthlm = datetime.combine(idag + timedelta(days=10), time(12), tzinfo=ZoneInfo("Europe/Stockholm"))
    monkeypatch.setattr(service, "stockholm_now", lambda: nu_sthlm)
    user = {"id": 2, "roll": "BESLUTSFATTARE", "rollkod": "BESLUTSFATTARE", "sysadmin": False}
    svar, bekraftelse = chatt_installningar.bekrafta_installning(
        _Conn(), user, {"nyckel": "konto_franvaro", "varde": imorgon_plus.isoformat(), "ersattare_id": "1"})
    assert "fel" in svar and "passerat" in svar["fel"], svar
    assert bekraftelse is None


def test_eht_forfallna_raknas_i_stockholmstid(monkeypatch):
    from diarium import eht_chatt
    idag = date.today()
    imorgon = idag + timedelta(days=1)
    nu_sthlm = datetime.combine(idag + timedelta(days=2), time(12), tzinfo=ZoneInfo("Europe/Stockholm"))
    monkeypatch.setattr(service, "stockholm_now", lambda: nu_sthlm)

    class R:
        def __init__(self, v): self.v = v
        def fetchone(self): return self.v
        def fetchall(self): return self.v

    class C:
        def execute(self, sql, params=()):
            if "FROM arende_uppgift" in sql:
                return R([(imorgon.isoformat(),)])
            return R((0,))

    ut = eht_chatt.vantar_pa_mig(C(), {"id": 1})
    assert ut["forsenade"] == 1, ut
