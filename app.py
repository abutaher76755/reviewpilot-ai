import os
import csv
import io
import sqlite3
import secrets
import threading
import time
from datetime import datetime, timezone
from functools import wraps
from html import escape

from flask import (
    Flask, request, redirect, url_for, session, flash,
    render_template_string, abort, Response
)
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
DB_PATH = os.environ.get("DATABASE_PATH", "reviewpilot.db")


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def db():
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = db()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS companies (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        website TEXT DEFAULT '',
        facts TEXT DEFAULT '',
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS drafts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        company_id INTEGER NOT NULL,
        title TEXT NOT NULL,
        content TEXT NOT NULL,
        content_type TEXT NOT NULL DEFAULT 'Blog article',
        status TEXT NOT NULL DEFAULT 'Draft',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY(company_id) REFERENCES companies(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS activity (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        message TEXT NOT NULL,
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS automation_settings (
        id INTEGER PRIMARY KEY CHECK (id=1),
        enabled INTEGER NOT NULL DEFAULT 0,
        company_id INTEGER,
        content_type TEXT NOT NULL DEFAULT 'Blog article',
        title_prefix TEXT NOT NULL DEFAULT 'Scheduled content',
        facts TEXT NOT NULL DEFAULT '',
        quantity INTEGER NOT NULL DEFAULT 1,
        interval_hours INTEGER NOT NULL DEFAULT 24,
        next_run TEXT DEFAULT '',
        last_run TEXT DEFAULT '',
        FOREIGN KEY(company_id) REFERENCES companies(id) ON DELETE SET NULL
    );
    """)
    conn.execute("""
        INSERT OR IGNORE INTO automation_settings
        (id, enabled, quantity, interval_hours)
        VALUES (1, 0, 1, 24)
    """)

    username = os.environ.get("ADMIN_USERNAME", "admin").strip() or "admin"
    password = os.environ.get("ADMIN_PASSWORD", "")
    user = conn.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()
    if not user:
        if not password:
            password = secrets.token_urlsafe(18)
            print("INITIAL_ADMIN_PASSWORD=" + password)
        conn.execute(
            "INSERT INTO users(username,password_hash) VALUES(?,?)",
            (username, generate_password_hash(password))
        )
    conn.commit()
    conn.close()


def log(message):
    conn = db()
    conn.execute(
        "INSERT INTO activity(message,created_at) VALUES(?,?)",
        (str(message)[:500], now_iso())
    )
    conn.commit()
    conn.close()


def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapped


STYLE = """
:root{color-scheme:dark;--bg:#0b1220;--panel:#121e31;--line:#263954;--text:#edf4ff;--muted:#9fb0c8;--blue:#3988ed}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px system-ui,Arial}
header{padding:18px 22px;background:#101c30;border-bottom:1px solid var(--line);font-size:21px;font-weight:750}
nav{display:flex;gap:10px;flex-wrap:wrap;padding:12px 22px;background:#0e192b;border-bottom:1px solid var(--line)}
a{color:#8fc4ff;text-decoration:none}nav a{padding:8px 11px;border-radius:8px;color:#e6efff}nav a:hover{background:#203653}
main{max-width:1100px;margin:auto;padding:20px}.card{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:18px;margin:0 0 15px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px}.metric{font-size:30px;font-weight:800;color:#8fc4ff}
label{display:block;margin:12px 0 5px;color:#c8d6e9}input,textarea,select{width:100%;padding:12px;border-radius:8px;border:1px solid #405675;background:#f4f7fb;color:#172033;font:inherit}
textarea{min-height:150px;resize:vertical}button,.btn{display:inline-block;border:0;border-radius:8px;padding:10px 14px;background:var(--blue);color:white;font-weight:650;cursor:pointer}
button:disabled{opacity:.5;cursor:not-allowed}.secondary{background:#344760}.danger{background:#a83c46}.muted{color:var(--muted);font-size:13px}.tag{display:inline-block;border-radius:20px;padding:4px 9px;background:#263e60;font-size:12px}
.row{display:flex;justify-content:space-between;gap:12px;align-items:center;flex-wrap:wrap}.flash{padding:11px;border-radius:8px;background:#49391f;margin-bottom:10px}
table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:10px;border-bottom:1px solid var(--line);vertical-align:top}
.actions{display:flex;gap:8px;flex-wrap:wrap}.content{white-space:pre-wrap;line-height:1.6;overflow-wrap:anywhere}
@media(max-width:600px){main{padding:12px}header{padding:15px;font-size:19px}td,th{padding:7px;font-size:13px}}
"""

SHELL = """<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ title }} · ReviewPilot AI</title><style>""" + STYLE + """</style></head><body>
<header>✦ ReviewPilot AI</header>
{% if session.get('user_id') %}
<nav>
<a href="{{url_for('dashboard')}}">Dashboard</a>
<a href="{{url_for('companies')}}">Companies</a>
<a href="{{url_for('new_draft')}}">Create content</a>
<a href="{{url_for('bulk_generate')}}">Bulk AI</a>
<a href="{{url_for('drafts')}}">Draft library</a>
<a href="{{url_for('automation')}}">Automation</a>
<a href="{{url_for('export_csv')}}">CSV Export</a>
<a href="{{url_for('activity')}}">Activity</a>
<a href="{{url_for('logout')}}">Logout</a>
</nav>
{% endif %}
<main>{% for m in get_flashed_messages() %}
<div class="flash">{{m}}</div>{% endfor %}{{ body|safe }}</main></body></html>"""


def page(body, title="Workspace"):
    return render_template_string(SHELL, body=body, title=title)


def generate_content(title, company, kind, length, facts):
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        return None, "Groq API key missing. Add GROQ_API_KEY in Render Environment."
    try:
        from groq import Groq
        client = Groq(api_key=api_key)
        prompt = f"""Write an original {kind} of about {length} words for {company}.
Title: {title}
Use only these supplied company facts/source notes:
{facts}
Do not invent reviews, testimonials, ratings, purchases, personal experiences,
product features, guarantees or factual claims. Mark anything needing verification.
Write naturally and professionally."""
        result = client.chat.completions.create(
            model=os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile"),
            messages=[
                {"role": "system", "content": "Create truthful content only from supplied facts. Never fabricate customer experiences."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.6,
            max_tokens=2500
        )
        text = result.choices[0].message.content
        if not text:
            return None, "Groq returned an empty response."
        return text, None
    except Exception as exc:
        app.logger.exception("Groq generation error")
        return None, "AI generation failed: " + str(exc)[:200]


def save_draft(company_id, title, content, kind):
    conn = db()
    cur = conn.execute("""
        INSERT INTO drafts(company_id,title,content,content_type,status,created_at,updated_at)
        VALUES(?,?,?,?,?,?,?)
    """, (company_id, title, content, kind, "Draft", now_iso(), now_iso()))
    conn.commit()
    draft_id = cur.lastrowid
    conn.close()
    log(f"Created draft #{draft_id}: {title}")
    return draft_id


@app.route("/")
def home():
    return redirect(url_for("dashboard") if session.get("user_id") else url_for("login"))


@app.route("/health")
def health():
    return {"status": "ok"}


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        conn = db()
        user = conn.execute(
            "SELECT * FROM users WHERE username=?",
            (request.form.get("username", "").strip(),)
        ).fetchone()
        conn.close()
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            return redirect(url_for("dashboard"))
        flash("Username or password did not match.")
    body = """<section class="card" style="max-width:430px;margin:35px auto">
    <h2>Admin Login</h2><form method="post">
    <label>Username</label><input name="username" autocomplete="username" required>
    <label>Password</label><input type="password" name="password" autocomplete="current-password" required>
    <p><button>Login</button></p></form>
    <p class="muted">Set ADMIN_USERNAME and ADMIN_PASSWORD in hosting Environment.</p></section>"""
    return page(body, "Login")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
def dashboard():
    conn = db()
    companies_count = conn.execute("SELECT COUNT(*) n FROM companies").fetchone()["n"]
    drafts_count = conn.execute("SELECT COUNT(*) n FROM drafts").fetchone()["n"]
    pending = conn.execute("SELECT COUNT(*) n FROM drafts WHERE status='Pending approval'").fetchone()["n"]
    approved = conn.execute("SELECT COUNT(*) n FROM drafts WHERE status='Approved'").fetchone()["n"]
    recent = conn.execute("""
        SELECT d.*,c.name company FROM drafts d JOIN companies c ON c.id=d.company_id
        ORDER BY d.id DESC LIMIT 10
    """).fetchall()
    conn.close()
    body = f"""<h2>Dashboard</h2><div class="grid">
    <div class="card"><div class="muted">Companies</div><div class="metric">{companies_count}</div></div>
    <div class="card"><div class="muted">All drafts</div><div class="metric">{drafts_count}</div></div>
    <div class="card"><div class="muted">Pending approval</div><div class="metric">{pending}</div></div>
    <div class="card"><div class="muted">Approved</div><div class="metric">{approved}</div></div></div>
    <section class="card"><div class="row"><h3>Quick actions</h3><div class="actions">
    <a class="btn" href="{url_for('companies')}">Add company</a>
    <a class="btn" href="{url_for('new_draft')}">Create content</a>
    <a class="btn" href="{url_for('bulk_generate')}">Bulk AI</a></div></div><h3>Recent drafts</h3>"""
    if recent:
        for d in recent:
            body += f'<p><a href="{url_for("draft_detail", draft_id=d["id"])}">{escape(d["title"])}</a> · {escape(d["company"])} · <span class="tag">{escape(d["status"])}</span></p>'
    else:
        body += '<p class="muted">No drafts yet.</p>'
    body += "</section>"
    return page(body, "Dashboard")


@app.route("/companies", methods=["GET", "POST"])
@login_required
def companies():
    conn = db()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        website = request.form.get("website", "").strip()
        facts = request.form.get("facts", "").strip()
        if not name:
            conn.close()
            flash("Company name is required.")
            return redirect(url_for("companies"))
        conn.execute("INSERT INTO companies(name,website,facts,created_at) VALUES(?,?,?,?)",
                     (name, website, facts, now_iso()))
        conn.commit()
        conn.close()
        log("Added company: " + name)
        flash("Company added.")
        return redirect(url_for("companies"))
    rows = conn.execute("SELECT * FROM companies ORDER BY name").fetchall()
    conn.close()
    body = """<section class="card"><h2>Company management</h2><form method="post">
    <label>Company name</label><input name="name" required>
    <label>Official website</label><input name="website" placeholder="https://example.com">
    <label>Verified company facts</label><textarea name="facts" placeholder="Use official, verified information only."></textarea>
    <button>Add company</button></form></section><section class="card"><h3>Saved companies</h3>"""
    for r in rows:
        body += f'<div class="row"><div><b>{escape(r["name"])}</b><p class="muted">{escape(r["website"] or "No website")}</p></div><a class="danger btn" href="{url_for("company_delete", company_id=r["id"])}" onclick="return confirm(\'Delete company and drafts?\')">Delete</a></div><hr>'
    if not rows:
        body += '<p class="muted">No companies added yet.</p>'
    return page(body + "</section>", "Companies")


@app.route("/company/<int:company_id>/delete", methods=["POST"])
@login_required
def company_delete(company_id):
    conn = db()
    conn.execute("DELETE FROM companies WHERE id=?", (company_id,))
    conn.commit()
    conn.close()
    log(f"Deleted company #{company_id}")
    flash("Company deleted.")
    return redirect(url_for("companies"))


def company_options(selected=None):
    conn = db()
    rows = conn.execute("SELECT id,name FROM companies ORDER BY name").fetchall()
    conn.close()
    return "".join(
        f'<option value="{r["id"]}" {"selected" if selected and r["id"] == selected else ""}>{escape(r["name"])}</option>'
        for r in rows
    ), rows


@app.route("/drafts/new", methods=["GET", "POST"])
@login_required
def new_draft():
    options, companies_list = company_options()
    if request.method == "POST":
        company_id = request.form.get("company_id", type=int)
        title = request.form.get("title", "").strip()
        facts = request.form.get("facts", "").strip()
        kind = request.form.get("kind", "Blog article")
        length = request.form.get("length", "600")
        conn = db()
        company = conn.execute("SELECT * FROM companies WHERE id=?", (company_id,)).fetchone()
        conn.close()
        if not company or not title or not facts:
            flash("Select a company and enter title and verified facts.")
            return redirect(url_for("new_draft"))
        content, error = generate_content(title, company["name"], kind, length, facts)
        if error:
            flash(error)
            return redirect(url_for("new_draft"))
        draft_id = save_draft(company_id, title, content, kind)
        return redirect(url_for("draft_detail", draft_id=draft_id))
    body = f"""<section class="card"><h2>AI Content Generator</h2><form method="post">
    <label>Company</label><select name="company_id" required>{options}</select>
    <label>Title</label><input name="title" required>
    <label>Content type</label><select name="kind"><option>Blog article</option><option>Product description</option><option>Customer support article</option><option>Social media post</option><option>Company announcement</option></select>
    <label>Length</label><select name="length"><option value="300">300 words</option><option value="600" selected>600 words</option><option value="900">900 words</option></select>
    <label>Verified facts/source notes</label><textarea name="facts" required></textarea><button {"disabled" if not companies_list else ""}>Generate draft</button></form></section>"""
    if not companies_list:
        body += '<section class="card">Add a company first in <a href="/companies">Company Management</a>.</section>'
    return page(body, "Create content")


@app.route("/bulk-generate", methods=["GET", "POST"])
@login_required
def bulk_generate():
    options, companies_list = company_options()
    if request.method == "POST":
        company_id = request.form.get("company_id", type=int)
        title_base = request.form.get("title", "").strip()
        facts = request.form.get("facts", "").strip()
        kind = request.form.get("kind", "Blog article")
        length = request.form.get("length", "600")
        quantity = max(1, min(request.form.get("quantity", 1, type=int) or 1, 10))
        conn = db()
        company = conn.execute("SELECT * FROM companies WHERE id=?", (company_id,)).fetchone()
        conn.close()
        if not company or not title_base or not facts:
            flash("Choose a company and provide a title and verified facts.")
            return redirect(url_for("bulk_generate"))
        made = 0
        for i in range(quantity):
            title = title_base if quantity == 1 else f"{title_base} - Version {i+1}"
            content, error = generate_content(title, company["name"], kind, length, facts)
            if error:
                flash(f"Stopped after {made} draft(s): {error}")
                break
            save_draft(company_id, title, content, kind)
            made += 1
        flash(f"Bulk generation complete: {made} draft(s) created.")
        return redirect(url_for("drafts"))
    body = f"""<section class="card"><h2>Bulk AI Draft Generation</h2>
    <p class="muted">Creates up to 10 separate draft variations. Generated content is saved as drafts for review, not auto-published.</p>
    <form method="post"><label>Company</label><select name="company_id" required>{options}</select>
    <label>Base title</label><input name="title" required>
    <label>Content type</label><select name="kind"><option>Blog article</option><option>Product description</option><option>Social media post</option><option>Company announcement</option></select>
    <label>Length</label><select name="length"><option value="300">300</option><option value="600" selected>600</option><option value="900">900</option></select>
    <label>Number of drafts (max 10)</label><input type="number" name="quantity" min="1" max="10" value="3" required>
    <label>Verified facts</label><textarea name="facts" required></textarea><button {"disabled" if not companies_list else ""}>Generate bulk drafts</button></form></section>"""
    return page(body, "Bulk AI")


@app.route("/drafts")
@login_required
def drafts():
    conn = db()
    rows = conn.execute("SELECT d.*,c.name company FROM drafts d JOIN companies c ON c.id=d.company_id ORDER BY d.id DESC").fetchall()
    conn.close()
    body = "<h2>Draft Library</h2>"
    if not rows:
        body += '<section class="card muted">No drafts yet.</section>'
    for d in rows:
        preview = escape((d["content"] or "")[:350])
        body += f"""<section class="card"><div class="row"><h3>{escape(d['title'])}</h3><span class="tag">{escape(d['status'])}</span></div>
        <p class="muted">{escape(d['company'])} · {escape(d['content_type'])} · {len((d['content'] or '').split())} words</p>
        <p class="content">{preview}...</p><a class="btn" href="{url_for('draft_detail', draft_id=d['id'])}">Open draft</a></section>"""
    return page(body, "Draft Library")


@app.route("/draft/<int:draft_id>", methods=["GET", "POST"])
@login_required
def draft_detail(draft_id):
    conn = db()
    draft = conn.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()
    if not draft:
        conn.close()
        abort(404)
    if request.method == "POST":
        action = request.form.get("action", "save")
        content = request.form.get("content", draft["content"])
        status = draft["status"]
        if action == "submit":
            status = "Pending approval"
        elif action == "approve":
            status = "Approved"
        elif action == "reject":
            status = "Rejected"
        elif action == "reset":
            status = "Draft"
        conn.execute("UPDATE drafts SET content=?,status=?,updated_at=? WHERE id=?",
                     (content, status, now_iso(), draft_id))
        conn.commit()
        conn.close()
        log(f"Updated draft #{draft_id}; status: {status}")
        flash("Draft updated.")
        return redirect(url_for("draft_detail", draft_id=draft_id))
    conn.close()
    body = f"""<section class="card"><div class="row"><h2>{escape(draft['title'])}</h2><span class="tag">{escape(draft['status'])}</span></div>
    <p class="muted">{escape(draft['content_type'])} · Draft #{draft_id}</p><form method="post">
    <label>Content</label><textarea name="content" style="min-height:360px">{escape(draft['content'])}</textarea>
    <div class="actions"><button class="secondary" name="action" value="save">Save edits</button><button name="action" value="submit">Submit for approval</button><button name="action" value="approve">Approve</button><button class="danger" name="action" value="reject">Reject</button><button class="secondary" name="action" value="reset">Return to Draft</button></div></form></section>
    <p class="muted">Approval is internal workflow only. Publishing requires authorized platform API access and compliance with that platform's rules.</p>"""
    return page(body, "Draft Detail")


@app.route("/automation", methods=["GET", "POST"])
@login_required
def automation():
    options, companies_list = company_options()
    conn = db()
    settings = conn.execute("SELECT * FROM automation_settings WHERE id=1").fetchone()
    if request.method == "POST":
        enabled = 1 if request.form.get("enabled") == "on" else 0
        company_id = request.form.get("company_id", type=int)
        kind = request.form.get("kind", "Blog article")
        prefix = request.form.get("title_prefix", "").strip() or "Scheduled content"
        facts = request.form.get("facts", "").strip()
        quantity = max(1, min(request.form.get("quantity", 1, type=int) or 1, 5))
        interval = max(1, min(request.form.get("interval_hours", 24, type=int) or 24, 720))
        next_run = now_iso() if enabled else ""
        conn.execute("""UPDATE automation_settings SET enabled=?,company_id=?,content_type=?,title_prefix=?,facts=?,quantity=?,interval_hours=?,next_run=? WHERE id=1""",
                     (enabled, company_id, kind, prefix, facts, quantity, interval, next_run))
        conn.commit()
        conn.close()
        log("Automation settings saved; enabled=" + str(enabled))
        flash("Automation settings saved. When enabled, the scheduler checks for due jobs periodically while the web process is running.")
        return redirect(url_for("automation"))
    conn.close()
    body = f"""<section class="card"><h2>Scheduled Draft Automation</h2>
    <p class="muted">This creates drafts on a schedule. It does not post reviews or publish automatically. Render may restart/sleep, so this in-process scheduler is not a guaranteed always-on scheduler; use an external cron/worker for reliable timing.</p>
    <form method="post"><label><input type="checkbox" name="enabled" style="width:auto" {"checked" if settings["enabled"] else ""}> Enable scheduled draft creation</label>
    <label>Company</label><select name="company_id" required>{options}</select>
    <label>Title prefix</label><input name="title_prefix" value="{escape(settings['title_prefix'])}" required>
    <label>Content type</label><select name="kind"><option>Blog article</option><option>Product description</option><option>Social media post</option><option>Company announcement</option></select>
    <label>Drafts per run (max 5)</label><input type="number" name="quantity" min="1" max="5" value="{settings['quantity']}">
    <label>Run interval (hours)</label><input type="number" name="interval_hours" min="1" max="720" value="{settings['interval_hours']}">
    <label>Verified facts</label><textarea name="facts" required>{escape(settings['facts'])}</textarea>
    <button {"disabled" if not companies_list else ""}>Save automation</button></form></section>
    <section class="card"><h3>Run automation now</h3><form method="post" action="{url_for('automation_run')}"><button class="secondary">Run now</button></form></section>"""
    return page(body, "Automation")


@app.route("/automation/run", methods=["POST"])
@login_required
def automation_run():
    conn = db()
    settings = conn.execute("SELECT * FROM automation_settings WHERE id=1").fetchone()
    company = conn.execute("SELECT * FROM companies WHERE id=?", (settings["company_id"],)).fetchone() if settings["company_id"] else None
    conn.close()
    if not company or not settings["facts"].strip():
        flash("Automation needs a saved company and verified facts.")
        return redirect(url_for("automation"))
    made = 0
    for i in range(max(1, min(settings["quantity"], 5))):
        title = settings["title_prefix"] + " " + datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M") + (f" #{i+1}" if settings["quantity"] > 1 else "")
        content, error = generate_content(title, company["name"], settings["content_type"], 600, settings["facts"])
        if error:
            flash(error)
            break
        save_draft(company["id"], title, content, settings["content_type"])
        made += 1
    conn = db()
    conn.execute("UPDATE automation_settings SET last_run=?,next_run=? WHERE id=1",
                 (now_iso(), datetime.now(timezone.utc).timestamp() + settings["interval_hours"] * 3600))
    conn.commit()
    conn.close()
    flash(f"Automation run created {made} draft(s).")
    return redirect(url_for("automation"))


@app.route("/export.csv")
@login_required
def export_csv():
    conn = db()
    rows = conn.execute("SELECT d.id,d.title,c.name company,d.content_type,d.status,d.content,d.created_at,d.updated_at FROM drafts d JOIN companies c ON c.id=d.company_id ORDER BY d.id DESC").fetchall()
    conn.close()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["id", "title", "company", "content_type", "status", "content", "created_at", "updated_at"])
    for r in rows:
        writer.writerow([r[k] for k in ["id","title","company","content_type","status","content","created_at","updated_at"]])
    return Response(output.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=reviewpilot_drafts.csv"})


@app.route("/activity")
@login_required
def activity():
    conn = db()
    rows = conn.execute("SELECT * FROM activity ORDER BY id DESC LIMIT 100").fetchall()
    conn.close()
    body = "<section class='card'><h2>Activity History</h2>"
    for r in rows:
        body += f"<p>{escape(r['created_at'])} · {escape(r['message'])}</p><hr>"
    if not rows:
        body += "<p class='muted'>No activity yet.</p>"
    return page(body + "</section>", "Activity")


# Lightweight in-process scheduler: Render restarts can interrupt it.
_scheduler_started = False
_scheduler_lock = threading.Lock()


def scheduler_loop():
    while True:
        try:
            conn = db()
            settings = conn.execute("SELECT * FROM automation_settings WHERE id=1").fetchone()
            conn.close()
            if settings and settings["enabled"] and settings["next_run"]:
                try:
                    due = datetime.fromisoformat(settings["next_run"]).timestamp() <= time.time()
                except (ValueError, TypeError):
                    due = False
                if due:
                    conn = db()
                    company = conn.execute("SELECT * FROM companies WHERE id=?", (settings["company_id"],)).fetchone() if settings["company_id"] else None
                    conn.close()
                    if company and settings["facts"].strip():
                        for i in range(max(1, min(settings["quantity"], 5))):
                            title = settings["title_prefix"] + " " + datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M") + (f" #{i+1}" if settings["quantity"] > 1 else "")
                            content, error = generate_content(title, company["name"], settings["content_type"], 600, settings["facts"])
                            if error:
                                log("Scheduled automation failed: " + error)
                                break
                            save_draft(company["id"], title, content, settings["content_type"])
                    conn = db()
                    conn.execute("UPDATE automation_settings SET last_run=?,next_run=? WHERE id=1",
                                 (now_iso(), datetime.now(timezone.utc).timestamp() + settings["interval_hours"] * 3600))
                    conn.commit()
                    conn.close()
                    log("Scheduled automation cycle finished.")
        except Exception:
            app.logger.exception("Scheduler loop failure")
        time.sleep(60)


def start_scheduler():
    global _scheduler_started
    with _scheduler_lock:
        if not _scheduler_started and os.environ.get("DISABLE_SCHEDULER") != "1":
            _scheduler_started = True
            thread = threading.Thread(target=scheduler_loop, daemon=True)
            thread.start()


init_db()
start_scheduler()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
