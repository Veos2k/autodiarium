"""Gallring i praktiken (öppna frågor från genomgången 2026-11-04, användaren 2026-11-04): sidan /gallring visar de
handlingar vars bevarandetid har gått ut, och den som har delegation att besluta verkställer gallringen.

Reglerna (styrdokumentet beslut_gallring och 29 kap. 16 f § skollagen):
- Styrelsens beslut om gallring ska gälla (underskrivet). Utan det gallras inget.
- Bevarandetiden enligt informationshanteringsplanen (handling.bevaras_till) ska ha gått ut, och det ska ha gått sju
  år sedan handlingen kom in eller upprättades (service._yngre_an_sju_ar). Från 2029 krävs också arkivmyndighetens
  gallringsbeslut för processen (process.gallringsbeslut_ref, i service.gallra).
- En handling som ingår i en öppen begäran, eller vars behandling är begränsad (artikel 18), gallras inte.
- Beslutet sparas i tabellen beslut (typ GALLRING, utan ärende), med vilka handlingar som gallrades (bara nummer,
  process och typ). Gallringen loggas och skrivs i gallringsjournalen (service.gallra).
"""
import json

from .service import gallra, gallringshinder, stockholm_now, _yngre_an_sju_ar

BESLUT_TYP = "GALLRING"


def styrelsens_beslut(conn):
    """Det gällande styrdokumentet Styrelsens beslut om gallring, eller None."""
    from . import styrdokument as sd
    return sd.gallande(conn, "beslut_gallring")


def _mogna_rader(conn, now=None):
    """Handlingar vars bevarandetid har gått ut och som inte är gallrade eller makulerade."""
    now = now or stockholm_now()
    idag = now.date().isoformat()
    rader = conn.execute(
        "SELECT h.id, h.lopnr, h.process_kod, p.namn AS process_namn, h.handlingstyp, h.bevaras_till, "
        "COALESCE(h.inkom_at, h.upprattad_at) AS datum, p.gallringsbeslut_ref "
        "FROM handling h LEFT JOIN process p ON p.kod = h.process_kod "
        "WHERE h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
        "AND h.bevaras_till IS NOT NULL AND substr(h.bevaras_till, 1, 10) <= ? "
        "ORDER BY h.process_kod, h.handlingstyp, h.lopnr", (idag,)).fetchall()
    from .service import effektivt_lage
    full = effektivt_lage(conn, now) == "FULL"
    return [dict(r) for r in rader
            if not _yngre_an_sju_ar(conn, r["id"]) and not (full and not r["gallringsbeslut_ref"])]


def kandidater_och_stoppade(conn, now=None):
    """Gallringsmogna handlingar uppdelade i (kandidater, stoppade) i en enda genomgång (P4-8 / F11)."""
    kand, stopp = [], []
    for h in _mogna_rader(conn, now):
        hinder = gallringshinder(conn, h["id"])
        if hinder:
            stopp.append({**h, "hinder": hinder})
        else:
            kand.append(h)
    return kand, stopp


def kandidater(conn, now=None):
    """Handlingar som får gallras nu, ordnade efter process och typ."""
    return kandidater_och_stoppade(conn, now)[0]


def stoppade(conn, now=None):
    """Gallringsmogna handlingar som hålls kvar av gallringsstopp, begäran, överklagande, tillsyn eller art. 18 (GS6)."""
    return kandidater_och_stoppade(conn, now)[1]


def grupper(lista):
    """[(process, typ, [handlingar])] för sidan."""
    ut = {}
    for h in lista:
        nyckel = (f"{h['process_kod'] or ''} {h['process_namn'] or ''}".strip() or "Utan process", h["handlingstyp"] or "")
        ut.setdefault(nyckel, []).append(h)
    return [(p, t, hs) for (p, t), hs in ut.items()]


def gjorda(conn):
    """Gallringar som har verkställts, den senaste först."""
    ut = []
    for b in conn.execute("SELECT b.id, b.beslutat_at, b.omfattning, b.motivering, u.namn FROM beslut b "
                          "LEFT JOIN anvandare u ON CAST(u.id AS TEXT) = b.beslutsfattare "
                          "WHERE b.typ = ? ORDER BY b.id DESC", (BESLUT_TYP,)):
        try:
            handlingar = json.loads(b["omfattning"] or "[]")
        except ValueError:
            handlingar = []
        ut.append({"id": b["id"], "beslutat_at": b["beslutat_at"], "namn": b["namn"], "motivering": b["motivering"],
                   "handlingar": [h for h in handlingar if "person" not in h],
                   "personer": sum("person" in h for h in handlingar)})
    return ut


