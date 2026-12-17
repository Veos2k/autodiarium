"""Tester för 7-dagarsinloggning (kom_ihag) och betrodd webbläsare för 2FA (lita_pa / betrodd_webb).

Plan: docs/plan/2026-12-17_inlogg_vecka_och_betrodd_webblasare.md.
"""
import re
from datetime import timedelta

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from diarium import auth, export, konto
from diarium.db import connect
from test_konto import _ny_anvandare, _webb


def _aktivera_konto(db, epost="vera@skola.se"):
    c, aid, lank = _ny_anvandare(db, epost)
    with c:
        losen = konto.visa_losenord(c, konto.hitta_lank(c, lank))
        c.execute(
            "UPDATE anvandare SET epost_verifierad_at = '2026-01-01T00:00:00Z', "
            "aterhall_epost = ?, aterhall_verifierad_at = '2026-01-01T00:00:00Z', "
            "aktiverad_at = '2026-01-01T00:00:00Z', forsta_inlogg_utan_kod_till = NULL, "
            "forsta_inlogg_hash = NULL WHERE id = ?",
            ("reserv-" + epost, aid),
        )
    return c, aid, losen


def _set_cookie(resp, namn):
    return next((h for h in resp.headers.get_list("set-cookie") if h.startswith(f"{namn}=")), None)


def test_kryssrutor_pa_inlogg_ar_urkryssade_som_standard(tmp_path, monkeypatch):
    client, _ = _webb(tmp_path, monkeypatch)
    soup = BeautifulSoup(client.get("/inlogg").text, "html.parser")
    kom = soup.find("input", {"type": "checkbox", "name": "kom_ihag"})
    lita = soup.find("input", {"type": "checkbox", "name": "lita_pa"})
    assert kom is not None and not kom.has_attr("checked")
    assert lita is not None and not lita.has_attr("checked")
    hjalp = soup.find(id="lita-pa-hjalp")
    assert hjalp is not None and "egen dator" in hjalp.get_text()


def test_stanna_inloggad_i_7_dagar_och_overlever_inaktivitet_och_annan_inloggning(tmp_path, monkeypatch):
    client, db = _webb(tmp_path, monkeypatch)
    c, aid, losen = _aktivera_konto(db, "vecka@skola.se")
    _, aid2, losen2 = _aktivera_konto(db, "annan@skola.se")
    monkeypatch.setenv("DIARIUM_SMTP_HOST", "smtp.example")
    skickat = []
    monkeypatch.setattr("diarium.epost.skicka", lambda till, amne, text, **k: skickat.append((till, amne, text)))

    r = client.post(
        "/inlogg",
        data={"epost": "vecka@skola.se", "losenord": losen, "kom_ihag": "1"},
        follow_redirects=False,
    )
    assert r.status_code == 303 and r.headers["location"] == "/inlogg/kod"
    kod = re.search(r"kod är: (\d{6})", skickat[-1][2]).group(1)
    r_ok = client.post("/inlogg/kod", data={"kod": kod}, follow_redirects=False)
    assert r_ok.status_code == 303
    tok_hdr = _set_cookie(r_ok, "token")
    csrf_hdr = _set_cookie(r_ok, "csrf")
    assert tok_hdr and f"max-age={7 * 86400}" in tok_hdr.lower()
    assert csrf_hdr and f"max-age={7 * 86400}" in csrf_hdr.lower()
    assert _set_cookie(r_ok, "betrodd_webb") is None

    # Simulera att 3 dygn har gått (långt över 2 h inaktivitet och 12 h max): fortfarande inloggad!
    t0 = auth._nu()
    monkeypatch.setattr(auth, "_nu", lambda: t0 + timedelta(days=3))
    # En annan användares nya session får inte städa bort giltiga 7-dagarssessioner.
    auth.skapa(c, aid2)
    assert client.get("/").status_code == 200

    # Efter 7 dygn + 1 minut har sessionen gått ut.
    monkeypatch.setattr(auth, "_nu", lambda: t0 + timedelta(days=7, minutes=1))
    r_ut = client.get("/", follow_redirects=False)
    assert r_ut.status_code == 303 and "/inlogg" in r_ut.headers["location"]
    c.close()


