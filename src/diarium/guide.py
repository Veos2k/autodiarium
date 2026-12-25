"""Guiden och listan Att göra. Allt här är fasta texter och uppgifter ur diariet: inget kommer från AI-modellen,
så guiden visar aldrig fel väg och ger aldrig juridiska råd. Modellen används bara när personen skriver en fråga.
"""
import os
import re
from datetime import datetime
from urllib.parse import urlsplit

# Arbetets faser. Samma färg och samma namn överallt (Idag, Skapa, Begäran, Beslut, Så arbetar vi, guiden).
FASER = {"in": "Ta emot", "samla": "Samla", "prova": "Pröva och besluta", "skicka": "Skicka", "klar": "Klart",
         "makulerad": "Ingen begäran"}
# Elevärendena är inte diariets fyra steg (användaren 2026-10-24 kväll: rektorn hamnade på Samla handlingar och kom inte
# vidare). De står för sig, under Elevärenden.
FAS_NAMN = {**FASER, "eht": "Elevärenden", "tjanst": "Begäran om uppgifter (personal)", "system": "Systemet"}

# Klart-meddelanden som visas efter att ett steg är klart.
KLART = {
    "till-provning": "Klart. Begäran väntar nu på beslut. Här är nästa sak att göra.",
    "beslut": "Beslutet är fattat och sparat. Nästa steg: skicka svaret till personen.",
    "expedierad": "Svaret är skickat och begäran är klar. Här är nästa sak att göra.",
    "sparat": "Svaret är sparat i ärendet, och begäran är klar. Skicka nu svaret till personen. Klicka Visa svaret med länken nedan.",
    # Utan beslut (vägen "inga personuppgifter finns") finns ingen länk, men texten står på sidan så att man kan skicka
    # den (användaren 2026-11-14: förut stod svaret ingenstans, och man kunde glömma att skicka det).
    "sparat-avslutat": "Svaret är sparat i ärendet, och begäran är avslutad. Skicka nu svaret till personen. Texten står nedan.",
    "forberett": "Svaret är sparat i ärendet. Skicka det till personen. Begäran blir klar när du har registrerat leveransen.",
    "ny-lank": "Den nya länken är klar. Den gamla fungerar inte längre. Skicka den nya länken till personen.",
    "stangd": "Länken är stängd. Ingen kan hämta handlingarna med den.",
    "skickat": "Svaret är skickat med e-post, och begäran är klar. Här är nästa sak att göra.",
    "inga-handlingar": "Svaret är sparat i ärendet. Skicka det när du är klar.",
    "granskad": "Handlingen är granskad. Här är listan med det som är kvar att granska.",
    "granskad-alla": "Alla handlingar är granskade.",
    "ny-arende": "Ärendet är skapat, och handlingen ligger i det. Kontrollera rubriken och typen nedan. Ändra dem om de inte stämmer.",
    "ny-arende-tom": "Ärendet är skapat. Kontrollera rubriken och typen nedan. Ändra dem om de inte stämmer, eller ta bort ärendet om det blev fel.",
    "i-arendet": "Handlingarna ligger nu i ärendet. Kontrollera rubriken och typen nedan. Ändra dem om de inte stämmer.",
    "granskad-arende": "Handlingen är granskad och godkänd. Granska nästa i listan, eller lägg till fler.",
    "granskad-skapa": "Handlingen är granskad och godkänd. Granska nästa.",
}


def _url_utan_hash_och_query(url):
    """Jämför URL:er utan #hash och ?query."""
    parts = urlsplit(url)
    return parts.path


def _add_query(url, param, value):
    """Lägg till ett query-parameter till en URL (utan att ändra hash)."""
    path, hash_part = url.rsplit("#", 1) if "#" in url else (url, None)
    if "?" in path:
        path = path + f"&{param}={value}"
    else:
        path = path + f"?{param}={value}"
    return path + "#" + hash_part if hash_part is not None else path


def nasta_ogranskad(conn, efter=None):
    """Nästa handling att granska: först nästa i samma ärende som `efter` (så att en omgång granskas i följd),
    annars den äldsta i hela listan. None när allt är granskat."""
    villkor = "granskad_av IS NULL AND allman_status IS NOT 'EJ_ALLMAN' AND gallrad_at IS NULL"
    if efter is not None:
        r = conn.execute(f"SELECT MIN(h.id) FROM handling h WHERE {villkor} AND h.id != ? AND h.arende_id IS NOT NULL "
                         "AND h.arende_id = (SELECT arende_id FROM handling WHERE id = ?)", (efter, efter)).fetchone()
        if r and r[0] is not None:
            return r[0]
    r = conn.execute(f"SELECT MIN(id) FROM handling WHERE {villkor}" + (" AND id != ?" if efter is not None else ""),
                     (efter,) if efter is not None else ()).fetchone()
    return r[0] if r and r[0] is not None else None


def nasta(conn, user, klart, utom=None):
    """URL:en för nästa sak att göra (första punkten i Att göra som inte är `utom`)."""
    items = att_gora(conn, user)
    for item in items:
        if utom is None or _url_utan_hash_och_query(item["url"]) != _url_utan_hash_och_query(utom):
            return _add_query(item["url"], "klart", klart)
    return f"/?klart={klart}"


def har_aktiv_registrator(conn):
    """Finns minst en aktiv registrator (ADMIN) i systemet?"""
    return bool(conn.execute("SELECT 1 FROM anvandare WHERE roll = 'ADMIN' AND aktiv = 1 LIMIT 1").fetchone())


def registrator_skickar_begaran(conn, user, b):
    """BK3/BK4 (beslut av användaren 2026-12-03): när BESLUTSFATTARE har beslutat i en begäran som inte är
    tilldelad hen (och hen inte själv sparat ingar_av) sköter en aktiv registrator utskicket (4. Skicka)."""
    if not user or user.get("roll") != "BESLUTSFATTARE":
        return False
    uid = user["id"]
    if b["tilldelad_id"] == uid:
        return False
    if b["ingar_av"] is not None and str(b["ingar_av"]) == str(uid):
        return False
    return har_aktiv_registrator(conn)


def _tid(b, now):
    """Hur lång tid som är kvar till tidsmålet, för en begäran: (text, prio, nivå). Se service.tid_kvar."""
    try:
        from .service import tid_kvar  # räknar i arbetsdagar: helger och helgdagar räknas inte
        text, niva, prio = tid_kvar(b["tidsmal_at"], now)
    except (TypeError, ValueError, AttributeError):
        # Ett ärende utan tidsmål har ingen tid att visa (granskning 2026-10-21).
        return "", 1, ""
    return text, prio, niva


