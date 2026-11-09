"""Märket "Inget maskat än" lade sin text över raden före (användaren 2026-11-09).

Raderna på Beslut har ett hängande indrag: summary har text-indent negativt och padding som kompenserar. Text-indent ärvs,
så märket (en inline-block i raden) flyttade sin egen första rad utanför sin ruta och lade texten över "Delvis sekretess
– lämnas ut med maskning". CSS:en nollställer nu indraget i radens delar. Via HTTP (AGENTS.md T1).
"""
import os
import re
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401


def test_indraget_pa_beslutraden_nollstalls_i_markets_ruta(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    css = client.get("/static/app.css").text
    # Märket självt: ingen text-indent, annars ritas texten utanför rutan.
    badge = re.search(r"\.badge \{([^}]*)\}", css)
    assert badge and "text-indent: 0" in badge.group(1), "märket ska nollställa indraget"
    # Radens delar (rubriken och den lilla texten), och allt inuti den lilla texten.
    assert re.search(r"details\.handling:not\(\.chatt\):not\(\.installning\) > summary > \*[^{]*\{ text-indent: 0; \}", css), \
        "radens delar ska nollställa indraget"
    assert re.search(r"\.handling-meta \*, \.begaran-meta \*", css), "märken inuti den lilla texten"
