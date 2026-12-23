"""Rollstyrda inställningsverktyg och exakt gränssnitts-/sidkarta för Fråga AI.

Plan: docs/plan/2026-12-03_chatt_installningar_och_sidkarta.md (regler CI1–CI5).
Beslut av användaren 2026-12-03:
- Användaren ska kunna läsa och ändra alla inställningar som den inloggade rollen själv har
  behörighet till (alltid via Ja/Nej-bekräftelse mot befintliga POST-vägar).
- Chatten ska veta exakt hur toppmenyn, ikonerna och sidorna faktiskt ser ut.
"""
from datetime import date
import json
import os
import re
from urllib.parse import urlsplit

from .katalog import CONTENT_DIR

# 16 utvalda teman med stor bredd som visas direkt i väljaren på /mitt-konto och /installningar
# (beslut av användaren 2026-12-03). Övriga 30 teman i teman.json finns under utfällbara "Fler teman".
VALDA_TEMAN = (
    "fjallvidd",    # Ljust — standard, svalt isblått med fjäll
    "morgonskar",   # Ljust — varmt morgonljus över hav och kobbar
    "skolan",       # Ljust — skolbyggnad i tegel med flagga
    "sommarang",    # Ljust — glatt korall och salvia
    "granskog",     # Ljust färgtema — djupgrönt och mossa
    "kanel",        # Ljust färgtema — varm kanel och serif-typsnitt
    "norrsken",     # Mörkt — natthimmel med norrsken
    "midnatt",      # Mörkt färgtema — kall blå ton
    "korsbar",      # Ljust — vårigt blommande körsbärsträd
    "djur",         # Ljust — älg och hare i svensk granskog
    "djuphav",      # Mörkt — lysande maneter och bubblor
    "vinter",       # Ljust — snö över fjäll och röd stuga
    "jul",          # Mörkt — julgran, paket och snö
    "galax",        # Mörkt — snurrande galax och stjärnor
    "tron",         # Mörkt — neonrutnät och ljusspår
    "dalahast",     # Ljust — röda dalahästar och kurbits
)

# Vanliga svenska/engelska alias för teman utöver id och svenskt namn i teman.json.
_TEMA_ALIAS = {
    "christmas": "jul",
    "xmas": "jul",
    "jul": "jul",
    "jultema": "jul",
    "julgran": "jul",
    "tomte": "jul",
    "santa": "jul",
    "winter": "vinter",
    "vinter": "vinter",
    "vinterstuga": "vinter",
    "sno": "vinter",
    "snow": "vinter",
    "easter": "pask",
    "pask": "pask",
    "midsummer": "midsommar",
    "midsommar": "midsommar",
    "halloween": "halloween",
    "pumpa": "halloween",
    "dark": "norrsken",
    "dark mode": "norrsken",
    "morkt": "norrsken",
    "mork": "norrsken",
    "morkt lage": "norrsken",
    "light": "fjallvidd",
    "light mode": "fjallvidd",
    "ljust": "fjallvidd",
    "ljus": "fjallvidd",
    "ljust lage": "fjallvidd",
    "aurora": "norrsken",
    "northern lights": "norrsken",
    "midnight": "midnatt",
    "rainbow": "regnbage",
    "pride": "regnbage",
    "unicorn": "enhorning",
    "space": "rymden",
    "galaxy": "galax",
    "school": "skolan",
    "preschool": "forskolan",
    "summer": "sommarang",
    "sommar": "sommarang",
    "cats": "katter",
    "katt": "katter",
    "dogs": "hundar",
    "hund": "hundar",
    "horses": "hastar",
    "hast": "hastar",
    "birds": "faglar",
    "jungle": "djungel",
    "ocean": "havet",
    "sea": "havet",
    "desert": "oknen",
    "forest": "granskog",
    "skog": "granskog",
    "cars": "bilar",
    "bil": "bilar",
    "c64": "commodore",
    "commodore 64": "commodore",
}

_STANDARD_ORD = {"", "standard", "system", "systemtema", "samma", "samma som for alla", "folj systemet", "default"}

_EPOST_ICKE_HEMLIGA = ("smtp_host", "smtp_port", "smtp_user", "smtp_from", "publik_url", "imap_pa", "imap_host")
_SKOLREGISTER_ICKE_HEMLIGA = (
    "google_admin",
    "google_elev_ou",
    "google_personal_ou",
    "google_mentor_prefix",
    "eht_huvudman_epost",
    "eht_anmal_doman",
    "lamna_in",
    "eht_anmalan",
)
_SYSADMIN_NYCKLAR = {"system_tema", "ai_namn", "varumarke_namn", "ovningslage", "styrdokument_mapp"}
# Diariemappen på filservern: Fråga AI läser läget men ändrar aldrig inställningarna (03-spec §10).
_DIARIEMAPP_NYCKLAR = {"diariemapp", "filserver_typ", "filserver_url", "filserver_anvandare", "filserver_mapp",
                       "diariemapp_intervall", "diariemapp_kontroll_tid", "diariemapp_oppna_timmar",
                       "diariemapp_oppna_arbetsdagar"}

_HEMLIGA_NYCKLAR = {"smtp_pass", "google_nyckel", "brave_api_key", "mcp_token", "mcp_token_extern", "filserver_losenord"}
_LOSENORDS_NYCKLAR = {"nytt_losenord", "losenord", "password", "token"}
_DESTRUKTIVA_NYCKLAR = {
    "ovningslage_nollstall",
    "nollstall",
    "radera_anvandare",
    "ta_bort_anvandare",
    "byt_roll",
    "aterstall",
    "backup_aterstall",
}
_BACKUP_NYCKLAR = {
    "backup_mapp",
    "backup_pa",
    "backup_tid",
    "backup_dagar",
    "backup_skicka",
    "backup_fjarr",
    "backup_mottagare",
    "provlas_pa",
    "provlas_dag",
    "provlas_tid",
    "export_mapp",
}

_TEMAN_CACHE = None


def _ladda_teman():
    """Läs teman.json en gång och returnera (standard_id, {id: tema_dict})."""
    global _TEMAN_CACHE
    if _TEMAN_CACHE is None:
        with open(os.path.join(CONTENT_DIR, "teman.json"), encoding="utf-8") as fh:
            data = json.load(fh)
        _TEMAN_CACHE = (data.get("standard", "fjallvidd"), {t["id"]: t for t in data["teman"]})
    return _TEMAN_CACHE


def _vik(text):
    """Förenkla svensk/engelsk sträng för robust matchning (å/ä->a, ö->o, gemener)."""
    s = " ".join(str(text or "").strip().lower().split())
    return s.translate(str.maketrans("åäöéü", "aaoeu"))


def matcha_tema(varde, tillat_standard=True):
    """Matcha ett användarangivet tema mot teman.json.

    Returnerar tema-id (eller "" när tillat_standard=True och användaren valde standard), eller None vid okänt tema.
    """
    standard_id, teman = _ladda_teman()
    v = _vik(varde)
    if v in _STANDARD_ORD:
        return "" if tillat_standard else standard_id
    # Ta bort vanliga suffix ("christmas theme" -> "christmas", "jultema" -> "jul")
    kandidater = [v]
    for suffix in (" theme", "-theme", " tema", "-tema", "tema", "theme"):
        if v.endswith(suffix) and len(v) > len(suffix):
            kandidater.append(v[: -len(suffix)].strip())
    for k in kandidater:
        if k in teman:
            return k
        if k in _TEMA_ALIAS and _TEMA_ALIAS[k] in teman:
            return _TEMA_ALIAS[k]
    for k in kandidater:
        for tid, t in teman.items():
            if _vik(t.get("namn")) == k:
                return tid
    for k in kandidater:
        if len(k) >= 3:
            traffar = [tid for tid, t in teman.items() if k in tid or k in _vik(t.get("namn"))]
            if len(traffar) == 1:
                return traffar[0]
    return None


def _pa_av(varde):
    v = _vik(varde)
    if v in ("pa", "1", "true", "ja", "yes", "on", "oppen", "aktiv", "aktivera", "visa"):
        return True
    if v in ("av", "0", "false", "nej", "no", "off", "stangd", "inaktiv", "stang av", "dolj"):
        return False
    return None


def _uppgifter_karta():
    from .ui import UPPGIFTER

    return {nyckel: etikett for nyckel, _, etikett in UPPGIFTER}


