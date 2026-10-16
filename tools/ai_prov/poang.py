"""Poäng för provbänken: jämför modellens svar med facit i fall.py, per tankenivå.

    uv run python tools/ai_prov/poang.py            # tabell per nivå
    uv run python tools/ai_prov/poang.py medium     # och felen för en nivå
"""
import json, os, statistics, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from fall import FALL

UT = Path(os.environ.get("AIPROV_UT", "/tmp/aiprov"))
FACIT = {f["nr"]: f for f in FALL}
FALT = ["avsikt", "process_kod", "riktning", "larm", "allman_status"]


def ratt(falt, svar, facit):
    v = svar.get(falt)
    if v in facit.get("godta", {}).get(falt, []):
        return True
    if falt == "process_kod":
        return v == facit["process_kod"] or v in facit["alt_process"]
    if falt == "allman_status":   # bara tydliga fall räknas strängt: ALLMAN och RINGA_BETYDELSE ligger nära varandra
        return v == facit[falt] or {v, facit[falt]} <= {"ALLMAN", "RINGA_BETYDELSE"}
    return v == facit[falt]


def las(niva):
    fil = UT / f"res_{niva}.jsonl"
    return [json.loads(r) for r in fil.read_text().splitlines()] if fil.exists() else []


def tabell(nivaer):
    print(f"{'nivå':8}{'n':>4}{'fel':>4}" + "".join(f"{f[:9]:>10}" for f in FALT) + f"{'alla':>7}{'begäran':>9}{'larm-träff':>11}{'s/fall':>8}{'ut-token':>9}{'utan tanke':>11}")
    for niva in nivaer:
        rader = las(niva)
        if not rader:
            continue
        ok = [r for r in rader if r["svar"]]
        p = {f: sum(ratt(f, r["svar"], FACIT[r["nr"]]["facit"]) for r in ok) for f in FALT}
        alla = sum(all(ratt(f, r["svar"], FACIT[r["nr"]]["facit"]) for f in FALT) for r in ok)
        beg = [r for r in ok if FACIT[r["nr"]]["facit"]["avsikt"] in ("tf_begaran", "gdpr_begaran")]
        beg_ok = sum(r["svar"]["avsikt"] == FACIT[r["nr"]]["facit"]["avsikt"] for r in beg)
        larm = [r for r in ok if FACIT[r["nr"]]["facit"]["larm"]]
        larm_ok = sum(bool(r["svar"].get("larm")) for r in larm)
        n = len(ok)
        print(f"{niva:8}{len(rader):>4}{len(rader) - n:>4}" + "".join(f"{100 * p[f] / n:>9.0f}%" for f in FALT)
              + f"{100 * alla / n:>6.0f}%{beg_ok:>5}/{len(beg):<3}{larm_ok:>7}/{len(larm):<3}"
              + f"{statistics.median(r['sek'] for r in rader):>8.0f}{statistics.median(r['token'].get('completion_tokens', 0) for r in rader):>9.0f}"
              + f"{sum(r['utan_tanke'] for r in rader):>11}")


def fel(niva):
    for r in sorted(las(niva), key=lambda r: r["nr"]):
        f = FACIT[r["nr"]]
        if not r["svar"]:
            print(f"#{r['nr']:3} FEL {r['fel']}")
            continue
        miss = [f"{x}: {r['svar'].get(x)} (facit {f['facit'][x]})" for x in FALT if not ratt(x, r["svar"], f["facit"])]
        if miss:
            print(f"#{r['nr']:3} {f['amne'][:40]:40} " + "; ".join(miss))


if __name__ == "__main__":
    tabell(["none", "low", "medium", "high"])
    for niva in sys.argv[1:]:
        print(f"\nFel på nivå {niva}:")
        fel(niva)
