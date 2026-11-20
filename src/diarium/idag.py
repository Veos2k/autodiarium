"""Idag: avsnittet Pågående processer (öppna begäranden och ärenden)."""
from .guide import FASER, _tid
from .service import stockholm_now, begaran_fas


def pagaende_processer(conn, now=None, user=None):
    """Öppna begäranden (det med kortast tid kvar först, med fas och tidsläge) och öppna ärenden (nyast först).
    Högst 10 av varje. Antalen gäller alla, för länkarna Visa alla."""
    now = now or stockholm_now()
    begaran = conn.execute("""
        SELECT b.id, b.status, b.mottagen_at, b.tidsmal_at, b.sokning_intygad_at, b.ingar_av, b.begaran_text, a.arende_nr, a.rubrik, a.typ,
               (SELECT COUNT(*) FROM begaran_handling bh WHERE bh.begaran_id = b.id) AS antal
        FROM begaran b LEFT JOIN arende a ON a.id = b.arende_id
        WHERE b.status IN ('NY', 'BESLUTAD') ORDER BY b.tidsmal_at""").fetchall()
    # Alla öppna ärenden, också de som fått en typ (KRANKNING, OLYCKA, ELEVHALSA …). Ett elevärende som
    # aldrig syns här finns inte i någons medvetande (plan: docs/plan/2026-10-21_elevarende.md, P0.1).
    arenden = conn.execute("SELECT id, arende_nr, rubrik, oppnad_at, (SELECT COUNT(*) FROM handling h "
                           "WHERE h.arende_id = arende.id AND h.gallrad_at IS NULL) AS antal FROM arende "
                           "WHERE status = 'OPPEN' ORDER BY oppnad_at DESC").fetchall()
    ut_b = []
    for b in begaran[:10]:
        # Fasen kommer från service.begaran_fas: samma svar som på begärans sida och i guiden (granskningen N2).
        fas = begaran_fas(conn, user, b)
        ut_b.append({"nr": b["arende_nr"] or str(b["id"]), "rubrik": b["rubrik"] or "", "gdpr": b["typ"] == "BEGARAN_GDPR",
                     "vad": (b["begaran_text"] or "").strip(), "url": f"/begaran/{b['id']}", "oppnad": b["mottagen_at"], "fas": fas, "fas_namn": FASER[fas],
                     "tid": _tid(b, now)[0]})
    # Ett öppet ärende står i steget Samla och besluta (som stegraden på ärendets sida) tills det avslutas.
    # Hur länge det har varit öppet syns, så att gamla ärenden inte glöms (användaren 2026-10-15).
    ut_a = [{"nr": a["arende_nr"] or str(a["id"]), "rubrik": a["rubrik"] or "", "url": f"/arenden/{a['id']}",
             "oppnad": a["oppnad_at"], "antal": a["antal"], "dagar": _dagar_sedan(a["oppnad_at"], now)}
            for a in arenden[:10]]
    # Hämtlänkar som fungerar: en genväg till sidan Hämtlänkar (2026-10-11).
    lankar = conn.execute("SELECT COUNT(*) FROM utlamning_lank WHERE aterkallad_at IS NULL AND antal < max_antal "
                          "AND giltig_till > ?", (now.isoformat(),)).fetchone()[0]
    # Personal som ber om uppgifter för sitt arbete (docs/plan/2026-11-19_tjanstebehov.md, TJ4): allt som väntar på
    # ett beslut står på en sida (användaren 2026-11-20).
    from .tjanst import att_gora as tjanst_att_gora
    tjanst = tjanst_att_gora(conn)
    return {"tjanst": tjanst[:10], "antal_tjanst": len(tjanst),
            "begaranden": ut_b, "antal_begaranden": len(begaran), "arenden": ut_a, "antal_arenden": len(arenden),
            "hamtlankar": lankar, "hamtlankar_alla": conn.execute("SELECT COUNT(*) FROM utlamning_lank").fetchone()[0]}


def _dagar_sedan(iso, now):
    """Hela dagar sedan iso-tiden, minst 0. None om tiden saknas eller inte går att läsa."""
    from datetime import datetime
    try:
        t = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=now.tzinfo)
    return max(0, (now.date() - t.astimezone(now.tzinfo).date()).days)
