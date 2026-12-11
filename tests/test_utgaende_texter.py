"""Texterna som går ut till den som begär: svaret, beslutet, rättelsen och beskedet om mer tid.
Granskning 2026-11-12 (natten): varje text skapad genom sidorna och läst som personen läser den."""
import io
import sqlite3
import zipfile

import pymupdf
from bs4 import BeautifulSoup

from test_ui_flows import env, htmx_post, logga_in, rader  # noqa: F401

ADM = {"Authorization": "Bearer admin-token"}
BF = {"Authorization": "Bearer beslutsfattare-token", "X-Step-Up": "beslutsfattare-token"}
CHECK = {"andra_system": True, "lagrum_varje_ruta": True, "resten_lamnas_ut": True}


def _h(c):
    return {"X-CSRF": c.cookies.get("csrf", ""), "HX-Request": "true"}


def _soup(c, url):
    return BeautifulSoup(c.get(url).text, "html.parser")


def _filer(db, bid):
    c = sqlite3.connect(db)
    try:
        return [r[0] for r in c.execute("SELECT f.id FROM begaran_handling bh JOIN fil f ON f.handling_id = bh.handling_id "
                                        "WHERE bh.begaran_id = ? AND f.roll = 'ORIGINAL'", (bid,))]
    finally:
        c.close()


def _beslut(client, db, bid, typ, hdr, maskning_ids=(), lagrum=()):
    r = client.post(f"/api/begaran/{bid}/beslut", headers=hdr, json={
        "typ": typ, "fil_ids": _filer(db, bid), "maskning_ids": list(maskning_ids), "lagrum": list(lagrum),
        "motivering": "Skälen.", "checklista": CHECK})
    assert r.status_code == 200, r.text
    r = client.get(f"/api/beslut/{r.json()['beslut_id']}/paket", headers=hdr)
    z = zipfile.ZipFile(io.BytesIO(r.content))
    return " ".join("".join(p.get_text() for p in pymupdf.open(stream=z.read("beslut.pdf"))).split())


def _form(client, bid, onskad):
    r = client.post(f"/api/begaran/{bid}/uppgifter", headers=_h(client), data={
        "onskad_form": onskad, "sokande": "Johanna Ek", "kontakt": "nyhet@lokaltidningen.example"})
    assert r.status_code in (200, 204), r.text


def _utkast(client, bid):
    ta = _soup(client, f"/begaran/{bid}").select_one("form[hx-post$='/skicka'] textarea[name=text]")
    assert ta, "svaret går att läsa innan det skickas"
    return ta.get_text()


def test_beslut_att_lamna_ut_allt_har_ingen_besvarshanvisning(env):
    """Ett beslut att lämna ut allt kan inte överklagas av den som begärde. Förut stod det och sedan ändå
    "Så överklagar du", med en rå markdown-rubrik mitt i stycket."""
    client, db = env
    logga_in(client, "ADMIN")
    t = _beslut(client, db, 1, "UTLAMNANDE", ADM)
    assert "kan inte överklagas" in t
    assert "Så överklagar du" not in t and "##" not in t and "inom tre veckor" not in t


