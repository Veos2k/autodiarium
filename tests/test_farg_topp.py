"""Färgad topp för personalens roller (SU5–SU9 i docs/plan/2026-11-14_utseende.md, granskningen 2026-11-18).

Via HTTP som en användare (AGENTS.md T1), det användaren ser (T4) och det som inte ska synas (T3):
- SU9: rollens val när personen inte har valt (på för HUVUDMAN, ADMIN, BESLUTSFATTARE, EHT, REVISOR; av för SYSADMIN),
  och valet under Mitt konto → Utseende (POST /api/konto/farg-topp, PA eller AV).
- SU5: toppen på Idag med rollens tal i stegets färg (F1). Varje tal leder till rätt del; ett tal utan något att leda
  till är en ruta utan länk. En h1 per sida.
- SU6: arbetssidorna har bara en tunn linje. SU7: de öppna sidorna har en lugn variant, alltid.
- Av: personalens sidor som förut; styrelsens topp behåller rubrik, rad och tal med länkar, i neutrala färger.
"""
import os
import re
import sqlite3
import sys
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401

CSS = (Path(__file__).resolve().parents[1] / "src/diarium/static/app.css").read_text(encoding="utf-8")
STEG = {"fas-in", "fas-samla", "fas-prova", "fas-skicka", "fas-klar"}
START = {"ADMIN": "/", "BESLUTSFATTARE": "/", "EHT": "/eht", "REVISOR": "/", "SYSADMIN": "/", "HUVUDMAN": "/huvudman"}


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf", "")}


def _sida(client, url):
    r = client.get(url, follow_redirects=False)
    assert r.status_code == 200, (url, r.status_code, r.text[:300])
    return BeautifulSoup(r.text, "html.parser")


def _valj(client, varde):
    return client.post("/api/konto/farg-topp", data={"farg_topp": varde}, headers=_h(client))


def _tal(s):
    """Talen i toppen: [(text, tal eller None, href eller None, klasser)]."""
    ut = []
    for li in s.select(".roll-topp .styr-tal > li"):
        a = li.find("a")
        n = li.select_one(".styr-tal-n")
        ut.append((li.select_one(".styr-tal-text").get_text(" ", strip=True), n.get_text(strip=True) if n else None,
                   a["href"] if a else None, set(li.get("class", []))))
    return ut


def _en_h1(s):
    h1 = s.find_all("h1")
    assert len(h1) == 1, [h.get_text(" ", strip=True) for h in h1]
    return h1[0]


def _leder_till_delen(s, href):
    """Ett tal leder till en del som finns på sidan, eller till en annan sida."""
    if href.startswith("#"):
        assert s.find(id=href[1:]), href
    else:
        assert href.startswith("/"), href


# --- SU9: rollens val -----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("roll,pa", [("ADMIN", True), ("BESLUTSFATTARE", True), ("EHT", True), ("REVISOR", True),
                                     ("HUVUDMAN", True), ("SYSADMIN", False)])
def test_rollens_val_nar_personen_inte_har_valt(env, roll, pa):
    client, _ = env
    logga_in(client, roll)
    s = _sida(client, START[roll])
    h1 = _en_h1(s)
    if roll == "HUVUDMAN":
        assert s.select_one(".styr-topp") and "farg-topp-av" not in (s.body.get("class") or [])
    elif pa:
        topp = s.select_one(".roll-topp")
        assert topp is not None, roll
        assert topp.find("h1") is h1  # rubriken står i toppen, en gång
        assert topp.select(".styr-tal > li"), roll
    else:  # SYSADMIN: som före SU5
        assert not s.select_one(".roll-topp") and not s.select_one(".styr-topp")
        assert h1.get_text(strip=True) == "Idag"
    # Mitt konto visar det som gäller för personen.
    k = _sida(client, "/mitt-konto")
    vald = k.select_one('#farg-topp input[name="farg_topp"][checked]')
    assert vald is not None and vald["value"] == ("PA" if pa else "AV"), roll