def att_gora(conn, user, now=None):
    """Det personen ska göra nu, i arbetets ordning (Ta emot, Samla, Pröva, Skicka), och inom varje fas det
    försenade först. Varje punkt har ett id, en fas, en text och en länk."""
    from .service import stockholm_now, arende_fas
    from .delegation import kan_besluta
    from .nasta_steg import IDAG, nasta_steg
    from . import semesterlage
    now = now or stockholm_now()
    roll, uid = user["roll"], user["id"]
    if roll in ("REVISOR", "HUVUDMAN"):  # huvudmannen ser bara /huvudman (2026-10-24 kväll)
        return []
    # P2-EXT-01: när användaren har aktivt semesterläge med ställföreträdare styrs Att göra till ersättaren.
    if semesterlage.aktiv_ersattare(conn, uid, now.date()):
        return []
    ersatter = semesterlage.ersatter_lista(conn, uid, now.date())
    ersatter_ids = {e["id"] for e in ersatter}
    ersatter_str_ids = {str(e["id"]) for e in ersatter}
    ersatter_namn = {e["id"]: e["namn"] for e in ersatter}
    mina_ids = {uid} | ersatter_ids
    mina_str_ids = {str(uid)} | ersatter_str_ids

    def _via(ansv_id):
        if ansv_id is not None and ansv_id in ersatter_namn:
            return f" (ställföreträdare för {ersatter_namn[ansv_id]})"
        return ""

    # Dual-hat systemadmin (P2-IMP-03): i en liten skola har systemadministratören ofta även registratorsrollen och
    # ser både Systemet (#fas-system) och arbetets fyra steg (1-2-3-4) på Idag.
    system_ut = ([{"id": i, "fas": "system", "fas_namn": FAS_NAMN["system"], "text": t, "url": u, "tid": ""}
                  for t, u, i in system_punkter(conn, now)] if user.get("sysadmin") else [])
    far = conn.execute("SELECT far_besluta FROM anvandare WHERE id = ?", (uid,)).fetchone()
    # Ersättare får ALDRIG mer beslutsrätt än sin egen roll och sitt eget delegationsbeslut.
    beslutar = kan_besluta(roll, far[0] if far else 0)
    namn = {str(r[0]): r[1] for r in conn.execute("SELECT id, namn FROM anvandare")}
    aktiv_reg = har_aktiv_registrator(conn)
    ut = []
    # Fasen för en begäran räknas inte här: punkterna nedan säger vem som gör vad, och var begäran är
    # kommer från service.begaran_fas (granskningen N2, 2026-10-23).
    for b in conn.execute(
            "SELECT b.id, b.status, b.mottagen_at, b.tidsmal_at, b.tilldelad_id, b.sokning_intygad_at, b.ingar_av, a.arende_nr, a.typ, "
            "(SELECT COUNT(*) FROM begaran_handling bh WHERE bh.begaran_id = b.id) AS antal, "
            "(SELECT beslutsfattare FROM beslut WHERE arende_id = b.arende_id ORDER BY id DESC LIMIT 1) AS beslutsfattare, "
            # Behöver listan ett beslut som kräver delegation? (regel M3)
            "EXISTS (SELECT 1 FROM begaran_handling bh JOIN handling h ON h.id = bh.handling_id WHERE bh.begaran_id = b.id "
            "AND (bh.status != 'OFFENTLIG' OR COALESCE(bh.lagrum, '') != '' OR COALESCE(h.sekretess_lagrum, '') != '')) AS kraver, "
            "u.roll AS ansv_roll, u.far_besluta AS ansv_far "
            "FROM begaran b LEFT JOIN arende a ON a.id = b.arende_id LEFT JOIN anvandare u ON u.id = b.tilldelad_id "
            "WHERE b.status IN ('NY', 'BESLUTAD') "
            "ORDER BY b.tidsmal_at"):
        tid, prio, niva = _tid(b, now)
        vad = "Begäran " + (b["arende_nr"] or str(b["id"])) + (" (GDPR)" if b["typ"] == "BEGARAN_GDPR" else "")
        mig = b["tilldelad_id"] in mina_ids
        via = _via(b["tilldelad_id"])
        if b["status"] == "BESLUTAD":
            if b["beslutsfattare"]:
                # BK4 (beslut av användaren 2026-12-03): registratorn tar alltid 4. Skicka; beslutsfattaren bara när
                # begäran är tilldelad hen, hen själv sparat svaret (ingar_av), eller skolan saknar aktiv registrator.
                bo_skickar = (b["beslutsfattare"] in mina_str_ids
                              and (mig or (b["ingar_av"] is not None and str(b["ingar_av"]) in mina_str_ids) or not aktiv_reg))
                if roll == "ADMIN" or bo_skickar:
                    # "och handlingarna" bara när något dokument följer med; ett avslag utan handlingar har bara beslutet.
                    # Samma verb som steget och knappen på sidan (UX-svepet 2026-11-13): "expedierad" finns inte som knapp.
                    text = ("skicka beslutet och handlingarna till personen" if b["antal"]
                            else "skicka beslutet till personen")
                    ut.append(("skicka", f"{vad}: {text}{via}",
                               f"/begaran/{b['id']}", tid, prio, f"b{b['id']}-skicka"))
            elif b["ingar_av"]:
                # Svaret "inget finns" är sparat och väntar på leveransen: den som skrev det och registratorn sköter
                # det. Ingen andra kontroll (beslut av användaren 2026-11-12, regel M1).
                if roll == "ADMIN" or str(b["ingar_av"]) in mina_str_ids:
                    ut.append(("skicka", f"{vad}: registrera hur svaret lämnades och avsluta{via}",
                               f"/begaran/{b['id']}", tid, prio, f"b{b['id']}-skicka"))
        elif b["ingar_av"]:
            # Svaret "inget finns" är sparat men inte skickat: den som skrev det skickar det själv, eller registratorn.
            # Rektorn behövs inte (beslut av användaren 2026-11-12, regel M1 i docs/plan/2026-11-12_rektorn_bara_nar_det_behovs.md).
            if roll == "ADMIN" or mig or str(b["ingar_av"]) in mina_str_ids:
                vad_finns = "inga personuppgifter" if b["typ"] == "BEGARAN_GDPR" else "inga handlingar"
                ut.append(("skicka", f"{vad}: skicka svaret att {vad_finns} finns{via}", f"/begaran/{b['id']}#inga-handlingar",
                           tid, prio, f"b{b['id']}-skicka"))
        elif b["antal"] == 0:
            # En ny begäran utan handlingar syns för registratorn och för den som får besluta
            # (användaren 2026-10-20: en nyskapad begäran ska synas på Idag). Den som får besluta ser den bara när den
            # är flyttad till hen: ingen ansvarar för den, så den är registratorns (beslut av användaren 2026-11-12,
            # regel L6 i docs/plan/2026-11-12_lankar_och_begaran_vy.md).
            if roll == "ADMIN" or (beslutar and mig):
                ut.append(("samla", f"{vad}: ta fram de handlingar som begärs{via}", f"/begaran/{b['id']}", tid, prio,
                           f"b{b['id']}-samla"))
        elif roll == "ADMIN" and not b["sokning_intygad_at"]:
            # Samma fas som på begärans sida (ui.begaran_nu): registratorn samlar tills listan är klar (2026-10-11).
            ut.append(("samla", f"{vad}: gå igenom listan och klicka Listan är klar{via}", f"/begaran/{b['id']}", tid, prio,
                       f"b{b['id']}-samla"))
        else:
            # Regel M3 (beslut av användaren 2026-11-12): den som får besluta får en begäran bara när den är flyttad till
            # hen, eller när listan behöver ett beslut som kräver delegation (sekretess, maskning, skyddade
            # personuppgifter) och den som ansvarar inte får fatta det. Är allt offentligt lämnar registratorn ut själv.
            intygad = bool(b["sokning_intygad_at"])
            kraver = bool(b["kraver"])
            if intygad and not kraver:
                from .service import skydd_i_begaran
                kraver = skydd_i_begaran(conn, b["id"])
            ansv_far = bool(b["tilldelad_id"]) and kan_besluta(b["ansv_roll"], b["ansv_far"] or 0)
            prova_ = (f"/beslut/{b['id']}", (f"{vad}: pröva handlingarna och besluta" if kraver
                      else f"{vad}: allt är offentligt. Pröva och lämna ut") + via)
            if mig and (beslutar or not kraver):
                ut.append(("prova", prova_[1], prova_[0], tid, prio, f"b{b['id']}-prova"))
            elif mig:
                ut.append(("prova", f"{vad}: du är ansvarig men har inte rätt att besluta. Lämna över till någon som har det{via}",
                           f"/begaran/{b['id']}#kommentarer", tid, prio, f"b{b['id']}-lamna"))
            elif intygad and kraver and beslutar and not ansv_far:
                ut.append(("prova", prova_[1], prova_[0], tid, prio, f"b{b['id']}-prova"))
            elif intygad and not kraver and roll == "ADMIN" and not b["tilldelad_id"]:
                ut.append(("prova", prova_[1], prova_[0], tid, prio, f"b{b['id']}-prova"))
            elif roll == "ADMIN" and intygad:
                vem = namn.get(str(b["tilldelad_id"])) if b["tilldelad_id"] else None
                ut.append(("prova", f"{vad}: väntar på beslut" + (f" av {vem}" if vem else ". Be någon med rätt att besluta pröva den"),
                           f"/begaran/{b['id']}", tid, prio + 3, f"b{b['id']}-vantar"))
    # Elevärendemodulen (R6 i plan: docs/plan/2026-10-21_elevarende.md): det tilldelade ärendet och uppgifterna hör hit.
    # Ett ärende utan tilldelning syns för alla som får besluta, ett tilldelat bara för den tilldelade (eller ersättaren).
    # Begärandens ärenden har egna punkter ovan och tas inte med här (de blev dubbletter, granskning 2026-10-21).
    from .service import ELEVARENDE_TYPER, BEGARAN_TYPER, arbetsdagar_fram, arende_faser
    # En enstaka kränkning som anmälaren hanterar själv (eht_vanlig, användaren 2026-11-01) väntar inte på någon.
    ph_mina = ",".join("?" * len(mina_ids))
    har_eht = conn.execute("SELECT 1 FROM anvandare WHERE aktiv = 1 AND roll = 'EHT' LIMIT 1").fetchone() is not None
    oppna_kand = []
    for a in conn.execute("SELECT id, arende_nr, rubrik, typ, tilldelad_id, tidsmal_at, oppnad_at FROM arende "
                          "WHERE status = 'OPPEN' AND typ NOT IN (%s) AND NOT (tilldelad_id IS NULL AND "
                          "COALESCE(json_extract(anmalan_data, '$.spar'), '') = 'ANMALAREN') ORDER BY tidsmal_at"
                          % ",".join("?" * len(BEGARAN_TYPER)), tuple(BEGARAN_TYPER)):
        if a["tilldelad_id"] is not None:
            if a["tilldelad_id"] not in mina_ids:
                continue
        elif not (beslutar and roll == "BESLUTSFATTARE" and a["typ"] in ELEVARENDE_TYPER):
            continue  # registratorn kan inte öppna elevärendet (NS9)
        elif roll == "BESLUTSFATTARE" and har_eht and conn.execute(
                "SELECT 1 FROM huvudman_anmalan WHERE arende_id = ? LIMIT 1", (a["id"],)).fetchone():
            continue  # BK6 (beslut av användaren 2026-12-04): rektorn har anmält till huvudmannen; EHT tar över.
        # Behörighetsgräns för ersättare: en ställföreträdare får inte ärenden utanför sin egen roll.
        if a["tilldelad_id"] is not None and a["tilldelad_id"] != uid:
            if a["typ"] in ELEVARENDE_TYPER and roll not in ("EHT", "BESLUTSFATTARE"):
                continue
            if a["typ"] not in ELEVARENDE_TYPER and roll == "EHT":
                continue
        if a["typ"] not in ELEVARENDE_TYPER and conn.execute(
                f"SELECT 1 FROM arende_uppgift WHERE arende_id = ? AND ansvarig IN ({ph_mina}) AND klar_at IS NULL",
                (a["id"], *mina_ids)).fetchone():
            continue  # uppgiften nedan är raden för ärendet: en rad, inte två (F3 2026-11-18, alla typer sedan 2026-12-22, NS5)
        oppna_kand.append(a)
    faser = arende_faser(conn, [a["id"] for a in oppna_kand
                                if a["typ"] not in ELEVARENDE_TYPER and a["typ"] != "GDPR_RADERING"])
    for a in oppna_kand:
        tid_mal = a
        # P1.4 (docs/plan/2026-10-21_elevarende.md): ett KRANKNING-ärende utan ansvarig efter 1 arbetsdag syns som försenat.
        if a["typ"] == "KRANKNING" and a["tilldelad_id"] is None and a["oppnad_at"]:
            try:
                vakt = arbetsdagar_fram(datetime.fromisoformat(a["oppnad_at"]), 1).strftime("%Y-%m-%d")
                if not a["tidsmal_at"] or vakt < str(a["tidsmal_at"])[:10]:
                    tid_mal = {"tidsmal_at": vakt}
            except (TypeError, ValueError):
                pass
        tid, prio, niva = _tid(tid_mal, now)
        via = _via(a["tilldelad_id"])
        vad = f"Ärende {a['arende_nr']}: {a['rubrik']}"
        # Ett elevärende har sin sida under /eht (användaren 2026-10-24 kväll: länken till /arenden/{id} ledde till en
        # sida där rektorn inte kunde göra något).
        if a["typ"] in ELEVARENDE_TYPER:
            ut.append(("eht", vad + ("" if a["tilldelad_id"] else ". Ingen ansvarar för det än") + via,
                       f"/eht/arenden/{a['id']}", tid, prio, f"a{a['id']}"))
            continue
        if a["typ"] == "GDPR_RADERING":
            ut.append(("skicka", f"Begäran om radering {a['arende_nr']}: skicka standardsvar och avsluta{via}",
                       f"/arenden/{a['id']}#gdpr-radering", tid, prio, f"a{a['id']}"))
            continue
        fas_nr = faser[a["id"]]
        if fas_nr == 3:
            ut.append(("prova", f"{vad}. Allt är gjort: skriv resultatet och avsluta ärendet{via}", f"/arenden/{a['id']}#avsluta",
                       tid, prio, f"a{a['id']}"))
        else:
            nu = nasta_steg(conn, user, a["id"], now) if a["tilldelad_id"] else None
            ut.append(("in" if fas_nr == 1 else "samla",
                       vad + (f". {nu['fraga']}" if nu and nu["lage"] == "uppgift" else "")
                       + ("" if a["tilldelad_id"] else ". Ingen ansvarar för det än") + via,
                       f"/arenden/{a['id']}", tid, prio, f"a{a['id']}"))
    from . import eht_mallar as M
    huvudman, huvudman_typer, en_rad = [], set(), set()
    for u in conn.execute(f"SELECT u.id, u.arende_id, u.text, u.tidsmal_at, u.mall, u.ansvarig, a.arende_nr, a.typ FROM arende_uppgift u "
                          f"JOIN arende a ON a.id = u.arende_id WHERE u.ansvarig IN ({ph_mina}) AND u.klar_at IS NULL "
                          # Huvudmans begäran besvaras också i ett avslutat ärende (G46).
                          "AND (a.status = 'OPPEN' OR u.mall = 'SVAR_HUVUDMAN') ORDER BY u.tidsmal_at", tuple(mina_ids)):
        if u["ansvarig"] != uid:
            if u["typ"] in ELEVARENDE_TYPER and roll not in ("EHT", "BESLUTSFATTARE"):
                continue
            if u["typ"] not in ELEVARENDE_TYPER and roll == "EHT":
                continue
        tid, prio, niva = _tid(u, now)
        via = _via(u["ansvarig"])
        # En uppgift i ett elevärende leder till sitt formulär, eller till ärendets uppgifter (användaren 2026-10-24 kväll).
        if u["typ"] in ELEVARENDE_TYPER:
            if u["mall"] in M.REKTORNS and u["mall"].startswith("ANMAL_HUVUDMAN"):  # inte Svara huvudmannen
                huvudman.append(u)  # en rad: "N kränkningar att anmäla till huvudmannen", nedan
                huvudman_typer.add(u["typ"])
                continue
            from .service import huvudman_ord
            ut.append(("eht", f"Uppgift i ärende {u['arende_nr']}: {huvudman_ord(u['text'])}{via}",
                       f"/eht/arenden/{u['arende_id']}/uppgifter/{u['id']}" if u["mall"]
                       else f"/eht/arenden/{u['arende_id']}#eht-uppgifter", tid, prio, f"u{u['id']}"))
            continue
        if u["mall"] == "IMY_72H":
            # Personuppgiftsincident (användaren 2026-11-04): timmar, inte arbetsdagar, och alltid överst.
            from .service import incident_tid_kvar
            tid, _niva = incident_tid_kvar(u["tidsmal_at"], now)
            ut.append(("in", f"Personuppgiftsincident i ärende {u['arende_nr']}: anmäl till IMY senast "
                             f"{u['tidsmal_at'][:16].replace('T', ' kl. ')}, eller skriv varför det inte behövs{via}",
                       f"/arenden/{u['arende_id']}#gor-nu", tid, -1, f"u{u['id']}"))
            continue
        if (u["mall"] or "").startswith(("SKOLA_", "FOREMAL_")):
            # Ett klagomål till skolan och ett omhändertaget föremål står en gång: som nästa uppgift (F3 2026-11-18).
            if u["arende_id"] in en_rad:
                continue
            en_rad.add(u["arende_id"])
        text = f"Ärende {u['arende_nr']}: {IDAG[u['mall']]}" if u["mall"] in IDAG else f"Uppgift i ärende {u['arende_nr']}: {u['text']}"
        ut.append(("samla", text + via, f"/arenden/{u['arende_id']}#gor-nu", tid, prio, f"u{u['id']}"))
    # Klagomål där rektorn har något att göra (skollagen 4 kap. 8 §, användaren 2026-11-10): yttrandet till styrelsen,
    # eller att åtgärda det styrelsen har beslutat.
    from .klagomal import att_gora_rektor
    if roll in ("ADMIN", "BESLUTSFATTARE"):
        for k in att_gora_rektor(conn):
            ut.append(("prova", f"Klagomål {k['arende_nr']}: {k['text']}"
                                + (f" senast {k['senast']}" if k["senast"] else ""),
                       k["lank"], "", 0, f"k{k['arende_id']}"))
    if roll == "ADMIN":
        from . import klasslistor
        from .eht_statistik import lasar_text
        ar = klasslistor.behovs(conn, now.date())
        if ar:
            ut.append(("klar", f"Lägg klasslistorna för läsåret {lasar_text(ar)} i diariet innan eleverna byter klass",
                       "/installningar#klasslistor", "", 6, f"klasslistor{ar}"))
        # Det öppna diariet visar en fil först när registratorn har läst kopian (pass 03, punkt 10).
        from .bladdra import att_godkanna as oppet_att_godkanna
        oppna = oppet_att_godkanna(conn)
        if oppna:
            n = len(oppna)
            ut.append(("prova", f"Läs {n} {'kopia' if n == 1 else 'kopior'} och godkänn "
                                f"{'den' if n == 1 else 'dem'} för det öppna diariet",
                       f"/handlingar/{oppna[0]}/oppet-kopia" if n == 1 else "/handlingar/oppet-kopia", "", 7, f"oppet{max(oppna)}"))
        # Styrelsen läser klagomålets text först när registratorn har godkänt tvätten (pass 03, punkt 39).
        from .klagomal import att_godkanna_alla
        for k in att_godkanna_alla(conn):
            ut.append(("prova", f"Klagomål {k['arende_nr']}: läs den tvättade texten och godkänn den. Styrelsen ser den "
                                "först då", f"/arenden/{k['id']}#klagomal-tvatt", "", 6, f"ktvatt{k['id']}"))
    if roll == "ADMIN":
        # Styrelsens beslut (HB2, användaren 2026-11-15): beslutar styrelsen på ett sammanträde, för registratorn in
        # beslutet i samma formulär som styrelsen använder. Inga handlingar läggs in för hand.
        from .huvudman_ansvar import att_gora as styrelsens
        n = sum(1 for s in styrelsens(conn) if s["sort"] in ("Bedöma", "Klagomål"))
        if n:
            ut.append(("prova", f"Styrelsen har {n} steg att göra. Har styrelsen beslutat på ett sammanträde? För in "
                                "det", "/huvudman", "", 8, "styrelsen"))
    if roll in ("BESLUTSFATTARE", "EHT"):
        # Den anonyma kopian av ett avslutat elevärende läses och godkänns innan huvudmannen och revisorn ser den
        # (säkerhetsgranskningen pass 03, punkt 34).
        from .eht_anonym import att_granska
        for a in att_granska(conn, user):
            ut.append(("eht", f"Ärende {a['arende_nr']}: läs den anonyma kopian och godkänn den",
                       f"/eht/arenden/{a['id']}/anonym-kopia", "", 5, f"anonym-{a['id']}"))
    if roll == "BESLUTSFATTARE":
        # Planen mot kränkande behandling (6 kap. 8 § skollagen) fastställer rektorn, och skriver den själv (S1,
        # docs/plan/2026-11-13_sex_beslut.md). En punkt när den saknas, väntar på underskrift eller ska ses över snart.
        from . import styrdokument
        p = styrdokument.plan_lage(conn)
        text = {"SAKNAS": "Skriv skolans plan mot kränkande behandling. Den ska finnas och ses över varje år",
                "UNDERSKRIFT": "Planen mot kränkande behandling väntar på underskrift. Skriv under och registrera den",
                "SASES_OVER": "Se över planen mot kränkande behandling. Den ses över varje år"}.get(p["kod"])
        if not text and p.get("snart"):
            text = f"Se över planen mot kränkande behandling senast {p['oversyn']}"
        if text:
            ut.append(("eht", text, "/installningar/styrdokument/plan_krankande", "", 5, "plan-krankande"))
    if huvudman:
        # Hur många som väntar, med tiden för den som är mest bråttom (användaren 2026-10-24 kväll och 2026-12-22). Id:t
        # har den senaste uppgiften, så att en ny anmälan mejlas (epostnotis) men samma lista inte mejlas igen.
        n = len(huvudman)
        # "kränkning" bara när alla är kränkningar: listan kan också ha frånvaro (UX-svepet 2026-11-13).
        ord_ = ("kränkning", "kränkningar") if huvudman_typer <= {"KRANKNING"} else ("ärende", "ärenden")
        ut.append(("eht", f"Anmäl {n} {ord_[0] if n == 1 else ord_[1]} till huvudman",
                   f"/eht/arenden/{huvudman[0]['arende_id']}#huvudman-ruta" if n == 1 else
                   "/eht" if roll == "EHT" else "/?fas=ovrigt#fas-ovrigt",
                   _tid(huvudman[0], now)[0], 0, f"huvudman{max(u['id'] for u in huvudman)}"))
    # Beslutsfattare utan delegation: begärandena syns under Allt som pågår men är inte hens att pröva.
    # Säg varför, så att listan inte bara är tom (användaren 2026-10-15).
    if roll == "BESLUTSFATTARE" and not beslutar:
        n = conn.execute("SELECT COUNT(*) FROM begaran WHERE status = 'NY'").fetchone()[0]
        if n:
            ut.append(("prova", f"{n} {'begäran väntar' if n == 1 else 'begäranden väntar'} på beslut, men du får inte "
                       "besluta än. Du behöver finnas med i ett underskrivet delegationsbeslut. Fråga registratorn",
                       "/sa-arbetar-vi", "", 9, "ej-delegation"))
    # Förut (2026-10-22–25) stod här "N handlingar som du lade till väntar på att registratorn granskar dem". Användaren
    # 2026-10-25: "Ska de handlingarna ligga där om det ändå inte är något som rektorn kan göra åt dem?" Väntar på dig
    # visar bara det som du själv kan göra. Handlingssidan visar fortfarande att handlingen väntar på granskning.
    # Granska: led till listan Att granska på Idag, som fälls ut (användaren 2026-11-14). Förut ledde punkten direkt
    # till den första handlingen; då såg man inte listan med gröna, gula och röda.
    # Bara registratorn granskar. Beslutsfattaren ser handlingarna men ändrar inte uppgifterna.
    first_ogranskad = nasta_ogranskad(conn) if roll == "ADMIN" else None
    if first_ogranskad is not None:
        n = conn.execute("SELECT COUNT(*) FROM handling WHERE granskad_av IS NULL AND allman_status IS NOT 'EJ_ALLMAN' "
                         "AND gallrad_at IS NULL").fetchone()[0]
        ut.append(("in", f"Granska {n} {'ny handling' if n == 1 else 'nya handlingar'} som AI-stödet har föreslagit uppgifter för",
                   "/#granska-kort", "", 3, "granska"))
    if roll in ("ADMIN", "BESLUTSFATTARE"):
        # Uppgifter ur diariet för arbetet (TJ4, docs/plan/2026-11-19_tjanstebehov.md): registratorn, rektorn och
        # elevhälsan prövar och lämnar ut (beslut av användaren 2026-11-20). Elevhälsan ser dem på /eht.
        from .tjanst import att_gora as tjanst_att_gora
        for t in tjanst_att_gora(conn, roll):
            vad = " ".join((t.get("vad") or "").split())
            kort = vad if len(vad) <= 70 else vad[:67].rstrip() + "…"
            ut.append(("tjanst", f"Begäran om uppgifter (personal): {kort}" if kort else "Begäran om uppgifter (personal). Pröva och svara",
                       f"/tjanst/{t['id']}", "", 2, f"tj{t['id']}"))
    if roll == "ADMIN" and not user.get("sysadmin"):
        # Manuellt läge eller rader som förts in för hand: registratorn får också veta (03-spec §18 svar 3).
        # Systemadministratören har samma punkt under Systemet.
        from .diariemapp import hand_punkter
        for t, u, i in hand_punkter(conn):
            ut.append(("in", t, u, "", 2, i))
    if roll == "ADMIN":
        # Bortsorterad e-post (systemmejl/massutskick i karantän före diarienummer, beslut av användaren 2026-12-16).
        from . import epost_filter
        n_kar = epost_filter.antal_karantan(conn)
        if n_kar:
            ut.append(("in", f"{n_kar} {'bortsorterat mejl' if n_kar == 1 else 'bortsorterade mejl'} att kontrollera",
                       "/#epost-karantan", "", 3, "epost-karantan"))
    if roll == "ADMIN":
        # Filer från /lamna-in som AI-stödet inte registrerade själv (L6, docs/plan/2026-11-19_lamna_in.md).
        from .inlamning import att_besluta
        n = len(att_besluta(conn))
        if n:
            ut.append(("in", f"Bestäm om {n} {'inlämnad fil' if n == 1 else 'inlämnade filer'} ska sparas i diariet",
                       "/inlamningar", "", 3, "inlamningar"))
    if roll == "ADMIN":
        n = conn.execute("SELECT COUNT(*) FROM rattelse WHERE status = 'FORSLAG'").fetchone()[0]
        if n:
            ut.append(("in", f"Godkänn eller avslå {n} {'rättelse' if n == 1 else 'rättelser'}", "/#rattelser", "", 3, "rattelser"))
        from .service import tagg_forslag
        n = len(tagg_forslag(conn))
        if n:
            ut.append(("in", f"Godkänn eller avslå {n} {'ny tagg' if n == 1 else 'nya taggar'}", "/#taggar", "", 4, "taggar"))
    from .overklagande import att_gora_punkter  # överklaganden som väntar på skolan
    ut += att_gora_punkter(conn, user)
    # Arbetets ordning: Ta emot, Samla, Pröva, Skicka. Inom varje fas kommer det försenade först.
    ordning = list(FAS_NAMN)
    ut.sort(key=lambda x: (ordning.index(x[0]), x[4]))
    return system_ut + [{"id": i, "fas": f, "fas_namn": FAS_NAMN[f], "text": t, "url": u, "tid": tid} for f, t, u, tid, _, i in ut]

