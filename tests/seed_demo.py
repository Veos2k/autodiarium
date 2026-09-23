"""Seed a demo database with synthetic data.

Usage: uv run python tests/seed_demo.py <dir>

Creates <dir>/d.db and <dir>/obj with synthetic data.
"""
import os
import sys
import sqlite3
import hashlib
import uuid
import email
import io
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

# Short, neutral synthetic Swedish texts
TEXTS = [
    "Hej, jag skickar med detta mejlet en ansökan om information.",
    "Jag vill gärna ha en kopia av handlingarna från förra veckan.",
    "Vi har noterat en brist som behöver åtgärdas.",
    "Jag skriver för att bekräfta att jag har mottagit er respons.",
    "Kan ni svara på följande fråga om er process?",
    "Jag vill anmäla en händelse som inträffade i går.",
    "Tack för er hjälp med ärendet.",
    "Jag har en fråga om min ansökan.",
    "Vi behöver diskutera det vi kom överens om.",
    "Jag vill tacka för den snabba service ni gav mig.",
    "Kan ni skicka mer information om detta?",
    "Jag bekräftar att jag har läst och förstått dokumentet.",
]


def create_eml(text, message_id=None):
    """Create a simple .eml message."""
    if message_id is None:
        message_id = f"<{uuid.uuid4()}@example.se>"
    
    msg = MIMEMultipart()
    msg["From"] = "skickar@example.se"
    msg["To"] = "mottagare@example.se"
    msg["Subject"] = "Demo-mejl"
    msg["Message-ID"] = message_id
    
    body = MIMEText(text, "plain", "utf-8")
    msg.attach(body)
    
    return msg.as_bytes()


def create_pdf(text, filename="doc.pdf"):
    """Create a small PDF with pymupdf."""
    import pymupdf
    doc = pymupdf.Document()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 50), text, fontsize=12)
    stream = io.BytesIO()
    doc.save(stream)
    stream.seek(0)
    return stream.read()


def main(output_dir=None):
    if output_dir is None:
        if len(sys.argv) < 2:
            print("Usage: seed_demo.py <dir>")
            sys.exit(1)
        output_dir = sys.argv[1]
    os.makedirs(output_dir, exist_ok=True)
    
    db_path = os.path.join(output_dir, "d.db")
    obj_dir = os.path.join(output_dir, "obj")
    os.makedirs(obj_dir, exist_ok=True)
    
    # Set environment variables
    os.environ["DIARIUM_DB"] = db_path
    os.environ["DIARIUM_STORE"] = obj_dir
    
    # Initialize database
    from diarium.db import init_db, connect
    conn = connect(db_path)
    init_db(conn)
    
    # Create users for each role
    import hashlib
    users = [
        ("Admin Användare", "ADMIN", "admin-token", None),
        ("Registrator", "REGISTRATOR", "registrator-token", None),
        ("Beslutsfattare", "BESLUTSFATTARE", "beslutsfattare-token", "del-1"),
        ("Revisor", "REVISOR", "revisor-token", None),
    ]
    
    for namn, roll, token, delegation_ref in users:
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        conn.execute(
            "INSERT INTO anvandare (namn, roll, token_hash, delegation_ref, aktiv) "
            "VALUES (?, ?, ?, ?, 1)",
            (namn, roll, token_hash, delegation_ref)
        )
    conn.commit()
    
    # Create store
    from diarium.store import Store
    store = Store(obj_dir)
    
    # Ingest synthetic handlingar
    from diarium.intake import ingest
    from diarium.service import klassa
    
    print(f"Ingesting {len(TEXTS)} handlingar...")
    for i, text in enumerate(TEXTS):
        # Create .eml
        eml_data = create_eml(text)
        handling_id = ingest(conn, store, eml_data, ursprungsnamn=f"mejl_{i}.eml", 
                           mime="application/eml", aktor=("SYSTEM", None))
        
        # Classify
        klassa(conn, handling_id, "inkommen_handling", "ALLMAN", "9.9",
              "INKOMMEN", "", "skickar@example.se", "mottagare@example.se",
              text[:80], [], [], "Demo", aktor=("SYSTEM", None))
        
        if i % 4 == 0:
            print(f"  Ingested {i+1}/{len(TEXTS)}")
    
    conn.commit()
    
    # Create PDFs and ingest
    print("Creating PDFs...")
    for i in range(3):
        pdf_data = create_pdf(f"PDF dokument {i}: {TEXTS[i]}")
        handling_id = ingest(conn, store, pdf_data, ursprungsnamn=f"pdf_{i}.pdf",
                           mime="application/pdf", aktor=("SYSTEM", None))
        
        klassa(conn, handling_id, "inkommen_handling", "ALLMAN", "9.9",
              "INKOMMEN", "", "skickar@example.se", "mottagare@example.se",
              f"PDF {i}", [], [], "Demo", aktor=("SYSTEM", None))
    
    conn.commit()
    
    # Create begäran
    from diarium.service import begaran_skapa, maskning_foresla, tagg_foresla, rattelse_foresla
    
    print("Creating begäran...")
    begaran_skapa(conn, text="TF begäran om allmän handling", kanal="MEJL", typ="TF")
    begaran_skapa(conn, text="GDPR begäran om registerutdrag", kanal="MEJL", typ="GDPR")
    
    # Create maskning proposal
    # First, get a fil_id from one of the PDFs
    fil_row = conn.execute("SELECT id FROM fil LIMIT 1").fetchone()
    if fil_row:
        maskning_foresla(conn, fil_row[0], [
            {"sida": 0, "x0": 50, "y0": 50, "x1": 200, "y1": 100, "lagrum": "OSL 23:1"}
        ], aktor=("AI", None))
    
    # Create tag proposals
    tagg_foresla(conn, "test-tag-1", "amne", "Test tagg 1", aktor=("AI", None))
    tagg_foresla(conn, "test-tag-2", "amne", "Test tagg 2", aktor=("AI", None))
    
    # Create rättelse proposal
    handling_row = conn.execute("SELECT id FROM handling LIMIT 1").fetchone()
    if handling_row:
        # Granska the handling first
        from diarium.service import granska
        granska(conn, [handling_row[0]], "Admin Användare")
        rattelse_foresla(conn, handling_row[0], "beskrivning", "Rättad beskrivning",
                       "Test rättelse", aktor=("AI", None))
    
    conn.commit()
    conn.close()
    
    # Print tokens
    print("\nDemo data seeded successfully!")
    print(f"Database: {db_path}")
    print(f"Object store: {obj_dir}")
    print("\nUser tokens:")
    for namn, roll, token, _ in users:
        print(f"  {roll}: {namn} -> {token}")


if __name__ == "__main__":
    main()