# --- SU5: talen på Idag ---------------------------------------------------------------------------------------------
def test_registratorns_tal_leder_till_delarna(env):
    client, _ = env
    logga_in(client, "ADMIN")
    s = _sida(client, "/")
    tal = _tal(s)
    assert [t[0] for t in tal] == ["Att granska", "Begäran med kort tid kvar", "Försenat"], tal
    granska = tal[0]
    rader = s.select("#att-granska tbody tr:not(.nyss-godkand)")
    assert granska[1] == str(len(rader)) and rader, "demon har handlingar att granska"
    assert granska[2] == "#granska-kort" and "fas-in" in granska[3]  # stegets färg: Ta emot (F1)
    for text, n, href, klass in tal:
        assert not any(k.startswith("amne-") and k != "amne-ingen" for k in klass), (text, klass)  # inte ämnesfärg (F7)
        assert n is not None and n.isdigit(), text
        if n == "0":
            assert href is None, text  # inget att leda till: en ruta utan länk
        else:
            assert href, text
            _leder_till_delen(s, href)
    # Försenat räknar det som är försenat i Väntar på dig.
    sena = [b for b in s.select("#att-gora .bricka") if b.get_text(strip=True).startswith("Försenad")]
    assert tal[2][1] == str(len(sena))


def test_rektorns_tal(env):
    client, _ = env
    logga_in(client, "BESLUTSFATTARE")
    s = _sida(client, "/")
    tal = _tal(s)
    assert [t[0] for t in tal] == ["Beslut som väntar", "Att göra i elevärenden", "Att anmäla till huvudmannen"], tal
    assert tal[0][1] == str(len(s.select("#fas-prova li")))
    assert "fas-prova" in tal[0][3]
    assert tal[1][1] == str(len(s.select("#fas-eht li")))
    assert tal[2][1] == str(len(s.select("#huvudman-att-anmala tbody tr")))
    assert "fas-skicka" in tal[2][3]
    for text, n, href, _k in tal:
        if n == "0":
            assert href is None, text
        else:
            _leder_till_delen(s, href)


def test_elevhalsans_tal(env):
    client, _ = env
    logga_in(client, "EHT")
    s = _sida(client, "/eht")
    tal = _tal(s)
    assert [t[0] for t in tal] == ["Mina ärenden", "Steg i veckan", "Försenat"], tal
    assert tal[0][1] == str(len(s.select("#vantar article.vantar-grupp")))
    sena = s.select_one("#vantar > summary .bricka.fel")
    assert tal[2][1] == (sena.get_text(strip=True).split()[0] if sena else "0")
    for text, n, href, klass in tal:
        assert STEG & klass or "kpi-varning" in klass or "amne-ingen" in klass, (text, klass)
        if n == "0":
            assert href is None, text
        else:
            _leder_till_delen(s, href)
    # Instruktionen står bakom ?-ikonen vid rubriken, som förut (användaren 2026-10-22, tests/test_eht.py e1).
    assert s.select_one(".roll-topp .rubrik-med-hjalp h1") is _en_h1(s)
    assert s.select_one(".roll-topp .rubrik-med-hjalp details.hjalp .hjalp-text").get_text(strip=True)
    assert s.find(id="instruktion") is None
    # T1: ett nytt elevärende genom formuläret på sidan. Personen blir ansvarig och får uppgifter: talet ökar och leder
    # till Väntar på dig.
    fore = int(tal[0][1])
    r = client.post("/api/arenden", data={"typ": "KRANKNING", "rubrik": "Kränkande behandling, åk 7"}, headers=_h(client))
    assert r.status_code == 200, r.text[:200]
    s = _sida(client, "/eht")
    mina = _tal(s)[0]
    assert mina[1] == str(fore + 1) and mina[2] == "#vantar" and s.find(id="vantar")
    assert mina[1] == str(len(s.select("#vantar article.vantar-grupp")))


def test_revisorns_sammanfattning_med_lankar(env):
    client, _ = env
    logga_in(client, "REVISOR")
    s = _sida(client, "/")
    tal = _tal(s)
    assert tal and all(t[2] for t in tal), tal  # en sammanfattning med länkar
    for _t, _n, href, _k in tal:
        _leder_till_delen(s, href)
    assert "/granskning" in [t[2] for t in tal]


