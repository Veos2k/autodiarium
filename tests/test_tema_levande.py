"""Ett tema med "levande": true rör sig på alla sidor, inte bara på inloggningssidan (Enhörning, användaren 2026-10-16).
De andra bildtemana står still på arbetssidorna, för att spara CPU (användaren 2026-10-11)."""
import json
import re
from pathlib import Path

import diarium
from test_ui_flows import env  # noqa: F401

TEMAN = json.loads((Path(diarium.__file__).parent / "content" / "teman.json").read_text(encoding="utf-8"))["teman"]


def test_bara_enhorning_ror_sig_overallt():
    assert [t["id"] for t in TEMAN if t.get("levande")] == ["enhorning"]


def test_levande_tema_har_den_rorliga_bilden_overallt(env):
    client, _ = env
    t = client.get("/tema.css?tema=enhorning").text.replace(" ", "")
    assert re.search(r"--bild:url\(/static/teman/enhorning\.svg\?v=[0-9a-f]{10}\)", t)
    t = client.get("/tema.css?tema=regnbage").text.replace(" ", "")
    assert re.search(r"--bild:url\(/tema-bild/regnbage\.svg\?v=[0-9a-f]{10}\)", t)


def _valj(client, val):
    from urllib.parse import urlencode
    h = {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf"), "Content-Type": "application/x-www-form-urlencoded"}
    return client.post("/api/konto/rorelse", content=urlencode({"rorelse": val}), headers=h, follow_redirects=False)


def test_var_och_en_valjer_rorelse_for_alla_teman(env):
    """Mitt konto > Rörelse: PA = rörlig bild i alla teman, AV = stilla även i Enhörning (användaren 2026-10-16)."""
    from test_ui_flows import logga_in
    client, _ = env
    logga_in(client, "SYSADMIN")
    # Ändrat medvetet (P2-SLIM-01 / P4-SLIM-04): Rörelse-inställningen togs bort från Mitt konto-gränssnittet;
    # API:t /api/konto/rorelse och beteendet i /tema.css behålls för bakåtkompatibilitet.
    sida = client.get("/mitt-konto").text
    assert 'id="rorelse"' not in sida

    def bild(tema):
        t = client.get(f"/tema.css?tema={tema}").text.replace(" ", "")
        return re.search(r"--bild:url\((/[^?]+)", t).group(1)

    assert bild("regnbage") == "/tema-bild/regnbage.svg" and bild("enhorning") == "/static/teman/enhorning.svg"
    assert _valj(client, "PA").status_code == 200
    assert bild("regnbage") == "/static/teman/regnbage.svg"
    assert _valj(client, "AV").status_code == 200
    assert bild("enhorning") == "/tema-bild/enhorning.svg"
    assert _valj(client, "").status_code == 200
    assert bild("enhorning") == "/static/teman/enhorning.svg"
    assert _valj(client, "fel").status_code == 400