def _alla_installningar_db(conn):
    from .db import HEMLIGA_INSTALLNINGAR

    hemliga = set(HEMLIGA_INSTALLNINGAR) | _HEMLIGA_NYCKLAR
    return {
        r["nyckel"]: r["varde"]
        for r in conn.execute("SELECT nyckel, varde FROM installning")
        if r["nyckel"] not in hemliga
    }


def verktyg_spec(roll, sysadmin=False):
    """OpenAI-verktygsspecifikationer för las_installningar och andra_installning anpassade efter roll."""
    roll_norm = "ADMIN" if sysadmin else roll
    kan_lista = ["konto_tema (alla 46 teman, t.ex. jul, vinter, norrsken, eller '' för standard)", "konto_rorelse (PA/AV/'')"]
    if roll_norm != "REVISOR":
        kan_lista += [
            "konto_epost_ny (pa/av)",
            "konto_epost_paminn (pa/av)",
            "konto_epost_vecka (pa/av)",
            "konto_epost_sorter (kommaseparerade sorter)",
            "konto_franvaro (datum ÅÅÅÅ-MM-DD + ersattare_id, eller '' för att stänga av)",
        ]
    if roll_norm == "ADMIN":
        kan_lista += [
            "konto_dag1 (visa/dolj)",
            "huvudman_* (namn, orgnr, postadress, besoksadress, oppettider, epost, telefon, dso, dso_epost, kommuner, enheter, utbyten)",
            "kammarratt",
            "mal_utan_sekretess_dagar, mal_med_sekretess_dagar",
            "avgift_kopia_kr_per_sida, avgift_fri_sidor, avgift_grund_kr, swish_nummer, statens_avgifter",
            "fyra_ogon (pa/av)",
            "portal (pa/av)",
            "auto_godkann (pa/av)",
            "sekretess_tid (direkt/arbetstid)",
            "ai_arbetstid_fran, ai_arbetstid_till",
            "smtp_host, smtp_port, smtp_user, smtp_from, publik_url, imap_pa, imap_host",
            "google_admin, google_elev_ou, google_personal_ou, google_mentor_prefix, eht_huvudman_epost, eht_anmal_doman, lamna_in, eht_anmalan",
            "lagwiki_intervall (AR/HALVAR/AV)",
        ]
    if sysadmin:
        kan_lista += [
            "system_tema (systemtema för alla, t.ex. jul eller fjallvidd)",
            "ai_namn (AI-assistentens namn)",
            "varumarke_namn (skolans visningsnamn i toppmenyn)",
            "ovningslage (pa/av)",
            "styrdokument_mapp (sökväg på filservern för kopior av styrdokument, eller tomt)",
        ]
    return [
        {
            "type": "function",
            "function": {
                "name": "las_installningar",
                "description": (
                    "Läs aktuella inställningar och tillgängliga teman som den inloggade personen har behörighet "
                    "att se och ändra (inklusive alla 46 teman i systemet, bl.a. Jul, Vinterstuga, Påsk, Halloween, "
                    "Midsommar, Norrsken m.fl.). Returnerar aldrig lösenord eller hemliga API-nycklar."
                ),
                "parameters": {"type": "object", "properties": {}},
            },
        },
        {
            "type": "function",
            "function": {
                "name": "andra_installning",
                "description": (
                    "Föreslå en ändring av en inställning som den inloggade personen har behörighet till. "
                    "Skapar alltid en Ja/Nej-fråga i chatten; inget sparas förrän personen klickar Ja. "
                    "För eget tema (t.ex. jul / christmas) för vilken roll som helst: använd nyckel='konto_tema'. "
                    "Tillåtna nycklar för den här rollen: " + "; ".join(kan_lista) + "."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "nyckel": {
                            "type": "string",
                            "description": "Inställningsnyckel, t.ex. konto_tema, portal, fyra_ogon eller system_tema",
                        },
                        "varde": {
                            "type": "string",
                            "description": "Nytt värde, t.ex. jul, pa, av, 2, HALVAR eller '' för standard",
                        },
                        "ersattare_id": {
                            "type": "integer",
                            "description": "Endast för konto_franvaro när semesterläge slås på: kollegans id ur semester_kandidater",
                        },
                    },
                    "required": ["nyckel", "varde"],
                },
            },
        },
    ]


def las_installningar(conn, user):
    """Läs aktuella inställningar filtrerat efter roll. Läcker aldrig HEMLIGA_INSTALLNINGAR eller andras konton."""
    from . import assistent, epostnotis, lagkallor, ovningslage, semesterlage, service, styrdokument, varumarke

    roll = user.get("roll")
    sysadmin = bool(user.get("sysadmin"))
    rollkod = user.get("rollkod", roll)
    kan_andra = not bool(user.get("visa_som_av"))

    standard_id, teman = _ladda_teman()
    inst = _alla_installningar_db(conn)
    sys_tema_id = inst.get("tema") if inst.get("tema") in teman else standard_id

    rad = conn.execute(
        "SELECT tema, rorelse, epost_ny, epost_paminn, epost_vecka, epost_valt, epost_sorter, "
        "dag1_dold, franvarande_till, ersattare_id FROM anvandare WHERE id = ?",
        (user["id"],),
    ).fetchone()
    eget_tema = (rad["tema"] or "") if rad else ""
    effektivt_tema = eget_tema if eget_tema in teman else sys_tema_id

    mitt_konto = {
        "konto_tema": {
            "eget_val": eget_tema or "standard (följer systemtemat)",
            "aktivt_tema_id": effektivt_tema,
            "aktivt_tema_namn": teman[effektivt_tema]["namn"],
        },
        "konto_rorelse": (rad["rorelse"] or "standard (som temat säger)") if rad else "standard",
    }
    if roll != "REVISOR":
        ny_pa = bool(rad["epost_ny"]) if (rad and rad["epost_valt"]) else True
        paminn_pa = bool(rad["epost_paminn"]) if (rad and rad["epost_valt"]) else True
        vecka_pa = bool(rad["epost_vecka"]) if (rad and rad["epost_valt"]) else False
        tillatna_sorter = epostnotis.sorter_for_roll(roll, sysadmin)
        try:
            sparade_sorter = json.loads(rad["epost_sorter"]) if (rad and rad["epost_sorter"]) else None
        except (TypeError, ValueError):
            sparade_sorter = None
        valda_sorter = sparade_sorter if isinstance(sparade_sorter, list) else tillatna_sorter
        mitt_konto["epost_notiser"] = {
            "konto_epost_ny": "pa" if ny_pa else "av",
            "konto_epost_paminn": "pa" if paminn_pa else "av",
            "konto_epost_vecka": "pa" if vecka_pa else "av",
            "konto_epost_sorter": valda_sorter,
            "tillgangliga_sorter": {k: epostnotis.SORTER[k][0] for k in tillatna_sorter if k in epostnotis.SORTER},
        }
    if rollkod in semesterlage.FRANVARO_ROLLER:
        kandidater = semesterlage.kandidater(conn, user["id"])
        ers_namn = None
        if rad and rad["ersattare_id"]:
            er = conn.execute("SELECT namn FROM anvandare WHERE id = ?", (rad["ersattare_id"],)).fetchone()
            ers_namn = er["namn"] if er else None
        mitt_konto["semesterlage"] = {
            "franvarande_till": (rad["franvarande_till"] or "") if rad else "",
            "ersattare_id": rad["ersattare_id"] if rad else None,
            "ersattare_namn": ers_namn,
            "kandidater": [{"id": k["id"], "namn": k["namn"]} for k in kandidater],
        }
    if roll == "ADMIN":
        mitt_konto["konto_dag1"] = "dold" if (rad and rad["dag1_dold"]) else "visas"

    ut = {
        "roll": rollkod,
        "kan_andra": kan_andra,
        "mitt_konto": mitt_konto,
        "teman": {
            "systemtema": {"id": sys_tema_id, "namn": teman[sys_tema_id]["namn"]},
            "standard_i_valjaren": [
                {"id": tid, "namn": teman[tid]["namn"], "beskrivning": teman[tid].get("beskrivning", "")}
                for tid in VALDA_TEMAN
                if tid in teman
            ],
            "alla": [
                {"id": tid, "namn": t["namn"], "beskrivning": t.get("beskrivning", "")}
                for tid, t in teman.items()
            ],
            "tips": "16 utvalda teman visas direkt i väljaren och övriga 30 under Fler teman. Alla 46 teman kan väljas med konto_tema (eller system_tema för systemadmin).",
        },
    }
    if not kan_andra:
        ut["obs"] = "Du ser Autodiarium som någon annan (Visa som) och kan inte ändra inställningar."

    if roll == "ADMIN":
        skola = {}
        for nyckel in _uppgifter_karta():
            skola[nyckel] = inst.get(nyckel, "")
        skola.update({
            "kammarratt": inst.get("kammarratt", ""),
            "kammarratt_val": list(service.KAMMARRATTER),
            "mal_utan_sekretess_dagar": inst.get("mal_utan_sekretess_dagar", ""),
            "mal_med_sekretess_dagar": inst.get("mal_med_sekretess_dagar", ""),
            "avgift_kopia_kr_per_sida": inst.get("avgift_kopia_kr_per_sida", ""),
            "avgift_fri_sidor": inst.get("avgift_fri_sidor", ""),
            "avgift_grund_kr": inst.get("avgift_grund_kr", ""),
            "swish_nummer": inst.get("swish_nummer", ""),
            # Läses bara: styrelsens underskrivna beslut styr, inte en inställning (beslut av användaren 2026-12-09).
            "inget_dataskyddsombud": styrdokument.inget_dataskyddsombud(conn),
            "fyra_ogon": "pa" if inst.get("fyra_ogon") == "1" else "av",
            "portal": inst.get("portal", "av"),
            "auto_godkann": inst.get("auto_godkann", "av"),
            "sekretess_tid": inst.get("sekretess_tid", "direkt"),
            "ai_arbetstid_fran": inst.get("ai_arbetstid_fran", ""),
            "ai_arbetstid_till": inst.get("ai_arbetstid_till", ""),
            "lagwiki_intervall": inst.get("lagwiki_intervall", "HALVAR"),
            "lagwiki_intervall_val": dict(lagkallor.INTERVALL),
        })
        for nyckel in _EPOST_ICKE_HEMLIGA:
            skola[nyckel] = inst.get(nyckel, "")
        for nyckel in _SKOLREGISTER_ICKE_HEMLIGA:
            skola[nyckel] = inst.get(nyckel, "")
        ut["skola"] = skola

    if roll == "ADMIN":
        from . import diariemapp
        dm = diariemapp.status(conn)
        ut["diariemapp"] = {  # bara läsa; aldrig lösenordet (03-spec §10)
            "lage": dm["lage"], "svar_till_vakten": dm["vakt"], "senast_uppdaterad": dm["senast"],
            "senaste_kontroll": dm["kontroll"], "fel": dm["fel"], "antal": {k: dm["antal"].get(k) for k in
                                                                           ("arenden", "handlingar", "filer")},
            "att_se_over": dm["att_se_over"], "vantar_pa_inlasning": dm["vantar"],
            "vakten_horde_av_sig": dm["vakt_senast"],
            "andras": "Bara på sidan Inställningar → Diariemapp på filserver (systemadministratören).",
        }
    if sysadmin:
        ut["system"] = {
            "system_tema": {"id": sys_tema_id, "namn": teman[sys_tema_id]["namn"]},
            "ai_namn": assistent.namn(conn) or "(standard: AI-assistenten)",
            "varumarke_namn": inst.get(varumarke.NYCKEL_NAMN, ""),
            "ovningslage": "pa" if ovningslage.ovningslage_pa(conn) else "av",
            "styrdokument_mapp": inst.get("styrdokument_mapp", ""),
        }
    return ut


