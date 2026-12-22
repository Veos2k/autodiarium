"""Den öppna demon på internet: knappen för systemadministratören gav vem som helst åtkomst till mapparna på datorn
som kör demon, och registratorn kunde byta e-postserver (granskningen 2026-12-22, P0)."""
import pytest
from bs4 import BeautifulSoup

from tests.test_ui_flows import env  # noqa: F401


@pytest.fixture
def demo(env, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DIARIUM_DEMO", "1")
    monkeypatch.delenv("DIARIUM_DEMO_SYSADMIN", raising=False)
    return env[0]


def _knappar(client):
    soup = BeautifulSoup(client.get("/inlogg").text, "html.parser")
    return {f.get_text(" ", strip=True): f.find("input", {"name": "anvandare_id"})["value"]
            for f in soup.select("form.demo-inlogg")}


def _sam(knappar):
    return next(v for k, v in knappar.items() if "Sam Systemadmin" in k)


def test_ingen_systemadministrator_i_den_oppna_demon(demo, monkeypatch):
    assert not any("Sam Systemadmin" in k for k in _knappar(demo))
    monkeypatch.setenv("DIARIUM_DEMO_SYSADMIN", "1")
    sam = _sam(_knappar(demo))
    monkeypatch.delenv("DIARIUM_DEMO_SYSADMIN")
    assert demo.post("/inlogg/demo", data={"anvandare_id": sam}, follow_redirects=False).status_code == 403
    assert demo.post("/inlogg", data={"namn": "Sam Systemadmin", "token": "sysadmin-token"},
                     follow_redirects=False).status_code == 401
    assert demo.get("/api/installningar/inlamningsmappar/bladdra?sokvag=/",
                    headers={"Authorization": "Bearer sysadmin-token"}).status_code == 401


def test_en_pagaende_inloggning_slutar_galla(demo, monkeypatch):
    monkeypatch.setenv("DIARIUM_DEMO_SYSADMIN", "1")
    demo.post("/inlogg/demo", data={"anvandare_id": _sam(_knappar(demo))}, follow_redirects=False)
    vag = "/api/installningar/inlamningsmappar/bladdra?sokvag=/"
    assert demo.get(vag).status_code == 200
    monkeypatch.delenv("DIARIUM_DEMO_SYSADMIN")
    assert demo.get(vag).status_code == 401


def test_registratorn_i_demon_byter_inte_epostserver(demo):
    demo.post("/inlogg/demo", data={"anvandare_id": next(v for k, v in _knappar(demo).items() if "Rita" in k)})
    h = {"X-CSRF": demo.cookies.get("csrf", "")}
    for vag in ("/api/installningar/epost", "/api/installningar/epost/prov", "/api/installningar/skolregister",
                "/api/installningar/skolregister/hamta"):
        r = demo.post(vag, data={"smtp_host": "mejl.exempel.se"}, headers=h)
        assert r.status_code == 403 and "demo" in r.text.lower(), vag


def test_utanfor_demon_ar_allt_som_forut(env, monkeypatch):  # noqa: F811
    monkeypatch.delenv("DIARIUM_DEMO", raising=False)
    assert env[0].get("/api/installningar/inlamningsmappar/bladdra?sokvag=/",
                      headers={"Authorization": "Bearer sysadmin-token"}).status_code == 200
