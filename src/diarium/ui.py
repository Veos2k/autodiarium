"""UI: Jinja2 templates + HTMX, Swedish text."""
import os
import json
import secrets
import hashlib
from datetime import datetime

from fastapi import Request, HTTPException, Response
from fastapi.staticfiles import StaticFiles
import jinja2

TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), "templates")
STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")

from datetime import datetime
from zoneinfo import ZoneInfo

jinja_env = jinja2.Environment(
    loader=jinja2.FileSystemLoader(TEMPLATES_DIR),
    autoescape=True
)

def _now():
    return datetime.now(ZoneInfo("Europe/Stockholm")).strftime("%Y-%m-%d")

jinja_env.globals["now"] = _now


def render_template(name, context):
    """Render a Jinja2 template."""
    template = jinja_env.get_template(name)
    return template.render(**context)



def render_markdown(text):
    """Render Markdown to HTML with HTML sanitization."""
    import markdown
    import html
    
    # Escape raw HTML before rendering
    escaped = html.escape(text, quote=False)
    
    md = markdown.Markdown(extensions=["tables", "fenced_code"])
    return md.convert(escaped)


def register_ui_routes(app):

    """Register UI routes on the FastAPI app."""
    # Static files
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    def get_db():
        from .api import get_db as api_get_db
        return api_get_db()

    def get_user(request):
        """Get user from cookie or bearer header."""
        token = request.cookies.get("token")
        if not token:
            auth = request.headers.get("authorization", "")
            if auth.startswith("Bearer "):
                token = auth[7:]
        if not token:
            return None

        conn = get_db()
        try:
            token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
            row = conn.execute(
                "SELECT id, namn, roll, aktiv FROM anvandare WHERE token_hash = ? AND aktiv = 1",
                (token_hash,)
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    def require_user(request):
        user = get_user(request)
        if not user:
            raise HTTPException(303, None, headers={"Location": "/inlogg"})
        return user

    @app.get("/")
    async def idag(request: Request):
        user = require_user(request)
        conn = get_db()
        try:
            if user["roll"] == "REVISOR":
                # REVISOR sees a different page
                html = render_template("revisor.html", {
                    "active": "idag",
                    "user": user
                })
                return Response(html, media_type="text/html")
            ogranskade = conn.execute("""
                SELECT h.id, h.inkom_at, h.upprattad_at, h.beskrivning, h.avsandare
                FROM handling h
                WHERE h.granskad_av IS NULL AND h.allman_status != 'EJ_ALLMAN'
                ORDER BY h.inkom_at DESC
            """).fetchall()

            begaraner = conn.execute("""
                SELECT b.id, b.mottagen_at, b.tidsmal_at, b.status
                FROM begaran b
                WHERE b.status IN ('NY', 'FORSLAG_KLART', 'BESLUTAD')
                ORDER BY b.tidsmal_at ASC
            """).fetchall()

            # Calculate tidsmal color
            from .service import stockholm_now
            now = stockholm_now()
            for i, b in enumerate(begaraner):
                b = dict(b)
                begaraner[i] = b
                try:
                    tidsmal = datetime.fromisoformat(b["tidsmal_at"])
                    mottagen = datetime.fromisoformat(b["mottagen_at"])
                    if tidsmal.tzinfo is None:
                        from zoneinfo import ZoneInfo
                        tidsmal = tidsmal.replace(tzinfo=ZoneInfo("Europe/Stockholm"))
                        mottagen = mottagen.replace(tzinfo=ZoneInfo("Europe/Stockholm"))
                    # Elapsed share of (mottagen -> tidsmal)
                    total = (tidsmal - mottagen).total_seconds()
                    elapsed = (now - mottagen).total_seconds()
                    share = elapsed / total if total > 0 else 1.0
                    if share >= 1.0:
                        b["tidsmal_klass"] = "tidsmal-rad"
                    elif share >= 0.5:
                        b["tidsmal_klass"] = "tidsmal-gul"
                    else:
                        b["tidsmal_klass"] = "tidsmal-gren"
                except Exception as e:
                    print(f"tidsmal error: {e}")
                    b["tidsmal_klass"] = ""

            html = render_template("idag.html", {
                "active": "idag",
                "ogranskade": [dict(r) for r in ogranskade],
                "begaraner": [dict(r) for r in begaraner]
            })
            return Response(html, media_type="text/html")
        finally:
            conn.close()

    @app.get("/sok")
    async def sok_page(request: Request):
        user = require_user(request)
        if user["roll"] == "REVISOR":
            raise HTTPException(403, "REVISOR cannot view this page")
        q = request.query_params.get("q", "")
        resultat = []
        if q:
            from .service import sok
            conn = get_db()
            try:
                resultat = sok(conn, q)
            finally:
                conn.close()
        html = render_template("sok.html", {
            "active": "sok",
            "q": q,
            "resultat": resultat
        })
        return Response(html, media_type="text/html")

    @app.get("/arenden/{id}")
    async def arende_page(request: Request, id: int):
        user = require_user(request)
        if user["roll"] == "REVISOR":
            raise HTTPException(403, "REVISOR cannot view this page")
        conn = get_db()
        try:
            arende = conn.execute("SELECT * FROM arende WHERE id = ?", (id,)).fetchone()
            if not arende:
                raise HTTPException(404, "Ärende hittades inte")
            handlings = conn.execute("""
                SELECT h.id, h.inkom_at, h.upprattad_at, h.riktning, h.beskrivning
                FROM handling h
                WHERE h.arende_id = ?
                ORDER BY h.inkom_at DESC
            """, (id,)).fetchall()
            rattelser = conn.execute("""
                SELECT r.id, r.handling_id, r.falt, r.nytt_varde, r.orsak, r.status
                FROM rattelse r
                JOIN handling h ON r.handling_id = h.id
                WHERE h.arende_id = ?
            """, (id,)).fetchall()
            html = render_template("arende.html", {
                "active": "sok",
                "arende": dict(arende),
                "handlings": [dict(r) for r in handlings],
                "rattelser": [dict(r) for r in rattelser]
            })
            return Response(html, media_type="text/html")
        finally:
            conn.close()

    @app.get("/beslut")
    async def beslut_page(request: Request):
        user = require_user(request)
        if user["roll"] == "REVISOR":
            raise HTTPException(403, "REVISOR cannot view this page")
        conn = get_db()
        try:
            begaraner = conn.execute("""
                SELECT b.id, b.status
                FROM begaran b
                WHERE b.status IN ('FORSLAG_KLART', 'BESLUTAD')
                ORDER BY b.tidsmal_at ASC
            """).fetchall()
            html = render_template("beslut.html", {
                "active": "beslut",
                "begaraner": [dict(r) for r in begaraner],
                "maskningar": []
            })
            return Response(html, media_type="text/html")
        finally:
            conn.close()

    @app.get("/inlogg")
    async def inlogg(request: Request):
        html = render_template("inlogg.html", {})
        return Response(html, media_type="text/html")

    @app.post("/inlogg")
    async def inlogg_post(request: Request):
        form = await request.form()
        token = form.get("token", "")
        if not token:
            raise HTTPException(400, "Token krävs")

        conn = get_db()
        try:
            token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
            row = conn.execute(
                "SELECT id, namn, roll, aktiv FROM anvandare WHERE token_hash = ? AND aktiv = 1",
                (token_hash,)
            ).fetchone()
            if not row:
                raise HTTPException(401, "Fel token")
        finally:
            conn.close()

        import secrets
        resp = Response(status_code=303, headers={"Location": "/"})
        resp.set_cookie("token", token, httponly=True, samesite="strict", secure=False)
        resp.set_cookie("csrf", secrets.token_urlsafe(), httponly=False, samesite="strict", secure=False)
        return resp

    @app.get("/loggut")
    async def loggut(request: Request):
        resp = Response(status_code=303, headers={"Location": "/inlogg"})
        resp.delete_cookie("token")
        return resp



    @app.get("/hjalp")
    async def hjalp_index(request: Request):
        # Publik sida: utan inloggning visas bara externa.
        import os
        from .katalog import CONTENT_DIR
        inloggad = get_user(request) is not None

        sections = []
        for mapp in (["handbok", "externa", "dokument"] if inloggad else ["externa"]):
            mapp_path = os.path.join(CONTENT_DIR, mapp)
            if os.path.exists(mapp_path):
                files = sorted(os.listdir(mapp_path))
                files = [f for f in files if f.endswith('.md')]
                file_items = []
                for f in files:
                    with open(os.path.join(mapp_path, f), 'r') as fh:
                        content = fh.read()
                    # Get first "# " heading
                    heading = f
                    for line in content.split('\n'):
                        if line.startswith('# '):
                            heading = line[2:].strip()
                            break
                    file_items.append({"namn": f[:-3], "heading": heading})
                sections.append({"mapp": mapp, "titel": mapp.capitalize(), "file_items": file_items})
        
        # Add onboarding
        onboarding_path = os.path.join(CONTENT_DIR, "onboarding.md")
        if inloggad and os.path.exists(onboarding_path):
            with open(onboarding_path, 'r') as fh:
                content = fh.read()
            heading = "Onboarding"
            for line in content.split('\n'):
                if line.startswith('# '):
                    heading = line[2:].strip()
                    break
            sections.append({"mapp": "onboarding", "titel": "Onboarding", "file_items": [{"namn": "onboarding", "heading": heading}]})
        
        html = render_template("hjalp.html", {
            "active": "hjalp",
            "sections": sections
        })
        return Response(html, media_type="text/html")


    # Help pages
    import re
    from .katalog import CONTENT_DIR

    ALLOWED_MAPPS = {"handbok", "externa", "dokument", "onboarding"}

    @app.get("/hjalp/{mapp}/{namn}")
    async def hjalp_page(request: Request, mapp: str, namn: str):
        # Validate mapp
        if mapp not in ALLOWED_MAPPS:
            raise HTTPException(404, "Not found")
        
        # Validate namn
        if not re.match(r'^[a-z0-9_]+$', namn):
            raise HTTPException(404, "Not found")
        
        # Determine file path
        if mapp == "onboarding":
            full_path = os.path.join(CONTENT_DIR, "onboarding.md")
        else:
            full_path = os.path.join(CONTENT_DIR, mapp, f"{namn}.md")
        
        if not os.path.exists(full_path):
            raise HTTPException(404, "Not found")
        
        # Require login except for externa
        if mapp != "externa":
            user = require_user(request)
        
        with open(full_path, 'r') as fh:
            md_content = fh.read()
        
        # Get heading
        heading = namn
        for line in md_content.split('\n'):
            if line.startswith('# '):
                heading = line[2:].strip()
                break
        
        html_content = render_markdown(md_content)
        
        html = render_template("hjalp_sida.html", {
            "active": "hjalp",
            "heading": heading,
            "content": html_content
        })
        return Response(html, media_type="text/html")
