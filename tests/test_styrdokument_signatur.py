"""Kryptografisk kontroll av digitalt signerade PDF-styrdokument (PAdES / CMS /ByteRange).

Prövar både giltiga signerade PDF:er (inkl. nollutfyllnad och två underskrifter) och förfalskningar
(kommentarer, ändrad byte, tillägg efter signaturen, trasig CMS-data), inklusive HTTP-registrering (T1).
"""
import datetime
import os
import sys

import pymupdf
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs7
from cryptography.x509.oid import NameOID

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in, rader  # noqa: E402,F401


_KEY_CERT = None


def _skapa_cert(cn="Styrelse Ordförande"):
    global _KEY_CERT
    if _KEY_CERT is not None and cn == "Styrelse Ordförande":
        return _KEY_CERT
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=30))
        .sign(key, hashes.SHA256())
    )
    if cn == "Styrelse Ordförande":
        _KEY_CERT = (key, cert)
    return key, cert


def signera_pdf_pades(pdf_bytes: bytes, cn: str = "Styrelse Ordförande", pad_bytes: int = 4096) -> bytes:
    """Lägg till en riktig PAdES-signatur (/Type /Sig med /ByteRange och DER PKCS#7 /Contents) som inkrementell uppdatering."""
    key, cert = _skapa_cert(cn)
    placeholder_hex = b"0" * (pad_bytes * 2)
    br_placeholder = b"[0 0000000000 0000000000 0000000000]"
    prefix = (
        pdf_bytes.rstrip(b"\r\n")
        + b"\n99 0 obj\n<< /Type /Sig /Filter /Adobe.PPKLite /SubFilter /adbe.pkcs7.detached /ByteRange "
        + br_placeholder
        + b" /Contents <"
    )
    suffix = b"> >>\nendobj\n%%EOF\n"
    buf = bytearray(prefix + placeholder_hex + suffix)

    contents_start = len(prefix) - 1  # position of '<'
    contents_end = contents_start + 1 + len(placeholder_hex) + 1  # byte right after '>'
    br_val = f"[0 {contents_start} {contents_end} {len(buf) - contents_end}]".encode("ascii")
    br_padded = br_val + b" " * (len(br_placeholder) - len(br_val))
    br_pos = buf.index(br_placeholder)
    buf[br_pos:br_pos + len(br_placeholder)] = br_padded

    signed_data = bytes(buf[:contents_start]) + bytes(buf[contents_end:])
    der = (
        pkcs7.PKCS7SignatureBuilder()
        .set_data(signed_data)
        .add_signer(cert, key, hashes.SHA256())
        .sign(serialization.Encoding.DER, [pkcs7.PKCS7Options.DetachedSignature, pkcs7.PKCS7Options.Binary])
    )
    hex_der = der.hex().encode("ascii")
    assert len(hex_der) <= len(placeholder_hex)
    buf[contents_start + 1:contents_start + 1 + len(hex_der)] = hex_der
    return bytes(buf)


def _enkel_pdf(text: str) -> bytes:
    d = pymupdf.open()
    d.new_page().insert_text((72, 72), text)
    return d.tobytes()


def test_pades_giltig_och_flera_underskrifter():
    from diarium.styrdokument import digitalt_signerad

    grund = _enkel_pdf("Fastställt styrdokument 2026")
    assert digitalt_signerad(grund) is False

    en_sig = signera_pdf_pades(grund, "Ordförande")
    assert digitalt_signerad(en_sig) is True

    # Två underskrifter i rad (ordförande + ledamot): sista signaturen täcker hela dokumentet.
    tva_sig = signera_pdf_pades(en_sig, "Ledamot")
    assert digitalt_signerad(tva_sig) is True


def test_pades_avvisar_kommentar_manipulation_tillagg_och_trasig_cms():
    from diarium.styrdokument import digitalt_signerad

    grund = _enkel_pdf("Styrelsens beslut om gallring")
    # 1. Falsk PDF-kommentar (det som tidigare slank igenom).
    falsk_kommentar = grund + b"\n% 1 0 obj << /Type /Sig /ByteRange [0 10 20 30] >>\n"
    assert digitalt_signerad(falsk_kommentar) is False

    # 2. Manipulerad byte i det signerade innehållet.
    giltig = bytearray(signera_pdf_pades(grund))
    giltig[10] ^= 0x01
    assert digitalt_signerad(bytes(giltig)) is False

    # 3. Tillägg efter signaturen (inte täckt av /ByteRange).
    med_tillagg = signera_pdf_pades(grund) + b"\n% extra osignerat innehall\n1 0 obj << >> endobj\n"
    assert digitalt_signerad(med_tillagg) is False

    # 4. Giltig /ByteRange-ram men trasig PKCS#7-data i /Contents.
    trasig = bytearray(signera_pdf_pades(grund))
    pos = trasig.index(b"/Contents <") + len(b"/Contents <")
    trasig[pos:pos + 20] = b"deadbeefdeadbeefdead"
    assert digitalt_signerad(bytes(trasig)) is False


def test_http_registrera_kraver_riktig_signatur_utan_bekraftelse(env):
    client, db = env
    logga_in(client, "ADMIN")
    h = {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}
    # Skapa ett utkast av beslut_gallring och hämta PDF-utkastet med kontrollkod.
    r = client.post(
        "/api/styrdokument/beslut_gallring/utkast",
        data={"text": "# Beslut om gallring\n\nStyrelsen beslutar om gallring."},
        headers=h,
    )
    assert r.status_code in (200, 204), r.text[:200]
    sid = rader(db, "SELECT id FROM styrdokument WHERE nyckel = 'beslut_gallring' AND status = 'UTKAST' ORDER BY id DESC LIMIT 1")
    utkast_pdf = client.get(f"/api/styrdokument/{sid}/pdf").content

    # Falsk kommentar utan bekraftar=1 ska avvisas (400).
    falsk = utkast_pdf + b"\n% /Type /Sig /ByteRange [0 10 20 30]\n"
    r_falsk = client.post(
        f"/api/styrdokument/{sid}/underskriven",
        files={"file": ("falsk.pdf", falsk, "application/pdf")},
        headers=h,
    )
    assert r_falsk.status_code == 400, r_falsk.text[:200]

    # Riktig PAdES-signatur utan bekraftar=1 godtas och sparas som DIGITAL.
    signerad = signera_pdf_pades(utkast_pdf)
    r_ok = client.post(
        f"/api/styrdokument/{sid}/underskriven",
        files={"file": ("signerad.pdf", signerad, "application/pdf")},
        headers=h,
    )
    assert r_ok.status_code in (200, 204), r_ok.text[:200]
    assert rader(db, f"SELECT signering FROM styrdokument WHERE id = {sid}") == "DIGITAL"