def verkstall(conn, handling_ids, user, store=None, now=None, person_ids=()):
    """Den som får besluta gallrar de valda handlingarna och personerna i skolregistret. Returnerar beslutets id.

    PermissionError utan delegation, LookupError utan styrelsens beslut, ValueError om något inte får gallras
    (då gallras inget)."""
    from . import service, skolregister_gallring as sg
    from .delegation import kan_besluta
    if not kan_besluta(user.get("roll"), user.get("far_besluta") or user.get("kan_besluta")):
        raise PermissionError("Bara den som har delegation att besluta får gallra.")
    styrelsen = styrelsens_beslut(conn)
    if not styrelsen:
        raise LookupError("Styrelsens beslut om gallring är inte underskrivet än. Det behövs innan något gallras.")
    try:
        ids, pids = sorted({int(x) for x in handling_ids}), sorted({int(x) for x in person_ids})
    except (TypeError, ValueError):
        raise ValueError("Välj det som ska gallras.")
    if not ids and not pids:
        raise ValueError("Välj det som ska gallras.")
    tillatna = {h["id"]: h for h in kandidater(conn, now)} if ids else {}
    personer = {p["id"]: p for p in sg.kandidater_och_stoppade(conn, now)[0]} if pids else {}
    if any(i not in tillatna for i in ids) or any(i not in personer for i in pids):
        raise ValueError("Något av det du valde får inte gallras nu. Ladda om sidan och välj igen.")
    lista = [{"id": i, "lopnr": tillatna[i]["lopnr"], "process": tillatna[i]["process_kod"],
              "typ": tillatna[i]["handlingstyp"]} for i in ids]
    lista += [{"person": i, "allt": personer[i]["allt"]} for i in pids]
    dnr = ""
    if styrelsen.get("handling_id"):
        r = conn.execute("SELECT lopnr FROM handling WHERE id = ?", (styrelsen["handling_id"],)).fetchone()
        dnr = f" ({r[0]})" if r and r[0] else ""
    motivering = (f"Bevarandetiden enligt informationshanteringsplanen har gått ut. "
                  f"Styrelsens beslut om gallring{dnr}.")
    with conn:
        cur = conn.execute("INSERT INTO beslut (arende_id, typ, omfattning, lagrum, motivering, beslutsfattare, beslutat_at) "
                           "VALUES (NULL, ?, ?, ?, ?, ?, ?)",
                           (BESLUT_TYP, json.dumps(lista, ensure_ascii=False), "29 kap. 16 f § skollagen; arkivlagen 10 §",
                            motivering, str(user["id"]), (now or stockholm_now()).isoformat()))
        beslut_id = cur.lastrowid
        aktor = ("ANVANDARE", str(user["id"]))
        borta = {"allt": [i for i in pids if personer[i]["allt"]], "kontakt": [i for i in pids if not personer[i]["allt"]]}
        for vad, vilka in borta.items():
            sg.ta_bort(conn, vilka, vad == "allt", f"beslut {beslut_id}", aktor)
    if pids:
        service.journal_personer(conn, borta, beslut_id)
    if ids:
        gallra(conn, ids, beslut_id, store=store, aktor=aktor)
    return beslut_id


def registrera_rutter(app):
    from fastapi import HTTPException, Request
    from fastapi.responses import JSONResponse, Response
    from .api import get_db, require_role, steg_bekrafta
    from .store import get_store
    from .ui import render_template

    @app.get("/gallring")
    async def gallring_sida(request: Request):
        """Det som får gallras nu, handlingar och personer i skolregistret, och gallringar som är gjorda."""
        user = require_role(request, "ADMIN", "BESLUTSFATTARE")
        conn = get_db()
        try:
            lista, stopp = kandidater_och_stoppade(conn)
            from . import skolregister_gallring as sg
            personer, personer_stopp = sg.kandidater_och_stoppade(conn)
            # Bara rektorn får veta vilka elever som är med i ett ärende (docs/reference/roles.md).
            ser_arenden = user["roll"] == "BESLUTSFATTARE"
            tid = sg.tider(conn)
            html = render_template("gallring.html", {
                "active": None, "user": user, "grupper": grupper(lista), "antal": len(lista) + len(personer),
                "personer": personer, "personer_stopp": personer_stopp, "ser_arenden": ser_arenden,
                "planen_saknar_registret": not (sg.NAMN in tid and sg.KONTAKT in tid),
                "stoppade": stopp,
                "styrelsen": styrelsens_beslut(conn), "gjorda": gjorda(conn),
                "kan_besluta": bool(user.get("kan_besluta"))})
        finally:
            conn.close()
        return Response(html, media_type="text/html")

    @app.post("/api/gallring")
    async def gallring_verkstall(request: Request):
        """Gallra de valda handlingarna och personerna (den som får besluta, med bekräftelse)."""
        user = require_role(request, "BESLUTSFATTARE", "ADMIN")
        form = await request.form()
        if not user.get("kan_besluta"):
            raise HTTPException(403, "Bara den som har delegation att besluta får gallra.")
        if form.get("bekraftar") != "1":
            raise HTTPException(400, "Kryssa i att du har kontrollerat det du valde. Gallringen går inte att ångra.",
                                headers={"X-Fel-Falt": "bekraftar"})
        steg_bekrafta(request, user, form.get("step_up"))
        conn = get_db()
        try:
            try:
                bid = verkstall(conn, form.getlist("handling_id"), user, store=get_store(),
                                person_ids=form.getlist("person_id"))
            except PermissionError as e:
                raise HTTPException(403, str(e))
            except LookupError as e:
                raise HTTPException(409, str(e))
            except ValueError as e:
                raise HTTPException(400, str(e), headers={"X-Fel-Falt": "handling_id"})
        finally:
            conn.close()
        return JSONResponse({"beslut_id": bid}, headers={"HX-Refresh": "true"})


