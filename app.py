import os
import csv
import io
import sqlite3
import secrets
from datetime import datetime
from functools import wraps
from html import escape

from flask import (
    Flask, request, redirect, url_for, session, flash,
    render_template_string, send_file, Response
)

try:
    from groq import Groq
except ImportError:
    Groq = None

APP_NAME = "ReviewPilot AI"
DB_PATH = os.environ.get("DATABASE_PATH", "reviewpilot.db")
SECRET_KEY = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
GROQ_MODEL = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")

app = Flask(__name__)
app.secret_key = SECRET_KEY
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS companies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                website TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS drafts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_id INTEGER,
                company_name TEXT DEFAULT '',
                topic TEXT NOT NULL,
                content TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'draft',
                batch_id TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(company_id) REFERENCES companies(id)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS activity (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        # Compatibility with an earlier app.py database
        for column, definition in [
            ("company_name", "TEXT DEFAULT ''"),
            ("batch_id", "TEXT DEFAULT ''"),
            ("updated_at", "TEXT DEFAULT ''"),
        ]:
            try:
                conn.execute(f"ALTER TABLE drafts ADD COLUMN {column} {definition}")
            except sqlite3.OperationalError:
                pass
        conn.execute("""
            CREATE TABLE IF NOT EXISTS automation_queue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_name TEXT NOT NULL,
                topic TEXT NOT NULL,
                instructions TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'queued',
                draft_id INTEGER,
                created_at TEXT NOT NULL
            )
        """)
        # Render environment variables are the source of truth for the configured admin.
        # This updates an existing account too, so changing ADMIN_PASSWORD fixes stale DB credentials.
        username = os.environ.get("ADMIN_USERNAME", "admin").strip() or "admin"
        password = os.environ.get("ADMIN_PASSWORD", "")
        if not password:
            # Backward-compatible first boot only; set a strong password in Render immediately.
            password = "admin123"
        existing = conn.execute(
            "SELECT id FROM users WHERE username=?", (username,)
        ).fetchone()
        if existing:
            conn.execute("UPDATE users SET password=? WHERE username=?", (password, username))
        else:
            conn.execute(
                "INSERT INTO users(username,password,created_at) VALUES(?,?,?)",
                (username, password, datetime.now().isoformat(timespec="seconds"))
            )


def log(message):
    with db() as conn:
        conn.execute(
            "INSERT INTO activity(message,created_at) VALUES(?,?)",
            (message, datetime.now().isoformat(timespec="seconds"))
        )


def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("user"):
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapped


def generate_text(company, topic, instructions=""):
    if not GROQ_API_KEY:
        raise RuntimeError("Render-এ GROQ_API_KEY সেট করা নেই।")
    if Groq is None:
        raise RuntimeError("groq package ইনস্টল নেই। requirements.txt-এ groq যোগ করুন।")
    client = Groq(api_key=GROQ_API_KEY)
    prompt = f"""Create useful, original marketing/content copy. Do NOT invent customer reviews,
testimonials, ratings, personal experiences, or claims that are not supported by the input.
If asked for a review, instead create a neutral review-request message or a template clearly
marked for a real customer to fill in.
Company/business: {company}
Topic: {topic}
Additional factual instructions: {instructions}
Write polished, readable content with a clear title and useful call to action.
"""
    response = client.chat.completions.create(
        model=GROQ_MODEL,
        messages=[
            {"role": "system", "content": "You are a careful professional content writing assistant. Never fabricate customer experiences or factual claims."},
            {"role": "user", "content": prompt}
        ],
        temperature=0.7,
        max_tokens=1200
    )
    return response.choices[0].message.content.strip()


BASE = """
<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ title }} · ReviewPilot AI</title>
<style>
:root{--bg:#0b1020;--panel:#141c31;--panel2:#1a2540;--text:#eef3ff;--muted:#9eacc8;--blue:#5b8cff;--green:#26c281;--red:#ff647c;--line:#293652}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 Arial,sans-serif}
a{color:#9dbbff;text-decoration:none}a:hover{text-decoration:underline}
.nav{display:flex;align-items:center;justify-content:space-between;gap:15px;padding:16px 5%;background:#10182b;border-bottom:1px solid var(--line);flex-wrap:wrap}
.brand{font-weight:800;font-size:20px;color:white}.navlinks{display:flex;gap:16px;flex-wrap:wrap}
.wrap{max-width:1150px;margin:28px auto;padding:0 18px}.heading{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
h1{font-size:27px;margin:0 0 8px}h2{font-size:19px;margin-top:0}.muted{color:var(--muted)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:16px;margin:22px 0}
.card{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:20px;margin:14px 0}
.stat{font-size:32px;font-weight:800;margin:8px 0}.btn,button{display:inline-block;border:0;border-radius:9px;background:var(--blue);color:white;padding:11px 15px;font-weight:700;cursor:pointer;font-size:14px}
.btn.secondary,button.secondary{background:#34415d}.btn.green,button.green{background:var(--green);color:#062317}.btn.red,button.red{background:var(--red);color:#2a0810}
input,textarea,select{width:100%;background:#0d1527;color:var(--text);border:1px solid #34415d;border-radius:8px;padding:11px;margin:6px 0 14px;font:inherit}
textarea{min-height:120px;resize:vertical}label{font-weight:700;color:#dce5fb}
table{width:100%;border-collapse:collapse;overflow-wrap:anywhere}th,td{text-align:left;padding:12px;border-bottom:1px solid var(--line);vertical-align:top}th{color:var(--muted)}
.badge{display:inline-block;padding:4px 9px;border-radius:30px;background:#2c3c5d;font-size:12px}
.flash{background:#293c61;padding:12px 15px;border-radius:9px;margin:12px 0}
.content{white-space:pre-wrap;overflow-wrap:anywhere;background:#0d1527;padding:16px;border-radius:10px}
.actions{display:flex;gap:8px;flex-wrap:wrap}.small{font-size:12px}.two{display:grid;grid-template-columns:1fr 1fr;gap:14px}
@media(max-width:650px){.two{grid-template-columns:1fr}.wrap{margin:18px auto}h1{font-size:23px}th,td{padding:8px}}
</style></head><body>
<div class="nav"><a class="brand" href="{{ url_for('dashboard') }}">⚡ ReviewPilot AI</a>
<div class="navlinks">
{% if session.get('user') %}
<a href="{{ url_for('dashboard') }}">Dashboard</a><a href="{{ url_for('bulk') }}">Bulk Generator</a>
<a href="{{ url_for('drafts') }}">Draft Library</a><a href="{{ url_for('companies') }}">Businesses</a>
<a href="{{ url_for('queue') }}">Queue</a><a href="{{ url_for('activity') }}">Activity</a><a href="{{ url_for('logout') }}">Logout</a>
{% endif %}</div></div>
<div class="wrap">
{% with messages=get_flashed_messages() %}{% for message in messages %}<div class="flash">{{ message }}</div>{% endfor %}{% endwith %}
{{ body|safe }}
</div></body></html>
"""


def page(title, body, **context):
    return render_template_string(BASE, title=title, body=body, **context)


@app.route("/")
def home():
    return redirect(url_for("dashboard") if session.get("user") else url_for("login"))


@app.route("/health")
def health():
    return {"status": "ok", "app": APP_NAME}


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        with db() as conn:
            user = conn.execute(
                "SELECT * FROM users WHERE username=? AND password=?",
                (username, password)
            ).fetchone()
        if user:
            session.clear()
            session["user"] = username
            log(f"User {username} logged in")
            return redirect(url_for("dashboard"))
        flash("Login ভুল হয়েছে।")
    body = """
    <div class="card" style="max-width:430px;margin:70px auto">
    <h1>Welcome back</h1><p class="muted">Sign in to your content workspace.</p>
    <form method="post"><label>Username</label><input name="username" required>
    <label>Password</label><input name="password" type="password" required>
    <button style="width:100%">Login</button></form>
    <p class="small muted">Default login: admin / admin123 — Render-এ ADMIN_USERNAME ও ADMIN_PASSWORD বদলে দিন।</p></div>"""
    return page("Login", body)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
def dashboard():
    with db() as conn:
        total = conn.execute("SELECT COUNT(*) FROM drafts").fetchone()[0]
        pending = conn.execute("SELECT COUNT(*) FROM drafts WHERE status='draft'").fetchone()[0]
        approved = conn.execute("SELECT COUNT(*) FROM drafts WHERE status='approved'").fetchone()[0]
        companies = conn.execute("SELECT COUNT(*) FROM companies").fetchone()[0]
        queued = conn.execute("SELECT COUNT(*) FROM automation_queue WHERE status='queued'").fetchone()[0]
        recent = conn.execute("SELECT * FROM drafts ORDER BY id DESC LIMIT 7").fetchall()
    rows = "".join(
        f"<tr><td><a href='/draft/{r['id']}'>#{r['id']} {escape(r['topic'])}</a></td>"
        f"<td>{escape(r['company_name'] or '')}</td><td><span class='badge'>{escape(r['status'])}</span></td>"
        f"<td>{escape(r['created_at'])}</td></tr>" for r in recent
    ) or "<tr><td colspan='4'>এখনো কোনো draft নেই। Bulk Generator দিয়ে শুরু করুন।</td></tr>"
    body = f"""
    <div class="heading"><div><h1>Dashboard</h1><p class="muted">Your AI content workspace at a glance.</p></div>
    <a class="btn" href="/bulk">＋ Create bulk content</a></div>
    <div class="grid">
    <div class="card"><div class="muted">Total Drafts</div><div class="stat">{total}</div></div>
    <div class="card"><div class="muted">Waiting Review</div><div class="stat">{pending}</div></div>
    <div class="card"><div class="muted">Approved</div><div class="stat">{approved}</div></div>
    <div class="card"><div class="muted">Businesses</div><div class="stat">{companies}</div></div>
    <div class="card"><div class="muted">Queue Pending</div><div class="stat">{queued}</div></div></div>
    <div class="card"><h2>Recent Drafts</h2><table><tr><th>Draft</th><th>Business</th><th>Status</th><th>Created</th></tr>{rows}</table>
    <div class="actions" style="margin-top:16px"><a class="btn" href="/bulk">Bulk Generator</a><a class="btn secondary" href="/drafts">Open Draft Library</a><a class="btn secondary" href="/export">Download CSV</a></div></div>"""
    return page("Dashboard", body)


@app.route("/companies", methods=["GET", "POST"])
@login_required
def companies():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        website = request.form.get("website", "").strip()
        notes = request.form.get("notes", "").strip()
        if name:
            with db() as conn:
                conn.execute("INSERT INTO companies(name,website,notes,created_at) VALUES(?,?,?,?)",
                             (name, website, notes, datetime.now().isoformat(timespec="seconds")))
            log(f"Business added: {name}")
            flash("Business যোগ হয়েছে।")
        return redirect(url_for("companies"))
    with db() as conn:
        items = conn.execute("SELECT * FROM companies ORDER BY id DESC").fetchall()
    rows = "".join(
        f"<tr><td>{escape(r['name'])}</td><td>{escape(r['website'] or '')}</td><td>{escape(r['notes'] or '')}</td>"
        f"<td><form method='post' action='/company/{r['id']}/delete'><button class='red'>Delete</button></form></td></tr>"
        for r in items
    ) or "<tr><td colspan='4'>কোনো business যোগ করা হয়নি।</td></tr>"
    body = f"""<h1>Businesses</h1><div class="two"><div class="card"><h2>Add Business</h2>
    <form method="post"><label>Name</label><input name="name" required><label>Website</label><input name="website">
    <label>Facts / notes</label><textarea name="notes" placeholder="Only verified business details"></textarea><button>Add Business</button></form></div>
    <div class="card"><h2>Saved Businesses</h2><table><tr><th>Name</th><th>Website</th><th>Notes</th><th></th></tr>{rows}</table></div></div>"""
    return page("Businesses", body)


@app.route("/company/<int:company_id>/delete", methods=["POST"])
@login_required
def company_delete(company_id):
    with db() as conn:
        conn.execute("DELETE FROM companies WHERE id=?", (company_id,))
    log(f"Business deleted: #{company_id}")
    flash("Business মুছে ফেলা হয়েছে।")
    return redirect(url_for("companies"))


@app.route("/bulk", methods=["GET", "POST"])
@login_required
def bulk():
    if request.method == "POST":
        topics_text = request.form.get("topics", "")
        company = request.form.get("company", "").strip() or "Business"
        instructions = request.form.get("instructions", "").strip()
        topics = [line.strip() for line in topics_text.splitlines() if line.strip()]
        if not topics:
            flash("কমপক্ষে একটি topic লিখুন।")
            return redirect(url_for("bulk"))
        if len(topics) > 50:
            flash("একবারে সর্বোচ্চ ৫০টি topic দিন।")
            return redirect(url_for("bulk"))
        batch_id = secrets.token_hex(5)
        created = 0
        for topic in topics:
            try:
                content = generate_text(company, topic, instructions)
                now = datetime.now().isoformat(timespec="seconds")
                with db() as conn:
                    conn.execute("""INSERT INTO drafts(company_name,topic,content,status,batch_id,created_at,updated_at)
                                    VALUES(?,?,?,'draft',?,?,?)""",
                                 (company, topic, content, batch_id, now, now))
                created += 1
            except Exception as exc:
                with db() as conn:
                    conn.execute("""INSERT INTO automation_queue(company_name,topic,instructions,status,created_at)
                                    VALUES(?,?,?,'failed',?)""",
                                 (company, topic, instructions, datetime.now().isoformat(timespec="seconds")))
                flash(f"'{topic}' তৈরি হয়নি: {str(exc)[:180]}")
        if created:
            log(f"Bulk batch {batch_id}: created {created} drafts for {company}")
            flash(f"Batch complete: {created}টি draft তৈরি হয়েছে।")
        return redirect(url_for("drafts"))
    body = """<h1>Bulk AI Generator</h1><p class="muted">একসাথে একাধিক topic দিয়ে draft তৈরি করুন। প্রতিটি topic আলাদা লাইনে লিখুন।</p>
    <div class="card"><form method="post"><label>Business / Brand Name</label><input name="company" placeholder="Your business name">
    <label>Topics (one per line, up to 50)</label><textarea name="topics" required placeholder="Website homepage introduction&#10;Facebook post about services&#10;Email campaign for new customers"></textarea>
    <label>Verified facts / extra instructions</label><textarea name="instructions" placeholder="Business details, tone, audience, facts to include"></textarea>
    <button>Generate Bulk Drafts</button></form></div>
    <div class="card"><h2>Bulk CSV Upload</h2><p>CSV columns: <code>company,topic,instructions</code>. Upload করলে topics queue-তে যোগ হবে।</p>
    <form method="post" action="/upload-csv" enctype="multipart/form-data"><input type="file" name="file" accept=".csv" required><button class="secondary">Upload CSV to Queue</button></form></div>
    <p class="small muted">এটি content drafts তৈরি করে—ভুয়া customer reviews বা testimonial তৈরি করে না।</p>"""
    return page("Bulk Generator", body)


@app.route("/upload-csv", methods=["POST"])
@login_required
def upload_csv():
    file = request.files.get("file")
    if not file or not file.filename.lower().endswith(".csv"):
        flash("একটি .csv ফাইল দিন।")
        return redirect(url_for("bulk"))
    try:
        stream = io.StringIO(file.stream.read().decode("utf-8-sig"))
        reader = csv.DictReader(stream)
        count = 0
        with db() as conn:
            for row in reader:
                company = (row.get("company") or "Business").strip()
                topic = (row.get("topic") or row.get("title") or "").strip()
                instructions = (row.get("instructions") or row.get("facts") or "").strip()
                if topic:
                    conn.execute("""INSERT INTO automation_queue(company_name,topic,instructions,status,created_at)
                                    VALUES(?,?,?,'queued',?)""",
                                 (company, topic, instructions, datetime.now().isoformat(timespec="seconds")))
                    count += 1
                if count >= 200:
                    break
        log(f"CSV uploaded: {count} queue items")
        flash(f"CSV থেকে {count}টি item queue-তে যোগ হয়েছে।")
    except Exception as exc:
        flash(f"CSV পড়তে সমস্যা: {str(exc)[:180]}")
    return redirect(url_for("queue"))


@app.route("/queue")
@login_required
def queue():
    with db() as conn:
        items = conn.execute("SELECT * FROM automation_queue ORDER BY id DESC LIMIT 300").fetchall()
    rows = "".join(
        f"<tr><td>{r['id']}</td><td>{escape(r['company_name'])}</td><td>{escape(r['topic'])}</td>"
        f"<td><span class='badge'>{escape(r['status'])}</span></td><td>{escape(r['created_at'])}</td></tr>"
        for r in items
    ) or "<tr><td colspan='5'>Queue খালি। CSV upload করে item যোগ করুন।</td></tr>"
    body = f"""<div class="heading"><h1>Automation Queue</h1><a class="btn" href="/queue/process">Process Queue</a></div>
    <div class="card"><p class="muted">CSV upload থেকে আসা queued items একে একে generate করুন।</p>
    <table><tr><th>ID</th><th>Business</th><th>Topic</th><th>Status</th><th>Added</th></tr>{rows}</table></div>"""
    return page("Queue", body)


@app.route("/queue/process")
@login_required
def process_queue():
    with db() as conn:
        items = conn.execute("SELECT * FROM automation_queue WHERE status='queued' ORDER BY id LIMIT 20").fetchall()
    made = 0
    for item in items:
        try:
            content = generate_text(item["company_name"], item["topic"], item["instructions"])
            now = datetime.now().isoformat(timespec="seconds")
            with db() as conn:
                cur = conn.execute("""INSERT INTO drafts(company_name,topic,content,status,batch_id,created_at,updated_at)
                                     VALUES(?,?,?,'draft','csv-queue',?,?)""",
                                  (item["company_name"], item["topic"], content, now, now))
                conn.execute("UPDATE automation_queue SET status='done',draft_id=? WHERE id=?",
                             (cur.lastrowid, item["id"]))
            made += 1
        except Exception as exc:
            with db() as conn:
                conn.execute("UPDATE automation_queue SET status='failed' WHERE id=?", (item["id"],))
            flash(f"Queue item #{item['id']} failed: {str(exc)[:130]}")
    if made:
        log(f"Queue processed: {made} drafts generated")
        flash(f"Queue থেকে {made}টি draft তৈরি হয়েছে।")
    else:
        flash("Process করার মতো queued item নেই বা generation error হয়েছে।")
    return redirect(url_for("queue"))


@app.route("/drafts")
@login_required
def drafts():
    status = request.args.get("status", "")
    with db() as conn:
        if status in ("draft", "approved", "rejected"):
            items = conn.execute("SELECT * FROM drafts WHERE status=? ORDER BY id DESC", (status,)).fetchall()
        else:
            items = conn.execute("SELECT * FROM drafts ORDER BY id DESC LIMIT 500").fetchall()
    rows = "".join(
        f"<tr><td>#{r['id']} {escape(r['topic'])}</td>"
        f"<td>{escape(r['company_name'] or '')}</td><td><span class='badge'>{escape(r['status'])}</span></td>"
        f"<td>{escape(r['updated_at'] or r['created_at'])}</td>"
        f"<td><a class='btn' href='{url_for('draft_detail', draft_id=r['id'])}'>Edit Draft</a></td></tr>" for r in items
    ) or "<tr><td colspan='5'>কোনো draft নেই।</td></tr>"
    body = f"""<div class="heading"><h1>Draft Library</h1><a class="btn" href="/export">Export CSV</a></div>
    <div class="actions"><a class="btn secondary" href="/drafts">All</a><a class="btn secondary" href="/drafts?status=draft">Draft</a>
    <a class="btn secondary" href="/drafts?status=approved">Approved</a><a class="btn secondary" href="/drafts?status=rejected">Rejected</a></div>
    <div class="card"><table><tr><th>Draft</th><th>Business</th><th>Status</th><th>Updated</th><th>Edit</th></tr>{rows}</table></div>"""
    return page("Draft Library", body)


@app.route("/draft/<int:draft_id>", methods=["GET", "POST"])
@login_required
def draft_detail(draft_id):
    with db() as conn:
        item = conn.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()
    if not item:
        flash("Draft পাওয়া যায়নি।")
        return redirect(url_for("drafts"))
    if request.method == "POST":
        action = request.form.get("action", "save")
        content = request.form.get("content", item["content"])
        status = item["status"]
        if action == "approve":
            status = "approved"
        elif action == "reject":
            status = "rejected"
        elif action == "reset":
            status = "draft"
        now = datetime.now().isoformat(timespec="seconds")
        with db() as conn:
            conn.execute("UPDATE drafts SET content=?,status=?,updated_at=? WHERE id=?",
                         (content, status, now, draft_id))
        log(f"Draft #{draft_id} updated: {action}")
        flash("Saved successfully! Draft content and status updated.")
        return redirect(url_for("draft_detail", draft_id=draft_id))
    body = f"""<h1>Draft #{item['id']}</h1><p class="muted">{escape(item['company_name'] or '')} · {escape(item['topic'])}
    · <span class="badge">{escape(item['status'])}</span></p><div class="card"><form method="post">
    <label>Edit content</label><textarea name="content" style="min-height:380px">{escape(item['content'])}</textarea>
    <div class="actions"><button name="action" value="save">Save Draft</button><button class="green" name="action" value="approve">Approve</button>
    <button class="red" name="action" value="reject">Reject</button><button class="secondary" name="action" value="reset">Reset Status</button>
    <a class="btn secondary" href="/drafts">Back to Library</a></div></form></div>"""
    return page(f"Draft #{draft_id}", body)


@app.route("/export")
@login_required
def export():
    with db() as conn:
        items = conn.execute("SELECT id,company_name,topic,content,status,batch_id,created_at,updated_at FROM drafts ORDER BY id DESC").fetchall()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["id", "company", "topic", "content", "status", "batch_id", "created_at", "updated_at"])
    writer.writerows([tuple(row) for row in items])
    return Response(
        output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=reviewpilot_drafts.csv"}
    )


@app.route("/activity")
@login_required
def activity():
    with db() as conn:
        items = conn.execute("SELECT * FROM activity ORDER BY id DESC LIMIT 250").fetchall()
    rows = "".join(f"<tr><td>{escape(r['created_at'])}</td><td>{escape(r['message'])}</td></tr>" for r in items)
    body = f"<h1>Activity Log</h1><div class='card'><table><tr><th>Time</th><th>Event</th></tr>{rows}</table></div>"
    return page("Activity", body)


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
