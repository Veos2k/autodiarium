"""Ärendets typ (användaren 2026-10-09): ARENDE heter Allmän, en begäran heter Begäran, och skolans vanliga typer går
att välja när ärendet startas och att ändra. Sök visar Visa typ. AI-stödet föreslår skolans överväganden på Beslut."""
# Ändrat medvetet (2026-11-18, användaren: "it should say huvudman everywhere"): testerna läser "huvudman" i stället för "huvudmannen".
from bs4 import BeautifulSoup

from diarium import formulera as fm
from diarium.service import ARENDE_TYPER
from test_ui_flows import env, logga_in, rader  # noqa: F401


def test_typer_skapa_andra_och_sok(env):
    client, db = env
    logga_in(client, "ADMIN")
    h = {"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"}
    s = BeautifulSoup(client.get("/skapa").text, "html.parser")
    assert {o["value"] for o in s.select("#nytt-arende-typ option")} == set(ARENDE_TYPER)
    r = client.post("/api/arenden", data={"rubrik": "Anmälan om kränkande behandling", "typ": "KRANKNING"}, headers=h)
    aid = r.json()["id"]
    assert rader(db, f"SELECT typ FROM arende WHERE id = {aid}") == "KRANKNING"
    assert client.post("/api/arenden", data={"rubrik": "Test", "typ": "BEGARAN_TF"}, headers=h).status_code == 400
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    assert "Kränkande behandling" in s.select_one("dl.uppgifter").get_text()
    assert client.post(f"/api/arenden/{aid}/uppgifter", data={"typ": "KLAGOMAL"}, headers=h).status_code == 200
    assert rader(db, f"SELECT typ FROM arende WHERE id = {aid}") == "KLAGOMAL"
    # En begäran byter inte typ.
    bid = rader(db, "SELECT arende_id FROM begaran LIMIT 1")
    assert client.post(f"/api/arenden/{bid}/uppgifter", data={"typ": "KLAGOMAL"}, headers=h).status_code == 400
    # Sök: Visa typ med Alla, Allmän, Begäran och de typer som finns.
    s = BeautifulSoup(client.get("/sok?visa=arenden").text, "html.parser")
    rad = s.select_one(".typval")
    namn = [a.contents[0].strip() for a in rad.select("a.chip")]
    assert rad.get_text().startswith("Visa typ:") and namn[:2] == ["Alla", "Allmän"] and "Begäran" in namn
    # Ändrat medvetet (2026-11-16, användaren: två sorters klagomål med olika namn, K7): typen heter Klagomål till
    # huvudmannen, förut Klagomål.
    assert "Klagomål till huvudman" in namn and "Olycka och tillbud" not in namn
    s = BeautifulSoup(client.get("/sok?visa=arenden&typ=KLAGOMAL").text, "html.parser")
    assert [a.get_text() for a in s.select("table.arenden tbody tr:not(.fler-rad) td.beskrcell a")] == \
        ["Anmälan om kränkande behandling"]
    assert client.get("/sok?visa=arenden&typ=arende").status_code == 200  # gamla länkar


def test_overvaganden(env, monkeypatch):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    h = {"X-CSRF": client.cookies.get("csrf")}

    async def llm(prompt, system, schema, vanta=None):
        llm.prompt = prompt
        return {"text": "Uppgifterna rör en enskild elev."}
    monkeypatch.setattr(fm, "_llm", llm)
    bid = rader(db, "SELECT MIN(begaran_id) FROM begaran_handling")
    import sqlite3
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE begaran_handling SET status = 'OFFENTLIG' WHERE begaran_id = ?", (bid,))
    c.close()
    assert client.post(f"/api/begaran/{bid}/overvaganden", headers=h).json() == {"text": None}
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE begaran_handling SET status = 'DELVIS', lagrum = 'OSL 23:2' WHERE begaran_id = ?", (bid,))
    c.close()
    assert client.post(f"/api/begaran/{bid}/overvaganden", headers=h).json() == {"text": "Uppgifterna rör en enskild elev."}
    assert "lämnas ut med maskning" in llm.prompt and "OSL 23:2" in llm.prompt
    s = BeautifulSoup(client.get(f"/beslut/{bid}").text, "html.parser")
    f = s.select_one(f"#motivering{bid}")
    assert f and f["data-ai-forslag"] == f"/api/begaran/{bid}/overvaganden" and f["data-formulera"] == "overvaganden"
