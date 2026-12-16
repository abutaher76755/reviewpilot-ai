import os
import sqlite3
import secrets
from datetime import datetime, timezone
from functools import wraps

from flask import (
    Flask, request, redirect, url_for, session, flash,
    render_template_string, abort
)
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
DB_PATH = os.environ.get("DATABASE_PATH", "reviewpilot.db")


def db():
    conn = sqlite3.connect(DB_PATH)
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
      content_type TEXT NOT NULL DEFAULT 'Article',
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
    """)

    username = os.environ.get("ADMIN_USERNAME", "admin").strip()
    password = os.environ.get("ADMIN_PASSWORD", "")
    existing = conn.execute(
        "SELECT id FROM users WHERE username=?", (username,)
    ).fetchone()

    if not existing:
        if not password:
            password = secrets.token_urlsafe(16)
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
        (message, datetime.now(timezone.utc).isoformat(timespec="seconds"))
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
.secondary{background:#344760}.danger{background:#a83c46}.muted{color:var(--muted);font-size:13px}.tag{display:inline-block;border-radius:20px;padding:4px 9px;background:#263e60;font-size:12px}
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
<a href="{{url_for('drafts')}}">Draft library</a>
<a href="{{url_for('activity')}}">Activity</a>
<a href="{{url_for('logout')}}">Logout</a>
</nav>
{% endif %}
<main>{% for m in get_flashed_messages() %}
<div class="flash">{{m}}</div>{% endfor %}{{ body|safe }}</main></body></html>"""


def page(body, title="Workspace"):
    return render_template_string(SHELL, body=body, title=title)


@app.route("/")
def home():
    return redirect(
        url_for("dashboard") if session.get("user_id")
        else url_for("login")
    )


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

        if user and check_password_hash(
            user["password_hash"], request.form.get("password", "")
        ):
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            return redirect(url_for("dashboard"))

        flash("Username or password did not match.")

    body = """<section class="card" style="max-width:430px;margin:35px auto">
    <h2>Admin Login</h2><form method="post">
    <label>Username</label><input name="username" autocomplete="username" required>
    <label>Password</label><input type="password" name="password"
    autocomplete="current-password" required>
    <p><button>Login</button></p></form>
    <p class="muted">Admin credentials are configured in your hosting environment.</p>
    </section>"""
    return page(body, "Login")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