# Det som diariet sparar bredvid ärendets handlingar, och som gallras med den sista av dem (GA1,
# docs/plan/2026-12-22_gallring_arbetstext.md): (tabell, villkor med ärendets id, {kolumn: nytt värde som SQL}).
# Raden, datumen och valen står kvar, så att diariet och statistiken stämmer.
_BEGARAN = "begaran_id IN (SELECT id FROM begaran WHERE arende_id = :aid)"
ARENDETS_TEXT = (
    ("arende", "id = :aid", {
        "anmalan_data": "NULL", "oklara_namn": "NULL", "avslut_anteckning": "NULL", "allvar_omprovad": "NULL",
        "gallringsstopp_skal": "NULL",
        # Bara huvudet blir kvar i den anonyma kopian. Utan kopia skulle AI-stödet göra en ny.
        "anonym": "CASE WHEN anonym IS NULL THEN NULL ELSE json_object(" + ", ".join(
            f"'{k}', json_extract(anonym, '$.{k}')" for k in ("rubrik", "arende_nr", "typ", "inkom", "avslutad", "handlingar")) + ") END"}),
    ("arende_deltagare", "arende_id = :aid", {"namn": "NULL", "enhet": "NULL", "klass_enhet": "NULL", "person_id": "NULL"}),
    ("arende_uppgift", "arende_id = :aid", {
        "data": "NULL", "svar_text": "NULL", "instruktion": "NULL", "ansvarig_epost": "NULL", "ansvarig_namn": "NULL",
        "ansvarig_person_id": "NULL", "klar_av_epost": "NULL",
        "text": "CASE WHEN mall IS NULL THEN 'Uppgiften är gallrad' ELSE text END"}),
    ("huvudman_anmalan", "arende_id = :aid", {"data": "json_remove(data, '$.sammanfattning', '$.atgarder')"}),
    ("huvudman_steg", "arende_id = :aid", {"text": "''", "anonym": "NULL"}),
    ("samtal_rad", "samtal_id IN (SELECT id FROM samtal WHERE komplettering_id IN "
                   "(SELECT id FROM anmal_komplettering WHERE arende_id = :aid))", {"text": "''"}),
    ("anmal_komplettering", "arende_id = :aid", {"fragor": "'[]'", "planerad": "NULL"}),
    ("arende_forslag", "arende_id = :aid", {"ny_rubrik": "NULL", "motivering": "NULL"}),
    ("klagomal", "arende_id = :aid", {
        "vad": "''", "kontakt": "''", "jav": "NULL", "beslut_motivering": "NULL", "anonym": "NULL", "yttrande_text": "NULL",
        "atgard_text": "NULL", "atgard_kommentar": "NULL", "besked_text": "NULL"}),
    ("klagomal_fraga", "arende_id = :aid", {"text": "''", "svar": "NULL"}),
    ("klagomal_handelse", "arende_id = :aid", {"text": "''"}),
    ("begaran_kommentar", _BEGARAN, {"text": "NULL"}),
    ("begaran_handling", _BEGARAN, {"motivering": "NULL", "skal": "NULL", "ai_kommentar": "NULL"}),
    ("overklagande", "arende_id = :aid", {"yttrande_beslutet": "NULL", "yttrande_asikt": "NULL", "yttrande_skal": "NULL"}),
    ("beslut", "arende_id = :aid", {"motivering": "NULL"}),
    ("begaran", "arende_id = :aid", {k: "NULL" for k in (
        "begaran_text", "sokande", "sokande_kontakt", "kontroll_notering", "sokord", "kommentar", "ai_sokord", "ai_sokplatser",
        "ai_fel", "extern_ref", "svar_utkast", "sokning_platser", "tillbaka_skal", "ombud_namn", "ombud_foretrader",
        "postadress", "forlangd_skal")}),
)
# Textkolumner som medvetet står kvar: nummer, koder, val och hänvisningar. tests/test_gallring_arbetstext.py kräver att en
# ny kolumn hamnar här eller ovanför.
BEHALLS = frozenset("""
arende.arende_nr arende.rubrik arende.typ arende.process_kod arende.status arende.sekretess_lagrum arende.gallringsstopp_typ
arende.allvar arende.omrade
arende_deltagare.roll arende_deltagare.del_roll arende_uppgift.mall
huvudman_anmalan.sort huvudman_anmalan.skal huvudman_steg.sort huvudman_steg.bedomning huvudman_steg.senast
huvudman_steg.beslutsform huvudman_steg.protokoll
anmal_komplettering.token_hash anmal_komplettering.skapad_av anmal_komplettering.status anmal_komplettering.sort
samtal_rad.fran
klagomal.enhet klagomal.arskurs klagomal.kanal klagomal.yttrande_senast klagomal.beslut_typ klagomal.atgard_senast
klagomal.beslutsform klagomal.beslut_protokoll klagomal.besked_satt klagomal_fraga.nr klagomal_handelse.datum
begaran.kanal begaran.onskad_form begaran.status begaran.lagstod utlamning_lank.token utlamning_lank.skapad_av
begaran_handling.status begaran_handling.lagrum begaran_handling.kalla begaran_handling.tillagd_av begaran_handling.ai_passar
beslut.typ beslut.omfattning beslut.lagrum beslut.beslutsfattare beslut.webauthn_assertion
overklagande.status overklagande.kammarratt overklagande.dom_utfall overklagande.skapad_av overklagande.malnummer
""".split())


