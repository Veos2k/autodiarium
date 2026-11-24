"""Övningsläge före skarpt bruk 2027 och ren nollställning av övningsdata (beslut 2026-11-24).

I övningsläge (`installning.ovningslage == "pa"`) kan skolan prova diariet med datum från 2026 utan att R1-spärren
(`FORE_2027`) tvingar handlingarna till att vara icke-allmänna. När skolan ska gå skarpt 2027 nollställer
`nollstall_ovningslage()` all övningsdata i FK-ordning, behåller användare, inställningar, skolregister, kalendarium,
lagwikikällor samt fastställda styrdokument/delegationsbeslut/IHP (`status = 'GALLER'`) med deras handlingar och filer,
återställer alla skyddstriggers och nollställer hashkedjan till en ny startpost så `diarium-verifiera` går igenom.
"""
import json
import os
import re

from .db import logg, skapa_skyddstriggers

_SHA_FIL = re.compile(r"^[0-9a-f]{64}$")

_RADERA_ORDNING = (
    "huvudman_jav",
    "huvudman_steg",
    "huvudman_anmalan",
    "klagomal_fraga",
    "klagomal_handelse",
    "klagomal",
    "overklagande",
    "utlamning_lank",
    "maskning",
    "beslut",
    "begaran_kommentar",
    "begaran_handling",
    "begaran",
    "tjanstebegaran_urval",
    "tjanstebegaran_handling",
    "tjanstebegaran_ai",
    "tjanstebegaran",
    "samtal_rad",
    "samtal",
    "inlamning",
    "porten_rad",
    "porten",
    "anmal_fil",
    "anmal_utkast",
    "anmal_komplettering",
    "arende_inbjudan",
    "arende_uppgift",
    "arende_deltagare",
    "arende_lank",
    "arende_forslag",
    "arende_borttaget",
    "handling_lank",
    "handling_tagg",
    "tagg_kalla",
    "rattelse",
    "sekretess_kontroll",
    "mapp_fil",
    "notis",
    "epost_notis",
    "godkannande",
    "kalender_paminnelse",
    "huvudman_alias",
    "jobb",
    "ihp_ai",
)


def ovningslage_pa(conn):
    """Sant när installationen är i övningsläge (`ovningslage == 'pa'`)."""
    r = conn.execute("SELECT varde FROM installning WHERE nyckel = 'ovningslage'").fetchone()
    return bool(r and r[0] == "pa")


def _tabell_finns(conn, namn):
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (namn,)).fetchone())


def _gallande_handling_ids(conn):
    """Handling-ID:n som ägs av fastställda styrdokument, delegationsbeslut eller IHP och måste bevaras."""
    hids = set()
    for tabell in ("styrdokument", "delegation", "ihp_version"):
        if _tabell_finns(conn, tabell):
            for (hid,) in conn.execute(
                f"SELECT handling_id FROM {tabell} WHERE status = 'GALLER' AND handling_id IS NOT NULL"
            ).fetchall():
                hids.add(int(hid))
    return sorted(hids)


def _gallande_styrdokument_handling(conn, handling_id):
    """Sant om handlingen är ett fastställt styrdokument/delegation/IHP som får behålla status ALLMAN trots 2026-datum."""
    if not handling_id:
        return False
    for tabell in ("styrdokument", "delegation", "ihp_version"):
        if _tabell_finns(conn, tabell) and conn.execute(
            f"SELECT 1 FROM {tabell} WHERE status = 'GALLER' AND handling_id = ? LIMIT 1", (handling_id,)
        ).fetchone():
            return True
    return False


def _rensa_orfan_store(conn, store):
    """Ta bort lagrade filobjekt som inte längre refereras av någon filrad eller varumärkeslogotyp."""
    if store is None or not os.path.isdir(store.root):
        return 0
    kvar = {r[0] for r in conn.execute("SELECT sha256 FROM fil WHERE sha256 IS NOT NULL").fetchall()}
    kvar |= {
        r[0] for r in conn.execute(
            "SELECT varde FROM installning WHERE nyckel = 'varumarke_logga_sha' AND varde IS NOT NULL"
        ).fetchall()
    }
    borttagna = 0
    for dirpath, _dirnames, filenames in os.walk(store.root):
        for fn in filenames:
            if not _SHA_FIL.match(fn) or fn in kvar:
                continue
            full = os.path.join(dirpath, fn)
            try:
                os.chmod(full, 0o644)
                os.unlink(full)
                borttagna += 1
            except OSError:
                pass
    return borttagna