def dashboard():
    conn = db()
    companies_count = conn.execute(
        "SELECT COUNT(*) n FROM companies"
    ).fetchone()["n"]
    drafts_count = conn.execute(
        "SELECT COUNT(*) n FROM drafts"
    ).fetchone()["n"]
    pending = conn.execute(
        "SELECT COUNT(*) n FROM drafts WHERE status='Pending approval'"
    ).fetchone()["n"]
    approved = conn.execute(
   IndentationError: expected an indented block after function definition on line 199
    recent = conn.execute("""
        SELECT d.*,c.name company FROM drafts d
        JOIN companies c ON c.id=d.company_id
        ORDER BY d.id DESC LIMIT 8
    """).fetchall()
    conn.close()

    body = f"""<h2>Dashboard</h2><div class="grid">
    <div class="card"><div class="muted">Companies</div>
    <div class="metric">{companies_count}</div></div>
    <div class="card"><div class="muted">All drafts</div>
    <div class="metric">{drafts_count}</div></div>
    <div class="card"><div class="muted">Pending approval</div>
    <div class="metric">{pending}</div></div>
    <div class="card"><div class="muted">Approved</div>
    <div class="metric">{approved}</div></div></div>
    <section class="card"><div class="row"><h3>Quick actions</h3>
    <div class="actions"><a class="btn" href="{url_for('companies')}">Add company</a>
    <a class="btn" href="{url_for('new_draft')}">Create content</a></div></div>
    <h3>Recent drafts</h3>"""

    if recent:
        for draft in recent:
            body += (
                f"""<p><a href="{url_for('draft_detail', draft_id=draft['id'])}">"""
                f"""{draft['title']}</a> · {draft['company']} · """
                f"""<span class="tag">{draft['status']}</span></p>"""
            )
    else:
        body += '<p class="muted">No drafts yet. Add a company to get started.</p>'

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

        if name:
            conn.execute(
                """INSERT INTO companies(name,website,facts,created_at)
                VALUES(?,?,?,?)""",
                (
                    name, website, facts,
                    datetime.now(timezone.utc).isoformat(timespec="seconds")
                )
            )
            conn.commit()
            log("Added company: " + name)
            flash("Company added.")
        else:
            flash("Company name is required.")

        conn.close()
        return redirect(url_for("companies"))

    rows = conn.execute(
        "SELECT * FROM companies ORDER BY name"
    ).fetchall()
    conn.close()

    body = """<section class="card"><h2>Company management</h2>
    <form method="post"><label>Company name</label><input name="name" required>
    <label>Official website</label><input name="website" placeholder="https://example.com">
    <label>Verified company facts</label>
    <textarea name="facts" placeholder="Only verified information from official sources.
Do not enter invented customer experiences."></textarea>
    <button>Add company</button></form></section>
    <section class="card"><h3>Saved companies</h3>"""

    for row in rows:
        body += f"""<div class="row"><div><b>{row['name']}</b>
        <p class="muted">{row['website'] or 'No website'} ·
        {len(row['facts'] or '')} fact characters</p></div>
        <a href="{url_for('company_delete', company_id=row['id'])}"
        onclick="return confirm('Delete this company and its drafts?')">Delete</a>
        </div><hr>"""

    if not rows:
        body += '<p class="muted">No companies added yet.</p>'

    body += "</section>"
    return page(body, "Companies")


@app.route("/company/<int:company_id>/delete")
@login_required
def company_delete(company_id):
    conn = db()
    conn.execute("DELETE FROM companies WHERE id=?", (company_id,))
    conn.commit()
    conn.close()
    log(f"Deleted company #{company_id}")
    return redirect(url_for("companies"))


def generate_content(title, company, kind, length, facts):
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        return None, (
            "Groq API is not connected. Add GROQ_API_KEY in Render Environment."
        )

    try:
        from groq import Groq

        client = Groq(api_key=api_key)
        prompt = f"""Create an original {kind} of about {length} words for {company}.
Title: {title}
Use ONLY these verified facts: {facts}
Do not invent customer reviews, testimonials, ratings, purchases,
personal experiences, product features, guarantees or claims.
If facts are insufficient, clearly identify what needs verification.
Write clearly, naturally and professionally."""

        response = client.chat.completions.create(
            model=os.environ.get(
                "GROQ_MODEL", "llama-3.3-70b-versatile"
            ),
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You write accurate content based only on supplied "
                        "verified facts. Never fabricate customer experiences."
                    )
                },
                {"role": "user", "content": prompt}
            ],
            temperature=0.7,
            max_tokens=2500
        )

        content = response.choices[0].message.content
        if not content:
            return None, "Groq returned an empty response. Please try again."
        return content, None

    except Exception as exc:
        return None, "Groq generation failed: " + str(exc)[:180]


@app.route("/drafts/new", methods=["GET", "POST"])
@login_required
def new_draft():
    conn = db()
    companies_list = conn.execute(
        "SELECT * FROM companies ORDER BY name"
    ).fetchall()

    if request.method == "POST":
        company = conn.execute(
            "SELECT * FROM companies WHERE id=?",
            (request.form.get("company_id"),)
        ).fetchone()
        title = request.form.get("title", "").strip()
        facts = request.form.get("facts", "").strip()
        kind = request.form.get("kind", "Blog article")
        length = request.form.get("length", "600")

        if not company or not title or not facts:
            flash("Choose a company and provide a title and verified facts.")
        else:
            content, error = generate_content(
                title, company["name"], kind, length, facts
            )

            if error:
                flash(error)
            else:
                now = datetime.now(timezone.utc).isoformat(timespec="seconds")
                cur = conn.execute(
                    """INSERT INTO drafts
                    (company_id,title,content,content_type,status,created_at,updated_at)
                    VALUES(?,?,?,?,?,?,?)""",
                    (
                        company["id"], title, content, kind, "Draft", now, now
                    )
                )
                conn.commit()
                draft_id = cur.lastrowid
                conn.close()
                log(f"Created draft #{draft_id}: {title}")
                return redirect(url_for("draft_detail", draft_id=draft_id))

    conn.close()

    options = "".join(
        f'<option value="{company["id"]}">{company["name"]}</option>'
        for company in companies_list
    )

    body = f"""<section class="card"><h2>AI content generator</h2>
    <p class="muted">Creates drafts from supplied verified company information.
    It does not create fake customer reviews.</p>
    <form method="post"><label>Company</label>
    <select name="company_id" required>{options}</select>
    <label>Content title</label><input name="title" required>
    <label>Content type</label><select name="kind">
    <option>Blog article</option><option>Product description</option>
    <option>Customer support article</option><option>Social media post</option>
    <option>Company announcement</option></select>
    <label>Approximate length</label><select name="length">
    <option value="300">300 words</option>
    <option value="600" selected>600 words</option>
    <option value="900">900 words</option></select>
    <label>Verified facts / source notes</label>
    <textarea name="facts" required placeholder="Paste official facts here"></textarea>
    <button {" " if companies_list else "disabled"}>Generate draft</button>
    </form></section>"""

    if not companies_list:
        body += (
            '<section class="card">First <a href="/companies">add a company</a>, '
            'then create a draft.</section>'
        )

    return page(body, "Create content")