# Guidens text för varje sida. (mönster, fas, text). Texten beskriver sidan och nästa steg, med knapparnas namn.
_SIDOR = [
    (r"/eht", "samla", "Här arbetar elevhälsoteamet med elevärendena. Överst står dina uppgifter, med det som är mest "
                       "bråttom först. Ett nytt ärende skapar du under Nytt elevärende. Skriv aldrig namn i rubriken."),
    (r"/eht/arenden/\d+", "samla", "Här arbetar du med elevärendet: uppgifterna, de som hör till ärendet, anteckningar "
                                   "och filer. När alla uppgifter är gjorda skriver du resultatet och avslutar ärendet."),
    (r"/eht/arenden/\d+/uppgifter/\d+", "samla", "Här fyller du i uppgiftens formulär. AI-stödet kan fylla i ett förslag "
                                                "ur det som står i ärendet; läs det, ändra det som är fel och skicka."),
    (r"/eht/(?:sok|personer)", "samla", "Här söker du i elevhälsan: alla elevärenden, öppna och avslutade, handlingarna "
                                        "i dem och skolregistret med elever och personal. Sök, eller välj en klass."),
    (r"/eht/personer/\d+", "samla", "Kortet visar klass, mentor, vårdnadshavare och elevens elevärenden. Varje visning "
                                    "loggas, utan namn."),
    (r"/|/logg/verifiera", "in", "Det här är Idag. Överst står det du ska göra, i ordning, med det som är mest bråttom först. "
               "Under Att granska ligger nya handlingar: öppna en, jämför AI-stödets förslag med filen, rätta det som är fel "
               "och klicka Spara och godkänn."),
    (r"/skapa", "in", "Här lägger du in nya handlingar. Dra in filerna eller använd Skanna med kamera direkt i webbläsaren "
                      "(bilden sparas inte i telefonens fotobibliotek), välj riktning och klicka Registrera filerna. "
                      "Ett samtal eller möte skriver du som en 2-stegs AI-tjänsteanteckning med 6 basuppgifter och elevsök."),
    (r"/sok", "samla", "Här söker du i diariet med fritext (även filtext) eller filter. Klicka på en rad för att öppna handlingen; "
                       "registratorn kan även använda massåtgärder och exportera CSV."),
    (r"/bladdra", "samla", "Här bläddrar du i diariet ordnat efter de 9 KlaSSa-processerna, år, ärenden och handlingar."),
    (r"/beslut/\d+", "prova", "Här prövar du begäran. Gå igenom varje handling: lämna ut, maska (med Byt lagrum per ruta vid "
                          "flera lagrum), lämna ut med förbehåll (10 kap. 14 § OSL) eller avslå. Kryssa i checklistan och "
                          "klicka Fatta beslut. Du beslutar, inte AI-stödet. Därefter är din del klar och registratorn "
                          "skickar svaret (eller du själv om begäran är tilldelad dig)."),
    (r"/arenden/\d+", "samla", "Ett ärende samlar allt om en sak: handlingar, uppgifter, ansvarig, beslut och eventuell "
                               "Gallringsstopp-panel. Lägg till fler handlingar här eller från Skapa."),
    (r"/gallring", "klar", "Här ser du handlingar redo för gallring (kräver styrelsens delegation och beslut) samt "
                           "handlingar som hålls kvar trots att bevarandetiden har gått ut (manuella gallringsstopp samt automatiska hinder vid begäran, "
                           "överklagande, öppet tillsynsärende eller GDPR art. 18)."),
    (r"/kalendarium", "klar", "Här samlas årliga styrdokumentöversyner, egna avtalspåminnelser, villkorlig PUB-påminnelse, "
                              "DPIA-status samt 1-klicks klarmarkering för samråd med kommunens arkivmyndighet inför 2029."),
    (r"/granskning", "klar", "Här drar revisorn slumpade stickprov (makulerade handlingar undantas) med förhandsgranskning "
                             "av metadata, handlingslogg och CSV-export."),
    (r"/inlamningar", "in", "Här bedömer registratorn handlingar som personalen skickat in via Personalingången: diarieför "
                            "eller avvisa."),
    (r"/tjanst(?:/\d+)?", "prova", "Här prövar registratorn, rektorn eller elevhälsan personalens begäranden om uppgifter "
                                   "för sitt arbete i skolan (visas i 7 dagar på Min sida utan nedladdning)."),
    (r"/handlingar/oppet-kopia", "skicka", "Här granskar och godkänner registratorn vilka filer och maskade kopior som får "
                                           "visas i det öppna diariet."),
    (r"/handlingar/\d+/oppet-kopia", "skicka", "Läs kopian noga och kontrollera att alla sekretesskyddade uppgifter är maskade "
                                               "innan du godkänner den för det öppna diariet."),
    (r"/statistik", "klar", "Här ser du nyckeltal, trender över tid och kan exportera underlag i Excel, CSV, PDF eller PowerPoint."),
    (r"/elevarenden(?:/\d+)?", "klar", "Här visas avslutade elevärenden i anonymiserad form utan elev- eller vårdnadshavarnamn."),
    # Styrelsens rum (docs/plan/2026-12-14_styrelsens_rum.md).
    (r"/installningar/styrdokument", "klar", "Här står alla styrdokument med läget: saknas, väntar på underskrift, dags att "
                                             "se över eller gäller. Öppna ett dokument för att läsa, kommentera eller ändra det."),
    (r"/installningar/styrdokument/[a-z_0-9]+", "klar", "Checka ut dokumentet för att ändra det: då kan ingen annan ändra det "
                                                        "samtidigt. När texten är klar: Klar för beslut. Ordföranden och "
                                                        "ledamoten skriver under med sammanträdets datum och paragraf."),
    (r"/installningar/styrdokument/[a-z_0-9]+/redigera", "klar", "Du har dokumentet. Skriv en rad om vad du ändrade och "
                                                                 "klicka Checka in. Då blir det en ny version."),
    (r"/installningar/styrdokument/[a-z_0-9]+/versioner", "klar", "Varje version och vad som ändrades mot den förra."),
    (r"/huvudman/tillsyn", "klar", "Läget i siffror, samma som revisorn ser, årsrapporten och personuppgiftsincidenterna."),
    (r"/huvudman/protokoll", "klar", "Ladda upp protokollet när det är justerat. Besluten om styrdokument kopplas till "
                                     "paragraferna."),
    (r"/huvudman", "prova", "Här ser styrelsen anmälningar, larm, klagomål till huvudman och personuppgiftsincidenter utan "
                            "personnamn. En ledamot med koppling till ett ärende kan anmäla eget jäv direkt på ärendet."),
    (r"/klagomal/\d+", "prova", "Här hanteras klagomål steg för steg (beredare, jäv, frågor till rektor, yttrande, "
                                "styrelsens beslut och återrapport)."),
    (r"/sakerhetskopia", "klar", "Här sköter systemadmin nattliga säkerhetskopior, provläsning, krypterad molnkopia, "
                                 "export, E-ARK-arkivpaket och återställning."),
    (r"/installningar(?:/.*)?", "klar", "Inställningar i fem grupper: skola och kontakt, användare och beslutsrätt, "
                                        "e-post och vägar in, begäran/styrdokument/IHP/skolregister (inkl. CSV/Excel-import) "
                                        "samt säkerhetskopia, diariemapp och övningsläge – plus Avancerat längst ned."),
    # Diariemappen på filservern (03-spec §10–§11).
    (r"/diariemapp", "klar", "Här ser du läget för kopian av diariet på filservern: när den senast uppdaterades, vakten och "
                             "det som behöver ses över. Autodiarium rör inte filer som någon annan har lagt dit eller ändrat."),
    (r"/diariemapp/inlasning", "klar", "Här läser systemadministratören in det som har förts in för hand. Varje rad med "
                                       "M-nummer blir en ny handling, som registratorn sedan granskar på Idag."),
    (r"/hjalp.*", "klar", "Hjälpen beskriver varje steg. Sidan Så arbetar vi visar hela flödet med färgerna."),
    (r"/sa-arbetar-vi", "klar", "Här är de tre flödena: en handling kommer in, någon begär handlingar, och ett ärende från början "
                                "till slut. Färgerna är desamma på alla sidor."),
    (r"/wiki.*", "klar", "Lagwikin förklarar reglerna i klarspråk, med länk till lagtexten."),
]