def nollstall_ovningslage(conn, store=None, anvandare_id=None, avsluta_ovning=False):
    """Nollställ all övningsdata när `ovningslage == 'pa'`. Returnerar sammanfattning av vad som togs bort/bevarades."""
    if not ovningslage_pa(conn):
        raise ValueError("Övningsläget är inte påslaget.")
    conn.execute("PRAGMA foreign_keys = ON")
    with conn:
        bevara = _gallande_handling_ids(conn)
        antal_fore_h = conn.execute("SELECT COUNT(*) FROM handling").fetchone()[0]
        antal_fore_a = conn.execute("SELECT COUNT(*) FROM arende").fetchone()[0]

        for tabell in _RADERA_ORDNING:
            if _tabell_finns(conn, tabell):
                conn.execute(f"DELETE FROM {tabell}")

        for tabell in ("styrdokument", "delegation", "ihp_version"):
            if _tabell_finns(conn, tabell):
                conn.execute(f"DELETE FROM {tabell} WHERE status != 'GALLER'")
        conn.execute("DELETE FROM tagg WHERE godkand = 0")

        # Fil-tabellen och audit_logg är append-only i normal drift; släpp tillfälligt triggarna i samma transaktion
        # och återskapa dem direkt efteråt.
        conn.execute("DROP TRIGGER IF EXISTS tg_fil_no_delete")
        conn.execute("DROP TRIGGER IF EXISTS tg_fil_no_update")
        conn.execute("DROP TRIGGER IF EXISTS tg_audit_no_delete")
        if bevara:
            ph = ",".join("?" * len(bevara))
            conn.execute(f"UPDATE fil SET harledd_fran = NULL WHERE handling_id IS NULL OR handling_id NOT IN ({ph})", bevara)
            conn.execute(f"DELETE FROM fil WHERE handling_id IS NULL OR handling_id NOT IN ({ph})", bevara)
            if _tabell_finns(conn, "fts_handling"):
                conn.execute(f"DELETE FROM fts_handling WHERE rowid NOT IN ({ph})", bevara)
            conn.execute(f"UPDATE handling SET arende_id = NULL WHERE id IN ({ph})", bevara)
            conn.execute(f"DELETE FROM handling WHERE id NOT IN ({ph})", bevara)
        else:
            conn.execute("UPDATE fil SET harledd_fran = NULL")
            conn.execute("DELETE FROM fil")
            if _tabell_finns(conn, "fts_handling"):
                conn.execute("DELETE FROM fts_handling")
            conn.execute("DELETE FROM handling")
        conn.execute("DELETE FROM arende")

        if avsluta_ovning:
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('ovningslage', 'av')")

        conn.execute("DELETE FROM audit_logg")
        skapa_skyddstriggers(conn)

        fk_fel = conn.execute("PRAGMA foreign_key_check").fetchall()
        if fk_fel:
            raise RuntimeError(f"FK-kontroll misslyckades efter nollställning: {len(fk_fel)} fel")

        aktor_typ = "ANVANDARE" if anvandare_id else "SYSTEM"
        logg(
            conn,
            aktor_typ,
            "NOLLSTALL",
            "system",
            0,
            efter=json.dumps(
                {
                    "ovningslage": "av" if avsluta_ovning else "pa",
                    "bevarade_handlingar": len(bevara),
                    "borttagna_handlingar": max(0, antal_fore_h - len(bevara)),
                    "borttagna_arenden": antal_fore_a,
                },
                ensure_ascii=False,
            ),
            orsak="Övningsläget nollställt inför skarpt bruk",
            aktor_id=str(anvandare_id or "diarium-init"),
        )

    rensade_filer = _rensa_orfan_store(conn, store)
    return {
        "bevarade_handlingar": len(bevara),
        "borttagna_handlingar": max(0, antal_fore_h - len(bevara)),
        "borttagna_arenden": antal_fore_a,
        "rensade_filer": rensade_filer,
        "ovningslage": "av" if avsluta_ovning else "pa",
    }
