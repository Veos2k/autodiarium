"""Tar om bilderna i handböckerna (src/diarium/static/hjalp/*.png) ur en ny demo med påhittade personer.

Kör när sidorna har ändrats, från repots rot:
    tools/persona_qa/.venv/bin/python tools/hjalpbilder.py [namn ...]
Utan namn tas alla bilder. Titta på bilderna innan du sparar dem i git: alt-texten i handboken ska stämma.
"""
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROT = Path(__file__).resolve().parents[1]
UT = ROT / "src/diarium/static/hjalp"
PORT = 8197
BAS = f"http://127.0.0.1:{PORT}"
ROLLER = {"admin": ("Rita Registrator", "admin-token"), "bf": ("Bo Beslutsfattare", "beslutsfattare-token"),
          "rev": ("Rut Revisor", "revisor-token"), "sys": ("Sam Systemadmin", "sysadmin-token"),
          "eht": ("Eva Elevhälsa", "eht-token"), "huv": ("Hugo Huvudman", "huvudman-token")}

# Ett omhändertaget föremål som läraren inte har lämnat tillbaka, så att rektorn har något att göra.
LYFT = """
import sys, sqlite3
from datetime import timedelta
from diarium import personal_uppgift
from diarium.service import stockholm_now
c = sqlite3.connect(sys.argv[1]); c.row_factory = sqlite3.Row
personal_uppgift.paminn(c, nu=(stockholm_now() + timedelta(days=4)).replace(hour=9), tvinga=True)
"""


def lank(g, monster):
    """Den första länken på sidan som passar mönstret."""
    return next(h for h in g.eval_on_selector_all("a[href]", "a => a.map(x => x.getAttribute('href'))") if re.search(monster, h))


def sida(vag, hojd=760):
    def ta(g, fil):
        g.goto(BAS + vag)
        g.wait_for_timeout(500)
        g.screenshot(path=fil, clip={"x": 0, "y": 0, "width": 1366, "height": hojd})
    return ta


def fran(g, fil, valj, hojd, luft=14):
    """Från elementet och nedåt, utan menyn."""
    g.add_style_tag(content="header, .sidhuvud, body > nav { position: static !important; }")
    g.locator(valj).first.evaluate("e => e.scrollIntoView({block: 'start'})")
    g.wait_for_timeout(300)
    r = g.locator(valj).first.bounding_box()
    y = max(0, r["y"] - luft)
    g.set_viewport_size({"width": 1366, "height": int(y + hojd)})
    g.wait_for_timeout(200)
    r = g.locator(valj).first.bounding_box()
    g.screenshot(path=fil, clip={"x": max(0, r["x"] - luft), "y": max(0, r["y"] - luft),
                                 "width": min(1366, r["width"] + 2 * luft), "height": min(hojd, r["height"] + 2 * luft)})


def gor_nu(g, fil):
    g.goto(BAS + "/")
    g.goto(BAS + lank(g, r"^/arenden/\d+#gor-nu"))
    fran(g, fil, "#gor-nu", 420)


def elevarenden(g, fil):
    g.goto(BAS + "/?fas=ovrigt")
    fran(g, fil, "#att-gora", 620)


def beslut(g):
    g.goto(BAS + "/")
    g.goto(BAS + lank(g, r"^/beslut/\d+"))
    g.wait_for_timeout(1500)


def beslut_handling(g, fil):
    beslut(g)
    fran(g, fil, "main details[open]:has(img), main .handling:has(img)", 820)


def checklista(g, fil):
    beslut(g)
    fran(g, fil, "main form:has([name=resten_lamnas_ut])", 1500)


def granska(g, fil):
    g.goto(BAS + "/")
    sida(lank(g, r"^/handlingar/\d+"), 860)(g, fil)


def chatt(g, fil):
    g.goto(BAS + "/skapa")
    g.wait_for_timeout(500)
    g.locator("details.hjalp:has(#sidans-hjalp) > summary").click()
    g.wait_for_timeout(900)
    g.locator("#chatt").screenshot(path=fil)


