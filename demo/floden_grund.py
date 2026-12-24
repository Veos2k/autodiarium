"""Skolregistret, delegationen, styrdokumenten, kalendariet, historiken och det som kom i dag."""
import json
import re
from datetime import datetime, timedelta

import dokument as dok
from handlingar import GAMLA, HISTORIK, INKORG
from motor import NU, SE, datum, om, steg
from skolan import INSTALLNINGAR, REGISTRATOR, SKYDD, SKOLA, elever_csv, personal_csv


@steg(74, "08:00")
def skolregistret(d):
    d.som("Rita")
    for namn, data in (("personal.csv", personal_csv()), ("skolan.csv", elever_csv(False)), ("forskolan.csv", elever_csv(True))):
        d.post("/api/installningar/skolregister/importera", filer={"fil": (namn, data, "text/csv")})
    d.som("Eva").post(f"/api/eht/personer/{d.person(SKYDD)}/skydd", {"skydd": "1"})


@steg(73, "09:00")
def delegation(d):
    from diarium import delegation as dg
    d.som("Rita").post("/api/delegation", {"person_ids": [str(d.konto("Bo")["id"])], "galler_fran": om(0)})
    did = d.rad("SELECT MAX(id) FROM delegation")
    skannat = dok.med_skannad_underskrift(dg.utkast_pdf(d.conn, did))
    d.post(f"/api/delegation/{did}/underskriven", {"bekraftar": "1"}, {"file": ("delegationsbeslut.pdf", skannat, "application/pdf")})


FYLL = {"dataskyddsombud": "Dataskyddsbyrån Norr, dso@asmyran.example", "organisationsnummer": INSTALLNINGAR["huvudman_orgnr"],
        "adress": "Smedjevägen 8, 199 41 Åsmyra", "kontakt_epost": REGISTRATOR, "telefon": INSTALLNINGAR["huvudman_telefon"],
        "ordforande": "Hugo Huvudman", "leverantor": "Larmtorp Data AB", "rektor": "Bo Beslutsfattare",
        "ai_modell": "Lokal språkmodell på skolans server (ingen molntjänst)", "beslutsfattare_namn": "Bo Beslutsfattare",
        "ersattare_namn": "Hugo Huvudman", "registrator_namn": "Rita Registrator", "delegationsbeslut_ref": "styrelsens delegationsbeslut (se diariet)",
        "mal_med": "3", "mal_utan": "1", "kommun": "Åsmyra kommun", "gallringsbeslut_kommun": "Åsmyra kommuns dokumenthanteringsplan för utbildning",
        "dso_yttrande": "Dataskyddsombudet har inga invändningar om åtgärderna genomförs.", "ort": "Åsmyra",
        "nodvandighet": "Diariet behövs för att skolan ska kunna registrera och lämna ut allmänna handlingar.",
        "slutsats": "Riskerna är låga efter åtgärderna. Behandlingen kan börja."}


def _fyll(text):
    for k, v in FYLL.items():
        text = text.replace("{{" + k + "}}", v)
    text = re.sub(r"\{\{risk\d_sannolikhet\}\}", "Låg", text)
    return re.sub(r"\{\{([a-z_0-9]+)\}\}", lambda m: "enligt skolans rutin", text)


def _styrdokument(d, nyckel, underskrivet=True):
    from diarium import ihp, styrdokument as sd
    rita = d.konto("Rita")
    if nyckel == "ihp":
        u = ihp.utkast(d.conn, user=rita)
        plan = ihp._komplettera(json.loads(u["plan_json"]))
        plan["uppgifter"] = {k: v or FYLL.get(k, "enligt skolans rutin") for k, v in plan["uppgifter"].items()}
        ihp.spara_utkast(d.conn, plan, rita)
        u = ihp.utkast(d.conn, user=rita)
        sid = sd.skapa_utkast(d.conn, "ihp", _fyll(ihp.som_markdown(plan, u)), rita, ref_id=u["id"])
    else:
        sid = sd.skapa_utkast(d.conn, nyckel, _fyll(sd.mall_text(d.conn, nyckel)), rita)
    utkast = sd.pdf(d.conn, sid)
    if underskrivet:
        sd.registrera(d.conn, d.store, sid, dok.med_skannad_underskrift(utkast), f"{nyckel}_underskriven.pdf", "application/pdf", rita, bekraftar=True)
    return sid