def _nu_pa_sidan(conn, user, vag):
    """Det användaren ska göra nu, på ärendets sida och på en granskad handling i ärendet (nasta_steg, NS4)."""
    from .nasta_steg import nasta_steg
    m = re.fullmatch(r"/(arenden|handlingar)/(\d+)", vag)
    if not m:
        return None
    aid = int(m.group(2))
    if m.group(1) == "handlingar":
        h = conn.execute("SELECT arende_id FROM handling WHERE id = ? AND granskad_av IS NOT NULL", (aid,)).fetchone()
        aid = h["arende_id"] if h else None
    nu = nasta_steg(conn, user, aid) if aid else None
    return nu if nu and nu["lage"] not in ("klar", "vanta") else None


def sidtext(conn, user, sida):
    """Guidens kommentar till sidan: {fas, fas_namn, text}. Sidor med ett läge (handling, begäran) får en text för läget."""
    vag = (sida or "/").split("?")[0].split("#")[0] or "/"
    fraga = (sida or "").split("?")[1] if "?" in (sida or "") else ""
    fas, text = None, None
    m = re.fullmatch(r"/handlingar/(\d+)", vag)
    if m:
        h = conn.execute("SELECT granskad_av, arende_id, riktning FROM handling WHERE id = ?", (int(m.group(1)),)).fetchone()
        if h and not h["granskad_av"] and (user or {}).get("roll") != "ADMIN":
            fas, text = "in", "AI-stödet har föreslagit uppgifterna för handlingen. Registratorn granskar dem."
        elif h and not h["granskad_av"]:
            fas, text = "in", ("AI-stödet har föreslagit uppgifterna för handlingen. Jämför dem med filen. Rätta det som är fel "
                               "och klicka Spara och godkänn. Hör den till en sak som redan har ett ärende? Lägg till den från ärendets sida.")
        elif h:
            fas, text = "samla", ("Handlingen är granskad." + ("" if h["arende_id"] else " Den hör inte till något ärende än. "
                                  "Hör den till en sak? Klicka Lägg i ett ärende."))
    nu = _nu_pa_sidan(conn, user, vag)
    if nu:
        fas, text = "samla", (nu["fraga"].rstrip(".?!") + ("?" if nu["fraga"].endswith("?") else ".") + " " + nu["gor"]).strip()
        if m:
            text = "Du behöver inte göra något på den här sidan. Handlingen är redan granskad."
    # Revisorn öppnar inte begärandena: sidan kommer från webbläsaren och ger inget om en begäran (säkerhetsgranskningen pass 03).
    m = re.fullmatch(r"/begaran/(\d+)", vag) if (user or {}).get("roll") != "REVISOR" else None
    if m:
        b = conn.execute("SELECT b.*, (SELECT COUNT(*) FROM begaran_handling bh WHERE bh.begaran_id = b.id) AS antal "
                         "FROM begaran b WHERE b.id = ?", (int(m.group(1)),)).fetchone()
        if b:
            # Fasen kommer från service.begaran_fas: samma svar som på begärans sida och på Idag (granskningen N2).
            from .service import begaran_fas
            fas = begaran_fas(conn, user, b)
            if fas == "klar":
                # "expedierad" bara när det stämmer: ett svar som sparas skickar personen själv (X24, junioren).
                text = "Begäran är klar. Inget mer att göra här."
            elif fas == "makulerad":
                text = "Det här var ingen begäran. Inget mer att göra."
            elif fas == "skicka" and b["status"] == "NY" and b["ingar_av"] is not None:
                # Svaret "inga handlingar" är sparat; den som skrev det skickar det själv (regel M1, 2026-11-12).
                from .utlamning import mejlas
                knapp = "Skicka svaret" if mejlas(b) else "Spara svaret och avsluta"  # samma ord som knappen (G36)
                text = f"Svaret att inga handlingar finns är sparat. Läs det en gång till och klicka {knapp}."
            elif fas == "skicka":
                # Samma ord som knapparna i steget (UX-svepet 2026-11-13): Markera som expedierad finns bara under Annat sätt.
                if registrator_skickar_begaran(conn, user, b):
                    text = ("Beslutet är fattat och din del är klar. Registratorn skickar svaret till personen, "
                            "men du kan också skicka det själv här om du vill.")
                else:
                    text = "Beslutet är fattat. Läs svaret till personen nedan, ändra det om du vill och skicka det."
            elif fas == "samla" and not b["antal"]:
                text = ("Ta fram handlingarna som begärs: sök, och klicka Lägg till på varje handling som hör hit. "
                        "Fråga aldrig vem personen är eller varför hen vill ha handlingarna. När listan är klar klickar du "
                        "Listan är klar – pröva nu.")
            elif fas == "samla":
                text = "Gå igenom listan och klicka Listan är klar."
            else:
                text = ("Handlingarna är samlade. Nu ska någon med rätt att besluta pröva dem. Klicka Listan är klar – pröva nu. "
                        "Ska någon annan pröva? Välj personen under Vill du att någon annan prövar och klicka Skicka till prövning. "
                        "Den som får besluta klickar Pröva nu och kommer till sidan Beslut.")
    if vag == "/skapa" and "nya=" in fraga:
        fas, text = "samla", ("Här ser du det som kom in. Kontrollera att allt kom med. Lägg sedan handlingarna i ett ärende, "
                              "eller låt dem vänta på Idag tills någon har granskat dem.")
    if text is None:
        for monster, f, t in _SIDOR:
            if re.fullmatch(monster, vag):
                fas, text = f, t
                break
    if text is None:
        return None
    # Texten följer rollen (UX-svepet 2026-11-13, junioren jr_visuell): Att granska finns bara för registratorn, och
    # revisorn läser men ändrar inget.
    roll = (user or {}).get("roll")
    if vag in ("/", "/logg/verifiera") and roll == "REVISOR":
        text = ("Det här är din startsida med Regelefterlevnad och tillsyn, hashkedjans kontroll och loggexport. "
                "Diariet läser du under Sök och stickprov gör du under Granskning.")
    elif vag == "/" and roll != "ADMIN":
        text = "Det här är Idag. Överst står det du ska göra, i ordning, med det som är mest bråttom först."
    elif roll == "REVISOR" and re.fullmatch(r"/arenden/\d+", vag):
        text = "Ett ärende samlar allt om en sak. Här ser du handlingarna och besluten i ordning. Du kan läsa, men inte ändra."
    elif roll == "HUVUDMAN" and vag == "/skapa":
        text = ("Här registrerar du ett klagomål som har kommit direkt till huvudmannen eller styrelsen. "
                "Dra in mejlet eller filerna så läser AI-stödet innehållet och fyller i förslag, eller skriv själv.")
    return {"fas": fas, "fas_namn": FASER[fas], "text": text}


# Instruktioner: stegen som visas under "Instruktioner" överst på sidan, efter sidans text (sidtext).
_STEG = [
    (r"/", ["Börja överst i Väntar på dig. Det som är mest bråttom står först.",
            "Öppna en handling under Att granska. Jämför AI-stödets förslag med filen.",
            "Rätta det som är fel och klicka Spara och godkänn på handlingens sida.",
            "Är du osäker? Klicka Fråga AI längst ner till höger."]),
    (r"/skapa", ["Dra in filerna i rutan, välj filer eller klicka Skanna med kamera direkt i webbläsaren.",
                 "Välj hur de kom in. Mejl (.eml och .msg) blir E-post av sig själv.",
                 "Klicka Registrera filerna. Filerna sparas som de är.",
                 "Kontrollera det som kom in och klicka Granska, eller låt det vänta på Idag.",
                 "Ett samtal eller möte skriver du som en 2-stegs AI-tjänsteanteckning med 6 basuppgifter och elevsök längre ner."]),
    (r"/sok", ["Skriv ett ord eller en fras och klicka Sök.",
               "Begränsa med filtren, till exempel datum, process eller tagg.",
               "Klicka på en rubrik i tabellen för att sortera.",
               "Klicka på en rad för att öppna handlingen."]),
    (r"/begaran/\d+", ["Sök fram handlingarna som begärs och klicka Lägg till på varje.",
                        "När listan är klar: klicka Listan är klar – pröva nu.",
                        "Vill du att någon annan prövar? Välj personen under Vill du att någon annan prövar.",
                        "När beslutet är fattat: läs svaret till personen och skicka det."]),
    (r"/beslut/\d+", ["Gå igenom varje handling: lämna ut, maska (använd Byt lagrum per ruta vid flera lagrum), lämna ut med förbehåll (10 kap. 14 § OSL) eller avslå.",
                  "Kryssa i att du har sökt i andra system och prövat sekretessen.",
                  "Klicka Fatta beslut. Beslutet blir en PDF och din del är klar – registratorn sköter steg 4 Skicka.",
                  "Du beslutar, inte AI-stödet."]),
    (r"/arenden/\d+", ["Här ser du ärendets handlingar, uppgifter, ansvarig och beslut i ordning.",
                        "Lägg till fler handlingar här eller från Skapa; sätt Gallringsstopp i panelen vid tillsyn eller tvist.",
                        "Klicka Godkänn och avsluta ärendet när saken är klar."]),
    (r"/handlingar/\d+", ["Öppna filen och jämför med uppgifterna (använd Pröva om om AI ska ompröva – befintlig sekretessmarkering behålls).",
                           "Ändra direkt i fälten det som är fel: beskrivning, datum, process, Typ av handling (styr bevarandetid) och taggar.",
                           "Kryssa bara i Dölj i diariet under avsändare eller mottagare om namnet avslöjar något känsligt; sätt Gallringsstopp under fliken Gallringsstopp vid behov.",
                           "Klicka Spara och godkänn. Vill du ha en andra åsikt? Klicka Fråga AI och fråga om fälten."]),
    (r"/diariemapp", ["Står något under Att se över? Flytta bort filen i filservern, eller läs in det som förts in för hand.",
                      "Uppdatera nu och Full kontroll nu gör samma sak som schemat, med detsamma."]),
    (r"/diariemapp/inlasning", ["Kontrollera raderna och filerna. En rad med problem hoppas över.",
                                "Klicka Läs in. Filerna tas bort ur mappen först när de finns i diariet.",
                                "Granska sedan de nya handlingarna på Idag, som vanligt."]),
    (r"/installningar", ["Klicka på en rubrik för att öppna den.",
                         "Ändringar sparas direkt. Du ser Sparat kl. … när det är klart.",
                         "En knapp som Lägg till och skicka inbjudan sparar först när du klickar på den."]),
    (r"/eht", ["Börja överst i Väntar på dig. Klicka på en uppgift för att öppna ärendet.",
               "Står ett ärende under Ingen har tagit de här ärendena? Klicka Jag tar ärendet, så blir du ansvarig.",
               "Nytt ärende: välj vad det gäller, skriv en rubrik utan namn och välj eleven. Uppgifterna läggs till av sig själva."]),
    (r"/eht/arenden/\d+/uppgifter/\d+", ["Står det något i ärendet att hämta, kan AI-stödet fylla i det. Det du har "
                                         "skrivit står kvar. Det som bara du vet, som ett samtal, skriver du själv.",
                                         "Läs det som står och ändra det som är fel. Formulera om med AI-stödet gör en text saklig.",
                                         "Klicka knappen längst ner. Formuläret sparas som en handling i ärendet."]),
    (r"/eht/(?:sok|personer)", ["Sök på ärendenummer, elev, personal eller ett ord i handlingarna, eller klicka på en klass.",
                        "Klicka på ett namn för att öppna Elevkortet eller personalkortet."]),
    (r"/eht/personer/\d+", ["Nytt elevärende: eleven blir deltagare direkt.",
                            "Elever, personal och vårdnadshavare kommer från Google-synk, CSV/Excel-import (Inställningar → Skolregister) eller InfoMentor. Saknas någon kan du lägga till hen här.",
                            "Fråga AI kan sammanfatta elevens ärenden åt dig."]),
    (r"/eht/arenden/\d+", ["Öppna en uppgift och fyll i den, eller låt AI-stödet fylla i ett förslag.",
                           "Skriv in eleven och andra som hör till ärendet under Deltagare. Namnen står bara där.",
                           "Skriv en anteckning efter varje samtal eller möte.",
                           "När allt är gjort: skriv vad som utreddes och gjordes, och klicka Avsluta ärendet."]),
    (r"/mitt-konto", ["Klicka på en rubrik för att öppna den.",
                      "Ställ in Semesterläge och ställföreträdare, E-post när något väntar och eget Utseende/tema (sparas direkt).",
                      "Kan någon annan känna till ditt lösenord? Öppna Lösenord och klicka Ge mig ett nytt lösenord. Då avslutas dina andra inloggningar."]),
]