def bekrafta_installning(conn, user, args):
    """Validera och bygg en Ja/Nej-bekräftelse för andra_installning.

    Returnerar (svar_dict, bekraftelse_eller_None). Inget sparas förrän användaren klickar Ja.
    """
    from . import assistent, epostnotis, lagkallor, ovningslage, semesterlage, service, varumarke

    if user.get("visa_som_av"):
        return {"fel": "Du ser Autodiarium som någon annan och kan inte ändra några inställningar."}, None

    nyckel = str(args.get("nyckel") or "").strip()
    varde_ra = "" if args.get("varde") is None else str(args.get("varde"))
    varde = varde_ra.strip()

    if not nyckel:
        return {"fel": "Ange vilken inställningsnyckel som ska ändras."}, None

    roll = user.get("roll")
    sysadmin = bool(user.get("sysadmin"))
    rollkod = user.get("rollkod", roll)

    # 1. Alltid förbjudet i chatten (hemligheter, lösenord, destruktiva åtgärder)
    if nyckel in _HEMLIGA_NYCKLAR:
        return {
            "fel": "Hemliga nycklar och lösenord (som SMTP-lösenord eller API-nycklar) ändras aldrig i chatten. "
                   "Ändra dem direkt på sidan Inställningar (/installningar)."
        }, None
    if nyckel in _LOSENORDS_NYCKLAR:
        return {
            "fel": "Lösenord ändras aldrig i chatten. Gå till Mitt konto (/mitt-konto#losenord) för att byta lösenord."
        }, None
    if nyckel in _DESTRUKTIVA_NYCKLAR:
        return {
            "fel": "Destruktiva åtgärder, kontohantering och återställning görs direkt på sidan, aldrig i chatten "
                   "(/installningar eller /sakerhetskopia)."
        }, None
    if nyckel in _DIARIEMAPP_NYCKLAR:
        return {"fel": "Ändra det på sidan Inställningar → Diariemapp på filserver (/installningar#diariemapp)."}, None
    if nyckel in _BACKUP_NYCKLAR:
        if sysadmin:
            return {"fel": "Använd verktyget sakerhetskopia_installning för säkerhetskopians inställningar."}, None
        return {"fel": "Bara systemadministratören kan ändra inställningar för säkerhetskopian."}, None

    # 2. Personliga inställningar (/mitt-konto)
    if nyckel == "konto_tema":
        standard_id, teman = _ladda_teman()
        tid = matcha_tema(varde, tillat_standard=True)
        if tid is None:
            return {
                "fel": f"Okänt tema: ”{varde}”. Anropa las_installningar för att se alla 46 teman "
                       "(t.ex. jul, vinter, norrsken, fjallvidd, morgonskar, skolan, sommarang, midnatt)."
            }, None
        rad = conn.execute("SELECT tema FROM anvandare WHERE id = ?", (user["id"],)).fetchone()
        nu = (rad["tema"] or "") if rad else ""
        if nu == tid:
            etikett = teman[tid]["namn"] if tid else "standard (samma som för alla)"
            return {"fel": f"Ditt tema är redan inställt på {etikett}."}, None
        if tid:
            t = teman[tid]
            fraga = f"Vill du byta ditt personliga tema till {t['namn']} ({t.get('beskrivning', '').rstrip('.')})?"
        else:
            fraga = "Vill du återställa ditt personliga tema till standard (samma som för alla)?"
        return {"vantar_pa_svar": True}, {"action": "/api/konto/tema", "falt": {"tema": tid}, "fraga": fraga}

    if nyckel == "konto_rorelse":
        v = _vik(varde)
        if v in ("pa", "1", "true", "ja"):
            ny, etikett = "PA", "på (rörliga temabilder)"
        elif v in ("av", "0", "false", "nej"):
            ny, etikett = "AV", "av (stillbild)"
        elif v in _STANDARD_ORD or v == "tema":
            ny, etikett = "", "standard (som temat säger)"
        else:
            return {"fel": "Ange PA, AV eller standard för rörelse i temabilder."}, None
        return {"vantar_pa_svar": True}, {
            "action": "/api/konto/rorelse",
            "falt": {"rorelse": ny},
            "fraga": f"Vill du ändra rörliga temabilder för ditt konto till {etikett}?",
        }

    if nyckel in ("konto_epost_ny", "konto_epost_paminn", "konto_epost_vecka"):
        if roll == "REVISOR":
            return {"fel": "Revisorn har inget som väntar och har därför inga e-postnotiser att ändra."}, None
        pa = _pa_av(varde)
        if pa is None:
            return {"fel": "Ange på eller av."}, None
        falt_namn = nyckel[len("konto_"):]
        etiketter = {
            "epost_ny": "e-post när något nytt väntar på dig",
            "epost_paminn": "daglig påminnelse om försenade uppgifter",
            "epost_vecka": "veckosammanfattning på måndag morgon",
        }
        return {"vantar_pa_svar": True}, {
            "action": "/api/konto/notiser",
            "falt": {falt_namn: "1" if pa else "0"},
            "fraga": f"Vill du slå {'på' if pa else 'av'} {etiketter[falt_namn]}?",
        }

    if nyckel == "konto_epost_sorter":
        if roll == "REVISOR":
            return {"fel": "Revisorn har inga e-postnotiser att ändra."}, None
        tillatna = epostnotis.sorter_for_roll(roll, sysadmin)
        valda = [s.strip() for s in re.split(r"[,;\s]+", varde) if s.strip()] if varde else []
        okanda = [s for s in valda if s not in tillatna]
        if okanda:
            return {
                "fel": f"Okänd notissort: {', '.join(okanda)}. Tillåtna för din roll: {', '.join(tillatna)}."
            }, None
        valda = [s for s in tillatna if s in valda]
        etikett = ", ".join(epostnotis.SORTER[s][0] for s in valda) if valda else "inga (alla av)"
        return {"vantar_pa_svar": True}, {
            "action": "/api/konto/notiser",
            "falt": {"epost_sorter_val": "1", "epost_sorter": valda},
            "fraga": f"Vill du ändra vilka e-postnotiser du får till: {etikett}?",
        }

    if nyckel == "konto_franvaro":
        if rollkod not in semesterlage.FRANVARO_ROLLER:
            return {"fel": "Semesterläge gäller inte din roll."}, None
        if not varde or _vik(varde) in ("av", "0", "false", "nej", "stang av", "off"):
            return {"vantar_pa_svar": True}, {
                "action": "/api/konto/franvaro",
                "falt": {"franvarande_till": "", "ersattare_id": ""},
                "fraga": "Vill du stänga av ditt semesterläge nu?",
            }
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", varde):
            return {"fel": "Skriv datumet som ÅÅÅÅ-MM-DD, till exempel 2027-07-15, eller tomt för att stänga av."}, None
        try:
            d = date.fromisoformat(varde)
        except ValueError:
            return {"fel": "Datumet finns inte i kalendern."}, None
        if d < service.stockholm_now().date():
            return {"fel": "Datumet har redan passerat. Välj i dag eller senare."}, None
        ers_ra = args.get("ersattare_id")
        try:
            ers_id = int(ers_ra)
        except (TypeError, ValueError):
            return {"fel": "Ange ersattare_id (en aktiv kollega ur semesterlage.kandidater i las_installningar)."}, None
        if ers_id == int(user["id"]):
            return {"fel": "Du kan inte välja dig själv som ställföreträdare."}, None
        ers = conn.execute("SELECT id, namn, roll, aktiv FROM anvandare WHERE id = ?", (ers_id,)).fetchone()
        if not ers or not ers["aktiv"] or ers["roll"] not in semesterlage.FRANVARO_ROLLER:
            return {"fel": "Välj en aktiv kollega ur listan över kandidater i las_installningar."}, None
        return {"vantar_pa_svar": True}, {
            "action": "/api/konto/franvaro",
            "falt": {"franvarande_till": d.isoformat(), "ersattare_id": str(ers["id"])},
            "fraga": f"Vill du aktivera semesterläge till och med {d.isoformat()} med {ers['namn']} som ställföreträdare?",
        }

    if nyckel == "konto_dag1":
        if roll != "ADMIN":
            return {"fel": "Checklistan Dag 1 finns bara för registrator och systemadmin."}, None
        pa = _pa_av(varde)
        if pa is None:
            return {"fel": "Ange visa (på) eller dölj (av) för checklistan Dag 1."}, None
        dold = "0" if pa else "1"
        return {"vantar_pa_svar": True}, {
            "action": "/api/konto/dag1",
            "falt": {"dold": dold},
            "fraga": f"Vill du {'visa' if pa else 'dölja'} checklistan Dag 1 på din startsida Idag?",
        }

    # 3. Systemadmin-inställningar (/installningar, bara SYSADMIN)
    if nyckel in _SYSADMIN_NYCKLAR:
        if not sysadmin:
            if nyckel == "system_tema":
                return {
                    "fel": "Bara systemadministratören kan ändra systemtemat för alla. "
                           "Använd nyckeln konto_tema för att ändra ditt eget tema i stället."
                }, None
            return {"fel": "Den här inställningen kan bara ändras av systemadministratören."}, None

        if nyckel == "system_tema":
            _, teman = _ladda_teman()
            tid = matcha_tema(varde, tillat_standard=False)
            if not tid or tid not in teman:
                return {"fel": f"Okänt tema: ”{varde}”. Anropa las_installningar för att se alla teman."}, None
            t = teman[tid]
            return {"vantar_pa_svar": True}, {
                "action": "/api/installningar/tema",
                "falt": {"tema": tid},
                "fraga": f"Vill du byta systemtemat (för alla utan eget val) till {t['namn']}?",
            }

        if nyckel == "ai_namn":
            val = " ".join(varde.split())
            fel = assistent.giltigt(val)
            if fel:
                return {"fel": fel}, None
            visas = f"{val} (AI)" if val else "AI-assistenten (standard)"
            return {"vantar_pa_svar": True}, {
                "action": "/api/installningar/ai-namn",
                "falt": {"ai_namn": val},
                "fraga": f"Vill du ändra AI-assistentens namn till {visas}?",
            }

        if nyckel == "varumarke_namn":
            val = " ".join(varde.split())
            fel = varumarke.giltigt_namn(val)
            if fel:
                return {"fel": fel}, None
            etikett = f"”{val}”" if val else "standard (skolans huvudmannanamn)"
            return {"vantar_pa_svar": True}, {
                "action": "/api/installningar/varumarke",
                "falt": {"varumarke_namn": val},
                "fraga": f"Vill du ändra skolans visningsnamn i toppmenyn till {etikett}?",
            }

        if nyckel == "ovningslage":
            pa = _pa_av(varde)
            if pa is None:
                return {"fel": "Ange på eller av för övningsläget."}, None
            ny = "pa" if pa else "av"
            nu = "pa" if ovningslage.ovningslage_pa(conn) else "av"
            if nu == ny:
                return {"fel": f"Övningsläget är redan {'påslaget' if pa else 'avstängt'}."}, None
            return {"vantar_pa_svar": True}, {
                "action": "/api/installningar/ovningslage",
                "falt": {"ovningslage": ny},
                "fraga": f"Vill du slå {'på' if pa else 'av'} övningsläget före 2027?",
            }

        if nyckel == "styrdokument_mapp":
            from . import styrdokument as sd
            sokvag = varde.strip()
            if sokvag:
                try:
                    sokvag = sd.kontrollera_mapp(conn, sokvag)
                except ValueError as e:
                    return {"fel": str(e)}, None
            nu = sd._installning(conn, "styrdokument_mapp")
            if nu == sokvag:
                return {"fel": f"Styrdokumentmappen är redan inställd på {sokvag or 'tomt'}."}, None
            fraga = (
                f"Vill du ställa in styrdokumentmappen till ”{sokvag}”?"
                if sokvag else "Vill du ta bort sökvägen för styrdokumentmappen (sluta spara lokala kopior)?"
            )
            return {"vantar_pa_svar": True}, {
                "action": "/api/installningar/styrdokument-mapp",
                "falt": {"sokvag": sokvag},
                "fraga": fraga,
            }

    # 4. Skol- och kansliinställningar (/installningar, ADMIN eller SYSADMIN)
    uppgifter = _uppgifter_karta()
    skol_nycklar = (
        set(uppgifter)
        | {
            "kammarratt",
            "mal_utan_sekretess_dagar",
            "mal_med_sekretess_dagar",
            "avgift_kopia_kr_per_sida",
            "avgift_fri_sidor",
            "avgift_grund_kr",
            "swish_nummer",
            "statens_avgifter",
            "fyra_ogon",
            "portal",
            "auto_godkann",
            "sekretess_tid",
            "ai_arbetstid_fran",
            "ai_arbetstid_till",
            "lagwiki_intervall",
        }
        | set(_EPOST_ICKE_HEMLIGA)
        | set(_SKOLREGISTER_ICKE_HEMLIGA)
    )
    if nyckel not in skol_nycklar:
        return {
            "fel": f"Okänd inställningsnyckel: ”{nyckel}”. Anropa las_installningar för att se vilka inställningar du kan ändra."
        }, None
    if roll != "ADMIN":
        return {"fel": "Bara registratorn eller systemadministratören kan ändra skolans inställningar."}, None

    if nyckel == "statens_avgifter":
        if not _pa_av(varde or "pa"):
            return {"fel": "Ange 'pa' för att återställa kopieavgifterna till statens avgifter."}, None
        return {"vantar_pa_svar": True}, {
            "action": "/api/installningar/statens-avgifter",
            "falt": {},
            "fraga": "Vill du ställa in statens avgifter för kopior (9 sidor gratis, 10 sidor 50 kr, sedan 2 kr/sida)?",
        }

    if nyckel == "fyra_ogon":
        pa = _pa_av(varde)
        if pa is None:
            return {"fel": "Ange på eller av för fyra ögon."}, None
        return {"vantar_pa_svar": True}, {
            "action": "/api/installningar/fyra-ogon",
            "falt": {"pa": "1" if pa else "0"},
            "fraga": f"Vill du slå {'på' if pa else 'av'} kravet på fyra ögon (två personer vid egen maskning)?",
        }

    if nyckel == "lagwiki_intervall":
        val = varde.upper()
        if val not in lagkallor.INTERVALL:
            return {"fel": f"Välj ett av intervallen: {', '.join(lagkallor.INTERVALL)}."}, None
        return {"vantar_pa_svar": True}, {
            "action": "/api/lagwiki/intervall",
            "falt": {"intervall": val},
            "fraga": f"Vill du ändra hur ofta lagwikin kontrolleras till ”{lagkallor.INTERVALL[val]}”?",
        }

    if nyckel in _EPOST_ICKE_HEMLIGA:
        from .api import _epost_fel

        val = varde
        if nyckel == "imap_pa":
            pa = _pa_av(val)
            if pa is None:
                return {"fel": "Ange på eller av för IMAP-inläsning."}, None
            val = "1" if pa else "0"
        fel = _epost_fel(nyckel, val)
        if fel:
            return {"fel": fel[0]}, None
        visat = ("på" if val == "1" else "av") if nyckel == "imap_pa" else (f"”{val}”" if val else "tomt")
        return {"vantar_pa_svar": True}, {
            "action": "/api/installningar/epost",
            "falt": {nyckel: val},
            "fraga": f"Vill du ändra e-postinställningen {nyckel} till {visat}?",
        }

    if nyckel in _SKOLREGISTER_ICKE_HEMLIGA:
        from .api import _skolregister_fel

        val = varde
        etikett = {"lamna_in": "personalingången (Lämna in)",
                   "eht_anmalan": "anmälan om elever på Personalingång"}.get(nyckel, nyckel)
        if nyckel in ("lamna_in", "eht_anmalan"):
            pa = _pa_av(val)
            if pa is None:
                return {"fel": f"Ange på (öppen) eller av (stängd) för {etikett}."}, None
            val = "pa" if pa else "av"
        fel = _skolregister_fel(nyckel, val)
        if fel:
            return {"fel": fel[0]}, None
        visat = ("öppen" if val == "pa" else "stängd") if nyckel in ("lamna_in", "eht_anmalan") else (f"”{val}”" if val else "tomt")
        return {"vantar_pa_svar": True}, {
            "action": "/api/installningar/skolregister",
            "falt": {nyckel: val},
            "fraga": f"Vill du ändra {etikett} till {visat}?",
        }

    # Övriga går till /api/installningar/uppgifter
    if nyckel in ("portal", "auto_godkann"):
        pa = _pa_av(varde)
        if pa is None:
            return {"fel": "Ange på eller av."}, None
        val = "pa" if pa else "av"
        etikett = "det öppna diariet för allmänheten" if nyckel == "portal" else "automatiskt godkännande av AI-förslag"
        return {"vantar_pa_svar": True}, {
            "action": "/api/installningar/uppgifter",
            "falt": {nyckel: val},
            "fraga": f"Vill du slå {'på' if pa else 'av'} {etikett}?",
        }

    if nyckel == "sekretess_tid":
        v = _vik(varde)
        val = "direkt" if v in ("direkt", "omedelbart", "genast") else ("arbetstid" if "arbetstid" in v or v == "natt" else "")
        if not val:
            return {"fel": "Välj 'direkt' (vid intaget) eller 'arbetstid' (bara under AI-stödets arbetstid)."}, None
        beskr = "direkt vid intaget" if val == "direkt" else "bara under AI-stödets arbetstid"
        return {"vantar_pa_svar": True}, {
            "action": "/api/installningar/uppgifter",
            "falt": {"sekretess_tid": val},
            "fraga": f"Vill du ändra när AI-stödet prövar sekretess till {beskr}?",
        }

    if nyckel == "kammarratt":
        val = " ".join(varde.split())
        if val and val not in service.KAMMARRATTER:
            traff = [k for k in service.KAMMARRATTER if _vik(val) in _vik(k)]
            if len(traff) == 1:
                val = traff[0]
            else:
                return {"fel": "Välj en av Sveriges fyra kammarrätter: " + ", ".join(service.KAMMARRATTER) + "."}, None
        visat = val or "standard (Kammarrätten i Stockholm)"
        return {"vantar_pa_svar": True}, {
            "action": "/api/installningar/uppgifter",
            "falt": {"kammarratt": val},
            "fraga": f"Vill du ändra kammarrätt för överklaganden till {visat}?",
        }

    if nyckel in ("mal_utan_sekretess_dagar", "mal_med_sekretess_dagar"):
        if varde and not (re.fullmatch(r"[0-9]{1,2}", varde) and int(varde) <= 30):
            return {"fel": "Skriv ett antal arbetsdagar mellan 0 och 30 (0 = samma arbetsdag, tomt = standard)."}, None
        val = str(int(varde)) if varde else ""
        etikett = "tidsmålet för begäran utan sekretess" if nyckel == "mal_utan_sekretess_dagar" else "tidsmålet för begäran med sekretess"
        visat = f"{val} arbetsdagar" if val else "standardvärdet"
        return {"vantar_pa_svar": True}, {
            "action": "/api/installningar/uppgifter",
            "falt": {nyckel: val},
            "fraga": f"Vill du ändra {etikett} till {visat}?",
        }

    if nyckel in ("ai_arbetstid_fran", "ai_arbetstid_till"):
        if varde and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", varde):
            return {"fel": "Skriv tiden som TT:MM, till exempel 22:00 (eller tomt för standard)."}, None
        etikett = "AI-stödets arbetstid (från)" if nyckel == "ai_arbetstid_fran" else "AI-stödets arbetstid (till)"
        return {"vantar_pa_svar": True}, {
            "action": "/api/installningar/uppgifter",
            "falt": {nyckel: varde},
            "fraga": f"Vill du ändra {etikett} till {varde or 'standard'}?",
        }

    if nyckel == "swish_nummer":
        if not re.fullmatch(r"[0-9 \-]{0,20}", varde):
            return {"fel": "Swishnumret får bara ha siffror, mellanslag och bindestreck, t.ex. 123 456 78 90."}, None
        return {"vantar_pa_svar": True}, {
            "action": "/api/installningar/uppgifter",
            "falt": {"swish_nummer": varde},
            "fraga": f"Vill du ändra Swish-nummer till {varde or 'tomt'}?",
        }

    if nyckel.startswith("avgift_"):
        val = varde.replace(",", ".")
        if val:
            try:
                if (int(val) if nyckel == "avgift_fri_sidor" else float(val)) < 0:
                    raise ValueError
            except ValueError:
                return {
                    "fel": "Antal fria sidor ska vara ett heltal (t.ex. 9)."
                    if nyckel == "avgift_fri_sidor"
                    else "Avgiften ska vara ett tal (t.ex. 2 eller 50)."
                }, None
        etiketter = {
            "avgift_kopia_kr_per_sida": "pris per sida (kr)",
            "avgift_fri_sidor": "antal kostnadsfria sidor",
            "avgift_grund_kr": "grundavgift (kr)",
        }
        return {"vantar_pa_svar": True}, {
            "action": "/api/installningar/uppgifter",
            "falt": {nyckel: val},
            "fraga": f"Vill du ändra {etiketter[nyckel]} till {val or 'tomt'}?",
        }

    # Huvudmans uppgifter (UPPGIFTER)
    if nyckel in ("huvudman_dso_epost", "huvudman_epost") and varde:
        if " " in varde or varde.count("@") != 1 or "." not in varde.split("@")[1]:
            return {"fel": "E-postadressen ser inte rätt ut."}, None
    etikett = uppgifter[nyckel]
    return {"vantar_pa_svar": True}, {
        "action": "/api/installningar/uppgifter",
        "falt": {nyckel: varde},
        "fraga": f"Vill du ändra {etikett.lower()} till {f'”{varde}”' if varde else 'tomt'}?",
    }