def test_vanlig_inloggning_utan_kom_ihag_behaller_2h_och_sessionskaka(tmp_path, monkeypatch):
    client, db = _webb(tmp_path, monkeypatch)
    c, _, losen = _aktivera_konto(db, "kort@skola.se")
    monkeypatch.setenv("DIARIUM_SMTP_HOST", "smtp.example")
    skickat = []
    monkeypatch.setattr("diarium.epost.skicka", lambda till, amne, text, **k: skickat.append((till, amne, text)))

    client.post("/inlogg", data={"epost": "kort@skola.se", "losenord": losen}, follow_redirects=False)
    kod = re.search(r"kod är: (\d{6})", skickat[-1][2]).group(1)
    r_ok = client.post("/inlogg/kod", data={"kod": kod}, follow_redirects=False)
    tok_hdr = _set_cookie(r_ok, "token")
    assert tok_hdr and "max-age=" not in tok_hdr.lower()

    t0 = auth._nu()
    monkeypatch.setattr(auth, "_nu", lambda: t0 + timedelta(hours=3))
    r_ut = client.get("/", follow_redirects=False)
    assert r_ut.status_code == 303 and "/inlogg" in r_ut.headers["location"]
    c.close()


def test_betrodd_webblasare_permanent_2fa_och_sakerhetsgranser(tmp_path, monkeypatch):
    from diarium.api import app

    client, db = _webb(tmp_path, monkeypatch)
    c, aid, losen = _aktivera_konto(db, "lita@skola.se")
    _, aid2, losen2 = _aktivera_konto(db, "granne@skola.se")
    monkeypatch.setenv("DIARIUM_SMTP_HOST", "smtp.example")
    skickat = []
    monkeypatch.setattr("diarium.epost.skicka", lambda till, amne, text, **k: skickat.append((till, amne, text)))

    # 1. Logga in med båda rutorna ikryssade -> går igenom 2FA en gång och får betrodd_webb-kaka.
    r1 = client.post(
        "/inlogg",
        data={"epost": "lita@skola.se", "losenord": losen, "kom_ihag": "1", "lita_pa": "1"},
        follow_redirects=False,
    )
    assert r1.status_code == 303 and r1.headers["location"] == "/inlogg/kod"
    steg2_soup = BeautifulSoup(client.get("/inlogg/kod").text, "html.parser")
    lita_cb = steg2_soup.find("input", {"type": "checkbox", "name": "lita_pa"})
    assert lita_cb is not None and lita_cb.has_attr("checked")
    kod = re.search(r"kod är: (\d{6})", skickat[-1][2]).group(1)
    r_ok = client.post(
        "/inlogg/kod",
        data={"kod": kod, "lita_pa_synlig": "1", "lita_pa": "1"},
        follow_redirects=False,
    )
    assert r_ok.status_code == 303
    bw_hdr = _set_cookie(r_ok, "betrodd_webb")
    assert bw_hdr is not None
    assert "httponly" in bw_hdr.lower() and "path=/inlogg" in bw_hdr.lower()
    assert f"max-age={konto.BETRODD_WEBB_DAGAR * 86400}" in bw_hdr.lower()
    bw_val = r_ok.cookies.get("betrodd_webb")
    assert bw_val
    # Bara hashen i DB, aldrig klartextkakan (varken i tabell eller audit_logg).
    rader = c.execute("SELECT id_hash FROM betrodd_webblasare WHERE anvandare_id = ?", (aid,)).fetchall()
    assert len(rader) == 1 and bw_val not in rader[0][0]
    for row in c.execute("SELECT * FROM audit_logg"):
        assert bw_val not in str(row[:])

    # Mitt konto visar att en betrodd webbläsare finns.
    mk = client.get("/mitt-konto").text
    assert "1 betrodd webbläsare" in mk

    # 2. Vanlig utloggning + 10 dagar senare: 7-dagarssessionen är borta, men betrodd_webb hoppar över 2FA!
    client.get("/loggut", follow_redirects=False)
    assert client.cookies.get("betrodd_webb") == bw_val
    skickat.clear()
    # Fel lösenord släpper aldrig in trots betrodd webbläsare!
    assert client.post("/inlogg", data={"epost": "lita@skola.se", "losenord": "fel-fel-fel"}, follow_redirects=False).status_code == 401
    # Rätt lösenord loggar in direkt utan 2FA och förnyar 400-dagarskakan!
    r2 = client.post(
        "/inlogg",
        data={"epost": "lita@skola.se", "losenord": losen, "kom_ihag": "1"},
        follow_redirects=False,
    )
    assert r2.status_code == 303 and r2.headers["location"] != "/inlogg/kod"
    assert skickat == []
    assert _set_cookie(r2, "betrodd_webb") is not None
    assert "INLOGG_BETRODD_WEBBLASARE" in [r[0] for r in c.execute("SELECT atgard FROM audit_logg")]

    # 3. En annan användare i SAMMA webbläsare får INTE hoppa över 2FA (T3).
    client.get("/loggut", follow_redirects=False)
    r_ann = client.post("/inlogg", data={"epost": "granne@skola.se", "losenord": losen2}, follow_redirects=False)
    assert r_ann.status_code == 303 and r_ann.headers["location"] == "/inlogg/kod" and len(skickat) == 1

    # 4. En annan webbläsare med påhittad kaka får INTE hoppa över 2FA (T3).
    forfalskad = TestClient(app)
    forfalskad.cookies.set("betrodd_webb", "forfalskad-kaka-123", path="/inlogg")
    r_forf = forfalskad.post("/inlogg", data={"epost": "lita@skola.se", "losenord": losen}, follow_redirects=False)
    assert r_forf.status_code == 303 and r_forf.headers["location"] == "/inlogg/kod"

    # 5. Export inkluderar aldrig betrodd_webblasare.
    assert "betrodd_webblasare" not in export.tabeller(c)

    # 6. "Logga ut på alla enheter" återkallar alla betrodda webbläsare -> 2FA krävs igen!
    r3 = client.post("/inlogg", data={"epost": "lita@skola.se", "losenord": losen}, follow_redirects=False)
    assert r3.status_code == 303 and r3.headers["location"] != "/inlogg/kod"
    r_ut_alla = client.post(
        "/api/konto/loggut-overallt",
        headers={"X-CSRF": client.cookies.get("csrf", "")},
        follow_redirects=False,
    )
    assert r_ut_alla.status_code == 200
    assert c.execute("SELECT COUNT(*) FROM betrodd_webblasare WHERE anvandare_id = ?", (aid,)).fetchone()[0] == 0
    # Även om en kopia av den gamla kakan skickas in ska 2FA krävas nu.
    stulen = TestClient(app)
    stulen.cookies.set("betrodd_webb", bw_val, path="/inlogg")
    r_efter = stulen.post("/inlogg", data={"epost": "lita@skola.se", "losenord": losen}, follow_redirects=False)
    assert r_efter.status_code == 303 and r_efter.headers["location"] == "/inlogg/kod"
    c.close()