def test_systemadministratoren_kan_sla_pa(env):
    client, _ = env
    logga_in(client, "SYSADMIN")
    assert not _sida(client, "/").select_one(".roll-topp")
    assert _valj(client, "PA").status_code == 200
    s = _sida(client, "/")
    assert s.select_one(".roll-topp") and _en_h1(s).find_parent(class_="roll-topp")
    assert [t[0] for t in _tal(s)] == ["Att göra i systemet"]


# --- SU9: av och på via Mitt konto -----------------------------------------------------------------------------------
def _ids(db):
    c = sqlite3.connect(db)
    try:
        arende = c.execute("SELECT id FROM arende WHERE typ = 'ARENDE' ORDER BY id LIMIT 1").fetchone()[0]
        begaran = c.execute("SELECT id FROM begaran ORDER BY id LIMIT 1").fetchone()[0]
        handling = c.execute("SELECT id FROM handling WHERE gallrad_at IS NULL AND makulerad_at IS NULL "
                             "ORDER BY id LIMIT 1").fetchone()[0]
    finally:
        c.close()
    return [f"/arenden/{arende}", f"/begaran/{begaran}", "/skapa", f"/handlingar/{handling}"]


def test_av_ger_sidorna_som_forut_och_pa_igen(env):
    client, db = env
    logga_in(client, "ADMIN")
    arbetssidor = _ids(db)
    for url in arbetssidor:  # SU6: på = en tunn linje, ingen hög topp
        s = _sida(client, url)
        assert s.select_one("main .arbets-linje"), url
        assert not s.select_one(".roll-topp") and not s.select_one(".styr-topp"), url
        _en_h1(s)
    r = _valj(client, "AV")
    assert r.status_code == 200 and "Sparat" in r.text
    s = _sida(client, "/")
    assert not s.select_one(".roll-topp")
    assert _en_h1(s).get_text(strip=True) == "Idag"
    assert s.select_one("#att-gora") and s.select_one("#granska-kort")  # inget annat försvinner
    for url in arbetssidor:
        assert not _sida(client, url).select_one(".arbets-linje"), url
    k = _sida(client, "/mitt-konto")
    assert k.select_one('#farg-topp input[value="AV"][checked]')
    assert "Sparat" in _valj(client, "PA").text
    assert _sida(client, "/").select_one(".roll-topp")


def test_styrelsen_av_behaller_talen_och_lankarna(env):
    client, _ = env
    logga_in(client, "HUVUDMAN")
    fore = _sida(client, "/huvudman")
    lankar = [a["href"] for a in fore.select(".styr-topp .styr-tal a")]
    tal = [n.get_text(strip=True) for n in fore.select(".styr-topp .styr-tal-n")]
    assert _valj(client, "AV").status_code == 200
    s = _sida(client, "/huvudman")
    assert "farg-topp-av" in s.body["class"]
    topp = s.select_one(".styr-topp")
    assert topp and topp.find("h1") is _en_h1(s) and topp.select_one(".styr-topp-rad")
    assert [a["href"] for a in s.select(".styr-topp .styr-tal a")] == lankar
    assert [n.get_text(strip=True) for n in s.select(".styr-topp .styr-tal-n")] == tal
    # Neutrala färger: regeln för av finns i CSS och tar bort den mörka ytan och ämnesfärgerna.
    regel = re.search(r"\.farg-topp-av \.styr-topp \{[^}]*\}", CSS)
    assert regel and "background: var(--surface)" in regel.group(0) and "color: var(--text)" in regel.group(0)


# --- Fel och fel roll (T3) ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("varde", ["", "JA", "pa", "1"])
def test_fel_varde_ger_400(env, varde):
    client, db = env
    logga_in(client, "ADMIN")
    r = _valj(client, varde)
    assert r.status_code == 400
    assert r.headers.get("X-Fel-Falt") == "farg_topp"
    assert "Välj på eller av." in r.text
    c = sqlite3.connect(db)
    try:
        assert c.execute("SELECT farg_topp FROM anvandare WHERE roll = 'ADMIN'").fetchone()[0] is None
    finally:
        c.close()