# --- CI3: Exakt gränssnitts- och sidkarta (server-side från faktiska mallar) ----------

_SIDKARTA = {
    "/": {
        "rubrik": "Idag",
        "delar": [
            "Väntar på dig (dina aktuella uppgifter i ordningen Ta emot, Samla handlingar, Pröva och besluta, Skicka; för revisor visas i stället Regelefterlevnad och tillsyn #revisor-tillsyn)",
            "Allt som pågår (öppna begäranden, ärenden, inlämningar, tjänstebegäranden och kalendarium)",
            "Att granska (ogranskade handlingar med massåtgärder för registrator)",
            "Sedan sist (kort överblick över vad kollegor gjort)",
            "Checklistan Dag 1 (för registrator/systemadmin tills den döljs)",
        ],
    },
    "/mitt-konto": {
        "rubrik": "Mitt konto",
        "delar": [
            "Rundturen (knapp Visa rundturen igen; för registrator även visa checklistan Dag 1 igen)",
            "Semesterläge och ställföreträdare (#franvaro, ej för revisor eller huvudman)",
            "E-post när något väntar (#notiser: nya saker, daglig påminnelse, veckosammanfattning, vilka sorter; ej för revisor)",
            "Utseende (#utseende: välj eget tema bland 16 utvalda teman eller fäll ut Fler teman för alla 46 teman, eller följ systemtemat; alla 46 teman går också att byta direkt via chatten)",
            "Lösenord (#losenord: skapa nytt sexords-lösenord)",
            "Inloggningar (#inloggningar: logga ut på alla enheter)",
        ],
    },
    "/installningar": {
        "rubrik": "Inställningar",
        "grupper": [
            "1. Skola och kontakt: Huvudman, Kammarrätt (#kammarratt)",
            "2. Användare och beslutsrätt: Användare (#anvandare-sektion, inkl. semesterläge för andra för systemadmin), Vem får besluta? (#vem-far-besluta)",
            "3. E-post och vägar in: Vägar in (#kallor), E-post (#epost), Inlämningsmappar (#inlamningsmappar)",
            "4. Begäran, styrdokument och elevhälsa: Tidsmål (#tidsmal), Avgifter (#avgifter), Styrdokument (/installningar/styrdokument), Informationshanteringsplan (/installningar/ihp), Öppet diarium (#oppet-diarium), Anmälningar till huvudman (#huvudman-anmalan), Skolregister (#skolregister: Google-synk, CSV/Excel-import utan Google och manuell hantering)",
            "5. Säkerhetskopia, diariemapp och övningsläge: Säkerhetskopia (/sakerhetskopia, bara systemadmin), Diariemapp på filserver (#diariemapp: läge Av/På/Manuellt, filserver, Testa anslutningen, Uppdatera nu, Full kontroll nu och vaktens status; registratorn ser bara läget), Övningsläge före 2027 (#ovningslage, bara systemadmin)",
            "Avancerat (#grupp-avancerat, hopfälld längst ned): Utseende (#utseende – namn, logotyp och systemtema, bara systemadmin), Godkänna automatiskt (#auto-godkann), AI-stödets arbetstid (#ai-arbetstid), AI-stödets träffsäkerhet (#ai-traffsakerhet), AI-assistentens namn (#ai-namn, bara systemadmin), Lagwikin (/installningar/lagwiki)",
        ],
    },
    "/skapa": {
        "rubrik": "Skapa",
        "delar": [
            "Ladda upp filer (inkommen/upprättad handling) eller Skanna med kamera direkt i webbläsaren (sparas inte i telefonens bildbibliotek)",
            "Skriv tjänsteanteckning (2-stegs AI-formulär med elevsök, 6 basuppgifter och saklig formulering)",
            "Registrera begäran (telefon, besök, brev eller mejl — TF allmän handling eller GDPR registerutdrag)",
            "Skapa ärende (vanligt ärende, GDPR-radering, tillsyn, PU-incident, klagomål m.m.)",
        ],
    },
    "/sok": {
        "rubrik": "Sök",
        "delar": [
            "Sökfält med fritextsökning (inkl. filtext, OCH/ELLER/+/-) och filter (datum, riktning, granskning, sekretess, ärende, process, taggar)",
            "Träfflista med handlingar, massåtgärder (för registrator) och export till CSV",
        ],
    },
    "/bladdra": {
        "rubrik": "Bläddra",
        "delar": ["Trädvy över de 9 KlaSSa-processerna (IHP), år, ärenden och handlingar"],
    },
    "/statistik": {
        "rubrik": "Statistik",
        "delar": ["Nyckeltal, tidsserier, svarstider och export (Excel, CSV, PDF, PowerPoint, JSON, SVG, PNG)"],
    },
    "/gallring": {
        "rubrik": "Gallring",
        "delar": [
            "Handlingar redo för gallring (gallringsbeslut kräver styrelsens delegation)",
            "Hålls kvar av gallringsstopp eller pågående ärende (#stoppade-gallring: handlingar vars bevarandetid har gått ut men som har manuella gallringsstopp samt automatiska hinder vid öppen begäran, överklagande, öppet tillsynsärende eller GDPR art. 18)",
            "Gallringsjournal och historik över verkställda gallringar",
        ],
    },
    "/kalendarium": {
        "rubrik": "Kalendarium",
        "delar": [
            "Kommande års- och lagpåminnelser (styrdokument, gallring, årsredovisning, villkorlig PUB-påminnelse, DPIA-status)",
            "Samråd med kommunens arkivmyndighet inför 2029 (#arkivmyndighet med 1-klicks klarmarkering/ångra)",
            "Lägg till egna händelser och exportera kalenderfil (.ics)",
        ],
    },
    "/inlamningar": {
        "rubrik": "Inlämningar från personal",
        "delar": ["Inskickade handlingar från Personalingången som väntar på registratorns beslut (diarieför eller avvisa)"],
    },
    "/tjanst": {
        "rubrik": "Tjänstebegäranden",
        "delar": ["Begäranden från personal om uppgifter för sitt arbete i skolan (prövning och 7-dagars läsvy i Personalingången)"],
    },
    "/tjanst/{id}": {
        "rubrik": "Tjänstebegäran",
        "delar": ["Detaljer om personalens begäran, kopplade handlingar, godkännande/avslag och 7-dagars åtkomst"],
    },
    "/handlingar/{id}": {
        "rubrik": "Handling",
        "delar": [
            "Förhandsvisning av dokumentet/sidbilder (alla öppningar loggas i åtkomstloggen)",
            "Metadata: beskrivning, datum, riktning, avsändare/mottagare, upprättad av, process & Typ av handling (IHP), taggar, allmän status och sekretessmarkering/Dölj i diariet",
            "Pröva om (AI-omprövning som behåller befintlig sekretessmarkering), rättelseförslag och godkännande",
            "Fliken Gallringsstopp (manuellt legal hold och GDPR art. 18 begränsning) samt Loggen för handlingen (#handlingslogg)",
        ],
    },
    "/arenden/{id}": {
        "rubrik": "Ärende",
        "delar": [
            "Ärendets uppgifter, ansvarig, tidsmål och kopplade handlingar (även koppla handling här)",
            "Uppgifter i ärendet (tilldelas användare eller personal i skolregistret), beslut och avslut",
            "Panelen Gallringsstopp (manuellt legal hold på hela ärendet; automatiskt på TILLSYN) samt 1-klicks standardsvar för GDPR_RADERING",
        ],
    },
    "/begaran/{id}": {
        "rubrik": "Begäran",
        "delar": [
            "Steg 1–4 (Ta emot, Samla handlingar, Pröva och besluta, Skicka), kommentarer och tilldelning",
            "Sök och koppla handlingar, intygande av sökning, myndighetsuppgifter (vid myndighetsbegäran) och GDPR-förlängning (2 mån)",
            "Leverans, hämtlänk, avgift/betalning och överklagande (TF-beslut till kammarrätt; GDPR registerutdrag överklagas ej till kammarrätt)",
        ],
    },
    "/beslut/{id}": {
        "rubrik": "Beslut i begäran",
        "delar": [
            "Prövning av varje handling (lämna ut, delvis maskning, avslag) med maskningsverktyg och Byt lagrum per enskild ruta",
            "Hopfälld del Utlämnande med förbehåll (10 kap. 14 § OSL, kräver delegation, namngiven mottagare och 3 kontrollrutor)",
            "Skolans överväganden (valfritt AI-utkast) och Fatta beslut (beslutsfattaren blir klar med sin del, registratorn sköter steg 4 Skicka)",
        ],
    },
    "/ihp": {
        "rubrik": "Informationshanteringsplan (IHP)",
        "delar": ["Alla 9 KlaSSa-processer (1.1, 1.2, 2.1, 3.1, 3.2, 3.3, 3.4, 3.5, 9.9) och 88 handlingstyper med bevarande- och gallringstider"],
    },
    "/installningar/ihp": {
        "rubrik": "Hantera informationshanteringsplanen",
        "delar": ["Lägg till, ändra eller dölj egna handlingstyper och bevarandetider per KlaSSa-process"],
    },
    "/styrdokument": {
        "rubrik": "Styrdokument",
        "delar": ["Skolans antagna styrdokument, rutiner, status/giltighet och nedladdning av Styrelsepaket (ZIP)"],
    },
    "/styrdokument/{slug}": {
        "rubrik": "Styrdokument",
        "delar": ["Innehåll, beslutsdatum, giltighet och nedladdning av det valda styrdokumentet"],
    },
    "/installningar/styrdokument": {
        "rubrik": "Styrdokument",
        "delar": ["Läget (Saknas, Väntar på underskrift, Dags att se över, Gäller) med en rad per dokument; ett utcheckat dokument visar vem som har det och till när",
                  "Ladda ner styrelsepaket (ZIP)",
                  "Underskrift i diariet (#underskrifter-installning, bara systemadmin): hur många av styrelsens konton som skriver under",
                  "Den öppna sidan och filservern (#publicering). Styrelsen (huvudman) når sidan från sin Idag"],
    },
    # Styrelsens rum (docs/plan/2026-12-14_styrelsens_rum.md): ett dokuments sida, redigeringssidan och versionerna.
    "/installningar/styrdokument/{nyckel}": {
        "rubrik": "Ett styrdokument",
        "delar": ["Läget (#lage): gäller, underskrivet i diariet, sammanträde och paragraf i protokollet",
                  "Klar för beslut (#beslut): underskrifterna (till exempel 1 av 2), Skriv under med sammanträdets datum och paragraf (bara styrelsen), Öppna igen, och Skriva under på papper eller med BankID i stället",
                  "Texten (#text): låset (#las) med Checka ut och redigera, Be om att få dokumentet (mejl till den som har det) och Tvinga fram frisläppning (bara systemadmin); den senaste versionen, Alla versioner, och knappen Klar för beslut",
                  "Kommentarer (#kommentarer): tråden, Markera som klar och Ny kommentar (styrelsen och registratorn)",
                  "Har ni redan ett underskrivet dokument? (#fardigt)"],
    },
    "/installningar/styrdokument/{nyckel}/redigera": {
        "rubrik": "Redigera ett styrdokument",
        "delar": ["Låset (#las-puls): förlängs medan sidan är öppen, som längst 8 timmar; säger till om någon ber om dokumentet eller om låset är släppt",
                  "Redigeraren, raden Vad ändrade du?, Checka in och Släpp utan att spara",
                  "Ladda upp en ny version från en fil (#ladda-upp-version: DOCX, ODT, PDF, MD eller TXT)"],
    },
    "/installningar/styrdokument/{nyckel}/versioner": {
        "rubrik": "Versioner",
        "delar": ["Varje version, nyast först: nummer, vem, när, raden om ändringen, filen om den laddades upp, och skillnaden mot den förra"],
    },
    "/huvudman/tillsyn": {
        "rubrik": "Regelefterlevnad och tillsyn",
        "delar": ["Läget i siffror (#tillsyn, samma som revisorns översikt)", "Årsrapport (#arsrapport: välj år och ladda ner PDF)",
                  "Personuppgiftsincidenter (#incidenter: 72 timmar och om IMY fick en anmälan, utan rubriker)"],
    },
    "/huvudman/protokoll": {
        "rubrik": "Styrelsens protokoll",
        "delar": ["Ladda upp ett protokoll (#ladda-upp-protokoll)", "Protokollen (#protokollen) med besluten om styrdokument och Koppla ett beslut"],
    },
    "/installningar/lagwiki": {
        "rubrik": "Lagwiki-inställningar",
        "delar": ["Intervall för automatisk kontroll mot riksdagens lagtexter och manuell kontroll"],
    },
    "/plan-mot-krankande-behandling": {
        "rubrik": "Plan mot kränkande behandling",
        "delar": ["Rektorns årliga plan mot kränkande behandling (6 kap. 8 § skollagen), utkast och fastställande"],
    },
    "/hamtlankar": {
        "rubrik": "Hämtlänkar",
        "delar": ["Aktiva och utgångna hämtlänkar för säkra utlämnanden (förläng tid/hämtningar eller spärra)"],
    },
    "/sedan-sist": {
        "rubrik": "Sedan sist",
        "delar": ["Kronologisk översikt över nyligen registrerade handlingar, beslut och ändringar"],
    },
    "/elevarenden": {
        "rubrik": "Elevärenden (översikt)",
        "delar": ["Översikt över elevärenden (metadata utan känsligt innehåll för revisor/huvudman)"],
    },
    "/diariemapp": {
        "rubrik": "Diariemappen på filservern",
        "delar": [
            "Läge (Av, På eller Manuellt), senast uppdaterad, antal ärenden, handlingar och filer, senaste kontroll och vakten på filservern",
            "Knapparna Uppdatera nu och Full kontroll nu (bara systemadmin)",
            "Att se över: filer i mappen som Autodiarium inte har skrivit, som har ändrats för hand eller som förts in för hand",
        ],
    },
    "/diariemapp/inlasning": {
        "rubrik": "Läs in handlingar som förts in för hand",
        "delar": [
            "Raderna med M-nummer i Manuell diarieförteckning.xlsx, filen som hittades och problem",
            "Knappen Läs in (bara systemadmin): varje rad blir en ny handling som registratorn granskar på Idag",
        ],
    },
    "/sakerhetskopia": {
        "rubrik": "Säkerhetskopia",
        "delar": [
            "Läget för nattlig säkerhetskopia, provläsning och molnkopia (rclone + PGP)",
            "Starta kopia, provläsning, molntest eller rensning (bara systemadmin)",
            "2029 / Export (hopfälld): periodutdrag, full export, E-ARK-arkivpaket och återställning",
        ],
    },
    "/granskning": {
        "rubrik": "Granskning",
        "delar": [
            "Revisorns slumpade stickprovsgranskning (automatiskt slumpat seed, makulerade handlingar undantas)",
            "Förhandsgranskning av metadata/handlingslogg (#handlingslogg) och CSV-export av stickprov",
        ],
    },
    "/logg/verifiera": {
        "rubrik": "Verifiera loggen",
        "delar": ["Kontroll av revisionsloggens kryptografiska hashkedja (inkl. fullständig READ-åtkomstloggning)"],
    },
    "/sa-arbetar-vi": {
        "rubrik": "Så arbetar vi",
        "delar": ["Översikt över skolans tre arbetsflöden (handling, begäran, ärende) och alla sex roller"],
    },
    "/eht": {
        "rubrik": "Elevärenden",
        "delar": [
            "Dina uppgifter och ärenden utan ansvarig (samt påminnelse om Plan mot kränkande behandling för rektor)",
            "Lista och filter över öppna och avslutade elevärenden (kränkning, frånvaro, elevhälsa)",
            "Skapa nytt elevärende, anmälan till huvudman och underrättelse till hemkommun vid frånvaro (7 kap. 22 §)",
        ],
    },
    "/eht/arenden/{id}": {
        "rubrik": "Elevärende",
        "delar": [
            "Deltagare (elever, personal, vårdnadshavare), uppgifter och stegformulär",
            "Anteckningar (2-stegs AI-tjänsteanteckning med 6 basuppgifter), filuppladdning/kameraskanning och komplettering från anmälare",
            "Anmälan till huvudman, hemkommun-underrättelse (7 kap. 22 §) och avslut",
        ],
    },
    "/eht/arenden/{id}/anonym-kopia": {
        "rubrik": "Anonym kopia av elevärende",
        "delar": [
            "Avidentifierad sammanfattning (alias i stället för namn) som huvudmannen och revisorn får läsa efter godkännande",
            "Granskning och godkännande av den anonyma kopian",
        ],
    },
    "/eht/sok": {
        "rubrik": "Sök i EHT",
        "delar": ["Sök i elevärenden, handlingar och skolregistret (elever, personal, vårdnadshavare)"],
    },
    "/eht/personer/{id}": {
        "rubrik": "Elevkort / personalkort",
        "delar": ["Klass/enhet, mentorer, vårdnadshavare med kontaktuppgifter och kopplade elevärenden (läsning loggas)"],
    },
    "/eht/statistik": {
        "rubrik": "Statistik i EHT",
        "delar": ["Antal elevärenden, ledtider och lagsteg i tid per period (bara aggregerade tal)"],
    },
    "/wiki": {
        "rubrik": "Lagwiki",
        "delar": ["Uppslagsverk för offentlighet, sekretess (OSL), skollagen, GDPR och arkivregler"],
    },
    "/hjalp": {
        "rubrik": "Hjälp",
        "delar": ["Handböcker per roll, externa guider, rutiner, styrande dokument, rundtur och Så arbetar vi"],
    },
}