for _n, _dagar in (("ihp", 72), ("plan_krankande", 71), ("rutin_begaran", 70), ("beslut_avgifter", 69), ("delegationsordning", 68),
                   ("policy_dataskydd", 67), ("incidentrutin", 66), ("registerforteckning", 65)):
    steg(_dagar, "10:00")(lambda d, n=_n: _styrdokument(d, n))


@steg(5, "15:00")
def styrdokument_att_skriva_under(d):
    """Väntar på styrelsen: ett dokument helt utan underskrift, och ett där Hugo har skrivit under men inte Lena."""
    _styrdokument(d, "beslut_gallring", underskrivet=False)
    _styrdokument(d, "konsekvensbedomning", underskrivet=False)


@steg(3, "11:00")
def styrdokument_utcheckat(d):
    d.som("Hugo").post("/api/styrdokument/plan_krankande/kommentar", {"text": "Ska vi skriva in att en vuxen alltid finns i omklädningsrummen?"})
    d.som("Rita").post("/api/styrdokument/plan_krankande/checka-ut")


@steg(60, "13:00")
def kalendariet(d):
    d.som("Rita")
    for titel, dagar, upprepa, paminn, text in (
            ("Avtalet om skolmåltider: ta in nya offerter", 40, "12", "60", "Uppsägningstiden är sex månader."),
            ("Brandövning hus A och B", 14, "12", "7", "Vaktmästaren bokar tiden med räddningstjänsten."),
            ("Hyresavtalet Smedjevägen 8: säga upp eller förlänga", 200, "36", "180", "Styrelsen beslutar.")):
        d.post("/api/kalendarium", {"titel": titel, "datum": (NU.date() + timedelta(days=dagar)).isoformat(), "upprepa": upprepa, "paminn": paminn, "beskrivning": text})


# --- Historiken: varje handling kommer in, klassas av AI-stödet och godkänns av registratorn samma dag -------------------
def _kom_in(d, h):
    from diarium.intake import ingest
    nar = datetime.now(SE).replace(microsecond=0)
    text = datum(h["text"], nar.date())
    if h["sort"] == "MEJL":
        filer = [(namn, gor(datum(t, nar.date()))) for namn, gor, t in h["filer"]]
        data, namn, mime, kanal = dok.eml(h["fran"], h["amne"], text, nar, REGISTRATOR, filer), f"{h['nyckel']}.eml", "application/eml", "MEJL"
    elif h["sort"] in ("SKANNER", "FIL"):
        namn, gor, _ = h["filer"][0]
        data, mime, kanal = gor(text), "application/pdf", "SKANNER" if h["sort"] == "SKANNER" else "UPLOAD"
    else:
        data, namn, mime, kanal = dok.pdf(text, SKOLA, "Smedjevägen 8, 199 41 Åsmyra"), h["amne"] + ".pdf", "application/pdf", "EGEN"
    hid = ingest(d.conn, d.store, data, namn, mime, kanal=kanal, inkom=nar.isoformat())
    d.klassa(hid, h, nar)
    d.v[h["nyckel"]] = hid
    d.som("Rita").post("/api/granska", {"handling_ids": [str(hid)]})
    if not d.rad("SELECT granskad_av FROM handling WHERE id = ?", hid):  # ett larm: registratorn öppnar handlingen först
        from diarium import service as s
        s.granska(d.conn, [hid], "Rita Registrator")


for _i, _h in enumerate(HISTORIK):
    steg(_h["dagar"], f"{8 + _i % 7:02d}:{(_i * 17) % 60:02d}")(lambda d, h=_h: _kom_in(d, h))


