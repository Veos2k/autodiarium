"""Diariemappen öppnas när ingen registrator är inne (docs/plan/2026-12-23_diariemapp_registrator_borta.md, BO1–BO9)."""
import os
import sys
import time
from datetime import datetime
from types import SimpleNamespace

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_diariemapp import dm, lage  # noqa: E402,F401
from test_diariemapp_rutter import nu_utc, post, satt  # noqa: E402
from test_ui_flows import env, logga_in  # noqa: E402,F401

from diarium import db, diariemapp  # noqa: E402

SE = diariemapp.SE
# Fredag 3 januari 2031. Måndag 6 januari är trettondedag jul, så nästa arbetsdag är tisdag 7 januari.
FREDAG, TISDAG_KVALL, ONSDAG_NATT = datetime(2031, 1, 3, 10, tzinfo=SE), datetime(2031, 1, 7, 23, 50, tzinfo=SE), datetime(2031, 1, 8, 0, 5, tzinfo=SE)


@pytest.fixture
def klocka(dm, monkeypatch):  # noqa: F811
    """klocka(tid): loggen och vakten tror att klockan är tid."""
    nu = SimpleNamespace(tid=None)
    borta = diariemapp.registrator_borta
    monkeypatch.setattr(db, "time", SimpleNamespace(strftime=time.strftime, gmtime=lambda: nu.tid.utctimetuple(), time=time.time))
    monkeypatch.setattr(diariemapp, "registrator_borta", lambda conn, _=None: borta(conn, nu.tid))

    def stall(tid):
        nu.tid = tid
    stall(FREDAG)
    lage(dm.conn, "pa")
    satt(dm.conn, "diariemapp_senast", nu_utc(1))
    return stall


def _pa(dm, dagar="1"):  # noqa: F811
    logga_in(dm.client, "SYSADMIN")
    r = post(dm.client, "/api/installningar/diariemapp", {"diariemapp_oppna_arbetsdagar": dagar})
    assert r.status_code == 200, r.text


def _svar(dm):  # noqa: F811
    r = dm.client.get("/diariemapp/vakt")
    assert set(r.json()) == {"status", "minuter"}, "adressen utan inloggning säger inte varför"
    return r.json()["status"]


def test_mappen_oppnas_natten_efter_en_arbetsdag_utan_registrator_och_stangs_nar_nagon_ar_tillbaka(dm, klocka):  # noqa: F811
    _pa(dm)
    logga_in(dm.client, "ADMIN")
    assert _svar(dm) == "ok"
    klocka(TISDAG_KVALL)  # helgen och trettondagen räknas inte, och tisdagen är inte slut
    assert _svar(dm) == "ok"
    klocka(ONSDAG_NATT)
    assert _svar(dm) == "manuell"
    logga_in(dm.client, "BESLUTSFATTARE")  # rektorn registrerar inte
    assert _svar(dm) == "manuell"
    logga_in(dm.client, "ADMIN")
    assert _svar(dm) == "ok"


def test_en_oppen_flik_haller_inte_mappen_stangd(dm, klocka):  # noqa: F811
    _pa(dm)
    logga_in(dm.client, "ADMIN")
    klocka(ONSDAG_NATT)
    for sida in ("/", "/idag", "/diariemapp"):
        dm.client.get(sida)
    assert _svar(dm) == "manuell"


def test_av_fran_borjan_och_fler_dagar_vantar_langre(dm, klocka):  # noqa: F811
    logga_in(dm.client, "ADMIN")
    klocka(ONSDAG_NATT)
    assert _svar(dm) == "ok"
    klocka(FREDAG)
    _pa(dm, "2")
    logga_in(dm.client, "ADMIN")
    klocka(ONSDAG_NATT)
    assert _svar(dm) == "ok"
    klocka(datetime(2031, 1, 9, 0, 5, tzinfo=SE))
    assert _svar(dm) == "manuell"


def test_oppnas_ocksa_nar_mappen_inte_uppdateras_men_aldrig_i_laget_av(dm, klocka):  # noqa: F811
    _pa(dm)
    logga_in(dm.client, "ADMIN")
    klocka(ONSDAG_NATT)
    satt(dm.conn, "diariemapp_senast", nu_utc(120))
    assert _svar(dm) == "manuell"
    lage(dm.conn, "av")
    assert _svar(dm) == "av"


def test_servern_kan_stalla_in_dagarna_och_sidan_visar_det(dm, klocka, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DIARIUM_DIARIEMAPP_OPPNA_ARBETSDAGAR", "1")
    logga_in(dm.client, "ADMIN")
    klocka(ONSDAG_NATT)
    assert _svar(dm) == "manuell"
    logga_in(dm.client, "SYSADMIN")
    sida = BeautifulSoup(dm.client.get("/installningar").text, "html.parser")
    assert sida.find(id="diariemapp_oppna_arbetsdagar")["placeholder"] == "1 (från servern)"
    assert "ingen registrator har varit inne sedan 2031-01-03" in sida.find(id="diariemapp-status").get_text(" ", strip=True)


@pytest.mark.parametrize("varde", ["21", "-1", "en"])
def test_fel_antal_dagar(dm, varde):  # noqa: F811
    logga_in(dm.client, "SYSADMIN")
    r = post(dm.client, "/api/installningar/diariemapp", {"diariemapp_oppna_arbetsdagar": varde})
    assert r.status_code == 400 and r.headers["X-Fel-Falt"] == "diariemapp_oppna_arbetsdagar"


def test_las_mig_forst_sager_nar_mappen_oppnas(dm):  # noqa: F811
    antal = {"arenden": 1, "handlingar": 2, "filer": 3}
    assert "registrator har varit inne" not in diariemapp.las_mig_text(dm.conn, antal, "i dag", "v1")
    satt(dm.conn, "diariemapp_oppna_arbetsdagar", "1")
    assert "när ingen registrator har varit inne i Autodiarium på en hel arbetsdag" in " ".join(diariemapp.las_mig_text(dm.conn, antal, "i dag", "v1").split())
