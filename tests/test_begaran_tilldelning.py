"""En begäran som är flyttad till någon står hos den personen (användaren 2026-11-12, regel B).

Rita ber Bo ta hand om begäran: den står hos honom. Bo skickar tillbaka den med en kommentar: den ska bara stå hos Rita,
inte hos båda (det var felet på demon med 2026-0003). Den som får besluta ser den igen när listan är klar för prövning.
Plan: docs/plan/2026-11-12_kalendarium_och_begaran.md, regel K5.
"""
import os
import re
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401


def _h(client):
    return {"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"}


def _post(client, vag, data):
    return client.post(vag, data=data, headers=_h(client))


def _vanta_pa_dig(client, bid):
    """Står begäran i Väntar på dig för den som är inloggad? Punkten kan peka på begäran eller på Beslut."""
    s = BeautifulSoup(client.get("/").text, "html.parser")
    ruta = s.select_one("#att-gora")
    assert ruta is not None
    return any(re.match(rf"^/(begaran|beslut)/{bid}(#|$)", a.get("href", "")) for a in ruta.select("a[href]"))


def _personer(db):
    import sqlite3
    c = sqlite3.connect(db)
    try:
        bo = c.execute("SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' ORDER BY id LIMIT 1").fetchone()[0]
        rita = c.execute("SELECT id FROM anvandare WHERE roll = 'ADMIN' ORDER BY id LIMIT 1").fetchone()[0]
        utan = c.execute("SELECT b.id FROM begaran b WHERE b.status = 'NY' AND NOT EXISTS (SELECT 1 FROM "
                         "begaran_handling bh WHERE bh.begaran_id = b.id) ORDER BY b.id LIMIT 1").fetchone()
        med = c.execute("SELECT b.id FROM begaran b WHERE b.status = 'NY' AND b.sokning_intygad_at IS NULL AND EXISTS "
                        "(SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id) ORDER BY b.id LIMIT 1").fetchone()
        return bo, rita, (utan[0] if utan else None), (med[0] if med else None)
    finally:
        c.close()


def test_begaran_star_bara_hos_den_som_den_ar_flyttad_till(env):
    client, db = env
    bo, rita, utan, med = _personer(db)
    bid = utan or med
    assert bid, "seed har en öppen begäran"
    # Rita tar den själv, så att den inte längre är allas.
    logga_in(client, "ADMIN")
    assert _post(client, f"/api/begaran/{bid}/kommentar",
                 {"text": "Jag tar den här.", "tilldela": str(rita)}).status_code == 200
    logga_in(client, "BESLUTSFATTARE")
    assert not _vanta_pa_dig(client, bid), "den som får besluta ska inte se en begäran som hör till någon annan"
    # Rita ber Bo ta hand om den: nu är den hans.
    logga_in(client, "ADMIN")
    assert _post(client, f"/api/begaran/{bid}/kommentar",
                 {"text": "Kan du ta hand om den här?", "tilldela": str(bo)}).status_code == 200
    logga_in(client, "BESLUTSFATTARE")
    assert _vanta_pa_dig(client, bid), "Bo ser den när Rita har bett honom"
    # Bo skickar tillbaka den: då är den bara Ritas igen.
    assert _post(client, f"/api/begaran/{bid}/kommentar",
                 {"text": "Inget att lägga till. Ta tillbaka den.", "tilldela": str(rita)}).status_code == 200
    assert not _vanta_pa_dig(client, bid), "Bo ska inte se den när han har skickat tillbaka den"
    logga_in(client, "ADMIN")
    assert _vanta_pa_dig(client, bid), "Rita ser den, för den är hennes igen"


def test_den_som_far_besluta_ser_begaran_nar_listan_ar_klar(env):
    """Regel B och M3: medan listan samlas ser den som får besluta inte begäran. När den är klar och allt är offentligt
    lämnar registratorn ut själv. Ändrat medvetet (beslut av användaren 2026-11-12, regel M3 i docs/plan/2026-11-12_rektorn_bara_nar_det_behovs.md)."""
    client, db = env
    bo, rita, utan, med = _personer(db)
    assert med, "seed har en begäran med handlingar som registratorn samlar i"
    logga_in(client, "ADMIN")
    assert _post(client, f"/api/begaran/{med}/kommentar",
                 {"text": "Jag samlar listan.", "tilldela": str(rita)}).status_code == 200
    logga_in(client, "BESLUTSFATTARE")
    assert not _vanta_pa_dig(client, med), "medan listan samlas väntar den inte på honom"
    logga_in(client, "ADMIN")
    r = _post(client, f"/api/begaran/{med}/till-provning",
              {"sokt_i": "E-post", "sokning_intyg": "1", "beslutsfattare": ""})
    assert r.status_code == 200, r.text[:300]
    logga_in(client, "BESLUTSFATTARE")
    # Ändrat medvetet (beslut av användaren 2026-11-12, regel M3 i docs/plan/2026-11-12_rektorn_bara_nar_det_behovs.md): förut såg han den när listan var klar. Är allt offentligt behövs han inte. Med sekretess: se
    # tests/test_rektorn_bara_nar.py::test_m3_lista_med_sekretess_star_hos_den_som_far_besluta.
    assert not _vanta_pa_dig(client, med), "allt är offentligt: registratorn lämnar ut själv"
    logga_in(client, "ADMIN")
    assert _vanta_pa_dig(client, med), "registratorn prövar och lämnar ut"
