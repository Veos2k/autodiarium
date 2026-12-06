"""Var man klagar på ett beslut om registerutdrag (beslut av användaren 2026-12-06: "find out what the law says and
implement it accordingly"; beslut: docs/plan/2026-12-05_genomgang_fel.md, G50).

Skolan är en enskild huvudman. Den jämställs med en myndighet bara när OSL tillämpas (2 kap. 3 a § OSL). Ett beslut
enligt artikel 15 kan överklagas bara när en myndighet har fattat det (7 kap. 2 § dataskyddslagen), och andra beslut
enligt dataskyddsförordningen får inte överklagas (7 kap. 5 §). Beslutet ska i stället säga att den registrerade kan
klaga hos IMY och gå till domstol (artikel 12.4, 77 och 79)."""
from test_genomgang_begaran import _beslut_pdf, _fatta_json, _filer, _gdpr_begaran, html
from test_ui_flows import env, logga_in  # noqa: F401


def _delvis(client, db):
    beg = _gdpr_begaran(db)
    r = _fatta_json(client, beg, "DELVIS_AVSLAG", fil_ids=_filer(db, beg), lagrum=["OSL 23:2 st.2"],
                    motivering="Uppgifter om en annan elev kan skada eleven.")
    assert r.status_code == 200, r.text
    return beg, r.json()["beslut_id"]


def test_delvis_avslag_pa_registerutdrag_sager_imy_och_domstol_inte_kammarratten(env):
    client, db = env
    _, bid = _delvis(client, db)
    t = _beslut_pdf(client, bid)
    assert "Beslutet kan inte överklagas" in t and "7 kap. 2 § dataskyddslagen" in t
    assert "Integritetsskyddsmyndigheten (IMY)" in t and "allmän domstol" in t and "artikel 79" in t
    assert "Så överklagar du" not in t and "ammarrätten" not in t and "tre veckor" not in t


def test_ett_beslut_om_registerutdrag_kan_inte_registreras_som_overklagat(env):
    """Registratorn får inget Registrera överklagande för ett registerutdrag, och sidan säger vad som gäller."""
    client, db = env
    beg, _ = _delvis(client, db)
    logga_in(client, "ADMIN")
    s = html(client, f"/begaran/{beg}")
    kort = s.find(id="overklagande")
    assert kort is not None and not kort.find("a", href=f"/begaran/{beg}/overklaga")
    assert "IMY" in kort.get_text(" ")
    sida = html(client, f"/begaran/{beg}/overklaga").get_text(" ")
    assert "kan inte överklagas" in sida and "IMY" in sida
    r = client.post(f"/api/begaran/{beg}/overklagande", data={"kom_in": "2026-12-06", "fick_del": "2026-12-06"},
                    files={"fil": ("o.txt", b"Jag overklagar", "text/plain")},
                    headers={"X-CSRF": client.cookies.get("csrf", "")})
    assert r.status_code == 400 and "kan inte överklagas" in r.text, r.text


def test_begaran_om_allman_handling_har_kvar_overklagandet(env):
    """Negativt: en vanlig begäran (TF) överklagas fortfarande till kammarrätten."""
    client, db = env
    r = _fatta_json(client, 3, "DELVIS_AVSLAG", fil_ids=_filer(db, 3), lagrum=["OSL 23:2 st.2"],
                    motivering="Uppgifterna om eleven kan skada eleven.")
    assert r.status_code == 200, r.text
    t = _beslut_pdf(client, r.json()["beslut_id"])
    assert "Så överklagar du" in t and "ammarrätten" in t and "dataskyddslagen" not in t
    logga_in(client, "ADMIN")
    assert html(client, "/begaran/3").find("a", href="/begaran/3/overklaga")


def test_gdpr_tidsmal_manadsslut_och_arsskifte():
    """GDPR-tidsmål (1 månad) klarar både 31 jan -> 28 feb och 31 dec -> 31 jan nästa år."""
    import sqlite3
    from datetime import datetime
    from diarium import db as dmod, service
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    dmod.init_db(conn)
    for now, vantat in ((datetime(2027, 1, 31, 10, 0, 0), "2027-02-28"),
                        (datetime(2027, 12, 31, 10, 0, 0), "2028-01-31")):
        bid, _ = service.begaran_skapa(conn, text="Test GDPR begäran", kanal="epost", typ="GDPR", now=now)
        row = conn.execute("SELECT tidsmal_at FROM begaran WHERE id = ?", (bid,)).fetchone()
        assert row and vantat in row["tidsmal_at"], (now, row["tidsmal_at"])
    conn.close()
