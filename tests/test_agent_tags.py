"""Agenten får bara välja godkända taggar (enum i json_schema)."""
from diarium.agent import klassa_schema


def test_schema_taggar_ar_enum_av_godkanda():
    s = klassa_schema(["OSL 23:2"], ["3.1"], ["anmalan", "krankande-behandling"])
    t = s["properties"]["taggar"]
    assert t["items"]["enum"] == ["anmalan", "krankande-behandling"]
    assert "taggar" in s["required"]


def test_schema_utan_taggar_tillater_inga():
    assert klassa_schema(["OSL 23:2"], ["3.1"])["properties"]["taggar"]["maxItems"] == 0
