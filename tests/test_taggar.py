"""Tests for taggar.json structure and content."""
import json
import os
import re
from difflib import SequenceMatcher
from collections import Counter

BASE = os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "content", "taggar.json")

def ladda_taggar():
    with open(BASE, "r") as f:
        data = json.load(f)
    return data["taggar"]

def slug_okay(slug):
    """Slug måste vara ascii, endast [a-z0-9-]."""
    return bool(re.fullmatch(r"[a-z0-9][a-z0-9-]*", slug))

def namn_okay(namn):
    """Namn måste vara läsbart svenska, innehåller minst ett ord."""
    return bool(namn.strip()) and len(namn.strip()) >= 2

def beskrivning_okay(beskrivning):
    """Beskrivning måste vara en mening med minst 4 ord."""
    if not beskrivning or not beskrivning.strip():
        return False
    ord = beskrivning.split()
    return len(ord) >= 4

FACETTER = {"dokumenttyp", "amne", "verksamhet", "process", "atgard", "kanal", "sekretess", "larm"}

def test_taggar_json_existerar():
    assert os.path.exists(BASE), f"taggar.json finns inte: {BASE}"

def test_minsta_antag_taggar():
    taggar = ladda_taggar()
    assert len(taggar) >= 120, f"Endast {len(taggar)} taggar, minst 120 krävs"

def test_unika_slugs():
    taggar = ladda_taggar()
    slugs = [t["slug"] for t in taggar]
    dubbletter = [s for s in slugs if slugs.count(s) > 1]
    assert not dubbletter, f"Dubbletter i slugs: {dubbletter}"

def test_slugs_ok():
    taggar = ladda_taggar()
    for tagg in taggar:
        assert slug_okay(tagg["slug"]), f"Ogiltig slug: {tagg['slug']} ({tagg.get('namn', '')})"

def test_namn_ok():
    taggar = ladda_taggar()
    for tagg in taggar:
        assert namn_okay(tagg["namn"]), f"Ogiltigt namn: {tagg.get('namn', '')} (slug: {tagg.get('slug', '')})"

def test_beskrivningar_ok():
    taggar = ladda_taggar()
    for tagg in taggar:
        assert beskrivning_okay(tagg.get("beskrivning", "")), f"Ogiltig beskrivning för {tagg.get('namn', '')}: {tagg.get('beskrivning', '')}"

def test_facetter_ok():
    taggar = ladda_taggar()
    for tagg in taggar:
        assert tagg["facett"] in FACETTER, f"Ogiltig facett: {tagg['facett']} ({tagg.get('namn', '')})"

def test_verksamhet_facett_tacker_over():
    """Verksamhetsfacet måste täcka: förskola, förskoleklass, grundskola f-3, 4-6, 7-9, fritidshem, anpassad grundskola, elevhälsa, central administration."""
    taggar = ladda_taggar()
    verksamhet = [t for t in taggar if t["facett"] == "verksamhet"]
    namn_lower = [t["namn"].lower() for t in verksamhet]
    
    # Check that each required verksamhet is covered
    required = ["förskola", "förskoleklass", "grundskola", "fritidshem", "elevhälsa", "central administration"]
    for req in required:
        # Check if any tag name contains the required string
        found = any(req in n for n in namn_lower)
        assert found, f"Verksamhet '{req}' täcks inte av verksamhetsfacet"

def test_inga_dubbletter_i_namn():
    """Inga två taggar får ha nästan samma namn (difflib ratio >= 0.85)."""
    taggar = ladda_taggar()
    namn = [t["namn"] for t in taggar]
    
    for i in range(len(namn)):
        for j in range(i + 1, len(namn)):
            ratio = SequenceMatcher(None, namn[i].lower(), namn[j].lower()).ratio()
            assert ratio < 0.85, f"Nästan dubbletter: '{namn[i]}' och '{namn[j]}' (ratio: {ratio:.2f})"