@app.route("/drafts")
@login_required
def drafts():
    conn = db()
    rows = conn.execute("""
        SELECT d.*,c.name company FROM drafts d
        JOIN companies c ON c.id=d.company_id
        ORDER BY d.id DESC
    """).fetchall()
    conn.close()

    body = "<h2>Draft library</h2>"
    if not rows:
        body += '<section class="card muted">No drafts yet.</section>'

    for draft in rows:
        preview = (
            (draft["content"] or "")[:320]
            .replace("<", "&lt;").replace(">", "&gt;")
        )
        body += f"""<section class="card"><div class="row">
        <h3>{draft['title']}</h3><span class="tag">{draft['status']}</span></div>
        <p class="muted">{draft['company']} · {draft['content_type']} ·
        {len((draft['content'] or '').split())} words</p>
        <p class="content">{preview}...</p>
        <a class="btn" href="{url_for('draft_detail', draft_id=draft['id'])}">
        Open draft</a></section>"""

    return page(body, "Draft library")


@app.route("/draft/<int:draft_id>", methods=["GET", "POST"])
@login_required
def draft_detail(draft_id):
    conn = db()
    draft = conn.execute(
        "SELECT * FROM drafts WHERE id=?", (draft_id,)
    ).fetchone()

    if not draft:
        conn.close()
        abort(404)

    if request.method == "POST":
        action = request.form.get("action")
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

        conn.execute(
            "UPDATE drafts SET content=?,status=?,updated_at=? WHERE id=?",
            (
                content, status,
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
                draft_id
            )
        )
        conn.commit()
        conn.close()
        log(f"Updated draft #{draft_id}; status: {status}")
        flash("Draft updated.")
        return redirect(url_for("draft_detail", draft_id=draft_id))

    conn.close()

    body = f"""<section class="card"><div class="row">
    <h2>{draft['title']}</h2><span class="tag">{draft['status']}</span></div>
    <p class="muted">{draft['content_type']} · Draft #{draft_id}</p>
    <form method="post"><label>Content</label>
    <textarea name="content" style="min-height:360px">{draft['content']}</textarea>
    <div class="actions">
    <button class="secondary" name="action" value="save">Save edits</button>
    <button name="action" value="submit">Submit for approval</button>
    <button name="action" value="approve">Approve</button>
    <button class="danger" name="action" value="reject">Reject</button>
    <button class="secondary" name="action" value="reset">Return to Draft</button>
    </div></form></section>
    <p class="muted">Approval records internal workflow status.
    Publishing must use a platform's authorized API and follow its rules.</p>"""

    return page(body, "Draft detail")


@app.route("/activity")
@login_required
def activity():
    conn = db()
    rows = conn.execute(
        "SELECT * FROM activity ORDER BY id DESC LIMIT 100"
    ).fetchall()
    conn.close()

    body = "<section class='card'><h2>Activity history</h2>"
    for row in rows:
        body += f"<p>{row['created_at']} · {row['message']}</p><hr>"

    if not rows:
        body += "<p class='muted'>No activity yet.</p>"

    body += "</section>"
    return page(body, "Activity")


# Initialize database tables when Gunicorn imports this module.
init_db()

if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000))
                                 )
