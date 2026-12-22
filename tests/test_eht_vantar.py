"""Korten för elevärendena är samma på /eht och Idag (NS9, docs/plan/2026-12-22_granskning_design.md)."""
import sqlite3
from datetime import date, timedelta

from test_beslutsfattare_klar_del import _byt, _soup
from test_elevarende_p0 import cid, env, id_for_roll, logga_in, rader, skapa_elevarende  # noqa: F401
from test_eht_formular import INFORMERA, nytt_krankningsarende, skicka, uppgift


def _kort(client, vag, plats, aid):
    k = _soup(client, vag).select_one(f"{plats} #kort-{aid}")
    return k and k.get_text(" ", strip=True)


def test_samma_kort_pa_idag_och_eht_och_jag_tar_arendet(env):
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    assert skicka(client, aid, uppgift(db, aid, "INFORMERA_REKTOR"), INFORMERA).status_code == 200
    _byt(client, "ADMIN")
    utan = skapa_elevarende(client, "KRANKNING")
    _byt(client, "BESLUTSFATTARE")
    assert _kort(client, "/", "#fas-ovrigt", aid) == _kort(client, "/eht", "#vantar", aid) is not None
    # Ett ärende som ingen har tagit: knappen finns på Idag, och kortet får sedan uppgifterna.
    assert "Jag tar ärendet" in _kort(client, "/", "#fas-ovrigt", utan)
    assert client.post(f"/api/eht/arenden/{utan}/ta?stanna=1", headers=cid(client)).status_code == 200
    assert "Dokumentera vad som hände" in _kort(client, "/", "#fas-ovrigt", utan)
    assert "Jag tar ärendet" not in _kort(client, "/", "#fas-ovrigt", utan)


def test_stallforetradaren_ser_uppgifterna_pa_eht(env):
    """Förut fick ställföreträdaren mejlet men såg inte uppgiften på /eht."""
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    eva, bo = id_for_roll(db, "EHT"), id_for_roll(db, "BESLUTSFATTARE")
    assert _kort(client, "/eht", "#vantar", aid)
    _byt(client, "BESLUTSFATTARE")
    assert "Dokumentera vad som hände" not in (_kort(client, "/eht", "#vantar", aid) or "")
    _byt(client, "EHT")
    r = client.post("/api/konto/franvaro", data={"franvarande_till": (date.today() + timedelta(days=5)).isoformat(),
                                                 "ersattare_id": str(bo)}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    _byt(client, "BESLUTSFATTARE")
    text = _kort(client, "/eht", "#vantar", aid)
    namn = rader(db, "SELECT namn FROM anvandare WHERE id = ?", (eva,))
    assert "Dokumentera vad som hände" in text and f"Du ersätter {namn}" in text


def test_registratorn_far_inga_elevarenden_som_hen_inte_kan_oppna(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = skapa_elevarende(client, "KRANKNING")
    with sqlite3.connect(db) as c:
        c.execute("UPDATE anvandare SET far_besluta = 1 WHERE roll = 'ADMIN'")
    lankar = [a["href"] for a in _soup(client, "/").select("#att-gora a")]
    assert client.get(f"/eht/arenden/{aid}").status_code == 403
    assert not [x for x in lankar if x.startswith("/eht/")]