def instruktion(conn, user, sida):
    """Sidans instruktion: {fas, fas_namn, text, steg}. Samma text som Hjälp med den här sidan, plus stegen."""
    vag = (sida or "/").split("?")[0].split("#")[0] or "/"
    # Sidor som man bara läser (hjälpen, lagwikin, planen, Så arbetar vi) behöver ingen instruktion (användaren 2026-10-18).
    if re.fullmatch(r"/(hjalp|wiki)(/.*)?|/ihp|/sa-arbetar-vi", vag):
        return None
    steg = next((s for monster, s in _STEG if re.fullmatch(monster, vag)), [])
    if vag == "/" and (user or {}).get("roll") != "ADMIN":  # Att granska finns bara för registratorn
        steg = [s for s in steg if "granska" not in s.lower() and "Spara och godkänn" not in s]
    if re.fullmatch(r"/begaran/\d+", vag) and (bas := sidtext(conn, user, sida)) and bas.get("fas") in ("klar", "makulerad"):
        steg = []  # en klar begäran: stegen är gjorda (junioren jr_visuell)
    if (user or {}).get("roll") == "REVISOR":  # revisorn läser: inga steg som kräver knappar hen inte har
        if vag == "/":
            steg = []
        elif re.fullmatch(r"/arenden/\d+", vag):
            steg = ["Här ser du ärendets handlingar och beslut i ordning.",
                    "Öppna en handling för att läsa den. Du kan läsa, men inte ändra."]
    if re.fullmatch(r"/handlingar/\d+", vag) and (user or {}).get("roll") != "ADMIN":
        steg = ["Öppna filen och läs uppgifterna.", "Registratorn granskar och rättar uppgifterna.",
                "Har du en fråga om handlingen? Klicka Fråga AI, eller fråga registratorn."]
    nu = _nu_pa_sidan(conn, user, vag)
    if nu and vag.startswith("/arenden/"):
        knapp = nu.get("knapp") or ("Avsluta ärendet" if nu["lage"] == "avsluta" else "Lägg till")
        steg = ["Läs rutan Gör det här nu, överst på sidan.", f"Klicka på knappen {knapp} när det stämmer.",
                "Då visar rutan nästa sak. Resten av sidan behöver du inte läsa."]
    elif nu:
        steg = ["Läs handlingen om du vill veta mer.", "Klicka på Tillbaka till det du ska göra."]
    if vag == "/skapa" and (user or {}).get("roll") == "HUVUDMAN":
        steg = ["Dra in mejlet eller filerna du fick (eller klicka och välj) så fyller AI-stödet i fälten som förslag.",
                "Kontrollera rubriken (utan personnamn), området, datumet och sammanfattningen, och ändra det som inte stämmer.",
                "Klicka Registrera klagomålet."]
    bas = sidtext(conn, user, sida)
    if bas is None and not steg:
        return None
    ut = dict(bas or {"fas": None, "fas_namn": "", "text": ""})
    ut["steg"] = steg
    # Rutinen för begäran: länk på sidorna där en begäran tas emot, samlas och prövas.
    ut["rutin"] = bool(re.fullmatch(r"/(begaran(/\d+)?|beslut/\d+)", vag))
    return ut


# Sidan Så arbetar vi: de tre flödena. Samma faser som ovan.
FLODEN = [
    {"id": "handling", "rubrik": "En handling kommer in",
     "ingress": "Ett brev, ett mejl, en anmälan eller ett dokument som skolan själv har skrivit.",
     "steg": [
         {"fas": "in", "rubrik": "Registrera", "text": "Handlingen kommer in med e-post, skanner, Personalingången eller "
          "via Skapa (även Skanna med kamera och 2-stegs AI-tjänsteanteckning). Den sparas som den är och får datum och nummer.",
          "vem": "registratorn, beslutsfattaren eller personal, eller automatiskt", "lank": "/skapa", "var": "Skapa"},
         {"fas": "in", "rubrik": "AI-stödet föreslår", "text": "AI-stödet läser handlingen och föreslår beskrivning, avsändare, "
          "process och sekretessmarkering. Texten i bilder och skannade sidor blir sökbar.", "vem": "AI-stödet (bara förslag)",
          "lank": None, "var": ""},
         {"fas": "in", "rubrik": "Granska", "text": "Jämför förslaget med filen. Rätta det som är fel och klicka Spara och godkänn.",
          "vem": "registratorn", "lank": "/#att-granska-rubrik", "var": "Idag, Att granska"},
         {"fas": "samla", "rubrik": "Lägg i ett ärende", "text": "Hör handlingen till en sak, till exempel en anmälan? Lägg den i "
          "ärendet, eller starta ett nytt.", "vem": "registratorn eller beslutsfattaren", "lank": "/skapa", "var": "Skapa, eller handlingens sida"},
         {"fas": "klar", "rubrik": "Bevara eller gallra", "text": "Handlingen sparas enligt de 9 KlaSSa-processerna i "
          "informationshanteringsplanen och skyddas av Gallringsstopp vid tillsyn, tvist, begäran eller överklagande. "
          "Gallring kräver styrelsens delegation och beslut.",
          "vem": "den som har delegation för gallring", "lank": "/gallring", "var": "Gallring"},
     ]},
    {"id": "begaran", "rubrik": "Någon vill ta del av handlingar",
     "ingress": "En begäran om allmän handling (TF) eller om registerutdrag (GDPR art. 15). Vid TF gäller efterforskningsförbud "
                "(fråga aldrig vem eller varför); vid GDPR kontrolleras alltid sökandens identitet.",
     "steg": [
         {"fas": "in", "rubrik": "Registrera begäran", "text": "En begäran via webben eller mejl kommer in av sig själv. "
          "Telefon, besök eller brev registrerar du. Tidsmålet börjar räknas.", "vem": "registratorn eller beslutsfattaren", "lank": "/skapa#ny-begaran", "var": "Skapa"},
         {"fas": "samla", "rubrik": "Ta fram handlingarna", "text": "Sök fram det som begärs och lägg till det. AI-stödet föreslår "
          "handlingar, men du väljer. Har du själv rätt att besluta kan du pröva direkt.", "vem": "registratorn eller beslutsfattaren", "lank": "/", "var": "begärans sida, från Idag"},
         {"fas": "prova", "rubrik": "Pröva och besluta", "text": "Varje handling prövas: lämna ut, maska (med lagrum per ruta), "
          "lämna ut med förbehåll (10 kap. 14 § OSL) eller avslå. TF-beslut får besvärshänvisning till kammarrätten; "
          "beslut om GDPR-registerutdrag överklagas inte till kammarrätten utan hänvisar till IMY och allmän domstol.",
          "vem": "den som har rätt att besluta",
          "lank": "/", "var": "Beslut, från Idag"},
         {"fas": "skicka", "rubrik": "Skicka", "text": "Efter beslutsfattarens beslut sköter registratorn normalt steg 4 "
          "och skickar svaret, beslutet och handlingarna på ett säkert sätt.", "vem": "registratorn, eller den som har beslutat", "lank": "/", "var": "begärans sida, från Idag"},
         {"fas": "klar", "rubrik": "Klart", "text": "Begäran är avslutad. Allt finns kvar i ärendet.", "vem": "–",
          "lank": None, "var": ""},
     ]},
    {"id": "arende", "rubrik": "Ett ärende från början till slut",
     "ingress": "Till exempel en anmälan om kränkande behandling: allt som hör till saken samlas i ett ärende.",
     "steg": [
         {"fas": "in", "rubrik": "Det första kommer in", "text": "Anmälan, brevet eller mejlet registreras som en handling.",
          "vem": "registratorn eller beslutsfattaren", "lank": "/skapa", "var": "Skapa"},
         {"fas": "samla", "rubrik": "Starta ärendet och samla", "text": "Starta ett ärende. Lägg dit allt som hör till saken: mejl, "
          "tjänsteanteckningar från samtal och möten, och dokument som skolan skriver.", "vem": "registratorn eller beslutsfattaren",
          "lank": "/skapa", "var": "Skapa"},
         {"fas": "prova", "rubrik": "Besluta i saken", "text": "Beslutet fattas av den som har rätt enligt delegationsordningen, "
          "och läggs i ärendet som en handling.", "vem": "den som har rätt att besluta", "lank": None, "var": ""},
         {"fas": "skicka", "rubrik": "Skicka beslutet", "text": "När skolan skickar ett dokument till någon utanför skolan blir det "
          "en allmän handling (TF 2 kap. 10 §).", "vem": "registratorn", "lank": None, "var": ""},
         {"fas": "klar", "rubrik": "Avsluta ärendet", "text": "Skolans egna dokument som inte har skickats blir allmänna när "
          "ärendet är avslutat.", "vem": "registratorn", "lank": None, "var": ""},
     ]},
]