def test_losenordsbyte_aterkallar_betrodd_webblasare_och_lank_bevarar_val(tmp_path, monkeypatch):
    client, db = _webb(tmp_path, monkeypatch)
    c, aid, losen = _aktivera_konto(db, "lank@skola.se")
    monkeypatch.setenv("DIARIUM_SMTP_HOST", "smtp.example")
    skickat = []
    monkeypatch.setattr("diarium.epost.skicka", lambda till, amne, text, **k: skickat.append((till, amne, text)))

    # Logga in via mejllänk + "Skicka en ny kod" bevarar kom_ihag och lita_pa.
    client.post(
        "/inlogg",
        data={"epost": "lank@skola.se", "losenord": losen, "kom_ihag": "1", "lita_pa": "1"},
        follow_redirects=False,
    )
    client.post("/inlogg/kod/ny", follow_redirects=False)
    varde = re.search(r"/inlogg/lank/(\S+)", skickat[-1][2]).group(1)
    r_lank = client.post(f"/inlogg/lank/{varde}", follow_redirects=False)
    assert r_lank.status_code == 303
    assert f"max-age={7 * 86400}" in (_set_cookie(r_lank, "token") or "").lower()
    assert _set_cookie(r_lank, "betrodd_webb") is not None
    assert c.execute("SELECT COUNT(*) FROM betrodd_webblasare WHERE anvandare_id = ?", (aid,)).fetchone()[0] == 1

    # Lösenordsbyte på Mitt konto rensar betrodda webbläsare.
    with c:
        konto.byt_losenord(c, aid, losen)
    assert c.execute("SELECT COUNT(*) FROM betrodd_webblasare WHERE anvandare_id = ?", (aid,)).fetchone()[0] == 0
    c.close()
