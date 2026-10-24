"""Morgonrundan 2026-10-24: Väntar på dig i EHT grupperat per elevärende med märke för sorten, och alla sökfält
byggda likadant (etikett + kort förklarande text i fältet)."""
import os
import re
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import env, logga_in, skapa_elevarende  # noqa: E402,F401

MALLAR = os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "templates")


def test_vantar_grupperat_per_arende_med_sort(env):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client, "KRANKNING")
    s = BeautifulSoup(client.get("/eht").text, "html.parser")
    grupp = s.select_one(f'#vantar article.vantar-grupp[aria-labelledby="vg-{aid}"]')
    assert grupp, "uppgifterna står under sitt elevärende"
    assert grupp.select_one(f'h3 a[href="/eht/arenden/{aid}"]') and "Kränkande behandling" in grupp.get_text()
    rader = grupp.select("li.vantar-uppgift")
    sorter = [r.select_one(".sort-markering").get_text(strip=True) for r in rader]
    assert {"Dokumentera", "Utreda", "Följa upp"} <= set(sorter), sorter  # förut "Informera rektorn": användaren 2026-10-24 tog bort utskicket, steget dokumenterar
    # Raden leder direkt till uppgiftens formulär, och rubriken är formulärets korta titel.
    lank = rader[0].select_one("a.eht-titel")
    assert re.fullmatch(rf"/eht/arenden/{aid}/uppgifter/\d+", lank["href"]) and lank.get_text(strip=True) == "Dokumentera vad som hände"
    assert "uppgifter klara" in grupp.select_one(".vantar-steg").get_text()


def test_uppgift_rad():
    from diarium.eht_mallar import uppgift_rad
    # Förut "Informera rektorn"; användaren 2026-10-24 tog bort utskicket, steget dokumenterar.
    assert uppgift_rad("Dokumentera vad som hände (rektorn har fått en notis)", "INFORMERA_REKTOR") == (
        "informera", "Dokumentera", "Dokumentera vad som hände", "Rektorn har fått en notis")
    assert uppgift_rad("Utred vad som har hänt: prata med eleven (6 kap. 10 a §)", "UTRED")[3] == "Prata med eleven (6 kap. 10 a §)"
    assert uppgift_rad("Ring föräldern", None) == ("annan", "Uppgift", "Ring föräldern", None)


def test_alla_sokfalt_har_etikett_och_forklarande_text():
    fel = []
    for f in os.listdir(MALLAR):
        for m in re.finditer(r"<input[^>]*type=\"search\"[^>]*>", open(os.path.join(MALLAR, f), encoding="utf-8").read()):
            if "placeholder=" not in m.group(0):
                fel.append((f, m.group(0)[:80]))
    assert not fel, fel
    css = open(os.path.join(MALLAR, "..", "static", "app.css"), encoding="utf-8").read()
    assert 'input[type=search] { background: var(--surface) url("/static/sok.svg")' in css
