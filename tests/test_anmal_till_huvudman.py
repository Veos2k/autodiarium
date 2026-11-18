"""Anmäl till huvudman (användaren 2026-11-18, som rektorn i v2026.11.18.2):

- "I tried to press Anmäl and the link Anmäl till huvudmannen. Nothing happened." Båda ledde till rutan Anmälan till
  huvudman, som står strax ovanför stegen: sidan flyttade sig bara lite. Nu skickar knappen Anmäl anmälan direkt, och
  stegets namn är ingen länk som bara leder tillbaka.
- "It should be 'Anmäl till huvudman' not ...mannen." Också i steg som sparades före i dag: namnet byts när det visas.

Via HTTP (T1), med elevhälsan som inte får skicka (T3), det användaren ser (T4)."""
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(__file__))
from test_eht import byt  # noqa: E402
from test_eht_formular import INFORMERA, nytt_krankningsarende, skicka, uppgift  # noqa: E402
from test_eht_huvudman import html, mejl  # noqa: E402,F401
from test_elevarende_p0 import cid, env, logga_in  # noqa: E402,F401


def _steget(sida):
    """Raden för steget Anmäl till huvudman i ärendets uppgifter."""
    return next(tr for tr in sida.select("tbody tr") if "skollagen 6 kap. 10 §" in tr.get_text(" "))


def _redo(client, db):
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    assert skicka(client, aid, uppgift(db, aid, "INFORMERA_REKTOR"), INFORMERA).status_code == 200
    return aid


def test_knappen_anmal_skickar_anmalan_direkt(env, mejl):
    client, db = env
    aid = _redo(client, db)
    # Elevhälsan får ingen knapp som skickar.
    assert not _steget(html(client, f"/eht/arenden/{aid}")).select(f'[hx-post="/api/eht/arenden/{aid}/huvudman"]')
    byt(client, "BESLUTSFATTARE")
    rad = _steget(html(client, f"/eht/arenden/{aid}"))
    assert not rad.select('a[href="#huvudman-ruta"]'), rad
    assert not rad.select(f'a[href^="/eht/arenden/{aid}/uppgifter/"]'), "stegets namn leder inte bara tillbaka"
    knapp = rad.select_one(f'button[hx-post="/api/eht/arenden/{aid}/huvudman"]')
    assert knapp and knapp.get_text(strip=True) == "Anmäl" and knapp.get("hx-disabled-elt"), rad
    r = client.post(knapp["hx-post"], headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    sida = html(client, f"/eht/arenden/{aid}")
    assert "Rektorn anmälde kränkningen till huvudman" in sida.select_one("#huvudman-ruta").get_text(" ")
    assert not _steget(sida).select("button"), "steget är gjort"


def test_det_heter_anmal_till_huvudman_ocksa_i_gamla_steg(env, mejl):
    client, db = env
    aid = _redo(client, db)
    # Ett steg sparat före 2026-11-18 har det gamla namnet. Raden skrivs som service.py skrev den då (T1: det läget finns
    # i varje databas från före i dag och kan inte skapas genom sidorna nu).
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE arende_uppgift SET text = 'Anmäl till huvudmannen (skollagen 6 kap. 10 §, rektorn gör det)' "
                  "WHERE arende_id = ? AND mall = 'ANMAL_HUVUDMAN'", (aid,))
    c.close()
    byt(client, "BESLUTSFATTARE")
    sida = html(client, f"/eht/arenden/{aid}")
    assert "Anmäl till huvudman (skollagen 6 kap. 10 §, rektorn gör det)" in _steget(sida).get_text(" ")
    assert "huvudmannen" not in _steget(sida).get_text(" ")
    assert "Anmälan till huvudman" in sida.select_one("#huvudman-ruta-rubrik").get_text(" ")
    idag = html(client, "/")
    assert "Att anmäla till huvudman" in idag.select_one("#huvudman-kort-rubrik").get_text(" ")
    assert "till huvudmannen" not in idag.select_one("#huvudman-kort").get_text(" ")
    assert "Anmäl 1 kränkning till huvudman" in idag.select_one("#fas-eht").get_text(" ")
    assert "Anmäl till huvudmannen" not in idag.get_text(" ")