# Kvitto efter en åtgärd (beslut av användaren 2026-09-27): varje lyckad ändring visar ett meddelande, så att ingen
# behöver undra om det gick, eller skicka samma sak två gånger. KlartMiddleware (api.py) sätter texten i svaret;
# app.js visar den, också efter att sidan har laddats om eller bytts. (metod, sökväg som reguljärt uttryck, text)
KLART_API = [
    ("POST", r"/api/hamtlankar/\d+/forlang", "Klart. Länken är förlängd."),
    # Diariemappen på filservern (03-spec §10). Läget, knapparna och inläsningen sätter sitt eget kvitto.
    ("POST", r"/api/installningar/diariemapp/lage$", "Klart. Läget är ändrat."),
    ("POST", r"/api/installningar/diariemapp$", "Klart. Diariemappens inställningar är sparade."),
    ("POST", r"/api/diariemapp/testa$", "Klart. Anslutningen är testad."),
    ("POST", r"/api/diariemapp/uppdatera$", "Klart. Uppdateringen har startat."),
    ("POST", r"/api/diariemapp/kontroll$", "Klart. Kontrollen har startat."),
    ("POST", r"/api/diariemapp/inlasning$", "Klart. Raderna är inlästa."),
    ("POST", r"/api/granska", "Klart. Handlingen är granskad och godkänd."),
    ("POST", r"/api/handlingar/\d+/oppet-kopia/neka", "Klart. Filen visas inte i det öppna diariet."),
    ("POST", r"/api/handlingar/\d+/oppet-kopia", "Klart. Allmänheten kan nu läsa kopian i det öppna diariet."),
    ("POST", r"/api/klagomal/\d+/tvatt", "Klart. Den tvättade texten är sparad."),
    ("POST", r"/api/upload", "Klart. Filen är uppladdad och registrerad."),
    ("POST", r"/api/skapa/filer", "Klart. Filerna är registrerade som handlingar."),
    ("POST", r"/api/inlamningar/\d+/diarifor", "Klart. Filen är diarieförd."),
    ("POST", r"/api/inlamningar/\d+/avvisa", "Klart. Filen sparas inte i diariet."),
    ("POST", r"/lamna-in/bekrafta/[\w-]+", "Tack. Filen har kommit in."),
    # Porten och hjälpen (P1–P7, docs/plan/2026-11-19_porten.md). Sidorna säger själva vad som har hänt (kvitto(None)).
    ("POST", r"/lamna-in/porten", "Klart. Öppna länken i mejlet."),
    ("POST", r"/lamna-in/oppna/[\w-]+", "Personalingång är öppen."),
    ("POST", r"/lamna-in/byt", "Klart. Skriv en ny e-postadress."),
    ("POST", r"/lamna-in/anmal/granska$", "AI-stödet har granskat din anmälan."),
    ("POST", r"/lamna-in/mina/samtal/\d+", "Tack. Svaret är sparat."),
    ("POST", r"/lamna-in/mina/komplettera/\d+", "Tack. Svaret är sparat."),
    ("POST", r"/lamna-in/mina/uppgift/\d+/klar$", "Klart. Uppgiften är markerad som gjord."),
    ("POST", r"/lamna-in/tjanst", "Klart. Begäran har skickats. Du får ett mejl när den är prövad."),
    ("POST", r"/lamna-in/klagomal$", "Tack. Ditt klagomål har kommit in."),
    ("POST", r"/lamna-in/foremal/forslag$", "AI-stödet har förberett dokumentationen."),
    ("POST", r"/lamna-in/foremal$", "Tack. Omhändertagandet är dokumenterat i diariet."),
    ("POST", r"/lamna-in/anteckning/forslag$", "AI-stödet har granskat din anteckning och fyllt i fälten."),
    ("POST", r"/lamna-in/anteckning$", "Tack. Tjänsteanteckningen är sparad i diariet."),
    ("POST", r"/api/tjanst/\d+/urval/\d+", "Sparat."),
    ("POST", r"/api/tjanst/\d+/urval", "Klart. Handlingarna ligger i urvalet, ikryssade."),
    ("POST", r"/api/tjanst/\d+/beslut", "Klart. Beslutet är sparat och personen har fått ett mejl."),
    ("POST", r"/lamna-in", "Klart. Kontrollera och lämna in."),
    ("POST", r"/api/skapa/anteckning/forslag$", "AI-stödet har granskat anteckningen och fyllt i fälten."),
    ("POST", r"/api/skapa/anteckning", "Klart. Tjänsteanteckningen är sparad."),
    ("POST", r"/api/rattelser/\d+/godkann", "Klart. Rättelsen är godkänd och införd."),
    ("POST", r"/api/rattelser/\d+/avsla", "Klart. Rättelseförslaget är avslaget."),
    ("POST", r"/api/handlingar/\d+", "Ändringarna är sparade."),
    ("POST", r"/api/arenden/\d+/gdpr-radering/besvara", "Klart. Svaret är registrerat och ärendet är avslutat."),
    ("POST", r"/api/arenden", "Klart. Ärendet är skapat."),
    ("POST", r"/api/arenden/\d+/deltagare/\d+/andra", "Klart. Deltagaren är ändrad."),
    ("POST", r"/api/arenden/\d+/deltagare/\d+/ta-bort", "Klart. Deltagaren är borttagen ur ärendet."),
    ("POST", r"/api/arenden/\d+/deltagare", "Klart. Deltagaren är tillagd i ärendet."),
    ("POST", r"/api/arenden/\d+/uppgift/\d+/klar", "Klart. Uppgiften är markerad som gjord."),
    ("POST", r"/api/arenden/\d+/uppgift/\d+/angra", "Klart. Det är ångrat. Uppgiften är inte gjord."),
    ("POST", r"/api/arenden/\d+/uppgift", "Klart. Uppgiften är tillagd i ärendet."),
    ("POST", r"/api/arenden/\d+/tilldela", "Klart. Ansvarig och tidsmål är sparade."),
    ("POST", r"/api/arenden/\d+/eht-inbjudan/\d+/ta-bort", "Klart. Inbjudan är borttagen."),
    ("POST", r"/api/eht/arenden/\d+/uppgifter/\d+/underlag-sett", "Klart. Steget är markerat som genomgånget."),
    ("POST", r"/api/arenden/\d+/eht-inbjudan", "Klart. Personen i elevhälsan är inbjuden och har fått en notis."),
    ("POST", r"/api/handlingar/\d+/arende", "Klart. Handlingen är kopplad till ärendet."),
    ("POST", r"/api/handlingar/\d+/chatt-andring", "Ändringen är sparad."),
    ("POST", r"/api/begaran", "Klart. Begäran är registrerad. Tidsmålet räknas från nu."),
    ("POST", r"/api/begaran/\d+/beslut", "Klart. Beslutet är fattat och sparat."),
    ("POST", r"/api/begaran/\d+/forbehall-kontroll$", "AI-stödet har kontrollerat förbehållet."),
    ("POST", r"/api/begaran/\d+/ai-sok", "Klart. AI-stödet har fått begäran igen och söker nu."),
    ("PUT", r"/api/installningar", "Klart. Inställningarna är sparade."),
    ("POST", r"/api/installningar/uppgifter", "Klart. Uppgifterna är sparade."),
    ("POST", r"/api/installningar/epost", "Klart. E-postinställningarna är sparade."),
    ("POST", r"/api/installningar/epost/prov", "Klart. Provmejlet är skickat."),
    ("POST", r"/api/epost-filter/karantan/slang-alla", "Klart. Alla bortsorterade mejl är slängda."),
    ("POST", r"/api/epost-filter/karantan/\d+/slang-ignorera", "Klart. Mejlet är slängt och avsändaren ignoreras framöver."),
    ("POST", r"/api/epost-filter/karantan/\d+/slang", "Klart. Mejlet är slängt."),
    ("POST", r"/api/epost-filter/karantan/\d+/ta-in", "Klart. Mejlet är registrerat i diariet."),
    ("POST", r"/api/epost-filter/regler/ta-bort", "Klart. Ignoreringsregeln är borttagen."),
    ("POST", r"/api/epost-filter/regler", "Klart. Ignoreringsregeln är sparad."),
    ("POST", r"/api/installningar/skolregister/importera", "Klart. Skolregistret är importerat."),
    ("POST", r"/api/installningar/skolregister/person/\d+/aktiv", "Klart. Personens status är ändrad."),
    ("POST", r"/api/installningar/skolregister/person", "Klart. Personen är tillagd i skolregistret."),
    ("POST", r"/api/installningar/skolregister/klasslistor", "Klart. Läsårets klasslistor är sparade i diariet."),
    ("POST", r"/api/installningar/skolregister/hamta", "Klart. Skolregistret är hämtat."),
    ("POST", r"/api/installningar/skolregister", "Klart. Skolregistrets inställningar är sparade."),
    ("POST", r"/api/installningar/infomentor", "Klart. Vårdnadshavarna är importerade."),
    ("POST", r"/api/eht/personer/\d+/andra", "Klart. Uppgifterna är sparade."),
    ("POST", r"/api/eht/personer", "Klart. Personen är tillagd i skolregistret."),
    ("POST", r"/api/installningar/inlamningsmappar", "Klart. Mappen är tillagd. Det som läggs där hämtas inom en minut, eller vid tiden du valde."),
    ("POST", r"/api/installningar/inlamningsmappar/ta-bort", "Klart. Mappen är borttagen ur listan. Filerna i den finns kvar."),
    ("POST", r"/api/installningar/inlamningsmappar/andra", "Klart. Mappen är ändrad."),
    ("POST", r"/api/installningar/inlamningsmappar/ny-mapp", "Klart. Mappen är skapad."),
    ("POST", r"/api/installningar/provlasning", "Klart. Provläsningen är registrerad."),
    ("POST", r"/api/installningar/fyra-ogon", "Klart. Inställningen för fyra ögon är sparad."),
    ("POST", r"/api/installningar/tema-bild", "Klart. Inställningen för temabilden är sparad."),
    ("POST", r"/api/konto/nytt-losenord", "Klart. Du har ett nytt lösenord. Skriv upp det."),
    ("POST", r"/api/konto/rorelse", "Klart. Valet om rörelse är sparat."),
    ("POST", r"/api/installningar/ai-namn", "Klart. AI-assistentens namn är sparat."),
    ("POST", r"/api/installningar/varumarke", "Klart. Namn och logotyp är sparade."),
    ("POST", r"/api/konto/notiser", "Klart. Ditt val om e-post är sparat."),
    ("POST", r"/api/tur/klar", "Klart. Rundturen startar inte av sig själv igen. Du startar den under Mitt konto."),
    ("POST", r"/api/konto/loggut-overallt", "Klart. Du är utloggad på alla andra enheter."),
    ("POST", r"/api/anvandare", "Klart. Användaren är tillagd och har fått ett mejl med en engångslänk."),
    ("POST", r"/api/anvandare/\d+/inaktivera", "Klart. Användaren är avstängd och utloggad."),
    ("POST", r"/api/anvandare/\d+/aktivera", "Klart. Användaren kan logga in igen."),
    ("POST", r"/api/anvandare/\d+/kod", "Klart. Den nya inloggningskoden gäller från nu."),
    ("POST", r"/api/anvandare/\d+/uppdrag", "Klart. Uppdraget är sparat. Det står vid underskrifterna."),
    ("POST", r"/api/anvandare/\d+/roller/lagg-till", "Klart. Rollen är tillagd och står i loggen."),
    ("POST", r"/api/anvandare/\d+/roller/ta-bort", "Klart. Rollen är borttagen och står i loggen."),
    ("POST", r"/api/anvandare/\d+/roll", "Klart. Rollen är bytt och gäller direkt. Bytet står i loggen."),
    ("POST", r"/api/anvandare/\d+/aterhallning", "Klart. Ett mejl med en engångslänk är skickat. Hen hämtar ett nytt lösenord och lägger till en reservadress igen."),
    ("POST", r"/api/anvandare/\d+/ta-bort", "Klart. Kontot är borttaget. E-postadressen kan registreras igen."),
    ("POST", r"/inlogg/kod", "Klart. Du är inloggad."),
    ("POST", r"/inlogg/kod/ny", "Klart. Ett nytt mejl med en kod är skickat."),
    ("POST", r"/inlogg/lank/[^/]+", "Klart. Du är inloggad."),
    ("POST", r"/glomt", "Om adressen finns får den ett mejl med en engångslänk."),
    ("POST", r"/aktivering/[\w-]+", "Klart. Adressen är bekräftad."),
    ("POST", r"/epost-verifiera/skicka", "Klart. Mejlet är skickat."),
    ("POST", r"/epost-verifiera/kod", "Klart. Adressen är bekräftad. Välkommen till Autodiarium!"),
    ("POST", r"/api/begaran/\d+/handlingar", "Klart. Handlingarna i begäran är sparade."),
    ("POST", r"/api/begaran/\d+/lagg-till", "Klart. Handlingen är tillagd i begäran."),
    ("POST", r"/api/begaran/\d+/ta-bort", "Klart. Handlingen är borttagen ur begäran."),
    ("POST", r"/api/begaran/\d+/uppgifter", "Klart. Uppgifterna om begäran är sparade."),
    ("POST", r"/api/begaran/\d+/expediera", "Klart. Begäran är markerad som skickad."),
    ("POST", r"/api/begaran/\d+/skicka", "Klart. Svaret är sparat och klart att skicka."),
    ("POST", r"/api/begaran/\d+/ny-lank", "Klart. En ny länk är skapad. Den gamla fungerar inte längre."),
    ("POST", r"/api/begaran/\d+/brev\.pdf", "Klart. Brevet med länken är klart att skriva ut."),
    ("POST", r"/api/begaran/\d+/aterkalla", "Klart. Länken är stängd."),
    ("POST", r"/api/begaran/\d+/ombud", "Klart. Ombudet är sparat. Ladda upp fullmakten och kontrollera den."),
    ("POST", r"/api/begaran/\d+/fullmakt", "Klart. Fullmakten ligger som handling i ärendet. Kontrollera den nu."),
    ("POST", r"/api/begaran/\d+/fullmakt-kontroll", "Klart. Fullmakten är kontrollerad. Kontrollen är loggad."),
    ("POST", r"/api/begaran/\d+/postadress", "Klart. Postadressen är sparad."),
    ("POST", r"/api/begaran/\d+/leverans", "Klart. Leveransen är registrerad, och begäran är klar."),
    ("POST", r"/api/begaran/\d+/mottagningsbevis", "Klart. Mottagningsbeviset är registrerat."),
    ("POST", r"/api/arenden/\d+/uppgifter", "Klart. Ärendets uppgifter är sparade."),
    ("POST", r"/api/begaran/\d+/overklagande", "Klart. Överklagandet är registrerat i ett nytt ärende."),
    ("POST", r"/api/overklaganden/\d+/rattidsprovning", "Klart. Rättidsprövningen är uppdaterad."),
    ("POST", r"/api/overklaganden/\d+/yttrande", "Klart. Utkastet till yttrande är sparat."),
    ("POST", r"/api/overklaganden/\d+/paket", "Klart. Paketet till kammarrätten är klart. Skicka det skyndsamt."),
    ("POST", r"/api/overklaganden/\d+/avvisa", "Klart. Överklagandet är avvisat."),
    ("POST", r"/api/overklaganden/\d+/omprovning", "Klart. Omprövningen är påbörjad. Fatta det nya beslutet på sidan Beslut."),
    ("POST", r"/api/overklaganden/\d+/omprovning/avbryt", "Klart. Omprövningen är avbruten. Beslutet är som förut."),
    ("POST", r"/api/overklaganden/\d+/kammarratt-underrattad", "Klart. Det är markerat att kammarrätten är underrättad."),
    ("POST", r"/api/overklaganden/\d+/dom", "Klart. Domen är registrerad."),
    ("POST", r"/api/overklaganden/\d+/dom-atgardad", "Klart. Det är markerat att domen är följd."),
    ("POST", r"/api/arenden/\d+/lank", "Klart. Ärendena hör nu ihop."),
    ("POST", r"/api/arenden/\d+/lank/\d+/ta-bort", "Klart. Kopplingen är borttagen."),
    ("POST", r"/api/arenden/\d+/ta-bort-handling", "Klart. Handlingen är borttagen ur ärendet. Den finns kvar i diariet."),
    ("POST", r"/api/arenden/\d+/ta-bort", "Klart. Ärendet är borttaget. Handlingarna ligger kvar i diariet."),
    ("POST", r"/api/arenden/\d+/bilaga", "Klart. Filen är registrerad och ligger i ärendet."),
    ("POST", r"/api/arenden/\d+/koppla-handling", "Klart. Handlingen ligger nu i ärendet."),
    ("POST", r"/api/klagomal/\d+/falt", "Klart. Uppgifterna är sparade."),
    ("POST", r"/api/klagomal/\d+/steg", "Klart. Steget är sparat."),
    ("POST", r"/api/klagomal/\d+/fraga", "Klart. Frågan är tillagd."),
    ("POST", r"/api/klagomal/\d+/fraga/\d+/svar", "Klart. Svaret är sparat."),
    ("POST", r"/api/klagomal/\d+/fraga/\d+/ta-bort", "Klart. Frågan är borttagen."),
    ("POST", r"/api/klagomal/\d+/jav", "Klart. Jävet är antecknat."),
    ("POST", r"/api/klagomal/\d+/jav/\d+/ta-bort", "Klart. Posten är borttagen."),
    ("POST", r"/api/klagomal/\d+/handelse/\d+/ta-bort", "Klart. Raden är borttagen ur kronologin."),
    ("POST", r"/api/klagomal/\d+/handelse", "Klart. Händelsen är tillagd i kronologin."),
    ("POST", r"/api/klagomal/analysera", "Klart. AI-stödet har fyllt i förslag."),
    ("POST", r"/api/klagomal", "Klart. Klagomålet är registrerat."),
    ("POST", r"/klagomal/lamna", "Tack. Klagomålet har kommit in."),
    ("POST", r"/api/lagwiki/kontrollera", "Diariet hämtar lagtexten nu och jämför den med wikin. Det tar någon minut."),
    ("POST", r"/granskning/spara", "Klart. Granskningsbedömningen är sparad i loggen."),
    ("POST", r"/api/begaran/\d+/gdpr-forlang", "Klart. Tiden är förlängd med två månader. Skicka mallen Vi behöver mer tid till personen."),
    ("POST", r"/api/handlingar/\d+/begransa", "Klart. Begränsningen är sparad."),
    ("POST", r"/api/handlingar/\d+/gallringsstopp", "Klart. Gallringsstoppet är sparat."),
    ("POST", r"/api/arenden/\d+/gallringsstopp", "Klart. Gallringsstoppet för ärendet är sparat."),
    ("POST", r"/api/gallring", "Klart. Det du valde är gallrat och gallringen är loggad."),
    ("POST", r"/api/lagwiki/intervall", "Klart. Inställningen är sparad."),
    ("POST", r"/api/lagwiki/forslag/\d+/godkann", "Klart. Sidan är uppdaterad i lagwikin."),
    ("POST", r"/api/lagwiki/forslag/\d+/avsla", "Klart. Sidan behålls som den är, och kontrollen är klar."),
    ("POST", r"/api/ihp/utkast", "Klart. Utkastet är sparat. AI-stödet granskar det nu."),
    ("POST", r"/api/ihp/granska", "AI-stödet granskar planen nu. Det kan ta några minuter."),
    ("POST", r"/api/ihp/andra", "AI-stödet arbetar med dina ändringar. Du ser förslaget när det är klart."),
    ("POST", r"/api/ihp/ai/\d+/godkann", "Klart. Ändringarna är med i utkastet. AI-stödet granskar det nu. Sedan skriver styrelsen under planen."),
    ("POST", r"/api/ihp/ai/\d+/avsla", "Klart. Förslaget är avslaget. Utkastet ändrades inte."),
    ("POST", r"/api/ihp/underskrift", "Klart. Ladda ner planen och låt styrelsen skriva under den."),
    ("POST", r"/api/ihp/aktivera-egen", "Klart. Er informationshanteringsplan gäller nu och styr bevarandetiderna i diariet."),
    ("POST", r"/api/styrdokument/\w+/utkast", "Klart. Ladda ner dokumentet och låt styrelsen skriva under det."),
    ("POST", r"/api/styrdokument/\d+/underskriven", "Klart. Det underskrivna dokumentet är registrerat och gäller nu."),
    ("POST", r"/api/styrdokument/\d+/ta-bort", "Klart. Utkastet är borttaget."),
    ("POST", r"/api/styrdokument/\w+/fardigt", "Klart. Det underskrivna dokumentet är registrerat och gäller nu."),
    ("POST", r"/api/styrdokument/\w+/koppla-handling", "Klart. Handlingen är kopplad som gällande styrdokument."),
    ("POST", r"/api/styrdokument/\w+/sok-handlingar", "Klart. Sökningen efter passande handlingar är färdig."),
    # Styrelsens rum S2 (docs/plan/2026-12-14_styrelsens_rum.md). Pulsen visar inget kvitto (kvitto(None) i svaret): den
    # går var 60:e sekund.
    ("POST", r"/api/styrdokument/\w+/puls", "Klart. Låset är förlängt."),
    ("POST", r"/api/styrdokument/\w+/checka-ut", "Klart. Dokumentet är utcheckat till dig. Ingen annan kan ändra det medan du skriver."),
    ("POST", r"/api/styrdokument/\w+/checka-in", "Klart. Ändringarna är en ny version, och dokumentet är incheckat."),
    ("POST", r"/api/styrdokument/\w+/slapp", "Klart. Dokumentet är incheckat utan ändringar."),
    ("POST", r"/api/styrdokument/\w+/ladda-upp", "Klart. Filens text är en ny version. Du har kvar dokumentet."),
    ("POST", r"/api/styrelsen/protokoll", "Klart. Protokollet är en handling i ärendet Styrelseprotokoll. Registratorn granskar det."),
    ("POST", r"/api/styrelsen/protokoll/\d+/beslut", "Klart. Beslutet är kopplat till protokollet."),
    ("POST", r"/api/styrdokument/\d+/skriv-under", "Klart. Din underskrift är sparad."),
    ("POST", r"/api/installningar/styrdok-underskrifter", "Klart. Antalet underskrifter är sparat."),
    ("POST", r"/api/styrdokument/kommentar/\d+/klar", "Klart. Kommentaren är markerad som klar."),
    ("POST", r"/api/styrdokument/\w+/kommentar", "Klart. Kommentaren är sparad."),
    ("POST", r"/api/styrdokument/\w+/be-om", "Klart. Den som har dokumentet har fått din begäran."),
    ("POST", r"/api/styrdokument/\w+/tvinga-slapp", "Klart. Låset är släppt, och den som hade dokumentet har fått ett mejl om det finns en adress."),
    ("POST", r"/api/styrdokument/\w+/publicera", "Klart. Det är sparat om dokumentet visas på den öppna sidan."),
    ("POST", r"/api/installningar/styrdokument-mapp", "Klart. Mappen för kopiorna på filservern är sparad."),
    ("POST", r"/api/behandlingar/forslag/\w+", "Klart. Behandlingen är med i listan. Fyll i systemet och ändra det som inte stämmer."),
    ("POST", r"/api/behandlingar/\d+/ta-bort", "Klart. Behandlingen är borttagen ur listan."),
    ("POST", r"/api/behandlingar/\d+/ai", "Klart. AI-stödet skriver ett utkast. Det tar några minuter."),
    ("POST", r"/api/behandlingar/\d+$", "Klart. Bedömningen är sparad."),
    ("POST", r"/api/behandlingar$", "Klart. Behandlingen är med i listan."),
    ("POST", r"/api/kalendarium/arkivmyndighet$", "Klart. Uppgiften om samråd med kommunens arkivmyndighet är sparad."),
    ("POST", r"/api/kalendarium$", "Klart. Händelsen finns i kalendariet."),
    ("POST", r"/api/kalendarium/\d+/klar", "Klart. Händelsen är markerad som klar."),
    ("POST", r"/api/kalendarium/\d+/ta-bort", "Klart. Händelsen är borttagen."),
    ("POST", r"/api/ihp/skolregistret", "Klart. Raderna om skolregistret ligger i utkastet. Styrelsen fastställer planen."),
    ("POST", r"/api/ihp/mall", "Klart. Utkastet är ersatt med mallen."),
    ("POST", r"/api/handlingar/\d+/begaran-forslag", "Klart. Begäran är startad."),
    ("POST", r"/api/handlingar/\d+/sekretess-forslag", "Klart. AI-stödet föreslår sekretess så snart det kan."),
    ("POST", r"/api/arenden/\d+/sekretess-forslag", "Klart. AI-stödet föreslår sekretess så snart det kan."),
    ("POST", r"/api/handlingar/\d+/makulera", "Klart. Registreringen är makulerad. Numret står kvar i diariet med skälet."),
    ("POST", r"/api/arenden/\d+/avsluta", "Klart. Ärendet är avslutat."),
    ("POST", r"/api/arenden/\d+/oppna", "Klart. Ärendet är öppnat igen."),
    ("POST", r"/api/eht/arenden/\d+/ta", "Klart. Du ansvarar nu för ärendet och har fått dess uppgifter."),
    ("POST", r"/api/eht/arenden/\d+/huvudman", "Klart. Kränkningen är anmäld till huvudmannen."),
    ("POST", r"/api/eht/arenden/\d+/anonym-kopia", "Klart. Den anonyma kopian är sparad."),
    ("POST", r"/api/eht/arenden/\d+/allvar", "Klart. Bedömningen är ändrad."),
    ("POST", r"/api/huvudman/\d+/last", "Klart. Det står att du har läst den."),
    ("POST", r"/api/huvudman/\d+/begaran", "Klart. Begäran är skickad till rektorn och sparad som en handling."),
    ("POST", r"/api/huvudman/\d+/bedomning", "Klart. Bedömningen är sparad som en handling i ärendet."),
    ("POST", r"/api/huvudman/\d+/visa-personal", "Klart. Namnet visas nedan. Det är loggat."),
    ("POST", r"/api/eht/arenden/\d+/fil", "Klart. Filen är sparad i ärendet."),
    ("POST", r"/api/eht/arenden/\d+/anteckning", "Klart. Anteckningen är sparad i ärendet."),
    ("POST", r"/api/eht/arenden/\d+/uppgifter/\d+", "Klart. Det är sparat i ärendet."),
    ("POST", r"/api/eht/arenden/\d+/uppgifter/\d+/ai", "Klart. AI-stödet har fyllt i formuläret. Läs det innan du skickar."),
    ("POST", r"/api/eht/arenden/\d+/uppgifter/\d+/formulera", "Klart. AI-stödet har formulerat om texten. Läs den."),
    ("POST", r"/api/eht/arenden/\d+/uppgifter/\d+/mall", "Klart. Mallen står i fältet. Skriv under rubrikerna."),
    ("POST", r"/api/eht/arenden/\d+/deltagare-person", "Klart. Personen är deltagare i ärendet."),
    ("POST", r"/api/eht/arenden/\d+/deltagare/\d+/del", "Klart. Delen i det som hände är ändrad."),
    ("POST", r"/api/eht/personer/\d+/vardnadshavare", "Klart. Vårdnadshavaren finns på Elevkortet."),
    ("POST", r"/api/eht/personer/\d+/vardnadshavare/\d+/ta-bort", "Klart. Vårdnadshavaren är borttagen från Elevkortet."),
    ("POST", r"/api/eht/arenden/\d+/sortera", "Klart. AI-stödet har sorterat anmälan. Kontrollera mot anmälarens ord."),
    ("POST", r"/api/eht/arenden/\d+/komplettering", "Klart. Anmälaren har fått frågorna med en länk i ett mejl."),
    ("POST", r"/komplettera/[\w-]+", "Tack. Svaret har kommit in till elevhälsan."),
    ("POST", r"/samtal/[\w-]+", "Meddelandet har kommit fram."),
    ("POST", r"/anmal/bekrafta/[\w-]+", "Tack. Anmälan har kommit in."),
    ("POST", r"/anmal/avbryt/[\w-]+", "Anmälan avbröts och inget sparades."),
    ("POST", r"/lamna-in/avbryt/[\w-]+", "Inlämningen avbröts och inget sparades."),
    ("POST", r"/api/eht/arenden/\d+/dela", "Klart. Varje elev har nu ett eget ärende i samma händelse."),
    ("POST", r"/api/eht/personer/\d+/kon", "Klart. Elevens kön är sparat."),
    ("POST", r"/api/eht/personer/\d+/skydd", "Klart. Uppgiften om skyddade personuppgifter är ändrad."),
    ("POST", r"/api/visa-som", "Klart."),
    ("POST", r"/api/byta-roll", "Klart. Du har bytt aktiv roll."),
    ("POST", r"/api/begaran/\d+/inga-handlingar", "Klart. Begäran är avslutad: det fanns inga handlingar."),
    ("POST", r"/api/begaran/\d+/till-provning", "Klart. Begäran väntar nu på beslut."),
    ("POST", r"/api/begaran/\d+/registrering", "Klart. Registreringen är ändrad."),
    ("POST", r"/api/begaran/\d+/tillbaka", "Klart. Begäran är tillbaka i Samla handlingar."),
    ("POST", r"/api/begaran/\d+/ingen-begaran", "Klart. Begäran är makulerad som felregistrering."),
    ("POST", r"/api/begaran/\d+/rattelse", "Klart. Rättelsen är sparad i ärendet."),
    ("POST", r"/api/installningar/statens-avgifter", "Klart. Statens avgifter gäller för beslut från nu."),
    ("POST", r"/api/begaran/\d+/kommentar", "Klart. Kommentaren är sparad."),
    ("POST", r"/api/begaran/\d+/diarieutdrag", "Klart. Diarieutdraget ligger i begäran."),
    ("POST", r"/api/notiser/lasta", "Klart. Notiserna är markerade som lästa."),
    ("POST", r"/api/delegation/fardigt$", "Klart. Det underskrivna delegationsbeslutet är registrerat och gäller."),
    ("POST", r"/api/delegation", "Klart. Utkastet till delegationsbeslut är skapat."),
    ("POST", r"/api/delegation/\d+/underskriven", "Klart. Det underskrivna delegationsbeslutet är registrerat och gäller."),
    ("POST", r"/api/delegation/\d+/ta-bort", "Klart. Utkastet är borttaget."),
    ("POST", r"/api/delegation/aterkallelse", "Klart. Personen finns nu i utkastet till beslut om återkallelse. Hen får besluta tills beslutet är registrerat."),
    ("POST", r"/api/delegation/aterkallelse/\d+/underskriven", "Klart. Beslutet om återkallelse är registrerat. Personerna i det får inte längre besluta."),
    ("POST", r"/api/delegation/aterkallelse/\d+/ta-bort", "Klart. Utkastet till återkallelse är borttaget."),
    ("POST", r"/api/taggar/\d+/godkann", "Klart. Taggen är godkänd."),
    ("POST", r"/api/taggar/\d+/avsla", "Klart. Taggförslaget är avslaget."),
    ("POST", r"/api/taggar/\d+/ta-bort$", "Klart. Taggen är borttagen ur tagglistan."),
    ("POST", r"/api/taggar$", "Klart. Taggen är tillagd."),
    ("POST", r"/api/maskning", "Klart. Maskningen är tillagd."),
    ("POST", r"/api/maskning/\d+/ta-bort", "Klart. Maskningsrutan är borttagen."),
    ("POST", r"/api/maskning/\d+/lagrum", "Klart. Rutan har fått det nya lagrummet."),
    ("POST", r"/api/maskningar/\d+/godkann", "Klart. Maskningen är godkänd."),
    ("POST", r"/api/sakerhetskopia/installning", "Klart. Inställningen är sparad."),
    ("POST", r"/api/sakerhetskopia/jobb", "Jobbet är startat. Du ser hur det går under Gör nu."),
    ("POST", r"/api/sakerhetskopia/nyckel", "Klart. Nyckeln är tillagd. Välj den under Inställningar."),
    ("POST", r"/api/sakerhetskopia/ta-bort", "Klart. Paketet är borttaget."),
    ("POST", r"/api/sakerhetskopia/ladda-upp-export", "Klart. Exporten finns nu i listan. Läs in den därifrån."),
    ("POST", r"/api/sakerhetskopia/godkannande/\d+/godkann", "Klart. Förslaget är godkänt och genomfört."),
    ("POST", r"/api/sakerhetskopia/godkannande/\d+/avsla", "Klart. Förslaget är avslaget. Inget ändrades."),
    ("POST", r"/api/installningar/ovningslage$", "Klart. Inställningen för övningsläge är sparad."),
    ("POST", r"/api/installningar/ovningslage/nollstall$", "Klart. All övningsdata är nollställd inför skarpt bruk."),
    ("POST", r"/api/konto/dag1$", "Klart. Inställningen för kom-igång-checklistan är sparad."),
    ("POST", r"/api/konto/idag-visa-alla$", "Klart. Inställningen för Väntar på dig är sparad."),
    ("POST", r"/api/konto/franvaro$", "Klart. Semesterläget är sparat."),
    ("POST", r"/api/anvandare/franvaro$", "Klart. Semesterläget för användaren är sparat."),
    ("POST", r"/api/anvandare/\d+/franvaro$", "Klart. Semesterläget för användaren är sparat."),
    ("POST", r"/api/handlingar/massa$", "Klart. Massåtgärden är genomförd."),
    ("POST", r"/api/overklaganden/\d+/malnummer$", "Klart. Domstolens målnummer är sparat."),
    ("POST", r"/api/begaran/\d+/avgift-betald$", "Klart. Avgiftsnoteringen är sparad."),
    ("POST", r"/api/begaran/\d+/avgiftsbeslut$", "Klart. Formellt avgiftsbeslut är diariefört med överklagandehänvisning till Skatteverket."),
    ("POST", r"/api/klagomal/\d+/sjalv-jav$", "Klart. Eget jäv är anmält och ärendet är dolt för dig."),
    ("POST", r"/api/huvudman/\d+/sjalv-jav$", "Klart. Eget jäv är anmält och anmälan är dold för dig."),
]


