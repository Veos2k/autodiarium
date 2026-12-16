"""Klagomål till huvudmannen — API-rutter (/api/klagomal/...). Logiken finns i klagomal.py.
Flyttat ur api.py 2026-11-22 som ett steg i att dela upp de stora modulerna efter område (analysen 2026-11-02, 4.1)."""
import json
import sys
import threading
import time

from fastapi import HTTPException, Request
from fastapi.responses import Response

_KLAGOMAL_SENASTE = {}  # ip -> tidpunkter i minnet (högst 5 klagomål per timme och IP, P1-EXT-01)
_KLAGOMAL_LAS = threading.Lock()
_KLAGOMAL_PER_TIMME = 5
_PERSONAL_KLAGOMAL_SENASTE = {}  # epost -> tidpunkter i minnet (högst 5 klagomål per timme och personal, KP2)
_PERSONAL_KLAGOMAL_LAS = threading.Lock()
_PERSONAL_KLAGOMAL_MAX_FILER = 5
_UTAN_SPAR = {"X-Robots-Tag": "noindex", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}


def personal_klagomal_sida(conn, s, v=None, fel=None, falt=None, status=200, klar=False, **extra):
    """Klagomålsformulär i Personalingången enbart för verifierad personal (KP1–KP3, beslut av användaren 2026-12-04)."""
    from . import api as api_mod, eht, porten as pt
    from .api import kvitto
    from .service import OMRADEN
    from .ui import render_template

    epost = s["epost"]
    namn = eht.anmal_namn(conn, epost)
    html = render_template("lamna_in_klagomal.html", {
        "active": None, "user": None, "porten": s, "hjalp": pt.hjalp_ctx(conn, s),
        "anmalare_namn": namn, "anmalare_epost": epost,
        "enheter": _tillatna_enheter(conn), "omraden": OMRADEN,
        "max_filer": _PERSONAL_KLAGOMAL_MAX_FILER, "max_mb": api_mod.MAX_FIL // 1_000_000,
        "v": {"mottagare": "SKOLA", "enhet": "", "omrade": "", "text": "", **(v or {})},
        "fel": fel, "fel_falt": falt, "klar": klar, **extra,
    })
    return Response(html, media_type="text/html", status_code=status,
                    headers={**_UTAN_SPAR, **kvitto(None), **({"X-Fel-Falt": falt} if falt else {})})


def _tillatna_enheter(conn):
    """Lista tillåtna verksamheter/enheter ur huvudman_enheter + standardval (aldrig fritext i rubriken)."""
    rad = conn.execute("SELECT varde FROM installning WHERE nyckel = 'huvudman_enheter'").fetchone()
    lista = []
    if rad and rad["varde"]:
        for del_ in str(rad["varde"]).split(","):
            ren = " ".join(del_.split()).strip()
            if ren and ren not in lista:
                lista.append(ren)
    for standard in ("Förskola", "Grundskola", "Fritidshem", "Annat"):
        if standard not in lista:
            lista.append(standard)
    return lista


def klagomal_tvatta(arende_id, underlag_user=None):
    """Tvätta klagomålets text för huvudmannen, efter svaret (klagomal.anonymisera, användaren 2026-11-12). Utan AI-svar
    görs det senare: nästa ändring, nästa gång huvudmannen öppnar sidan, eller agentens slinga."""
    from starlette.background import BackgroundTask
    from .api import get_db, get_store

    async def kor():
        from . import klagomal
        conn = get_db()
        try:
            ok = await klagomal.anonymisera(conn, arende_id)
            if ok:
                if underlag_user:
                    k = klagomal.hamta(conn, arende_id)
                    if k and not k.get("underlag_handling_id"):
                        try:
                            klagomal.skapa_underlag(conn, get_store(), arende_id, underlag_user)
                            await klagomal.anonymisera(conn, arende_id)
                        except klagomal.Last:
                            pass
                klagomal.notifiera_styrelsen_om_klar(conn, arende_id)
        except Exception as e:  # noqa: BLE001 – kontrollen görs om senare; svaret till användaren är redan skickat
            print(f"klagomal: tvätten för ärende {arende_id} gick inte: {type(e).__name__}: {e}", file=sys.stderr)
        finally:
            conn.close()
    return BackgroundTask(kor)