@steg(64, "09:00")
def gamla_handlingar(d):
    """Papper från tidigare år som registrerades när diariet startade. Bevarandetiden har gått ut: dags att gallra."""
    from diarium import service as s
    from diarium.intake import ingest
    for ar, amne, proc, typ, beskr in GAMLA:
        nar = datetime.now(SE).replace(year=NU.year - ar, microsecond=0)
        hid = ingest(d.conn, d.store, dok.pdf(f"# {amne}\n\nÅsmyrans Friskola AB"), amne + ".pdf", "application/pdf", kanal="UPLOAD", inkom=nar.isoformat())
        s.klassa(d.conn, hid, "inkommen_handling", "ALLMAN", proc, "INKOMMEN", nar.isoformat(), "Äldre handling", SKOLA, beskr, [], [],
                 "Inga känsliga uppgifter.", aktor=("AI", None), handlingstyp=typ, sakerhet={"niva": "GRON", "skal": ["Tydlig handling."]})
        s.granska(d.conn, [hid], "Rita Registrator")
        d.v[amne] = hid


@steg(12, "09:30")
def gallringsstopp(d):
    """En av de gamla handlingarna får inte gallras: den behövs i en tvist."""
    d.som("Rita").post(f"/api/handlingar/{d.v['Hyresavi 2018, kvartal 4']}/gallringsstopp", {"typ": "TVIST", "skal": "Tvist med Smedjan Fastigheter om hyran för 2018."})


@steg(7, "10:15")
def rattelser_och_taggar(d):
    from diarium import service as s
    s.rattelse_foresla(d.conn, d.v["buller"], "beskrivning", "Klagomål – buller från ventilation – granne", "Brevet är ett klagomål och ber om svar.", aktor=("AI", None))
    s.rattelse_foresla(d.conn, d.v["busstider"], "process_kod", "3.1", "Handlingen gäller elevernas skolväg.", aktor=("AI", None))
    s.tagg_foresla(d.conn, "Friluftsdag", "amne", "Flera handlingar om friluftsdagar saknar ämnestagg.", handling_id=d.v["motesant"])
    s.tagg_foresla(d.conn, "Elevdatorer", "amne", "Avtalet och protokollet handlar om elevdatorer.", handling_id=d.v["itavtal"])


@steg(6, "14:20")
def makulerad_och_begransad(d):
    """Samma faktura registrerades två gånger. Och en sökande vill att hens uppgifter begränsas medan de rättas."""
    from diarium.intake import ingest
    nar = datetime.now(SE)
    el = next(h for h in HISTORIK if h["nyckel"] == "el")
    hid = ingest(d.conn, d.store, dok.skanna(el["filer"][0][1](datum(el["filer"][0][2], nar.date()))), "skanning_0498.pdf", "application/pdf", kanal="SKANNER", inkom=nar.isoformat())
    d.klassa(hid, {**el, "sort": "SKANNER"}, nar)
    d.som("Rita").post(f"/api/handlingar/{hid}/makulera", {"skal": "DUBBEL", "text": "Samma faktura kom både med e-post och på papper.", "ersatt_av": str(d.v["el"])})
    d.post(f"/api/handlingar/{d.v['larare2']}/begransa", {"skal": "Den sökande säger att uppgiften om examen är fel. Begränsas medan det utreds."})


# --- I dag: ingen har rört handlingarna. AI-stödet i demon läser dem när den startar. -----------------------------------
@steg(0, "23:59")
def inkorgen(d):
    from diarium.intake import ingest
    for minuter, fran, amne, text, bilagor in sorted(INKORG, key=lambda x: -x[0]):
        nar = NU - timedelta(minutes=minuter)
        if fran:
            data = dok.eml(fran, amne, text, nar, REGISTRATOR, [(n, gor()) for n, gor in bilagor])
            hid = ingest(d.conn, d.store, data, "mejl.eml", "application/eml", inkom=nar.isoformat())
        else:
            hid = ingest(d.conn, d.store, text(), amne, dok.mime(amne), kanal="SKANNER", inkom=nar.isoformat())
        d.v[amne] = hid