def klart_text(metod, sokvag):
    """Kvittot för en lyckad åtgärd, eller None (till exempel för chatten, inloggningen och byte av tema)."""
    for m, monster, text in KLART_API:
        if m == metod and re.fullmatch(monster, sokvag):
            return text
    return None


def _sekretess_pagar(conn, h):
    """Väntar handlingen på AI-stödets sekretessprövning just nu? Begärd, eller ny (filen kom in den senaste
    halvtimmen) när prövningen sker direkt. Bara handlingar med text prövas."""
    from datetime import timezone, timedelta
    from .service import sekretess_direkt
    if not h.get("id") or "sekretess_ai_at" not in h or h.get("makulerad_at") or h.get("gallrad_at"):
        return False
    # Samma filurval som service.sekretess_begar (inkl. OCR för skannade PDF:er).
    rad = conn.execute("SELECT MIN(skapad_at) FROM fil WHERE handling_id = ? AND roll IN ('ORIGINAL', 'BILAGA', 'OCR') "
                       "AND COALESCE(extraherad_text, '') != ''", (h["id"],)).fetchone()
    if not rad or not rad[0]:
        return False
    # En aktiv begäran (Pröva om / sekretess_ai_begard_at) gäller även när handlingen har prövats tidigare
    # (sekretess_ai_at satt sedan förut) — annars säger /api/ai/aktivitet 'klar' medan sidan säger 'pagar'.
    if h.get("sekretess_ai_begard_at"):
        return True
    if h.get("sekretess_ai_at"):
        return False
    try:
        skapad = datetime.fromisoformat(rad[0])
        if skapad.tzinfo is None:
            skapad = skapad.replace(tzinfo=timezone.utc)
        # 6 timmars fönster i stället för 30 minuter: vid stor bulkuppladdning under Skapa (t.ex. 15–30 filer) kan
        # de sista filerna vänta mer än 30 min på sin tur innan steg 2 (sekretessprövning) hinner köra (2026-12-16).
        ny = datetime.now(timezone.utc) - skapad < timedelta(hours=6)
    except ValueError:
        return False
    return ny and sekretess_direkt(conn)