def registrera_rutter(app):
    from .api import get_db, get_store, kvitto, require_role

    def _klagomal_roll(request, *roller):
        return require_role(request, *roller)

    def _klagomal_jour(conn, arende_id, user=None):
        """Klagomålet, eller 404. 409 när ärendet är avslutat: då ändras ingenting i klagomålet (granskningen 2026-11-11).
        403 om styrelseledamoten (HUVUDMAN) själv har anmält jäv i klagomålet (P3-EXT-03)."""
        from . import huvudman_ansvar, klagomal
        if not klagomal.finns(conn, arende_id):
            raise HTTPException(404, "Klagomålet finns inte.")
        if user and user.get("roll") == "HUVUDMAN" and huvudman_ansvar.har_sjalv_jav(conn, user["id"], "KLAGOMAL", arende_id):
            raise HTTPException(403, "Du har anmält eget jäv i det här klagomålet och deltar inte i handläggningen.")
        if conn.execute("SELECT status FROM arende WHERE id = ?", (arende_id,)).fetchone()["status"] == "AVSLUTAD":
            raise HTTPException(409, "Ärendet är avslutat. Öppna det igen för att ändra något i klagomålet.")
        return klagomal.hamta(conn, arende_id)

    def _klagomal_fel(e, saknas="Klagomålet finns inte."):
        """Felen från klagomal.py som svar: fel läge 409, okänt 404, fel i ett fält 400 med fältet utpekat."""
        from . import klagomal
        if isinstance(e, klagomal.Last):
            return HTTPException(409, str(e))
        if isinstance(e, LookupError):
            return HTTPException(404, saknas)
        return HTTPException(400, str(e), headers={"X-Fel-Falt": e.falt} if isinstance(e, klagomal.Fel) else None)

    def _klagomal_svar(text, arende_id=None, underlag_user=None, **data):
        return Response(content=json.dumps({"ok": True, **data}), media_type="application/json",
                        headers=kvitto(text, **{"HX-Refresh": "true"}),
                        background=klagomal_tvatta(arende_id, underlag_user=underlag_user) if arende_id else None)

    @app.post("/api/klagomal/analysera")
    async def klagomal_analysera(request: Request):
        """Läs uppladdade filer med lokalt AI-stöd och returnera förslag till fälten i Nytt klagomål till huvudman
        (beslut av användaren 2026-11-22). Sparar inget i databasen eller fillagret."""
        from fastapi.responses import JSONResponse
        from . import api as api_mod, klagomal, skapa

        user = _klagomal_roll(request, *klagomal.ALLA)
        form = await request.form()
        ra_filer = [f for f in form.getlist("filer") if hasattr(f, "read") and (getattr(f, "filename", "") or "")]
        if not ra_filer:
            raise HTTPException(400, "Välj minst en fil att analysera.", headers={"X-Fel-Falt": "filer"})
        if len(ra_filer) > skapa.MAX_FILER:
            raise HTTPException(400, f"Du kan skicka högst {skapa.MAX_FILER} filer åt gången.",
                                headers={"X-Fel-Falt": "filer"})
        max_fil = api_mod.MAX_FIL
        bilagor = []
        for f in ra_filer:
            data = await f.read(max_fil + 1)
            if len(data) > max_fil:
                raise HTTPException(413, f"Filen är för stor. Största tillåtna storlek är {max_fil // 1_000_000} MB.",
                                    headers={"X-Fel-Falt": "filer"})
            if not data:
                raise HTTPException(400, "Filen är tom.", headers={"X-Fel-Falt": "filer"})
            bilagor.append((f.filename or "bilaga", f.content_type or "application/octet-stream", data))

        resultat = await klagomal.analysera_filer(bilagor, huvudman=(user["roll"] == "HUVUDMAN"))
        return JSONResponse(resultat, headers=kvitto(None))

    @app.post("/api/klagomal")
    async def klagomal_skapa(request: Request):
        """Skapa ett nytt klagomål till huvudman, med frivilliga bilagor (beslut av användaren 2026-11-22).
        Huvudmannen registrerar klagomål som kommer direkt till styrelsen (t.ex. e-post till ordföranden)
        och hamnar direkt på /klagomal/{id}. Registratorn får en notis."""
        from fastapi.responses import JSONResponse
        from . import api as api_mod, klagomal, skapa
        from .intake import ingest
        from .service import OMRADEN, arende_skapa, handling_koppla, stockholm_now

        user = _klagomal_roll(request, *klagomal.ALLA)
        form = await request.form()
        rubrik = str(form.get("rubrik", "")).strip()
        if not rubrik:
            raise HTTPException(400, "Skriv en rubrik.", headers={"X-Fel-Falt": "rubrik"})
        if len(rubrik) > 80:
            raise HTTPException(400, "Rubriken får vara högst 80 tecken.", headers={"X-Fel-Falt": "rubrik"})
        omrade = str(form.get("omrade", "")).strip()
        if omrade and omrade not in OMRADEN:
            raise HTTPException(400, "Välj vad klagomålet gäller i listan.", headers={"X-Fel-Falt": "omrade"})
        kanal = str(form.get("kanal", "")).strip()
        if kanal not in klagomal.KANALER:
            raise HTTPException(400, "Välj hur klagomålet kom in i listan.", headers={"X-Fel-Falt": "kanal"})
        inkom_raw = str(form.get("inkom_at", "")).strip()
        inkom_at = None
        if inkom_raw:
            try:
                inkom_at = klagomal._dag(inkom_raw, "inkom_at")
            except ValueError as e:
                raise _klagomal_fel(e)
            if inkom_at > stockholm_now().date().isoformat():
                raise HTTPException(400, "Datumet kan inte vara senare än i dag.", headers={"X-Fel-Falt": "inkom_at"})
        vad = str(form.get("vad", "")).strip()[:200]
        kontakt = str(form.get("kontakt", "")).strip()[:200]

        # Validera och läs eventuella bilagor innan ärendet skapas, så att ett fel aldrig lämnar ett tomt ärende.
        ra_filer = [f for f in form.getlist("filer") if hasattr(f, "read") and (getattr(f, "filename", "") or "")]
        if len(ra_filer) > skapa.MAX_FILER:
            raise HTTPException(400, f"Du kan skicka högst {skapa.MAX_FILER} filer åt gången.",
                                headers={"X-Fel-Falt": "filer"})
        max_fil = api_mod.MAX_FIL
        bilagor = []
        for f in ra_filer:
            data = await f.read(max_fil + 1)
            if len(data) > max_fil:
                raise HTTPException(413, f"Filen är för stor. Största tillåtna storlek är {max_fil // 1_000_000} MB.",
                                    headers={"X-Fel-Falt": "filer"})
            if not data:
                raise HTTPException(400, "Filen är tom.", headers={"X-Fel-Falt": "filer"})
            bilagor.append((f.filename or "bilaga", f.content_type or "application/octet-stream", data))

        aktor = ("ANVANDARE", str(user["id"]))
        conn = get_db()
        try:
            # Kontrollera dubbletter innan ärendet skapas: om alla uppladdade filer redan finns i diariet ska inget tomt
            # klagomålsärende lämnas kvar (P3-IMP-04).
            if bilagor:
                import email
                import email.policy
                fanns_redan = 0
                for filnamn, mime, data in bilagor:
                    if skapa.dublett(conn, data):
                        fanns_redan += 1
                        continue
                    if mime == "application/eml" or filnamn.lower().endswith(".eml"):
                        try:
                            msg = email.message_from_bytes(data, policy=email.policy.default)
                            mid = (msg.get("Message-ID") or "").strip()
                        except Exception:
                            mid = ""
                        if mid and conn.execute("SELECT 1 FROM handling WHERE kalla_ref IN (?, ?) LIMIT 1",
                                                (mid, mid.strip("<>"))).fetchone():
                            fanns_redan += 1
                if fanns_redan == len(bilagor):
                    fel_msg = ("Filen finns redan i diariet. Inget nytt klagomål skapades."
                               if len(bilagor) == 1 else
                               "Alla uppladdade filer finns redan i diariet. Inget nytt klagomål skapades.")
                    raise HTTPException(409, fel_msg, headers={"X-Fel-Falt": "filer"})
            try:
                aid = arende_skapa(conn, rubrik, typ=klagomal.TYP, aktor=aktor, omrade=omrade or None)
            except ValueError as e:
                raise HTTPException(400, api_mod._rubrik_fel(e), headers={"X-Fel-Falt": "rubrik"})
            falt = {k: v for k, v in (("vad", vad), ("kanal", kanal), ("kontakt", kontakt), ("inkom_at", inkom_at)) if v}
            if falt:
                try:
                    klagomal.uppdatera(conn, aid, aktor=aktor, **falt)
                except (ValueError, LookupError) as e:
                    raise _klagomal_fel(e)
            hids = []
            dubletter = 0
            for filnamn, mime, data in bilagor:
                # Fånga dubblettfiler (exakt samma innehåll i diariet eller upprepade i samma inskick) utan att
                # avslöja vilket annat ärende filen hör till för huvudmannen.
                if skapa.dublett(conn, data):
                    dubletter += 1
                    continue
                fore_hid = conn.execute("SELECT COALESCE(MAX(id), 0) FROM handling").fetchone()[0]
                in_kanal = ("MEJL" if (kanal == "E-post" or filnamn.lower().endswith((".eml", ".msg")))
                            else ("BREV" if kanal == "Brev" else "UPLOAD"))
                hid = ingest(conn, get_store(), data, filnamn, mime, aktor=aktor, kanal=in_kanal,
                             inkom=inkom_at or None)
                if hid <= fore_hid:
                    # Dubblett-Message-ID: flytta aldrig en handling som redan ligger i diariet (B6).
                    dubletter += 1
                    continue
                rad_h = conn.execute("SELECT arende_id, avsandare, sekretess_lagrum FROM handling WHERE id = ?", (hid,)).fetchone()
                if rad_h and rad_h["arende_id"] is None:
                    # Samma sekretessgolv som klagomålet från webbformuläret (säkerhetsgranskningen pass 03).
                    if not json.loads(rad_h["sekretess_lagrum"] or "[]"):
                        with conn:
                            conn.execute("UPDATE handling SET sekretess_lagrum = ?, sekretess_falt = ? WHERE id = ?",
                                         (json.dumps(["OSL 23:2 st.3"]),
                                          json.dumps(["avsandare"]) if (rad_h["avsandare"] or "").strip() else None, hid))
                    handling_koppla(conn, hid, aid, aktor=aktor)
                    hids.append(hid)
            if user["roll"] == "HUVUDMAN":
                from .eht import _notis
                with conn:
                    for adm in conn.execute("SELECT id FROM anvandare WHERE roll = 'ADMIN' AND aktiv = 1").fetchall():
                        _notis(conn, adm["id"], "ADMIN", "klagomal_fran_huvudman", f"/arenden/{aid}")
            nr = conn.execute("SELECT arende_nr FROM arende WHERE id = ?", (aid,)).fetchone()["arende_nr"]
            mal = f"/klagomal/{aid}" if user["roll"] == "HUVUDMAN" else f"/arenden/{aid}"
            kvitto_text = "Klart. Klagomålet är registrerat."
            if dubletter:
                kvitto_text += (f" {dubletter} {'fil fanns' if dubletter == 1 else 'filer fanns'} redan i diariet "
                                "och lades inte in igen.")
            return JSONResponse({"id": aid, "arende_nr": nr, "handling_ids": hids, "dubletter": dubletter},
                                headers=kvitto(kvitto_text, **{"HX-Redirect": mal}),
                                background=klagomal_tvatta(aid))
        finally:
            conn.close()

    @app.post("/api/klagomal/{arende_id}/falt")
    async def klagomal_falt(request: Request, arende_id: int):
        """Uppgifterna om klagomålet: vad det gäller, enhet, årskurs, kanal, kontakt och när det kom in (bara registratorn
        och rektorn, D4). Styrelsens fält (vem som bereder, och när yttrandet ska vara inne) sparar inte rektorn."""
        from . import klagomal
        user = _klagomal_roll(request, *klagomal.ALLA)
        form = await request.form()
        if any(f in form for f in klagomal.STYRELSENS_FALT):
            _klagomal_roll(request, *klagomal.STYRELSE)
        if "inkom_at" in form and user["roll"] not in klagomal.REKTOR:
            # D4 (användaren 2026-11-15): datumet sätter registratorn, som datumet på en handling. Inte styrelsen.
            raise HTTPException(403, "Datumet när klagomålet kom in sätter registratorn.")
        if user["roll"] == "HUVUDMAN" and any(f in form for f in ("vad", "enhet", "arskurs", "kanal", "kontakt")):
            # Huvudmannen ser skolans text tvättad, och ska inte kunna spara den tvättade texten över originalet
            # (användaren 2026-11-12). Skolan för in uppgifterna om klagomålet.
            raise HTTPException(403, "Uppgifterna om klagomålet för rektorn eller registratorn in.")
        conn = get_db()
        try:
            _klagomal_jour(conn, arende_id, user=user)
            falt = {k: str(form.get(k, "")).strip()[:200] for k in ("vad", "enhet", "arskurs", "kanal", "kontakt")
                    if k in form}
            if "yttrande_senast" in form:
                falt["yttrande_senast"] = str(form.get("yttrande_senast", "")).strip()
            if "inkom_at" in form:
                ny = str(form.get("inkom_at", "")).strip()
                # Formuläret skickar alltid datumet: bara ett ändrat datum räknas som satt för hand.
                if ny != (klagomal.hamta(conn, arende_id)["inkom_at"] or "")[:10]:
                    falt["inkom_at"] = ny
            if "beredare_id" in form:
                val = str(form.get("beredare_id", "")).strip()
                if val and not val.isdecimal():
                    raise HTTPException(400, "Välj en person i listan.", headers={"X-Fel-Falt": "beredare_id"})
                falt["beredare_id"] = int(val) if val else None
            try:
                klagomal.uppdatera(conn, arende_id, aktor=("ANVANDARE", str(user["id"])), **falt)
            except (ValueError, LookupError) as e:
                raise _klagomal_fel(e)
            return _klagomal_svar("Klart. Uppgifterna är sparade.", arende_id)
        finally:
            conn.close()

    @app.post("/api/klagomal/{arende_id}/steg")
    async def klagomal_steg(request: Request, arende_id: int):
        """Ett steg i klagomålsprocessen: kvittot, jävet, yttrandet, underlaget, beslutet, beskedet eller åtgärden."""
        from . import klagomal
        user = _klagomal_roll(request, *klagomal.ALLA)
        form = await request.form()
        steg = str(form.get("steg", "")).strip()
        if steg in klagomal.STYRELSENS_STEG:
            _klagomal_roll(request, *klagomal.STYRELSE)
        muntligt = str(form.get("muntligt", "")).strip().lower() in ("1", "true", "ja", "on")
        if steg == "yttrande" and user["roll"] == "HUVUDMAN" and not muntligt:
            # Skriftligt yttrande lämnar rektorn (eller registratorn åt rektorn). Muntligt yttrande får styrelsen
            # anteckna själv med tydlig märkning (beslut av användaren 2026-12-15).
            raise HTTPException(403, "Rektorn lämnar sitt skriftliga yttrande själv. Kom yttrandet muntligt? Använd rutan för muntligt yttrande.")
        if steg == "atgardad":
            _klagomal_roll(request, *klagomal.ATERRAPPORTERAR)  # rektorn eller registratorn, aldrig styrelsen (KR2)
        aktor = ("ANVANDARE", str(user["id"]))
        conn = get_db()
        try:
            _klagomal_jour(conn, arende_id, user=user)
            try:
                if steg == "kvittera":
                    klagomal.kvittera(conn, arende_id, aktor=aktor)
                    svar = "Klart. Klaganden har fått ett kvitto."
                elif steg == "jav_kontrollera":
                    klagomal.jav_kontrollera(conn, arende_id, aktor=aktor)
                    svar = "Klart. Jävet är kontrollerat."
                elif steg == "begar_yttrande":
                    klagomal.begar_yttrande(conn, arende_id, senast=str(form.get("yttrande_senast", "")), aktor=aktor)
                    svar = "Klart. Yttrandet är begärt från rektor."
                elif steg == "yttrande":
                    klagomal.yttrande_inkommet(conn, arende_id, aktor=aktor,
                                               text=str(form.get("yttrande_text", "")), muntligt=muntligt)
                    svar = ("Klart. Rektorns muntliga yttrande är antecknat." if muntligt else
                            "Klart. Rektors yttrande är registrerat som inkommet.")
                    return _klagomal_svar(svar, arende_id, underlag_user=user)
                elif steg == "underlag":
                    # Underlaget byggs av den tvättade texten utan att blockera HTTP-tråden: väntar något startas tvätten i
                    # bakgrunden och anropet får 409 (P3-IMP-05).
                    if klagomal.tvattad(conn, arende_id)[1]:
                        from fastapi.responses import JSONResponse
                        if not klagomal.tvattad(conn, arende_id, godkand=False)[1]:
                            return JSONResponse({"detail": "Registratorn har inte godkänt den tvättade texten än."},
                                                status_code=409)
                        return JSONResponse({"detail": "AI-stödet har inte kontrollerat texten i klagomålet än. Försök igen om en stund."},
                                            status_code=409, background=klagomal_tvatta(arende_id))
                    klagomal.skapa_underlag(conn, get_store(), arende_id, user)
                    svar = "Klart. Underlaget till styrelsen är sparat som handling i ärendet."
                elif steg == "beslut":
                    klagomal.beslut(conn, arende_id, str(form.get("beslut_typ", "")).strip(),
                                    str(form.get("beslut_motivering", "")), aktor=aktor,
                                    beslutsform=str(form.get("beslutsform", "")), protokoll=str(form.get("protokoll", "")),
                                    senast=str(form.get("atgard_senast", "")))
                    svar = "Klart. Beslutet är sparat."
                elif steg == "aterkoppling":
                    svar = klagomal.aterkoppla(
                        conn, arende_id, aktor=aktor,
                        text=str(form.get("besked_text", "")),
                        satt=str(form.get("besked_satt", "MANUELL")),
                    )
                    klagomal.beslut_handling(conn, get_store(), arende_id, user)  # beslutet är expedierat (TF 2:10, HA6)
                elif steg == "atgardad":
                    klagomal.atgardad(conn, arende_id, aktor=aktor, text=str(form.get("atgard_text", "")))
                    svar = "Klart. Åtgärden är återrapporterad. Styrelsen bedömer den."
                elif steg == "atgard_bedomd":
                    bed = str(form.get("bedomning", ""))
                    klagomal.atgard_bedomd(conn, arende_id, aktor=aktor, bedomning=bed,
                                           kommentar=str(form.get("atgard_kommentar", "")))
                    svar = ("Klart. Styrelsen har bedömt att bristen är åtgärdad." if bed == "RACKER" else
                            "Klart. Rektorn får steget tillbaka med det du skrev, och återrapporterar igen.")
                elif steg == "avsluta":
                    klagomal.avsluta(conn, arende_id, aktor=aktor)
                    svar = "Klart. Klagomålet är avslutat."
                else:
                    raise HTTPException(400, "Okänt steg.")
            except (ValueError, LookupError) as e:
                raise _klagomal_fel(e)
            return _klagomal_svar(svar, arende_id)
        finally:
            conn.close()

    @app.post("/api/klagomal/{arende_id}/tvatt")
    async def klagomal_tvatt_godkann(request: Request, arende_id: int):
        """Registratorn godkänner den tvättade texten, eller tar bort fler ord ur den (pass 03, punkt 39)."""
        from . import klagomal
        from .eht_anonym import Andrad, dolj_lista
        user = _klagomal_roll(request, "ADMIN")
        form = await request.form()
        if "dolj" in form and not dolj_lista(str(form["dolj"])):
            raise HTTPException(400, "Skriv det som ska tas bort, minst två tecken.", headers={"X-Fel-Falt": "dolj"})
        conn = get_db()
        try:
            if not klagomal.finns(conn, arende_id):
                raise HTTPException(404, "Klagomålet finns inte.")
            try:
                klar = klagomal.godkann_tvatt(conn, arende_id, user, str(form.get("summa", "")),
                                              str(form.get("dolj", ""))[:2000])
            except Andrad as e:
                raise HTTPException(409, str(e))
            k = klagomal.hamta(conn, arende_id)
            if klar and k.get("yttrande_at") and not k.get("underlag_handling_id"):
                try:  # som efter rektorns yttrande (klagomal_tvatta): underlaget görs när texten är klar
                    klagomal.skapa_underlag(conn, get_store(), arende_id, user)
                except klagomal.Last:
                    pass
            if klar:
                klagomal.notifiera_styrelsen_om_klar(conn, arende_id)
            text = ("Klart. Styrelsen kan nu läsa texten." if klar else
                    "Klart. Orden är borttagna. Läs texten igen och godkänn den.")
            return Response(content=json.dumps({"ok": True, "godkand": klar}), media_type="application/json",
                            headers=kvitto(text, **{"HX-Refresh": "true"}))
        finally:
            conn.close()

    @app.post("/api/klagomal/{arende_id}/fraga")
    async def klagomal_fraga(request: Request, arende_id: int):
        """En fråga från styrelsen till rektor, numrerad a, b, c ..."""
        from . import klagomal
        user = _klagomal_roll(request, *klagomal.STYRELSE)
        form = await request.form()
        conn = get_db()
        try:
            _klagomal_jour(conn, arende_id, user=user)
            try:
                nr = klagomal.fraga_lagg_till(conn, arende_id, str(form.get("text", "")), aktor=("ANVANDARE", str(user["id"])))
            except (ValueError, LookupError) as e:
                raise _klagomal_fel(e)
            return _klagomal_svar(f"Klart. Fråga {nr} är tillagd.", arende_id, nr=nr)
        finally:
            conn.close()

    @app.post("/api/klagomal/{arende_id}/fraga/{fraga_id}/svar")
    async def klagomal_fraga_svar(request: Request, arende_id: int, fraga_id: int):
        """Rektors svar på en fråga. Styrelsen skriver inte rektorns svar."""
        from . import klagomal
        user = _klagomal_roll(request, *klagomal.REKTOR)
        form = await request.form()
        conn = get_db()
        try:
            _klagomal_jour(conn, arende_id, user=user)
            try:
                klagomal.fraga_svara(conn, arende_id, fraga_id, str(form.get("svar", ""))[:2000],
                                     aktor=("ANVANDARE", str(user["id"])))
            except (ValueError, LookupError) as e:
                raise _klagomal_fel(e, "Frågan finns inte.")
            return _klagomal_svar("Klart. Svaret är sparat.", arende_id)
        finally:
            conn.close()

    @app.post("/api/klagomal/{arende_id}/fraga/{fraga_id}/ta-bort")
    async def klagomal_fraga_ta_bort(request: Request, arende_id: int, fraga_id: int):
        """Ta bort en fråga. Frågorna är styrelsens."""
        from . import klagomal
        user = _klagomal_roll(request, *klagomal.STYRELSE)
        conn = get_db()
        try:
            _klagomal_jour(conn, arende_id, user=user)
            try:
                klagomal.fraga_ta_bort(conn, arende_id, fraga_id, aktor=("ANVANDARE", str(user["id"])))
            except (ValueError, LookupError) as e:
                raise _klagomal_fel(e, "Frågan finns inte.")
            return _klagomal_svar("Klart. Frågan är borttagen.", arende_id)
        finally:
            conn.close()

    @app.post("/api/klagomal/{arende_id}/jav")
    async def klagomal_jav(request: Request, arende_id: int):
        """En ledamot som inte deltar i beredning eller beslut, och varför."""
        from . import klagomal
        user = _klagomal_roll(request, *klagomal.STYRELSE)
        form = await request.form()
        conn = get_db()
        try:
            _klagomal_jour(conn, arende_id, user=user)
            try:
                klagomal.jav_lagg_till(conn, arende_id, str(form.get("namn", "")), str(form.get("skal", "")),
                                       aktor=("ANVANDARE", str(user["id"])))
            except (ValueError, LookupError) as e:
                raise _klagomal_fel(e)
            return _klagomal_svar("Klart. Jävet är antecknat.", arende_id)
        finally:
            conn.close()

    @app.post("/api/klagomal/{arende_id}/jav/{index}/ta-bort")
    async def klagomal_jav_ta_bort(request: Request, arende_id: int, index: int):
        from . import klagomal
        user = _klagomal_roll(request, *klagomal.STYRELSE)
        conn = get_db()
        try:
            _klagomal_jour(conn, arende_id, user=user)
            try:
                klagomal.jav_ta_bort(conn, arende_id, index, aktor=("ANVANDARE", str(user["id"])))
            except (ValueError, LookupError) as e:
                raise _klagomal_fel(e, "Posten finns inte.")
            return _klagomal_svar("Klart. Posten är borttagen.", arende_id)
        finally:
            conn.close()

    @app.post("/api/klagomal/{arende_id}/sjalv-jav")
    async def klagomal_sjalv_jav(request: Request, arende_id: int):
        """Styrelseledamot (HUVUDMAN) anmäler eget jäv i klagomålet och döljer det för sig själv (P3-EXT-03)."""
        from fastapi.responses import JSONResponse
        from . import huvudman_ansvar
        user = _klagomal_roll(request, "HUVUDMAN")
        conn = get_db()
        try:
            huvudman_ansvar.anmal_sjalv_jav(conn, user, "KLAGOMAL", arende_id)
            return JSONResponse(
                {"ok": True},
                headers=kvitto("Klart. Eget jäv är anmält och ärendet är dolt för dig.",
                               **{"HX-Redirect": f"/klagomal/{arende_id}"}),
            )
        finally:
            conn.close()

    @app.post("/api/klagomal/{arende_id}/handelse")
    async def klagomal_handelse(request: Request, arende_id: int):
        """En rad i kronologin: vad som hände och när, utöver handlingarna i ärendet."""
        from . import klagomal
        user = _klagomal_roll(request, *klagomal.ALLA)
        form = await request.form()
        conn = get_db()
        try:
            _klagomal_jour(conn, arende_id, user=user)
            try:
                klagomal.handelse(conn, arende_id, str(form.get("datum", "")), str(form.get("text", "")),
                                  aktor=("ANVANDARE", str(user["id"])))
            except (ValueError, LookupError) as e:
                raise _klagomal_fel(e)
            return _klagomal_svar("Klart. Händelsen är tillagd i kronologin.", arende_id)
        finally:
            conn.close()

    @app.post("/api/klagomal/{arende_id}/handelse/{handelse_id}/ta-bort")
    async def klagomal_handelse_ta_bort(request: Request, arende_id: int, handelse_id: int):
        """Ta bort en rad som skrevs fel i kronologin."""
        from . import klagomal
        user = _klagomal_roll(request, *klagomal.ALLA)
        conn = get_db()
        try:
            _klagomal_jour(conn, arende_id, user=user)
            try:
                klagomal.handelse_ta_bort(conn, arende_id, handelse_id, aktor=("ANVANDARE", str(user["id"])))
            except (ValueError, LookupError) as e:
                raise _klagomal_fel(e, "Händelsen finns inte.")
            return _klagomal_svar("Klart. Raden är borttagen ur kronologin.", arende_id)
        finally:
            conn.close()

    def _klagomal_lamna_sida(request, conn, v=None, fel=None, falt=None, status=200):
        from . import auth, bladdra
        from .service import OMRADEN
        from .ui import render_template
        portal = bladdra.portal_pa(conn)
        html = render_template("klagomal_lamna.html", {
            "active": "hjalp", "user": auth.anvandare(conn, request), "oppet": portal, "portal": portal,
            "enheter": _tillatna_enheter(conn), "omraden": OMRADEN,
            "v": {"steg1": "", "mottagare": "SKOLA", "enhet": "", "omrade": "", "text": "", "namn": "", "kontakt": "",
                  **(v or {})},
            "fel": fel, "fel_falt": falt,
        })
        return Response(html, media_type="text/html", status_code=status,
                        headers={**_UTAN_SPAR, **kvitto(None), **({"X-Fel-Falt": falt} if falt else {})})

    @app.get("/klagomal/lamna")
    async def klagomal_lamna_form(request: Request):
        """Webbformulär för att lämna klagomål eller synpunkter (P1-EXT-01). Bara inloggade och personal bakom porten
        (I1, docs/plan/2026-12-10_inlamning_bakom_porten.md)."""
        from . import porten
        conn = get_db()
        try:
            return porten.stoppa(conn, request) or _klagomal_lamna_sida(request, conn)
        finally:
            conn.close()

    @app.post("/klagomal/lamna")
    async def klagomal_lamna_skicka(request: Request):
        """Ta emot klagomål från allmänheten (P1-EXT-01): obligatorisk steg 1-kontroll, honeypot, IP-gräns,
        noll PII i rubrik och logg, ogranskad handling till registratorns triage, aldrig råtext i klagomal.vad."""
        from . import auth, bladdra, klagomal
        from .db import logg
        from .eht import _notis
        from .intake import ingest
        from .service import OMRADEN, arende_skapa, fts_uppdatera, handling_koppla, pdf_fran_markdown, stockholm_now
        from .ui import render_template

        form = await request.form()
        v = {
            "steg1": str(form.get("steg1") or "").strip(),
            "mottagare": str(form.get("mottagare") or "").strip(),
            "enhet": " ".join(str(form.get("enhet") or "").split()),
            "omrade": str(form.get("omrade") or "").strip(),
            "text": str(form.get("text") or "").strip(),
            "namn": " ".join(str(form.get("namn") or "").split()),
            "kontakt": " ".join(str(form.get("kontakt") or "").split()),
        }
        if not v["mottagare"] and v["steg1"] in ("PRATAT", "BRADSKANDE"):
            v["mottagare"] = "HUVUDMAN" if v["steg1"] == "BRADSKANDE" else "SKOLA"

        conn = get_db()
        try:
            from . import porten
            if (stopp := porten.stoppa(conn, request)):
                return stopp
            enheter = _tillatna_enheter(conn)
            fel = falt = None
            if str(form.get("webbplats") or "").strip():
                fel, falt = "Klagomålet kunde inte skickas.", "text"
            elif v["steg1"] not in ("PRATAT", "BRADSKANDE"):
                fel, falt = (
                    "Börja gärna med att prata med barnets förskollärare, mentor, lärare eller rektorn — många frågor "
                    "löses snabbast nära verksamheten (4 kap. 8 § skollagen). Vill du ändå vända dig direkt till "
                    "huvudmannen eller är frågan brådskande, välj det alternativet ovan.",
                    "steg1",
                )
            elif v["mottagare"] not in ("SKOLA", "HUVUDMAN"):
                fel, falt = "Välj vem du riktar klagomålet till.", "mottagare"
            elif v["enhet"] and v["enhet"] not in enheter:
                fel, falt = "Välj verksamhet eller enhet i listan.", "enhet"
            elif v["omrade"] not in OMRADEN:
                fel, falt = "Välj vad klagomålet gäller i listan.", "omrade"
            elif len(v["text"]) < 10 or len(v["text"]) > 4000:
                fel, falt = "Beskriv vad som har hänt (10–4000 tecken).", "text"
            elif len(v["namn"]) > 200:
                fel, falt = "Namnet får vara högst 200 tecken.", "namn"
            elif len(v["kontakt"]) > 300:
                fel, falt = "Kontaktuppgiften får vara högst 300 tecken.", "kontakt"

            ip = request.client.host if request.client else "?"
            nu_ts = time.time()
            with _KLAGOMAL_LAS:
                for k in [k for k, v_ in _KLAGOMAL_SENASTE.items() if not v_ or nu_ts - v_[-1] >= 3600]:
                    _KLAGOMAL_SENASTE.pop(k, None)
                senaste = [t for t in _KLAGOMAL_SENASTE.get(ip, []) if nu_ts - t < 3600]
                if not fel and len(senaste) >= _KLAGOMAL_PER_TIMME:
                    fel, falt = (
                        "Du har skickat många klagomål på kort tid. Försök igen om en stund, eller kontakta oss via e-post eller telefon.",
                        "text",
                    )
                elif not fel:
                    _KLAGOMAL_SENASTE[ip] = senaste + [nu_ts]

            if fel:
                return _klagomal_lamna_sida(request, conn, v=v, fel=fel, falt=falt, status=400)

            typ = "KLAGOMAL" if v["mottagare"] == "HUVUDMAN" else "KLAGOMAL_SKOLA"
            enhet_ren = v["enhet"] if v["enhet"] and v["enhet"] != "Annat" else ""
            # Deterministisk neutral rubrik: aldrig namn, kontakt eller fritext (P1-EXT-01).
            rubrik = (f"Klagomål – {OMRADEN[v['omrade']].lower()}" + (f" – {enhet_ren}" if enhet_ren else ""))[:80]
            aktor = ("SYSTEM", None)
            aid = arende_skapa(conn, rubrik, typ=typ, aktor=aktor, omrade=v["omrade"])

            nu = stockholm_now()
            mottagare_etikett = "Huvudmannen (styrelsen)" if typ == "KLAGOMAL" else "Skolan / förskolan och rektorn"
            steg1_etikett = ("Har pratat med personalen eller rektorn" if v["steg1"] == "PRATAT"
                             else "Brådskande eller direkt till huvudmannen")
            md_rader = [
                f"# {rubrik}",
                "",
                f"Inkom via webbformulär {nu.strftime('%Y-%m-%d %H.%M')}.",
                "",
                f"- **Mottagare:** {mottagare_etikett}",
                f"- **Steg 1:** {steg1_etikett}",
                f"- **Område:** {OMRADEN[v['omrade']]}",
            ]
            if enhet_ren:
                md_rader.append(f"- **Verksamhet/enhet:** {enhet_ren}")
            if v["namn"]:
                md_rader.append(f"- **Namn:** {v['namn']}")
            if v["kontakt"]:
                md_rader.append(f"- **Kontakt:** {v['kontakt']}")
            if not v["namn"] and not v["kontakt"]:
                md_rader.append("- **Avsändare:** Anonym")
            md_rader += ["", "## Beskrivning", "", v["text"], ""]

            hid = ingest(conn, get_store(), pdf_fran_markdown("\n".join(md_rader)),
                         f"klagomal_{nu.strftime('%Y-%m-%d')}.pdf", "application/pdf",
                         aktor=aktor, kanal="WEBB")
            avsandare = (f"{v['namn']} <{v['kontakt']}>" if (v["namn"] and v["kontakt"])
                         else (v["namn"] or v["kontakt"] or "Anonym"))[:200]
            ar_forskola = bool(enhet_ren and "förskol" in enhet_ren.lower())
            lagrum = ["OSL 23:1"] if ar_forskola else ["OSL 23:2 st.3"]
            sek_falt = json.dumps(["avsandare"], ensure_ascii=False) if (v["namn"] or v["kontakt"]) else None
            with conn:
                # K5 (beslut av användaren 2026-12-06): process_kod lämnas NULL (bort med ogiltig '1.4')
                # så bakgrunds-AI:n klassar klagomålet (process, handlingstyp, taggar, larm) med sekretessgolvet kvar.
                conn.execute(
                    "UPDATE handling SET allman_status = 'ALLMAN', process_kod = NULL, riktning = 'INKOMMEN', "
                    "kanal = 'WEBB', avsandare = ?, beskrivning = ?, sekretess_lagrum = ?, sekretess_falt = ?, "
                    "granskad_av = NULL WHERE id = ?",
                    (avsandare, rubrik, json.dumps(lagrum, ensure_ascii=False), sek_falt, hid),
                )
                fts_uppdatera(conn, hid, rubrik)
            handling_koppla(conn, hid, aid, aktor=aktor)

            if typ == "KLAGOMAL":
                # Aldrig rå fritext i klagomal.vad eftersom HUVUDMAN läser fältet (H1–H4).
                klagomal.uppdatera(conn, aid, aktor=aktor, enhet=enhet_ren, kanal="Webbformulär",
                                   vad=OMRADEN[v["omrade"]], kontakt=v["kontakt"])

            with conn:
                for adm in conn.execute("SELECT id FROM anvandare WHERE roll = 'ADMIN' AND aktiv = 1").fetchall():
                    _notis(conn, adm["id"], "ADMIN", "klagomal_webb", f"/handlingar/{hid}")
                logg(conn, "SYSTEM", "CREATE", "klagomal_webb", aid,
                     efter=json.dumps({"typ": typ, "omrade": v["omrade"], "kanal": "WEBB"}), kanal="WEBB")

            arende_nr = conn.execute("SELECT arende_nr FROM arende WHERE id = ?", (aid,)).fetchone()["arende_nr"]
            portal = bladdra.portal_pa(conn)
            html = render_template("klagomal_lamna_klar.html", {
                "active": "hjalp", "user": auth.anvandare(conn, request), "oppet": portal, "portal": portal,
                "arende_nr": arende_nr,
                "mottagare_text": "huvudmannen (styrelsen)" if typ == "KLAGOMAL" else "rektorn och verksamheten",
                "har_kontakt": bool(v["kontakt"]),
            })
            bg = klagomal_tvatta(aid) if typ == "KLAGOMAL" else None
            return Response(html, media_type="text/html", headers={**_UTAN_SPAR, **kvitto(None)}, background=bg)
        finally:
            conn.close()

    @app.post("/lamna-in/klagomal")
    async def personal_klagomal_skicka(request: Request):
        """Ta emot klagomål från verifierad personal i Personalingången (KP1–KP3, beslut av användaren 2026-12-04):
        kräver Porten-session (403 utan), ingen anonymitet, avsändare alltid ur sessionen, noll PII i rubrik/logg/vad."""
        from . import api as api_mod, eht, epost as epost_mod, inlamning as li, klagomal, porten as pt
        from .db import logg
        from .eht import _notis
        from .intake import ingest
        from .service import OMRADEN, arende_skapa, fts_uppdatera, handling_koppla, pdf_fran_markdown, stockholm_now

        conn = get_db()
        try:
            if not li.pa(conn):
                raise HTTPException(404, "Personalingången är inte påslagen. Kontakta registratorn.")
            s = pt.hitta(conn, request)
            if not s:
                return pt.sida(conn, val="klagomal", status=403)

            form = await request.form()
            v = {
                "mottagare": str(form.get("mottagare") or "").strip(),
                "enhet": " ".join(str(form.get("enhet") or "").split()),
                "omrade": str(form.get("omrade") or "").strip(),
                "text": str(form.get("text") or "").strip(),
            }
            enheter = _tillatna_enheter(conn)
            fel = falt = None
            status = 400
            if v["mottagare"] not in ("SKOLA", "HUVUDMAN"):
                fel, falt = "Välj vem du riktar klagomålet till.", "mottagare"
            elif v["enhet"] and v["enhet"] not in enheter:
                fel, falt = "Välj verksamhet eller enhet i listan.", "enhet"
            elif v["omrade"] not in OMRADEN:
                fel, falt = "Välj vad klagomålet gäller i listan.", "omrade"
            elif len(v["text"]) < 10 or len(v["text"]) > 4000:
                fel, falt = "Beskriv vad klagomålet gäller (10–4000 tecken).", "text"

            bilagor = []
            if not fel:
                max_fil = api_mod.MAX_FIL
                for f in form.getlist("filer"):
                    if not hasattr(f, "read") or not (getattr(f, "filename", "") or "").strip():
                        continue
                    if len(bilagor) >= _PERSONAL_KLAGOMAL_MAX_FILER:
                        fel, falt = f"Du kan bifoga högst {_PERSONAL_KLAGOMAL_MAX_FILER} filer.", "filer"
                        break
                    data = await f.read(max_fil + 1)
                    if len(data) > max_fil:
                        fel, falt, status = (
                            f"Filen är för stor. Största tillåtna storlek är {max_fil // 1_000_000} MB.", "filer", 413,
                        )
                        break
                    if not data:
                        fel, falt = "En av de valda filerna är tom.", "filer"
                        break
                    bilagor.append((f.filename, f.content_type or "application/octet-stream", data))

            epost = s["epost"]
            nyckel = epost.lower()
            nu_ts = time.time()
            with _PERSONAL_KLAGOMAL_LAS:
                for k in [k for k, v_ in _PERSONAL_KLAGOMAL_SENASTE.items() if not v_ or nu_ts - v_[-1] >= 3600]:
                    _PERSONAL_KLAGOMAL_SENASTE.pop(k, None)
                senaste = [t for t in _PERSONAL_KLAGOMAL_SENASTE.get(nyckel, []) if nu_ts - t < 3600]
                if not fel and len(senaste) >= _KLAGOMAL_PER_TIMME:
                    fel, falt, status = (
                        "Du har skickat många klagomål den senaste timmen. Försök igen om en stund.", "text", 429,
                    )
                elif not fel:
                    _PERSONAL_KLAGOMAL_SENASTE[nyckel] = senaste + [nu_ts]

            if fel:
                return personal_klagomal_sida(conn, s, v=v, fel=fel, falt=falt, status=status)

            namn = eht.anmal_namn(conn, epost)
            upprattad_av = f"{namn} ({epost})"[:200]
            typ = "KLAGOMAL" if v["mottagare"] == "HUVUDMAN" else "KLAGOMAL_SKOLA"
            enhet_ren = v["enhet"] if v["enhet"] and v["enhet"] != "Annat" else ""
            # Neutral rubrik: aldrig namn, e-post eller fritext (R2, R10, KP3).
            rubrik = (f"Klagomål – {OMRADEN[v['omrade']].lower()}" + (f" – {enhet_ren}" if enhet_ren else ""))[:80]
            aktor = ("SYSTEM", None)
            aid = arende_skapa(conn, rubrik, typ=typ, aktor=aktor, omrade=v["omrade"])

            nu = stockholm_now()
            mottagare_etikett = "Huvudmannen (styrelsen)" if typ == "KLAGOMAL" else "Skolan / förskolan och rektorn"
            md_rader = [
                f"# {rubrik}",
                "",
                f"Inlämnat via Personalingången {nu.strftime('%Y-%m-%d %H.%M')}.",
                "",
                f"- **Anmälare (personal):** {namn} ({epost})",
                f"- **Mottagare:** {mottagare_etikett}",
                f"- **Område:** {OMRADEN[v['omrade']]}",
            ]
            if enhet_ren:
                md_rader.append(f"- **Verksamhet/enhet:** {enhet_ren}")
            md_rader += ["", "## Beskrivning", "", v["text"], ""]

            store = get_store()
            hid = ingest(conn, store, pdf_fran_markdown("\n".join(md_rader)),
                         f"klagomal_{nu.strftime('%Y-%m-%d')}.pdf", "application/pdf",
                         aktor=aktor, kanal="PERSONALPORTAL")
            ar_forskola = bool(enhet_ren and "förskol" in enhet_ren.lower())
            lagrum = ["OSL 23:1"] if ar_forskola else ["OSL 23:2 st.3"]
            nu_iso = nu.isoformat(timespec="seconds")
            with conn:
                # Personal i tjänst via Personalingången: UPPRATTAD med upprattad_av = anmälaren (2 kap. 10–11 §§ TF).
                # K5 (2026-12-06): process_kod lämnas NULL så AI-klassaren klassar både klagomål och bilagor.
                conn.execute(
                    "UPDATE handling SET allman_status = 'ALLMAN', process_kod = NULL, riktning = 'UPPRATTAD', "
                    "upprattad_at = ?, inkom_at = NULL, kanal = 'PERSONALPORTAL', avsandare = NULL, upprattad_av = ?, "
                    "beskrivning = ?, sekretess_lagrum = ?, sekretess_falt = NULL, granskad_av = NULL, datum_osaker = 0 "
                    "WHERE id = ?",
                    (nu_iso, upprattad_av, rubrik, json.dumps(lagrum, ensure_ascii=False), hid),
                )
                fts_uppdatera(conn, hid, rubrik)
            handling_koppla(conn, hid, aid, aktor=aktor)

            for filnamn, mime, data in bilagor:
                bhid = ingest(conn, store, data, filnamn, mime, aktor=aktor, kanal="PERSONALPORTAL")
                besk = "Fil bifogad till klagomål"
                with conn:
                    conn.execute(
                        "UPDATE handling SET allman_status = 'ALLMAN', process_kod = NULL, riktning = 'UPPRATTAD', "
                        "upprattad_at = ?, inkom_at = NULL, kanal = 'PERSONALPORTAL', avsandare = NULL, upprattad_av = ?, "
                        "beskrivning = ?, sekretess_lagrum = ?, granskad_av = NULL, datum_osaker = 0 WHERE id = ?",
                        (nu_iso, upprattad_av, besk, json.dumps(lagrum, ensure_ascii=False), bhid),
                    )
                    fts_uppdatera(conn, bhid, besk)
                handling_koppla(conn, bhid, aid, aktor=aktor)

            if typ == "KLAGOMAL":
                # Aldrig rå fritext i klagomal.vad eftersom HUVUDMAN läser fältet (H1–H4).
                klagomal.uppdatera(conn, aid, aktor=aktor, enhet=enhet_ren, kanal="Personalingång",
                                   vad=OMRADEN[v["omrade"]], kontakt=f"{namn} <{epost}>")

            with conn:
                for adm in conn.execute("SELECT id FROM anvandare WHERE roll = 'ADMIN' AND aktiv = 1").fetchall():
                    _notis(conn, adm["id"], "ADMIN", "klagomal_personal", f"/handlingar/{hid}")
                logg(conn, "SYSTEM", "CREATE", "klagomal_personal", aid,
                     efter=json.dumps({"typ": typ, "omrade": v["omrade"], "kanal": "PERSONALPORTAL"}),
                     kanal="PERSONALPORTAL")

            arende_nr = conn.execute("SELECT arende_nr FROM arende WHERE id = ?", (aid,)).fetchone()["arende_nr"]
            mottagare_text = "huvudmannen (styrelsen)" if typ == "KLAGOMAL" else "rektorn och verksamheten"
            mejlat = False
            if epost_mod.installd():
                try:
                    epost_mod.skicka(
                        epost,
                        f"Kvitto: ditt klagomål har kommit in ({arende_nr})",
                        f"Hej {namn}!\n\nDitt klagomål har tagits emot och registrerats med ärendenummer {arende_nr}.\n"
                        f"Mottagare: {mottagare_text}.\nOmråde: {OMRADEN[v['omrade']]}.\n",
                        avsandare="Klagomål",
                    )
                    mejlat = True
                except Exception as e:  # noqa: BLE001 — kvittomejl får inte hindra registrerat klagomål
                    print(f"klagomal_personal: kvittomejl misslyckades: {type(e).__name__}: {e}", file=sys.stderr)

            resp = personal_klagomal_sida(
                conn, s, klar=True, arende_nr=arende_nr, mottagare_text=mottagare_text, mejlat=mejlat,
            )
            if typ == "KLAGOMAL":
                resp.background = klagomal_tvatta(aid)
            return resp
        finally:
            conn.close()