_SIDA_MONSTER = (
    (re.compile(r"^/handlingar/\d+(?:/oppet-kopia(?:/\d+)?)?$"), "/handlingar/{id}"),
    (re.compile(r"^/arenden/\d+$"), "/arenden/{id}"),
    (re.compile(r"^/begaran/\d+(?:/overklaga)?$"), "/begaran/{id}"),
    (re.compile(r"^/beslut/\d+$"), "/beslut/{id}"),
    (re.compile(r"^/tjanst/\d+$"), "/tjanst/{id}"),
    (re.compile(r"^/styrdokument/[a-z0-9_]+$"), "/styrdokument/{slug}"),
    (re.compile(r"^/installningar/styrdokument/[a-z0-9_]+$"), "/installningar/styrdokument/{nyckel}"),
    (re.compile(r"^/installningar/styrdokument/[a-z0-9_]+/redigera$"), "/installningar/styrdokument/{nyckel}/redigera"),
    (re.compile(r"^/installningar/styrdokument/[a-z0-9_]+/versioner$"), "/installningar/styrdokument/{nyckel}/versioner"),
    (re.compile(r"^/elevarenden/\d+$"), "/elevarenden"),
    (re.compile(r"^/eht/arenden/\d+/anonym-kopia$"), "/eht/arenden/{id}/anonym-kopia"),
    (re.compile(r"^/eht/arenden/\d+(?:/uppgifter/\d+)?$"), "/eht/arenden/{id}"),
    (re.compile(r"^/eht/personer/\d+$"), "/eht/personer/{id}"),
)


