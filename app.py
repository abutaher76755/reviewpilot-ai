import os, sqlite3
from datetime import datetime
from functools import wraps
from flask import Flask, request, redirect, session, render_template_string, flash, url_for
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-before-deploying")
DB = os.environ.get("DATABASE_PATH", "reviewpilot.db")

def connect():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c

def init_db():
    c = connect()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS users(
      id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS companies(
      id INTEGER PRIMARY KEY, name TEXT NOT NULL, website TEXT, notes TEXT DEFAULT '');
    CREATE TABLE IF NOT EXISTS drafts(
      id INTEGER PRIMARY KEY, company_id INTEGER, title TEXT NOT NULL,
      content TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Draft',
      created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
      FOREIGN KEY(company_id) REFERENCES companies(id));
    """)
    if not c.execute("SELECT id FROM users LIMIT 1").fetchone():
        username = os.environ.get("ADMIN_USERNAME", "admin")
        password = os.environ.get("ADMIN_PASSWORD", "ChangeMe123!")
        c.execute("INSERT INTO users(username,password_hash) VALUES(?,?)",
                  (username, generate_password_hash(password)))
    c.commit()
    c.close()

def login_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if not session.get("uid"): return redirect(url_for("login"))
        return fn(*a, **kw)
    return wrapper

def layout(body, title="ReviewPilot AI"):
    return render_template_string("""
    <!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>{{title}}</title><style>
    *{box-sizing:border-box}body{margin:0;background:#0c1424;color:#edf3ff;font:15px Arial}
    header{background:#14233c;padding:17px 20px;font-size:21px;font-weight:bold}
    nav{background:#192b46;padding:12px;display:flex;gap:14px;flex-wrap:wrap}
    a{color:#8ec5ff;text-decoration:none}nav a{color:white}.wrap{max-width:1000px;margin:auto;padding:18px}
    .card{background:#17263d;border:1px solid #2b405f;border-radius:13px;padding:17px;margin:12px 0}
    .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:10px}
    .num{font-size:27px;font-weight:bold;color:#8ec5ff}input,textarea,select{width:100%;padding:12px;margin:7px 0 14px;border-radius:7px;border:1px solid #405675;background:#f4f7fb;color:#172033}
    textarea{min-height:170px}button,.btn{display:inline-block;background:#2477d4;color:white;border:0;padding:11px 15px;border-radius:7px;cursor:pointer}
    .muted{color:#a9bad1;font-size:13px}.tag{display:inline-block;padding:4px 8px;background:#263e60;border-radius:20px;font-size:12px}
    .danger{background:#a83c46}.flash{background:#533c20;padding:10px;border-radius:8px;margin:8px 0}
    </style></head><body><header>✦ ReviewPilot AI</header>
    {% if logged %}<nav><a href="/dashboard">Dashboard</a><a href="/companies">Companies</a><a href="/drafts/new">AI Content</a><a href="/drafts">Draft Library</a><a href="/logout">Logout</a></nav>{% endif %}
    <main class="wrap">{% for m in messages %}<div class="flash">{{m}}</div>{% endfor %}{{body|safe}}</main></body></html>
    """, body=body, title=title, logged=bool(session.get("uid")), messages=[])

@app.route("/")
def index(): return redirect(url_for("dashboard") if session.get("uid") else url_for("login"))

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method=="POST":
        c=connect(); u=c.execute("SELECT * FROM users WHERE username=?",(request.form.get("username",""),)).fetchone(); c.close()
        if u and check_password_hash(u["password_hash"],request.form.get("password","")):
            session["uid"]=u["id"]; session["username"]=u["username"]; return redirect(url_for("dashboard"))
        flash("Login details did not match.")
    return layout("""<div class="card" style="max-width:430px;margin:35px auto"><h2>Admin Login</h2>
    <form method="post"><label>Username</label><input name="username" required>
    <label>Password</label><input type="password" name="password" required><button>Login</button></form>
    <p class="muted">Initial credentials are set with ADMIN_USERNAME and ADMIN_PASSWORD environment variables.</p></div>""","Login")

@app.route("/logout")
def logout(): session.clear(); return redirect(url_for("login"))

@app.route("/dashboard")
@login_required
def dashboard():
    c=connect()
    counts=[c.execute("SELECT count(*) FROM companies").fetchone()[0],
            c.execute("SELECT count(*) FROM drafts").fetchone()[0],
            c.execute("SELECT count(*) FROM drafts WHERE status='Pending approval'").fetchone()[0],
            c.execute("SELECT count(*) FROM drafts WHERE status='Approved'").fetchone()[0]]
    recent=c.execute("""SELECT d.*,co.name company FROM drafts d LEFT JOIN companies co ON co.id=d.company_id ORDER BY d.id DESC LIMIT 5""").fetchall(); c.close()
    body="<h2>Dashboard</h2><div class='grid'>"
    for label,n in zip(["Companies","Drafts","Pending approval","Approved"],counts): body+=f"<div class='card'><div class='muted'>{label}</div><div class='num'>{n}</div></div>"
    body+="</div><div class='card'><h3>Quick actions</h3><a class='btn' href='/companies'>Add company</a> <a class='btn' href='/drafts/new'>Generate content</a></div><div class='card'><h3>Recent drafts</h3>"
    for d in recent: body+=f"<p><b>{d['title']}</b> · {d['company'] or 'No company'} · <span class='tag'>{d['status']}</span></p>"
    body+="</div>"
    return layout(body)

@app.route("/companies",methods=["GET","POST"])
@login_required
def companies():
    c=connect()
    if request.method=="POST":
        name=request.form.get("name","").strip(); website=request.form.get("website","").strip(); notes=request.form.get("notes","").strip()
        if name: c.execute("INSERT INTO companies(name,website,notes) VALUES(?,?,?)",(name,website,notes)); c.commit()
    rows=c.execute("SELECT * FROM companies ORDER BY name").fetchall(); c.close()
    body="""<div class="card"><h2>Company management</h2><form method="post"><label>Company name</label><input name="name" required>
    <label>Official website</label><input name="website" placeholder="https://example.com"><label>Verified company/product facts</label><textarea name="notes" placeholder="Only facts you have verified"></textarea><button>Add company</button></form></div><div class="card"><h3>Companies</h3>"""
    for r in rows: body+=f"<p><b>{r['name']}</b> · {r['website'] or 'No website'}<br><span class='muted'>{r['notes']}</span></p><hr>"
    body+="</div>"
    return layout(body)

def make_content(title, company, kind, length, facts):
    # Uses the OpenAI API only when a key is configured.
    key=os.environ.get("OPENAI_API_KEY")
    if not key: return None, "AI is not connected yet. Add an OPENAI_API_KEY in your hosting environment."
    try:
        from openai import OpenAI
        client=OpenAI(api_key=key)
        prompt=("Write a useful, natural, original "+kind+" of approximately "+str(length)+" words. "
        "Use only the supplied facts; do not invent product features, customer experiences, ratings, "
        "testimonials, guarantees, or claims. If facts are missing, say what needs verification. "
        "Do not present fictional customer reviews as genuine. Include clear headings.\n"
        f"Company: {company}\nTitle: {title}\nVerified facts: {facts}")
        result=client.responses.create(model=os.environ.get("OPENAI_MODEL","gpt-4.1-mini"),input=prompt)
        return result.output_text, None
    except Exception as e:
        return None, "AI generation failed. Check API key, billing and model settings. Details: "+str(e)[:220]

@app.route("/drafts/new",methods=["GET","POST"])
@login_required
def new_draft():
    c=connect(); companies=c.execute("SELECT * FROM companies ORDER BY name").fetchall()
    if request.method=="POST":
        co=c.execute("SELECT * FROM companies WHERE id=?",(request.form.get("company_id"),)).fetchone()
        title=request.form.get("title","").strip(); facts=request.form.get("facts","").strip()
        kind=request.form.get("kind","Blog article"); length=request.form.get("length","700")
        if co and title and facts:
            content,error=make_content(title,co["name"],kind,int(length),facts)
            if error: flash(error)
            else:
                now=datetime.now().isoformat(timespec="minutes")
                c.execute("INSERT INTO drafts(company_id,title,content,status,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                          (co["id"],title,content,"Draft",now,now)); c.commit()
                c.close(); return redirect(url_for("drafts"))
    c.close()
    opts="".join(f"<option value='{x['id']}'>{x['name']}</option>" for x in companies)
    body=f"""<div class="card"><h2>AI content generator</h2><form method="post">
    <label>Company</label><select name="company_id" required>{opts}</select>
    <label>Content title</label><input name="title" required>
    <label>Content type</label><select name="kind"><option>Blog article</option><option>Product description</option><option>Customer support article</option><option>Social media post</option></select>
    <label>Approximate length</label><select name="length"><option value="500">500 words</option><option value="700" selected>700 words</option><option value="1000">1000 words</option></select>
    <label>Verified facts and source information</label><textarea name="facts" required placeholder="Paste official product/company facts here"></textarea>
    <button>Generate AI draft</button></form><p class="muted">Requires an OpenAI API key configured securely by the site owner.</p></div>"""
    return layout(body)

@app.route("/drafts")
@login_required
def drafts():
    c=connect(); rows=c.execute("SELECT d.*,co.name company FROM drafts d LEFT JOIN companies co ON co.id=d.company_id ORDER BY d.id DESC").fetchall(); c.close()
    body="<h2>Draft library</h2>"
    for d in rows:
        body+=f"""<div class="card"><h3>{d['title']}</h3><p class="muted">{d['company'] or 'No company'} · <span class="tag">{d['status']}</span> · {len(d['content'].split())} words</p><p>{d['content'][:450].replace('<','&lt;')}...</p><a class="btn" href="/draft/{d['id']}">Open draft</a></div>"""
    return layout(body)

@app.route("/draft/<int:did>",methods=["GET","POST"])
@login_required
def draft_detail(did):
    c=connect(); d=c.execute("SELECT * FROM drafts WHERE id=?",(did,)).fetchone()
    if not d: c.close(); return redirect(url_for("drafts"))
    if request.method=="POST":
        content=request.form.get("content",""); action=request.form.get("action")
        status="Pending approval" if action=="submit" else d["status"]
        c.execute("UPDATE drafts SET content=?,status=?,updated_at=? WHERE id=?",(content,status,datetime.now().isoformat(timespec="minutes"),did)); c.commit()
        c.close(); return redirect(url_for("draft_detail",did=did))
    c.close()
    safe=d["content"].replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")
    body=f"""<div class="card"><h2>{d['title']}</h2><p class="tag">{d['status']}</p><form method="post"><textarea name="content">{safe}</textarea><button name="action" value="save">Save edits</button> <button name="action" value="submit">Submit for approval</button></form></div>"""
    return layout(body)

if __name__=="__main__":
    init_db()
    app.run(host="0.0.0.0",port=int(os.environ.get("PORT",5000)))
