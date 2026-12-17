"""Diariemappens XML-skydd (UTF-16) och InfoMentors XLSX-parsning (granskningen 2026-12-17)."""
import io
import zipfile

import pytest

from diarium import infomentor, intake
from diarium.diariemapp_mal import Konflikt, NextcloudMal, Otillganglig


DOCT = ('<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE x [<!ENTITY a "aaaa">]>'
        '<w:document>&a;</w:document>')


@pytest.mark.parametrize("kodning", ["ascii", "utf-16", "utf-16-le", "utf-16-be", "utf-32", "utf-32-le", "utf-32-be"])
def test_intake_xml_avvisar_doctype_i_alla_teckenkodningar(kodning):
    if kodning == "ascii":
        bomb = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><w:document>&a;</w:document>'
    elif kodning == "utf-16":
        bomb = DOCT.encode("utf-16")
    elif kodning == "utf-16-le":
        bomb = b"\xff\xfe" + DOCT.encode("utf-16-le")
    elif kodning == "utf-16-be":
        bomb = b"\xfe\xff" + DOCT.encode("utf-16-be")
    elif kodning == "utf-32":
        bomb = DOCT.encode("utf-32")
    elif kodning == "utf-32-le":
        bomb = b"\xff\xfe\x00\x00" + DOCT.encode("utf-32-le")
    else:
        bomb = b"\x00\x00\xfe\xff" + DOCT.encode("utf-32-be")
    with pytest.raises(ValueError):
        intake._xml(bomb)


def test_vanlig_xml_parsas_fortfarande():
    rot = intake._xml('<?xml version="1.0"?><document><a/></document>'.encode("utf-16"))
    assert rot.tag == "document"


def test_infomentor_xlsx_med_doctype_avvisas():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/workbook.xml", '<!DOCTYPE x [<!ENTITY a "aaaa">]><workbook>&a;</workbook>')
        z.writestr("xl/worksheets/sheet1.xml", "<worksheet/>")
    with pytest.raises(ValueError):
        infomentor.las_fil(buf.getvalue(), "klasslista.xlsx")