def sida_layout(sida, user=None):
    """Returnera faktisk struktur (rubrik och sektioner) för en sida, eller None."""
    if not isinstance(sida, str):
        return None
    orig_path = urlsplit(sida).path.rstrip("/") or "/"
    path = orig_path
    if path.startswith("/wiki/"):
        path = "/wiki"
    elif path.startswith("/hjalp/"):
        path = "/hjalp"
    else:
        for pat, nyckel in _SIDA_MONSTER:
            if pat.fullmatch(path):
                path = nyckel
                break
    info = _SIDKARTA.get(path)
    if not info:
        return None
    roll = (user or {}).get("roll")
    if (orig_path == "/installningar" or orig_path.startswith("/installningar/")) and roll != "ADMIN" and not (
            roll == "HUVUDMAN" and orig_path.startswith("/installningar/styrdokument")):  # styrelsens rum
        return None
    if orig_path == "/sakerhetskopia" and not (user or {}).get("sysadmin"):
        return None
    return {"sida": orig_path, **info}


def granssnitt_karta(user, sida=None):
    """Faktisk karta över toppmenyn, ikoner och aktuell sidas uppbyggnad för användarens roll.

    Viktigt: för rollen EHT får ordet 'Diariet' aldrig förekomma (skyddar EHT-isoleringen).
    """
    roll = user.get("roll")
    sysadmin = bool(user.get("sysadmin"))

    if roll == "EHT":
        meny = "Elevärenden (/eht), Sök (/eht/sok), Statistik (/eht/statistik)"
    elif roll == "BESLUTSFATTARE":
        meny = "Idag (/), EHT (/eht), Skapa (/skapa), Sök (/sok), Bläddra (/bladdra), Statistik (/statistik)"
    elif roll == "REVISOR":
        meny = "Idag (/), Sök (/sok, där Bläddra finns som flik), Granskning (/granskning), Elevärenden (/elevarenden), Statistik (/statistik)"
    else:
        meny = "Idag (/), Skapa (/skapa), Sök (/sok), Bläddra (/bladdra), Statistik (/statistik)"

    ikoner = [
        "bok med paragraftecken § = Lagwiki (/wiki)",
        "frågetecken ? i en cirkel = Hjälp (/hjalp)",
    ]
    if roll == "ADMIN":
        ikoner.append("tre horisontella reglage (sliders) = Inställningar (/installningar) – aldrig ett kugghjul")
    ikoner.append("dörr med pil utåt = Logga ut (/loggut)")

    if sysadmin:
        konto = (
            "Längst upp till höger finns ditt namn med initialer och en liten nedåtpil. "
            "Klick på namnet öppnar en meny med Mitt konto (/mitt-konto), Visa rundturen igen och Visa som."
        )
    else:
        konto = (
            "Längst upp till höger finns ditt namn med initialer. Det är en direktlänk till Mitt konto (/mitt-konto), "
            "där Utseende/tema, e-postnotiser, semesterläge, lösenord och inloggningar finns."
        )

    rader = [
        "## Så ser gränssnittet ut (faktisk sidkarta – gissa aldrig ikoner eller menyer)",
        f"- **Huvudmeny längst upp:** {meny}.",
        "- **Ikonrad uppe till höger (från vänster till höger):** " + "; ".join(ikoner) + ".",
        f"- **Mitt konto:** {konto}",
        "- **Viktigt om utseende/teman:** Det finns ingen temaväljare i någon sidfot och ingen kugghjulsikon. "
        "Temaväljaren på /mitt-konto#utseende visar 16 utvalda teman direkt (ljusa, mörka, natur, skola, årstider, "
        "rymd/teknik m.m., bl.a. Fjällvidd, Morgon i skärgården, Skolan, Sommaräng, Granskog, Kanel, Norrsken, Midnatt, "
        "Körsbärsblom, Djur i skogen, Djuphavet, Vinterstuga, Jul, Galax, Tron och Dalahäst) samt en utfällbar del "
        "**Fler teman** direkt under med resten av systemets totalt 46 teman. Alla 46 teman kan också väljas direkt "
        "här i chatten via `las_installningar` och `andra_installning` (`konto_tema`).",
        "- **Fråga AI-panelen (nere till höger):** Har låsknapp (håller panelen öppen över sidbyten och stänger inte "
        "automatiskt efter svar), i-knapp (kort info om integritet/samtal) och ?-knapp (Hjälp med den här sidan, fast "
        "text utan AI). Panelen öppnas automatiskt när AI:n arbetar med ett dokument eller utkast och stängs först en "
        "stund efter att arbetet är klart (om den inte var öppen innan eller är låst).",
    ]
    if roll == "ADMIN":
        rader.append(
            "- **Inställningar (/installningar):** Har 5 grupper (1. Skola och kontakt, 2. Användare och beslutsrätt, "
            "3. E-post och vägar in, 4. Begäran/styrdokument/elevhälsa, 5. Säkerhetskopia, diariemapp och övningsläge) samt en "
            "hopfälld del **Avancerat** längst ned med Utseende (namn, logotyp, systemtema för systemadmin), "
            "Godkänna automatiskt, AI-stödets arbetstid, AI-stödets träffsäkerhet, AI-assistentens namn och Lagwikin."
        )

    layout = sida_layout(sida, user) if sida else None
    if layout:
        delar = layout.get("grupper") or layout.get("delar") or []
        rader.append(f"- **Aktuell sidas delar ({layout['rubrik']}, {layout['sida']}):** " + " | ".join(delar) + ".")

    return "\n".join(rader)