def personal(g, fil):
    g.goto(BAS + "/lamna-in")
    g.fill("#porten-epost", "maja.mentorsson@exempelskolan.se")
    g.get_by_role("button", name="Skicka länken").click()
    g.wait_for_timeout(800)
    g.goto(BAS + lank(g, r"^/lamna-in/oppna/"))
    g.wait_for_timeout(500)
    oppna = g.locator("main form button[type=submit]")
    if oppna.count():
        oppna.first.click()
        g.wait_for_timeout(800)
    g.goto(BAS + "/lamna-in")
    g.wait_for_timeout(500)
    g.screenshot(path=fil, clip={"x": 0, "y": 0, "width": 1366, "height": 860})


def klagomal(g, fil):
    g.goto(BAS + "/klagomal")
    g.goto(BAS + lank(g, r"^/klagomal/\d+"))
    g.wait_for_timeout(500)
    fran(g, fil, "#klagomal-stegen", 900)


BILDER = {
    "admin_idag": ("admin", sida("/", 860)), "admin_handling": ("admin", granska),
    "admin_installningar": ("sys", sida("/installningar", 860)),
    "bf_gor_nu": ("bf", gor_nu), "bf_elevarenden": ("bf", elevarenden), "bf_beslut": ("bf", beslut_handling), "bf_checklista": ("bf", checklista),
    "revisor_start": ("rev", sida("/", 860)), "wiki_sida": ("rev", sida("/wiki/osl-23", 760)), "chatt": ("admin", chatt),
    "eht_start": ("eht", sida("/eht", 860)), "huvudman_idag": ("huv", sida("/huvudman", 860)),
    "huvudman_klagomal": ("huv", klagomal), "personalingang": (None, personal),
}


def main(namn):
    with tempfile.TemporaryDirectory() as kat:
        miljo = {**os.environ, "DIARIUM_DB": f"{kat}/d.db", "DIARIUM_STORE": f"{kat}/obj", "DIARIUM_DEMO": "1",
                 "DIARIUM_DEMO_SYSADMIN": "1", "LOCAL_LLM_URL": "http://127.0.0.1:9", "PYTHONPATH": "src"}
        py = str(ROT / ".venv/bin/python")
        subprocess.run([py, "tests/seed_demo.py", kat], cwd=ROT, env=miljo, check=True, stdout=subprocess.DEVNULL)
        subprocess.run([py, "-c", LYFT, f"{kat}/d.db"], cwd=ROT, env=miljo, check=True)
        server = subprocess.Popen([py, "-m", "uvicorn", "diarium.api:app", "--port", str(PORT), "--log-level", "error"],
                                  cwd=ROT, env=miljo)
        try:
            for _ in range(60):
                try:
                    urllib.request.urlopen(BAS + "/inlogg")
                    break
                except OSError:
                    time.sleep(.5)
            with sync_playwright() as p:
                b = p.chromium.launch(channel="chrome", args=["--lang=sv-SE"], env={**os.environ, "LANGUAGE": "sv", "LANG": "sv_SE.UTF-8"})
                for n in namn or BILDER:
                    roll, ta = BILDER[n]
                    c = b.new_context(viewport={"width": 1366, "height": 900}, locale="sv-SE", reduced_motion="reduce")
                    if roll:
                        c.request.post(BAS + "/inlogg", form=dict(zip(("namn", "token"), ROLLER[roll])), max_redirects=0)
                    g = c.new_page()
                    if roll:
                        g.goto(BAS + "/")
                        g.wait_for_timeout(500)
                        hoppa = g.get_by_text("Avsluta rundturen")
                        if hoppa.count() and hoppa.first.is_visible():
                            hoppa.first.click()
                    if n != "chatt":
                        c.add_init_script("addEventListener('DOMContentLoaded', () => { const s = document.createElement('style');"
                                          "s.textContent = '#chatt { display: none !important }'; document.head.append(s); })")
                    try:
                        ta(g, str(UT / f"{n}.png"))
                        print(n, "klar")
                    except Exception as e:  # en bild som inte går ska inte stoppa de andra
                        print(n, "GICK INTE:", str(e)[:300])
                    c.close()
                b.close()
        finally:
            server.terminate()


if __name__ == "__main__":
    main(sys.argv[1:])
