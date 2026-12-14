"""Årsrapport för styrelsen (styrelsens rum S10, docs/plan/2026-12-14_styrelsens_rum.md): en PDF för ett år med
statistiken, tillsynen, styrdokumentens läge och incidenterna. Bara antal, aldrig namn eller innehåll i handlingar."""
import json
from datetime import date


def uppgifter(conn, ar, idag):
    """Talen för året."""
    from . import huvudman_statistik as HS, styrdokument
    fran, till = date(ar, 1, 1), date(ar, 12, 31)
    s = HS.berakna(conn, "ar", fran, idag)
    m = s["matt"][0]
    p = f"{ar}-"
    inc = conn.execute("SELECT a.id, (SELECT data FROM arende_uppgift u WHERE u.arende_id = a.id AND u.mall = 'IMY_72H' "
                       "ORDER BY u.id LIMIT 1) AS data, (SELECT klar_at FROM arende_uppgift u WHERE u.arende_id = a.id "
                       "AND u.mall = 'IMY_72H' ORDER BY u.id LIMIT 1) AS klar_at, a.tidsmal_at FROM arende a "
                       "WHERE a.typ = 'PU_INCIDENT' AND a.oppnad_at LIKE ?", (p + "%",)).fetchall()

    def imy(r):
        try:
            return (json.loads(r["data"] or "{}") or {}).get("imy")
        except (TypeError, ValueError, AttributeError):
            return None
    sd = [d for d in styrdokument.aktuella(conn, max(ar, 2027))[0]]
    sd_rakn = {k: sum(1 for d in sd if d["kod"] == k and not (k == "SAKNAS" and d["vid_behov"]))
               for k in ("GALLER", "SASES_OVER", "UNDERSKRIFT", "SAKNAS")}
    beslutade = conn.execute("SELECT COUNT(*), SUM(signering = 'APPEN') FROM styrdokument WHERE status IN ('GALLER', 'ERSATT') "
                             "AND registrerad_at LIKE ?", (p + "%",)).fetchone()
    return {
        "ar": ar, "andel_i_tid": s["andel"][0], "matt": m,
        "handlingar": conn.execute("SELECT COUNT(*) FROM handling WHERE COALESCE(inkom_at, upprattad_at) LIKE ? "
                                   "AND makulerad_at IS NULL", (p + "%",)).fetchone()[0],
        "arenden": conn.execute("SELECT COUNT(*) FROM arende WHERE oppnad_at LIKE ?", (p + "%",)).fetchone()[0],
        "gallrade": conn.execute("SELECT COUNT(*) FROM handling WHERE gallrad_at LIKE ?", (p + "%",)).fetchone()[0],
        "ogranskade": conn.execute("SELECT COUNT(*) FROM handling WHERE granskad_av IS NULL AND gallrad_at IS NULL "
                                   "AND makulerad_at IS NULL AND allman_status != 'EJ_ALLMAN'").fetchone()[0],
        "logg": conn.execute("SELECT COUNT(*) FROM audit_logg WHERE ts LIKE ?", (p + "%",)).fetchone()[0],
        "ai_beslut": conn.execute("SELECT COUNT(*) FROM audit_logg WHERE aktor_typ = 'AI' AND atgard = 'DECIDE'").fetchone()[0],
        "stickprov": conn.execute("SELECT COUNT(*) FROM audit_logg WHERE atgard = 'BEDOMNING' AND ts LIKE ?",
                                  (p + "%",)).fetchone()[0],
        "inc": {"antal": len(inc), "anmalda": sum(1 for r in inc if imy(r) == "ANMALD"),
                "inte_anmalda": sum(1 for r in inc if imy(r) == "INTE_ANMALD"),
                "i_tid": sum(1 for r in inc if r["klar_at"] and r["tidsmal_at"] and r["klar_at"] <= r["tidsmal_at"])},
        "sd": sd_rakn, "sd_totalt": len([d for d in sd if not (d["kod"] == "SAKNAS" and d["vid_behov"])]),
        "sd_beslutade": beslutade[0] or 0, "sd_i_appen": beslutade[1] or 0,
        "sd_lista": [(d["titel"], d["text"], (d.get("datum") or "")[:10]) for d in sd
                     if not (d["kod"] == "SAKNAS" and d["vid_behov"])],
    }


def markdown(u, huvudman):
    m = u["matt"]
    andel = "–" if u["andel_i_tid"] is None else f"{u['andel_i_tid']} %"
    rader = [
        f"# Årsrapport {u['ar']}" + (f": {huvudman}" if huvudman else ""), "",
        "Rapporten är gjord ur diariet. Den har bara antal: inga namn och inget ur handlingarna.", "",
        "## Diariet", "",
        f"Handlingar registrerade under året: {u['handlingar']}. Ärenden som öppnades: {u['arenden']}.", "",
        f"Begäran om allmänna handlingar: {m['tf']}. Begäran enligt dataskyddsförordningen: {m['gdpr']}. "
        f"Överklaganden: {m['ov']}. Klart inom tidsfristen: {andel}.", "",
        "## Anmälningar och klagomål", "",
        f"Anmälda kränkningar till huvudmannen: {m['kr_anm']}. Frånvaroutredningar: {m['fr']}. Larm: {m['larm']}.", "",
        f"Klagomål till huvudmannen: {m['kl_h']}. Klagomål till skolan: {m['kl_s']}.", "",
        "## Personuppgiftsincidenter", "",
        f"Incidenter under året: {u['inc']['antal']}. Anmälda till IMY: {u['inc']['anmalda']}. Inte anmälda, med "
        f"skälet i ärendet: {u['inc']['inte_anmalda']}. IMY-steget gjort inom 72 timmar: {u['inc']['i_tid']}.", "",
        "## Styrdokument", "",
        f"Gäller: {u['sd']['GALLER']} av {u['sd_totalt']} som krävs (de som bara krävs vid behov räknas inte). Dags att se över: {u['sd']['SASES_OVER']}. "
        f"Väntar på underskrift: {u['sd']['UNDERSKRIFT']}. Saknas: {u['sd']['SAKNAS']}.", "",
        f"Beslutade och registrerade under året: {u['sd_beslutade']}, varav {u['sd_i_appen']} underskrivna i diariet.", "",
    ]
    rader += [f"{t}: {lage}{' ' + datum if datum else ''}." for t, lage, datum in u["sd_lista"]]
    rader += ["", "## Tillsyn", "",
              f"Rader i loggen under året: {u['logg']}. Beslut fattade av AI-stödet: {u['ai_beslut']}. "
              f"Handlingar som väntar på granskning nu: {u['ogranskade']}. Gallrade under året: {u['gallrade']}. "
              f"Revisorns stickprov under året: {u['stickprov']}.", ""]
    return "\n".join(rader)


def pdf(conn, ar, idag):
    from .service import pdf_fran_markdown
    r = conn.execute("SELECT varde FROM installning WHERE nyckel = 'huvudman_namn'").fetchone()
    return pdf_fran_markdown(markdown(uppgifter(conn, ar, idag), r[0] if r else ""), sidfot=f"Årsrapport {ar}")