def ai_lage_klar():
    return {"kod": "klar", "text": "AI-stödet har föreslagit uppgifterna. Kontrollera dem mot filen."}


# AI-stödet räknas som igång om det har hört av sig inom tre minuter. Ett anrop till språkmodellen kan ta mer än en
# minut, och då hörs AI-stödet inte av (användaren 2026-10-22: "inte igång" fast det arbetade).
from datetime import timedelta as _td  # noqa: E402
AI_PULS_GRANS = _td(minutes=3)


def ai_lage(conn, handling, kan_fylla_i=True):
    """Läget för AI-stödets förslag på en handling (visas på sidan och på Skapa). None när det inte behövs.

    klar: förslagen finns (eller en människa har redan fyllt i processen). arbetar: AI-stödet är igång och läser
    handlingen. av: AI-stödet är inte igång, så det kommer inga förslag."""
    from datetime import timezone
    h = dict(handling)
    if h.get("granskad_av") or h.get("gallrad_at"):
        return None
    rad = conn.execute("SELECT varde FROM installning WHERE nyckel = 'ai_puls'").fetchone()
    try:
        igang = rad and datetime.now(timezone.utc) - datetime.fromisoformat(rad[0]) < AI_PULS_GRANS
    except ValueError:
        igang = False
    if h.get("process_kod") and not h.get("ai_vantar"):
        if igang and _sekretess_pagar(conn, h):
            # Uppgifterna är ifyllda, och sekretessen prövas direkt efteråt (användaren 2026-10-09).
            return {"kod": "arbetar", "steg": 2,
                    "text": "AI-stödet har fyllt i uppgifterna och prövar nu sekretessen. Det tar oftast en minut. "
                            "Sidan visar förslaget när det är klart."}
        return ai_lage_klar()
    if igang:
        return {"kod": "arbetar", "steg": 1, "text": "AI-stödet läser handlingen och föreslår uppgifterna. Fälten fylls i när det "
                                                    "är klart, oftast inom ett par minuter. Du kan vänta här eller göra något annat."}
    # Har AI-stödet varit tyst länge (eller aldrig hörts av) får rutan en knapp som stänger den: annars ser sidan
    # trasig ut när tjänsten ligger nere (användaren 2026-11-09).
    tyst = ai_puls_minuter(conn)
    stang = tyst is None or tyst > 60
    if not kan_fylla_i:  # bara registratorn fyller i uppgifterna (användaren 2026-10-22: det fanns inget att fylla i)
        return {"kod": "av", "stang": stang,
                "text": "AI-stödet är inte igång just nu. Registratorn fyller i uppgifterna när hon eller han "
                        "granskar handlingen."}
    return {"kod": "av", "stang": stang,
            "text": "AI-stödet är inte igång just nu, så det kommer inga förslag. Fyll i uppgifterna själv."}


def ai_ko(conn, nu=None):
    """Handlingar som väntar på AI-stödets förslag: de saknar process och är inte godkända (användaren 2026-11-09).

    Returnerar {"antal": n, "aldsta_min": minuter} eller None när kön är tom. Kön behövs för att ett stopp i AI-stödet
    ska synas direkt, i stället för att en registrator upptäcker det."""
    from datetime import datetime, timezone
    rader = conn.execute(
        "SELECT COALESCE(inkom_at, upprattad_at) FROM handling "
        "WHERE (process_kod IS NULL OR ai_vantar = 1) AND granskad_av IS NULL "
        "AND gallrad_at IS NULL AND makulerad_at IS NULL").fetchall()
    if not rader:
        return None
    nu = nu or datetime.now(timezone.utc)
    aldst = None
    for (t,) in rader:
        try:
            d = datetime.fromisoformat(str(t))
        except (TypeError, ValueError):
            continue
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        minuter = (nu - d).total_seconds() / 60
        aldst = minuter if aldst is None else max(aldst, minuter)
    return {"antal": len(rader), "aldsta_min": int(aldst) if aldst is not None else None}


def ai_ko_sekretess(conn):
    """Antal handlingar som är klara med steg 1 (eller begärda för omprövning) och fortfarande väntar på steg 2
    (sekretessprövning). Räknas separat från ai_ko() så Idags '#ai-ko' fortsätter visa steg 1-kön medan
    Fråga AI:s ai-ko:1 väntar tills även steg 2 är klart innan den säger 'Klart!' (2026-12-16)."""
    rader = conn.execute(
        "SELECT id, makulerad_at, gallrad_at, sekretess_ai_at, sekretess_ai_begard_at FROM handling "
        "WHERE gallrad_at IS NULL AND makulerad_at IS NULL AND ("
        "  sekretess_ai_begard_at IS NOT NULL "
        "  OR (process_kod IS NOT NULL AND COALESCE(ai_vantar, 0) = 0 AND granskad_av IS NULL AND sekretess_ai_at IS NULL)"
        ")"
    ).fetchall()
    return sum(1 for r in rader if _sekretess_pagar(conn, dict(r)))


def _sedan(minuter):
    if minuter < 120:
        return f"{minuter} minuter"
    if minuter < 48 * 60:
        return f"{minuter // 60} timmar"
    return f"{minuter // (24 * 60)} dagar"


def system_punkter(conn, now=None):
    """Systemadministratörens punkter på Idag (S5e, docs/plan/2026-11-13_sex_beslut.md): e-posten, säkerhetskopian,
    konton som inte är aktiverade och AI-stödet. [(text, länk, id)]. Billiga kontroller: Idag ska laddas snabbt."""
    from . import backup, epost
    ut = []
    if not epost.installd():
        ut.append(("Ställ in e-posten. Utan den skickas inga mejl: inga svar, inga inloggningskoder och inga anmälningar.",
                   "/installningar#epost", "sys-epost"))
    if not backup.varde(conn, "backup_mapp"):
        ut.append(("Välj var säkerhetskopiorna ska sparas. Utan det tas ingen kopia.", "/sakerhetskopia", "sys-kopia"))
    elif backup.schema_kor(conn) is False:
        ut.append(("Säkerhetskopian tas inte av sig själv: schemat körs inte.", "/sakerhetskopia", "sys-kopia"))
    else:
        senaste = conn.execute("SELECT status FROM jobb ORDER BY id DESC LIMIT 1").fetchone()
        if senaste and senaste[0] == "FEL":
            ut.append(("Det senaste jobbet för säkerhetskopian misslyckades.", "/sakerhetskopia", "sys-kopia"))
    if backup.senaste_kopians_nyckel(conn) in ("ANNAN", "OSIGNERAD"):
        # Plan 2026-12-11_nyckelstatus_och_namngivna_elever, N3: annars märks det först när någon försöker återställa.
        ut.append(("Den senaste säkerhetskopian är gjord med en annan nyckel än serverns, eller inte signerad. "
                   "Den går inte att läsa tillbaka här. Ta en ny kopia nu, eller lägg till nyckeln i "
                   "betrodda-nycklar om kopian kommer från en gammal server.", "/sakerhetskopia", "sys-kopia-nyckel"))
    # Inte aktiverat: länken är skickad men lösenordet inte hämtat, eller reservadressen saknas (samma som Användare).
    n = conn.execute(
        "SELECT COUNT(*) FROM anvandare a WHERE a.aktiv = 1 AND a.aktiverad_at IS NULL AND (a.losen_hash IS NOT NULL "
        "OR EXISTS (SELECT 1 FROM aktivering k WHERE k.anvandare_id = a.id AND k.forbrukad_at IS NULL "
        "AND k.gjord_for = 'LOSEN'))").fetchone()[0]
    if n:
        ut.append((f"{n} {'konto är inte aktiverat' if n == 1 else 'konton är inte aktiverade'} än. "
                   "Se efter om personen behöver hjälp att logga in.", "/installningar#anvandare-sektion", "sys-konton"))
    hoppade = imap_hoppade(conn, now)
    if hoppade:
        ut.append((f"{hoppade} mejl kunde inte läsas in de senaste 7 dagarna. De ligger olästa i brevlådan. "
                   "Registrera dem för hand.", "/installningar#epost", "sys-imap"))
    if not os.environ.get("DIARIUM_KOD_NYCKEL"):
        ut.append(("DIARIUM_KOD_NYCKEL saknas i serverns inställningar. Utan den sparas inloggningskoderna svagare. "
                   "Sätt den en gång, spara en kopia utanför säkerhetskopian och starta om.",
                   "/installningar#anvandare-sektion", "sys-nyckel"))
    from . import diariemapp  # diariemappen på filservern (03-spec §12)
    ut += diariemapp.system_punkter(conn, now)
    puls = ai_puls_minuter(conn)
    if puls is None:
        ut.append(("AI-stödet har inte hört av sig än. Nya handlingar får inga förslag. Starta AI-stödet.",
                   "/installningar#grupp-ai", "sys-ai"))
    elif puls > 10:
        ut.append((f"AI-stödet har inte hört av sig på {_sedan(puls)}. Nya handlingar får inga förslag. "
                   "Se efter att det är igång.", "/installningar#grupp-ai", "sys-ai"))
    return ut


def imap_hoppade(conn, nu=None):
    """Hur många mejl e-postvakten har hoppat över de senaste 7 dagarna (watch.py, efter tre försök)."""
    import json
    from datetime import datetime, timedelta, timezone
    rad = conn.execute("SELECT varde FROM installning WHERE nyckel = 'imap_hoppade'").fetchone()
    grans = ((nu or datetime.now(timezone.utc)) - timedelta(days=7)).astimezone(timezone.utc).isoformat()
    return sum(1 for at in json.loads(rad[0] if rad and rad[0] else "[]") if at >= grans)


def ai_puls_minuter(conn, nu=None):
    """Hur många minuter sedan AI-stödet senast hörde av sig. None: det har aldrig gjort det."""
    from datetime import datetime, timezone
    rad = conn.execute("SELECT varde FROM installning WHERE nyckel = 'ai_puls'").fetchone()
    if not rad or not rad["varde"]:
        return None
    try:
        d = datetime.fromisoformat(rad["varde"])
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    nu = nu or datetime.now(timezone.utc)
    return int((nu - d).total_seconds() / 60)


def ai_aktivitet(conn, nu=None):
    """Pågående AI-uppgift från installning.ai_aktivitet om den är färsk (<= 20 min), annars None."""
    import json
    from datetime import datetime, timezone
    rad = conn.execute("SELECT varde FROM installning WHERE nyckel = 'ai_aktivitet'").fetchone()
    if not rad or not rad["varde"]:
        return None
    try:
        d = json.loads(rad["varde"])
        sedan = datetime.fromisoformat(d.get("sedan") or "")
        if sedan.tzinfo is None:
            sedan = sedan.replace(tzinfo=timezone.utc)
        nu = nu or datetime.now(timezone.utc)
        if (nu - sedan).total_seconds() > 20 * 60:
            return None
        return d if d.get("steg") else None
    except (TypeError, ValueError):
        return None
