"""Bara den ansvarige (eller rektorn när ingen aktiv ansvarig finns) godkänner den anonyma kopian (fynd 2)."""
from test_ui_flows import env, logga_in  # noqa: F401
from test_anonyma_elevarenden import _avslutat_elevarende
from test_elevarende_p0 import cid


def _ai(monkeypatch):
    from diarium import agent

    async def ask_llm(prompt, system, schema, tank=False):
        if "strangar" in schema["properties"]:
            return {"strangar": ["Kalle Kurator", "Elev A"]}
        return {}

    monkeypatch.setattr(agent, "ask_llm", ask_llm)


def test_ej_ansvarig_far_inte_godkanna_anonym_kopia(env, monkeypatch):
    _ai(monkeypatch)
    client, db = env
    aid, _ = _avslutat_elevarende(client, db)
    # Rektorn är inte ansvarig för det här ärendet (det är elevhälsan som skapade det).
    logga_in(client, "BESLUTSFATTARE")
    assert client.get(f"/eht/arenden/{aid}/anonym-kopia").status_code == 403
    assert client.post(f"/api/eht/arenden/{aid}/anonym-kopia", data={"summa": "x"},
                       headers=cid(client)).status_code == 403
    # Den ansvarige i elevhälsan får fortfarande godkänna.
    logga_in(client, "EHT")
    assert client.get(f"/eht/arenden/{aid}/anonym-kopia").status_code == 200
