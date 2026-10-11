"""Gate (junior): sök-översikt, årsfilter och trädvy (plan phase A)."""
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401


def get(client, url):
    r = client.get(url, follow_redirects=False)
    assert r.status_code == 200, (url, r.status_code, r.text[:300])
    return BeautifulSoup(r.text, "html.parser")


def test_menu_har_ingen_bladdra(env):
    client, db = env
    logga_in(client, "ADMIN")
    soup = get(client, "/")
    nav = soup.find("nav")
    text = nav.get_text() if nav else ""
    assert "Bläddra" not in text, "menyn ska inte ha Bläddra"


def test_sok_start_visar_oversikt_inte_tabell(env):
    client, db = env
    logga_in(client, "ADMIN")
    soup = get(client, "/sok")
    # Process cards present
    assert soup.select(".process-kort li"), "startsidan ska ha processkort"
    # No result table
    assert not soup.select("table.traffar"), "startsidan ska inte ha resultat-tabell"


def test_ar_chips_för_process(env):
    client, db = env
    logga_in(client, "ADMIN")
    # Find a process that has handlingar
    kod = rader(db, "SELECT process_kod FROM handling LIMIT 1")
    soup = get(client, f"/sok?process={kod}")
    chips = soup.select(".bladdra-trad li.vald ul a")
    assert chips, "vald process ska visa sina år i processlistan"
    # Each chip should have a year in href
    assert any("ar=" in c["href"] for c in chips), "år-chips ska länka med ar="


def test_ar_filter_matchar_sql(env):
    client, db = env
    logga_in(client, "ADMIN")
    kod = rader(db, "SELECT process_kod FROM handling LIMIT 1")
    # Get count with and without year filter from DB
    import sqlite3
    c = sqlite3.connect(db)
    years = {row[0] for row in c.execute("SELECT substr(COALESCE(inkom_at, upprattad_at), 1, 4) FROM handling WHERE process_kod = ?", (kod,))}
    c.close()
    if not years:
        return
    test_ar = max(years)  # use the latest year
    c = sqlite3.connect(db)
    expected = c.execute("SELECT COUNT(*) FROM handling WHERE process_kod = ? AND "
                        "substr(COALESCE(inkom_at, upprattad_at), 1, 4) = ?", (kod, test_ar)).fetchone()[0]
    c.close()
    soup = get(client, f"/sok?process={kod}&ar={test_ar}")
    # Count result rows (may include context rows for linked handlingar)
    rows = soup.select("table.traffar tbody tr")
    assert len(rows) >= expected, f"filter ar={test_ar}: page {len(rows)} should be >= SQL {expected}"
    # The year filter should show fewer results than no filter
    soup_all = get(client, f"/sok?process={kod}")
    rows_all = soup_all.select("table.traffar tbody tr")
    assert len(rows) <= len(rows_all), "year filter should reduce results"


def test_vy_trad_samma_ids_som_lista(env):
    client, db = env
    logga_in(client, "ADMIN")
    # List view for q=kränkande
    soup_list = get(client, "/sok?q=kränkande")
    ids_list = set()
    for a in soup_list.select("table.traffar tbody tr td:first-child > a"):
        hid = int(a["href"].rsplit("/", 1)[1].split("?")[0])
        ids_list.add(hid)
    # Tree view for same query
    soup_trad = get(client, "/sok?q=kränkande&vy=trad")
    ids_trad = set()
    for a in soup_trad.select(".bladdra-trad-vy a"):
        if "/handlingar/" in a["href"]:
            hid = int(a["href"].rsplit("/", 1)[1].split("?")[0])
            ids_trad.add(hid)
    assert ids_trad == ids_list, f"trädet ska ha samma ids som listan: {ids_trad ^ ids_list}"


def test_bladdra_omdirigerar_till_sok_trad(env):
    client, db = env
    logga_in(client, "ADMIN")
    r = client.get("/bladdra", follow_redirects=False)
    assert r.status_code == 303
    assert "vy=trad" in r.headers["location"]


def test_oppet_anonym_200(env):
    """/oppet ska fungera anonymt (public portal untouched)."""
    client, db = env
    logga_in(client, "ADMIN")
    # Turn on portal
    r = client.post("/api/installningar/uppgifter", data={"portal": "pa"},
                    headers={"X-CSRF": client.cookies.get("csrf")})
    assert r.status_code == 204
    # Anon user
    from fastapi.testclient import TestClient
    from diarium.api import app
    anonym = TestClient(app)
    r = anonym.get("/oppet")
    assert r.status_code == 200
    # Turn off
    client.post("/api/installningar/uppgifter", data={"portal": "av"},
                headers={"X-CSRF": client.cookies.get("csrf")})


def test_byta_process_och_filtret_stangt(env):
    """Efter ett klick på en process går det att byta till en annan, och filtret öppnas inte (användaren 2026-10-11)."""
    client, db = env
    logga_in(client, "ADMIN")
    koder = [r[0] for r in sqlite3.connect(db).execute("SELECT DISTINCT process_kod FROM handling WHERE process_kod IS NOT NULL")]
    soup = get(client, f"/sok?process={koder[0]}")
    andra = [a["href"] for a in soup.select(".bladdra-trad a") if f"process={koder[1]}" in a["href"]]
    assert andra, "de andra processerna ska gå att klicka på"
    assert soup.select_one(".bladdra-trad a[href*='process=']") is not None
    f = soup.select_one("details.sokfilter, details.filter")
    assert f is None or not f.has_attr("open"), "processvalet ska inte öppna filtret"
