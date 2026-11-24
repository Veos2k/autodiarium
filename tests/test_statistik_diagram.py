"""Statistiksidan och diagrammen (K5, 2026-10-25).

Användaren: "veckor förkortat W istället för v.", "svårt att följa vissa grafer när texten på x axeln flyter ihop",
"Se över statistiksidan och implementera ett riktigt bra UI/UX".
"""
import os
import re
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import env, logga_in  # noqa: E402,F401

from diarium.diagram import TECKEN, linje, period_kort, stapel  # noqa: E402
from diarium.statistik import serie_labels  # noqa: E402


def _x_texter(svg):
    """(x, text) för etiketterna under x-axeln (första raden, inte årtalen)."""
    s = BeautifulSoup(svg, "html.parser")
    ut = []
    for t in s.select("text[text-anchor=middle]"):
        if t.get("fill-opacity") or t.get("font-size") == "14":
            continue
        ut.append((float(t["x"]), t.get_text()))
    return ut


def test_veckor_heter_v_och_inte_w():
    assert period_kort("2026 v. 42") == ("v. 42", "2026")
    assert period_kort("2026-10") == ("okt", "2026")
    assert period_kort("2026 K3") == ("K3", "2026")
    assert period_kort("3.3") == ("3.3", None)
    labels = serie_labels("2026-01-01", "2026-12-31", "vecka")
    svg = stapel([("A", [1] * len(labels))], labels, "x", rubrik=False)
    assert "W" not in "".join(t for _, t in _x_texter(svg)) and "v. 1" in svg


def test_x_axelns_texter_flyter_inte_ihop():
    """En etikett får plats: avståndet mellan två etiketter är större än den bredaste texten."""
    for fran, skala in (("2026-01-01", "vecka"), ("2024-01-01", "manad"), ("2020-01-01", "kvartal")):
        labels = serie_labels(fran, "2026-12-31", skala)
        for rita in (lambda s, l: stapel(s, l, "t", rubrik=False), lambda s, l: linje(s, l, "t", rubrik=False),
                     lambda s, l: stapel(s, l, "t", rubrik=False, bredd=380)):
            xs = _x_texter(rita([("A", list(range(len(labels))))], labels))
            assert len(xs) >= 2, (skala, xs)
            bredast = max(len(t) for _, t in xs) * TECKEN
            minsta = min(b[0] - a[0] for a, b in zip(xs, xs[1:]))
            assert minsta > bredast, (skala, minsta, bredast)


def test_langa_kategorier_kortas_och_hela_texten_finns_i_verktygstipset():
    namn = ["Kränkande behandling och diskriminering", "Kort", "Frånvaro", "Olycka"]
    svg = stapel([("A", [1, 2, 3, 4])], namn, "t", rubrik=False)
    s = BeautifulSoup(svg, "html.parser")
    lang = [t for t in s.select("text") if t.title and "Kränkande behandling och diskriminering" in t.title.get_text()]
    assert lang and [t.get_text() for t in lang[0].select("tspan")] == ["Kränkande behandling", "och diskriminering"]
    svg = stapel([("A", [1, 2, 3, 4])], ["Kränkande behandling och diskriminering i skolan och på fritids"] + namn[1:], "t")
    rader = BeautifulSoup(svg, "html.parser").select("text tspan")
    assert rader[1].get_text().endswith("…") and len(rader[1].get_text()) <= len("och diskriminering i sk")


def test_tomt_diagram_sager_det():
    assert "inga data" in stapel([("A", [0, 0])], ["a", "b"], "Gallring", rubrik=False)


def test_statistiksidan_veckor_och_siffror(env):
    client, _ = env
    logga_in(client, "BESLUTSFATTARE")
    r = client.get("/statistik?skala=vecka")
    assert r.status_code == 200
    s = BeautifulSoup(r.text, "html.parser")
    assert s.select_one("#st-handlingar").get_text() == "Handlingar per vecka"
    sektion = s.select_one("#st-handlingar").parent
    rader = [tr.td.get_text() for tr in sektion.select("#siffror-handlingar tbody tr")]
    assert all(re.fullmatch(r"v\. \d{1,2} \d{4}", x) for x in rader) and len(rader) >= 52, rader
    assert sektion.select_one("svg.diagram-bred"), "det breda diagrammet kan rullas på mobilen"
    for id_ in ("st-process", "st-kanal", "st-begaran", "st-arenden", "st-sekretess", "st-krankning", "st-gallring"):
        assert s.select_one("#" + id_), id_
    etiketter = [k.get_text() for k in s.select(".stat-kpi .kpi-etikett")]
    assert etiketter == ["Nya handlingar", "Begäranden", "Handlingar med sekretess", "Öppna ärenden"]


def test_statistiksidan_ar_stangd_for_eht_och_oppen_for_admin(env):
    """P2-IMP-03 (T2): ADMIN får nu se /statistik (T3: EHT och HUVUDMAN får 403)."""
    client, _ = env
    logga_in(client, "ADMIN")
    assert client.get("/statistik", follow_redirects=False).status_code == 200
    logga_in(client, "EHT")
    assert client.get("/statistik", follow_redirects=False).status_code in (303, 403)