def test_beslutet_namnger_den_som_begar_och_skriver_lagrummet_i_ord(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    mask = rader(db, "SELECT id FROM maskning WHERE status = 'FORSLAG' ORDER BY id LIMIT 1")
    t = _beslut(client, db, 3, "DELVIS_AVSLAG", BF, [mask], ["OSL 23:2 st.2"])
    assert "Sökande: Karin Svensson" in t, "namnet, inte e-postadressen"
    # Lagrummet per maskning står som kod (OSL 23:2 st.2): grindfilen test_beslut_dokument kräver det. Förslag till
    # användaren: skriv det i ord. Inte ändrat utan beslut.
    assert "Ange vilket beslut du överklagar (ärende 2026-0003)" in t, "personen ser vilket nummer hen ska ange"


def test_den_som_hamtar_offentliga_kopior_far_ett_svar_om_kopior(env):
    """Hämtas (offentligt): svaret säger att kopiorna kan hämtas, vad de kostar, och att ingen legitimation behövs.
    Förut fick personen texten om att läsa gratis på plats."""
    client, db = env
    logga_in(client, "ADMIN")
    _form(client, 1, "HAMTAS")
    _beslut(client, db, 1, "UTLAMNANDE", ADM)
    t = _utkast(client, 1)
    assert "hämta kopiorna" in t and "behöver inte visa legitimation" in t and "Avgift:" in t
    assert "Det kostar ingenting att läsa på plats" not in t


def test_den_som_vill_ha_papper_far_ett_brev_med_kopiorna(env):
    """Papper: brevet säger att kopiorna ligger i brevet. Länken är ett extra val, inte det enda sättet."""
    client, db = env
    logga_in(client, "ADMIN")
    client.post("/api/begaran/1/uppgifter", headers=_h(client), data={
        "onskad_form": "PAPPER", "sokande": "Johanna Ek", "kontakt": "Johanna Ek\nStorgatan 5\n123 45 Exempelstad"})
    _beslut(client, db, 1, "UTLAMNANDE", ADM)
    t = _utkast(client, 1)
    assert "Här är kopior av handlingarna" in t and "digitalt" in t
    r = client.post("/api/begaran/1/skicka", headers=_h(client), data={"text": t})
    assert r.status_code == 200, r.text
    # Ändrat medvetet (pass 03, punkt 95): brevet med länken skrivs ut från rutan som visar en ny länk en gång.
    sida = client.get("/begaran/1").text
    knapp = BeautifulSoup(sida, "html.parser").select_one("#skicka-sjalv").find("form", attrs={"hx-post": "/api/begaran/1/ny-lank"})
    ruta = BeautifulSoup(htmx_post(client, sida, knapp).text, "html.parser")
    utskrift = ruta.find("form", attrs={"action": "/api/begaran/1/brev.pdf"})
    pdf = client.post(utskrift["action"], data={i["name"]: i.get("value", "") for i in utskrift.find_all("input")}).content
    brev = " ".join("".join(p.get_text() for p in pymupdf.open(stream=pdf)).split())
    assert brev.startswith("Johanna Ek Storgatan 5 123 45 Exempelstad"), "adressen överst, för fönsterkuvertet"


def test_las_pa_stallet_utan_dubbel_avgift_och_utan_fel_om_e_post(env):
    client, db = env
    logga_in(client, "ADMIN")
    _form(client, 1, "PA_STALLET")
    _beslut(client, db, 1, "UTLAMNANDE", ADM)
    t = _utkast(client, 1)
    assert "avgift enligt vår fastställda avgift" not in t
    assert client.post("/api/begaran/1/skicka", headers=_h(client), data={"text": t}).status_code == 200
    nu = _soup(client, "/begaran/1").select_one("#skicka-sjalv").get_text(" ", strip=True)
    assert "Diariet skickar inte e-post" not in nu, "e-posten kan vara inställd: skälet är att personen läser på plats"
    assert "Skicka det till personen" in nu


def test_inget_finns_svaret_borjar_med_halsningen(env):
    """Rubriken blir ämnesraden, som i de andra svaren. Den står inte först i texten."""
    client, db = env
    logga_in(client, "ADMIN")
    t = _soup(client, "/begaran/2").select_one("textarea#inga-svar").get_text()
    assert t.startswith("Hej Anders Berg,"), t[:80]
    assert "diariet (uppgifterna om handlingarna och texten i dem)" in t


def test_rattelsen_har_halsning_och_kontakt_och_kraver_det_som_ska_rattas(env):
    client, db = env
    logga_in(client, "ADMIN")
    _beslut(client, db, 1, "UTLAMNANDE", ADM)
    assert client.post("/api/begaran/1/skicka", headers=_h(client), data={"text": _utkast(client, 1)}).status_code == 200
    t = _soup(client, "/begaran/1").select_one("textarea#rattelse-text").get_text()
    assert t.startswith("Hej ") and "2026-0001" in t and "Frågor? Kontakta" in t and "[" in t
    r = client.post("/api/begaran/1/rattelse", headers=_h(client), data={"text": t})
    assert r.status_code == 400 and "Skriv vad som var fel" in r.json()["detail"]
    r = client.post("/api/begaran/1/rattelse", headers=_h(client), data={"text": t.replace(
        t[t.index("["):t.index("]") + 1], "Datumet i svaret var fel. Rätt datum är 3 november.")})
    assert r.status_code == 200, r.text


def test_beskedet_om_mer_tid_ar_ifyllt_pa_sidan(env):
    """GDPR: efter Förläng tiden står beskedet till personen ifyllt, med skälet och det nya datumet."""
    client, db = env
    logga_in(client, "ADMIN")
    r = client.post("/api/begaran/2/gdpr-forlang", headers=_h(client), data={"skal": "Begäran gäller många handlingar."})
    assert r.status_code == 204, r.text
    s = _soup(client, "/begaran/2")
    ta = s.select_one("#gdpr-forlangd textarea")
    assert ta, "beskedet visas"
    t = ta.get_text()
    assert t.startswith("Hej Anders Berg,") and "2026-0002" in t and "Begäran gäller många handlingar." in t
    assert "{{" not in t and "Du får vårt svar senast 20" in t
    assert s.select_one("#gdpr-forlangd [data-kopiera]")
    logga_in(client, "REVISOR")
    assert not _soup(client, "/begaran/2").select_one("#gdpr-forlangd textarea"), "revisorn läser, men skickar inget"


def test_ingen_avgift_utan_intern_forklaring():
    from diarium.service import avgift_rad
    assert avgift_rad(None, None, "2026-0001") == "Avgift: ingen."
