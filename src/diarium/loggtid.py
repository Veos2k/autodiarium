"""Tiden först på varje rad som en tjänst skriver ut (användaren 2026-11-04: "lägg till tider").

Demon skriver tjänsternas utskrifter till filer (/tmp/diarium-*.log), och de hade inga tider. Det gick inte att se
när ett fel hände. Skriver tjänsten till journalen (systemd sätter då JOURNAL_STREAM) sätter journalen själv tiden,
och då görs inget här.
"""
import logging
import os
import re
import sys
import time


class _MedTid:
    """Skriver tiden först på varje ny rad, och lämnar resten till den riktiga strömmen."""

    def __init__(self, ut):
        self._ut = ut
        self._ny_rad = True

    def write(self, text):
        if not text:
            return 0
        delar = []
        for bit in text.splitlines(keepends=True):
            if self._ny_rad:
                delar.append(time.strftime("%Y-%m-%d %H:%M:%S "))
            delar.append(bit)
            self._ny_rad = bit.endswith("\n")
        self._ut.write("".join(delar))
        if self._ny_rad:
            self._ut.flush()  # en hel rad syns direkt i filen, också när Python buffrar utskriften (diarium-watch)
        return len(text)

    def __getattr__(self, namn):
        return getattr(self._ut, namn)


def tidsstampla():
    """Sätt tiden först på raderna i stdout och stderr. Anropas först i tjänsternas startpunkter."""
    if os.environ.get("JOURNAL_STREAM"):
        return
    import logging
    for namn in ("stdout", "stderr"):
        strom = getattr(sys, namn)
        if strom is not None and not isinstance(strom, _MedTid):
            ny = _MedTid(strom)
            setattr(sys, namn, ny)
            # Loggare som redan skriver till strömmen (till exempel MCP-bibliotekets) får också tiden.
            for h in [*logging.root.handlers, *(l.handlers for l in logging.root.manager.loggerDict.values()
                                                 if isinstance(l, logging.Logger))]:
                for x in (h if isinstance(h, list) else [h]):
                    if isinstance(x, logging.StreamHandler) and getattr(x, "stream", None) is strom:
                        x.setStream(ny)


_NYCKEL_I_VAG = re.compile(r"(/(?:hamta|komplettera|samtal|aktivering|anmal/(?:bekrafta|avbryt)|lamna-in/(?:bekrafta|avbryt|oppna)"
                           r"|huvudman/personer)/)[^/?\s]+|((?:token|kod|lank)=)[^&\s]+")


class UtanNyckel(logging.Filter):
    """Åtkomstloggen skriver inte länkarnas nycklar (en hämtlänk i loggen gick att använda; säkerhetsgranskningen pass 03).
    Används i deploy/uvicorn-logg.json."""

    def filter(self, record):
        if isinstance(record.args, tuple) and len(record.args) >= 3 and isinstance(record.args[2], str):
            args = list(record.args)
            args[2] = _NYCKEL_I_VAG.sub(lambda m: (m[1] or m[2]) + "…", args[2])
            record.args = tuple(args)
        return True