def test_utan_inloggning_far_man_inte_valja(env):
    client, _ = env
    r = client.post("/api/konto/farg-topp", data={"farg_topp": "AV"}, headers={"X-CSRF": "x"})
    assert r.status_code in (401, 403), r.status_code


def test_loggraden_har_inget_namn(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    assert _valj(client, "AV").status_code == 200
    c = sqlite3.connect(db)
    try:
        rad = c.execute("SELECT aktor_id, efter FROM audit_logg WHERE kanal = 'konto/farg-topp' ORDER BY id DESC").fetchone()
        namn = c.execute("SELECT namn FROM anvandare WHERE roll = 'BESLUTSFATTARE'").fetchone()[0]
    finally:
        c.close()
    assert rad and '"AV"' in rad[1]
    assert namn not in rad[1] and namn.split()[0] not in rad[1]


def test_visa_som_kan_inte_andra_valet(env):
    """T3: medan systemadministratören ser Autodiarium som någon annan kan inget ändras (auth.visa_som_grind)."""
    client, db = env
    logga_in(client, "SYSADMIN")
    c = sqlite3.connect(db)
    try:
        uid = c.execute("SELECT id FROM anvandare WHERE roll = 'ADMIN'").fetchone()[0]
    finally:
        c.close()
    assert client.post("/api/visa-som", data={"anvandare_id": str(uid)}, headers=_h(client)).status_code in (200, 204)
    assert _valj(client, "AV").status_code == 403


# --- SU7: de öppna sidorna -----------------------------------------------------------------------------------------
def test_oppna_sidorna_har_en_lugn_variant(env):
    client, _ = env
    logga_in(client, "ADMIN")
    assert client.post("/api/installningar/uppgifter", data={"portal": "pa"},
                       headers={"X-CSRF": client.cookies.get("csrf", "")}).status_code == 204
    _valj(client, "AV")  # inställningen gäller inte de öppna sidorna
    for inloggad in (True, False):
        if not inloggad:
            client.cookies.clear()
        for url in ("/oppet", "/oppet/begar"):
            s = _sida(client, url)
            assert "oppen-sida" in s.select_one("main")["class"], url
            assert not s.select_one(".roll-topp") and not s.select_one(".styr-topp") and not s.select_one(".arbets-linje")
            _en_h1(s)


# --- Kontrast (WCAG 1.4.3): talen i stegets färg på den mörka toppen ----------------------------------------------------
def _hex(h):
    return [int(h[i:i + 2], 16) for i in (1, 3, 5)]


def _blanda(a, b, andel):
    return "#" + "".join(f"{round(p * andel + q * (1 - andel)):02x}" for p, q in zip(_hex(a), _hex(b)))


def test_stegets_tal_har_kontrast_pa_toppen():
    """Toppen är mörk i alla teman (samma botten som styrelsens, SU8). Talen och texten i rutorna når 4,5:1 mot den
    ljusaste delen av ytan, med rutans vita slöja (10 %)."""
    from test_teman import kontrast
    botten = re.search(r"\.roll-topp \{[^}]*linear-gradient\(135deg, (#[0-9a-f]{6}) 0%, (#[0-9a-f]{6}) 52%, (#[0-9a-f]{6}) 100%\)",
                       CSS)
    assert botten, "den mörka botten"
    ytor = [_blanda("#ffffff", f, .1) for f in botten.groups()]
    farger = dict(re.findall(r"\.roll-topp \.styr-tal > li\.fas-([a-z]+) \{ --amne: (#[0-9a-f]{6});", CSS))
    assert set(farger) == {"in", "samla", "prova", "skicka", "klar"}, farger
    fel = [f"{k} {kontrast(v, y):.2f}" for k, v in farger.items() for y in ytor if kontrast(v, y) < 4.5]
    fel += [f"vit {kontrast('#ffffff', y):.2f}" for y in ytor if kontrast("#ffffff", y) < 4.5]
    assert not fel, fel
    # Ingen ämnesfärg (F7) i personalens topp: inga rosa, blågröna eller orange skimmer i botten.
    regel = re.search(r"\.roll-topp \{[^}]*\}", CSS).group(0)
    assert "radial-gradient" not in regel or "219, 39, 119" not in regel
