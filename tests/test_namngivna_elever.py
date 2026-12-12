"""AI-bedömningen när en namngiven elev pekas ut, och att namnen står sist i en anmälan
(docs/plan/2026-12-11_nyckelstatus_och_namngivna_elever.md, A2, A3 och D1).

2026-12-11: en tillbudsrapport (en namngiven elev knuffade en annan, personalen pratade med eleven) bedömdes som
Offentlig av nattens prövning. Den lades sedan till i en begäran om en kränkningsutredning och prövades inte igen."""
import asyncio
from datetime import datetime

from test_begaran_ai import _fake, _ny_begaran_fran_karin, _utredning, call_tool, demo  # noqa: F401


def _provad_utan_fynd(c, hid, fid):
    """Som efter nattens prövning när AI-stödet inte hittade något."""
    with c:
        c.execute("UPDATE handling SET sekretess_lagrum = '[]', sekretess_ai_at = ? WHERE id = ?",
                  (datetime.now().isoformat(timespec="seconds"), hid))
        c.execute("DELETE FROM maskning WHERE fil_id = ?", (fid,))


def _kategori_svar(fragor):
    async def svar(prompt, props):
        fragor.append(prompt)
        return {"vem": "Elsa och Noah i 4B", "identifierbar": "JA", "men": "VISST",
                "kategorier": ["KRANKNING_DISCIPLIN_ELEVSTOD"], "skal": "En namngiven elev pekas ut."}
    return svar


def test_a2_tillagd_handling_provas_igen_med_begaran_som_sammanhang(demo):
    from diarium import service as s
    from diarium.agent import begaran_granska_once
    c = demo
    uid, fid = _utredning(c)
    _provad_utan_fynd(c, uid, fid)
    bid, _ = s.begaran_skapa(c, text="Allt om kränkningsutredningen om min dotter i 4B.", kanal="TELEFON", typ="TF",
                             aktor=("ANVANDARE", "1"))
    s.begaran_lagg_till(c, bid, [uid], aktor=("ANVANDARE", "1"))
    fragor = []
    kat = _kategori_svar(fragor)

    async def llm(prompt, system_prompt=None, schema=None):
        props = (schema or {}).get("properties", {})
        if "passar" in props:
            return {"passar": "JA", "skal": "Det är det som begärs."}
        if "kategorier" in props:
            return await kat(prompt, props)
        if "rutor" in props:
            return {"rutor": []}
        raise AssertionError(schema)
    asyncio.run(begaran_granska_once(call_tool, llm))
    c.commit()
    assert len(fragor) == 1 and "kränkningsutredningen om min dotter" in fragor[0]
    rad = c.execute("SELECT status, lagrum, motivering FROM begaran_handling WHERE begaran_id = ?", (bid,)).fetchone()
    assert rad["status"] == "DELVIS" and rad["lagrum"] == "OSL 23:2 st.2"
    assert "AI-granskningen" in rad["motivering"]


def test_a3_ai_valda_handlingar_provas_med_begaran_som_sammanhang(demo):
    from diarium.agent import begaran_forslag_once
    c = demo
    bid, _ = _ny_begaran_fran_karin(c)
    uid, fid = _utredning(c)
    _provad_utan_fynd(c, uid, fid)
    fragor = []
    kat = _kategori_svar(fragor)
    fake = _fake(uid, [])

    async def llm(prompt, system_prompt=None, schema=None):
        props = (schema or {}).get("properties", {})
        if "kategorier" in props:
            return await kat(prompt, props)
        sv = await fake(prompt, system_prompt, schema)
        if "val" in props:  # modellen tror att handlingen är offentlig
            sv["val"][0].update(status="OFFENTLIG", lagrum="", motivering="")
        return sv
    asyncio.run(begaran_forslag_once(call_tool, llm))
    c.commit()
    assert len(fragor) == 1 and "begär på nytt" in fragor[0] and "Handlingen ska lämnas ut som svar" in fragor[0]
    rad = c.execute("SELECT status, lagrum FROM begaran_handling WHERE begaran_id = ?", (bid,)).fetchone()
    assert rad["status"] == "DELVIS" and rad["lagrum"] == "OSL 23:2 st.2"


def test_d1_berorda_personer_star_sist_som_bilaga():
    from diarium.eht import anmal_markdown
    v = {"vad": "Noah knuffade Elsa vid gungorna. Elsa fick ett skrubbsår.", "roll": "Personal", "namn": "Lena Holm",
         "epost": "lena.holm@skolan.se", "sort_forval": "OLYCKA"}
    md = anmal_markdown(v, datetime(2026, 11, 19, 10, 0), valda=[
        {"namn": "Noah Berg", "typ": "ELEV", "klass": "4B"}, {"namn": "Elsa Svensson", "typ": "ELEV", "klass": "4B"}])
    egna, bilaga = md.index("## Anmälarens egna ord"), md.index("## Bilaga: berörda personer")
    assert egna < bilaga and md.index("Noah Berg") > bilaga and md.index("Elsa Svensson") > bilaga
    assert md.rstrip().endswith("Elsa Svensson (elev, 4B)")