def gallra_arbetstext(conn, handling_ids, orsak, aktor):
    """Förstör det som är sparat bredvid de gallrade handlingarna: formuläret som blev en handling, och ärendets övriga
    texter och namn när ärendets sista handling är gallrad. Körs efter gallringen, och igen när en kopia läses in (GA3).
    Kör i anroparens transaktion."""
    from .db import logg
    for hid in handling_ids:
        conn.execute("UPDATE arende_uppgift SET data = NULL WHERE data IS NOT NULL AND json_extract(data, '$.handling_id') = ?", (hid,))
        conn.execute("UPDATE arende_uppgift SET svar_text = NULL WHERE svar_handling_id = ?", (hid,))
        conn.execute("UPDATE arende SET anmalan_data = NULL WHERE json_extract(anmalan_data, '$.handling_id') = ?", (hid,))
        conn.execute("UPDATE huvudman_anmalan SET data = json_remove(data, '$.sammanfattning', '$.atgarder') WHERE handling_id = ?", (hid,))
        conn.execute("UPDATE huvudman_steg SET text = '' WHERE handling_id = ?", (hid,))
        conn.execute("UPDATE huvudman_steg SET anonym = NULL WHERE svar_handling_id = ?", (hid,))
        conn.execute("UPDATE handling SET upprattad_av = NULL, ai_sakerhet_skal = NULL, embedding = NULL WHERE id = ?", (hid,))
        conn.execute("UPDATE rattelse SET nytt_varde = '', orsak = '' WHERE handling_id = ?", (hid,))
        conn.execute("UPDATE sekretess_kontroll SET fore = NULL, efter = NULL, skal = '', ai_kommentar = NULL WHERE handling_id = ?", (hid,))
        conn.execute("UPDATE arende_forslag SET ny_rubrik = NULL, motivering = NULL WHERE handling_id = ?", (hid,))
    ph = ",".join("?" * len(handling_ids))
    for (aid,) in conn.execute(
            f"SELECT arende_id FROM handling WHERE id IN ({ph}) AND arende_id IS NOT NULL "
            f"UNION SELECT arende_id FROM handling_lank WHERE handling_id IN ({ph})", (*handling_ids, *handling_ids)).fetchall():
        if conn.execute("SELECT 1 FROM handling h WHERE h.gallrad_at IS NULL AND h.makulerad_at IS NULL AND (h.arende_id = :aid "
                        "OR h.id IN (SELECT handling_id FROM handling_lank WHERE arende_id = :aid)) LIMIT 1", {"aid": aid}).fetchone():
            continue
        for tabell, villkor, satt in ARENDETS_TEXT:
            conn.execute(f"UPDATE {tabell} SET {', '.join(f'{k} = {v}' for k, v in satt.items())} WHERE {villkor}", {"aid": aid})
        logg(conn, aktor[0], "DELETE", "arende", aid, efter=json.dumps({"gallrat": "arbetstext"}), orsak=orsak,
             kanal="gallring", aktor_id=aktor[1])
