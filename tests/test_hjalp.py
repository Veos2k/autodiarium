"""Tests for help pages (WP2)."""
import os
import re

import diarium.katalog as katalog
import diarium.service as service
import diarium.ui as ui

CONTENT_DIR = katalog.CONTENT_DIR

import hashlib
import pytest
from fastapi.testclient import TestClient

@pytest.fixture
def db_path(tmp_path):
    """Temporär fil-databas."""
    from diarium.db import connect
    path = str(tmp_path / "test.db")
    os.environ["DIARIUM_DB"] = path
    os.environ["DIARIUM_STORE"] = str(tmp_path / "objects")
    conn = connect(path)
    # Seeda en admin-användare
    token_hash = hashlib.sha256("testadmin".encode()).hexdigest()
    conn.execute("INSERT INTO anvandare (namn, roll, token_hash) VALUES (?, ?, ?)",
                 ("Test Admin", "ADMIN", token_hash))
    conn.commit()
    conn.close()
    return path


@pytest.fixture
def test_client(db_path):
    from diarium.api import app
    return TestClient(app)


def test_markdown_escapes_html():
    """Raw HTML is escaped."""
    result = ui.render_markdown("<script>alert('xss')</script>")
    assert "&lt;script&gt;" in result, f"Expected escaped HTML, got: {result}"
    assert "<script>" not in result, f"Raw HTML not escaped: {result}"

def test_markdown_renders_heading():
    """Headings render correctly."""
    result = ui.render_markdown("# Title")
    assert "<h1>Title</h1>" in result

def test_markdown_renders_list():
    """Lists render correctly."""
    result = ui.render_markdown("- Item 1\n- Item 2")
    assert "<li>Item 1</li>" in result
    assert "<li>Item 2</li>" in result

def test_content_dirs_exist():
    """Content directories exist with placeholder files."""
    for mapp in ["handbok", "externa", "dokument"]:
        path = os.path.join(CONTENT_DIR, mapp)
        assert os.path.exists(path), f"Missing dir: {path}"
        files = os.listdir(path)
        assert len(files) >= 1, f"Empty dir: {path}"

def test_onboarding_exists():
    """Onboarding file exists."""
    path = os.path.join(CONTENT_DIR, "onboarding.md")
    assert os.path.exists(path), f"Missing file: {path}"

def test_all_md_files_have_heading():
    """Every .md file has exactly one "# " heading."""
    for mapp in ["handbok", "externa", "dokument"]:
        mapp_path = os.path.join(CONTENT_DIR, mapp)
        for f in os.listdir(mapp_path):
            if f.endswith('.md'):
                full_path = os.path.join(mapp_path, f)
                with open(full_path, 'r') as fh:
                    content = fh.read()
                # Count "# " headings
                headings = [line for line in content.split('\n') if line.startswith('# ')]
                assert len(headings) == 1, f"{full_path}: expected 1 heading, got {len(headings)}"

def test_onboarding_has_heading():
    """Onboarding file has exactly one heading."""
    path = os.path.join(CONTENT_DIR, "onboarding.md")
    with open(path, 'r') as fh:
        content = fh.read()
    headings = [line for line in content.split('\n') if line.startswith('# ')]
    assert len(headings) == 1, f"onboarding.md: expected 1 heading, got {len(headings)}"

def test_all_md_files_render():
    """Every .md file renders without error."""
    import markdown
    for mapp in ["handbok", "externa", "dokument"]:
        mapp_path = os.path.join(CONTENT_DIR, mapp)
        for f in os.listdir(mapp_path):
            if f.endswith('.md'):
                full_path = os.path.join(mapp_path, f)
                with open(full_path, 'r') as fh:
                    content = fh.read()
                try:
                    ui.render_markdown(content)
                except Exception as e:
                    assert False, f"{full_path}: render failed: {e}"

def test_dokument_frontmatter():
    """Every dokument has valid front matter."""
    import json
    import re
    from diarium.katalog import las_frontmatter
    dokument_path = os.path.join(CONTENT_DIR, "dokument")
    for f in os.listdir(dokument_path):
        if f.endswith('.md'):
            full_path = os.path.join(dokument_path, f)
            with open(full_path, 'r') as fh:
                content = fh.read()
            front, body = las_frontmatter(content)
            # Check that every {{var}} in body is in frontmatter
            vars_in_body = set(re.findall(r"\{\{(\w+)\}\}", body))
            varlist = front.get("variabler", "[]")
            if isinstance(varlist, str):
                vars_in_fm = set(json.loads(varlist))
            else:
                vars_in_fm = set(varlist)
            for v in vars_in_body:
                assert v in vars_in_fm, f"{f}: {{{{{v}}}}} in body but not in frontmatter"
            for v in vars_in_fm:
                assert v in vars_in_body, f"{f}: {{{{{v}}}}} in frontmatter but not in body"


def test_hjalp_index_links_work(test_client):
    """All links on /hjalp return 200."""
    import subprocess
    import tempfile
    import sqlite3
    
    # Start the server
    
    # Get the index
    resp = test_client.get("/hjalp")
    assert resp.status_code == 200
    
    # Extract all /hjalp/ links
    import re
    links = re.findall(r'href="/hjalp/([^"]+)"', resp.text)
    assert len(links) > 0, "No links found on /hjalp"
    
    for link in links:
        resp = test_client.get(f"/hjalp/{link}")
        assert resp.status_code == 200, f"Link /hjalp/{link} returned {resp.status_code}"

def test_hjalp_login_required(test_client):
    """Non-externa help pages require login."""
    
    # Without login, handbok should redirect
    resp = test_client.get("/hjalp/handbok/_exempel", follow_redirects=False)
    assert resp.status_code == 303, f"Expected 303, got {resp.status_code}"
    assert "location" in resp.headers and resp.headers["location"] == "/inlogg", f"Should redirect to /inlogg, got: {resp.headers}"

def test_hjalp_externa_public(test_client):
    """Externa help pages are public."""
    
    # Without login, externa should work
    resp = test_client.get("/hjalp/externa/_exempel")
    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}"

def test_hjalp_invalid_mapp(test_client):
    """Invalid mapp returns 404."""
    
    resp = test_client.get("/hjalp/invalid/_exempel")
    assert resp.status_code == 404, f"Expected 404, got {resp.status_code}"

def test_markdown_lt_once():
    """a < b renders as a &lt; b once."""
    from diarium.ui import render_markdown
    result = render_markdown("a < b")
    assert "a &lt; b" in result, f"Expected 'a &lt; b', got: {result}"
    assert "&amp;lt;" not in result, f"Double-escaped: {result}"
