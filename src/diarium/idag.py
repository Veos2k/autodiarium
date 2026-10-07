"""Idag: avsnittet Pågående processer (öppna begäranden och ärenden)."""
from .guide import FASER, _tid
from .service import stockholm_now


def pagaende_processer(conn, now=None):
    """Öppna begäranden (det med kortast tid kvar först, med fas och tidsläge) och öppna ärenden (nyast först).
    Högst 10 av varje. Antalen gäller alla, för länkarna Visa alla."""
    now = now or stockholm_now()
    begaran = conn.execute("""
        SELECT b.id, b.status, b.mottagen_at, b.tidsmal_at, a.arende_nr, a.rubrik, a.typ,
               (SELECT COUNT(*) FROM begaran_handling bh WHERE bh.begaran_id = b.id) AS antal
        FROM begaran b LEFT JOIN arende a ON a.id = b.arende_id
        WHERE b.status IN ('NY', 'BESLUTAD') ORDER BY b.tidsmal_at""").fetchall()
    arenden = conn.execute("SELECT id, arende_nr, rubrik, oppnad_at FROM arende "
                           "WHERE status = 'OPPEN' AND typ = 'ARENDE' ORDER BY oppnad_at DESC").fetchall()
    ut_b = []
    for b in begaran[:10]:
        # Samma faser som guiden: beslutad -> skicka, inga handlingar än -> samla, annars pröva.
        fas = "skicka" if b["status"] == "BESLUTAD" else ("samla" if b["antal"] == 0 else "prova")
        ut_b.append({"nr": b["arende_nr"] or str(b["id"]), "rubrik": b["rubrik"] or "", "gdpr": b["typ"] == "BEGARAN_GDPR",
                     "url": f"/begaran/{b['id']}", "oppnad": b["mottagen_at"], "fas": fas, "fas_namn": FASER[fas],
                     "tid": _tid(b, now)[0]})
    ut_a = [{"nr": a["arende_nr"] or str(a["id"]), "rubrik": a["rubrik"] or "", "url": f"/arenden/{a['id']}",
             "oppnad": a["oppnad_at"]} for a in arenden[:10]]
    return {"begaranden": ut_b, "antal_begaranden": len(begaran), "arenden": ut_a, "antal_arenden": len(arenden)}
