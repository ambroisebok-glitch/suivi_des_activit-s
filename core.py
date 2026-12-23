"""Noyau de SA-TH : base de données, rapports, PDF, membres et e-mails (sans Streamlit)."""
import hashlib
import hmac
import io
import os
import re
import secrets
import smtplib
import sqlite3
import ssl
import unicodedata
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

DB = os.environ.get("SATH_DB", "sath.db")
CR = {"gombo": "Gombo", "patate": "Patate douce"}
DEF_DAYS = {"gombo": 60, "patate": 120}
BUD_CROPS = {"global": "Global (toutes cultures)", **CR}
EXP_CROPS = {**CR, "commun": "Commun aux deux cultures"}
CROP_ALL = {**CR, "global": "Global", "commun": "Commun", "general": "Général"}
PHOTO_CROPS = {**CR, "general": "Général / autre"}
CATS = ["Semences", "Main-d'œuvre", "Engrais", "Traitement", "Irrigation",
        "Transport", "Outillage", "Autre"]
FREQS = {"jour": "Rapport du jour (envoyé le lendemain matin)",
         "semaine": "Rapport de la semaine (envoyé le lundi)",
         "mois": "Rapport du mois (envoyé le 1er du mois suivant)"}
REPORT_HEAD = ["Type", "Date", "Culture", "Détail", "Saisi par"]


# ---------- base de données (SQLite par défaut, PostgreSQL si DATABASE_URL) ----------
def use_pg():
    return bool(os.environ.get("DATABASE_URL"))


_pool = None
_pool_url = None


def _pg_pool():
    global _pool, _pool_url
    url = os.environ["DATABASE_URL"]
    if _pool is None or _pool_url != url:
        from psycopg2.pool import ThreadedConnectionPool
        _pool = ThreadedConnectionPool(1, 5, url)
        _pool_url = url
    return _pool


def _exec(sql, args=(), fetch=False):
    if not use_pg():
        with closing(sqlite3.connect(DB)) as c:
            cur = c.execute(sql, args)
            out = cur.fetchall() if fetch else None
            n = cur.rowcount
            c.commit()
            return out, n
    import psycopg2
    sql = sql.replace("?", "%s")
    args = tuple(psycopg2.Binary(a) if isinstance(a, (bytes, bytearray)) else a for a in args)
    for attempt in (0, 1):
        pool = _pg_pool()
        conn = pool.getconn()
        bad = False
        try:
            conn.autocommit = True
            with conn.cursor() as cur:
                cur.execute(sql, args)
                out = cur.fetchall() if fetch else None
                if out:
                    out = [tuple(bytes(v) if isinstance(v, memoryview) else v for v in r) for r in out]
                return out, cur.rowcount
        except (psycopg2.OperationalError, psycopg2.InterfaceError):
            bad = True
            if attempt:
                raise
        finally:
            pool.putconn(conn, close=bad)


def run(sql, args=()):
    return _exec(sql, args)[1]


def rows(sql, args=()):
    return _exec(sql, args, fetch=True)[0]


_ready = set()


def ensure_db():
    key = (use_pg(), os.environ.get("DATABASE_URL", DB))
    if key in _ready:
        return
    pk = "SERIAL PRIMARY KEY" if use_pg() else "INTEGER PRIMARY KEY AUTOINCREMENT"
    num = "DOUBLE PRECISION"
    blob = "BYTEA" if use_pg() else "BLOB"
    for s_ in (
        "CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT)",
        f"CREATE TABLE IF NOT EXISTS projects(id {pk}, name TEXT, site TEXT, descr TEXT, d_start TEXT, d_end TEXT, status TEXT)",
        f"CREATE TABLE IF NOT EXISTS budgets(id {pk}, d TEXT, crop TEXT, amount {num}, note TEXT, author TEXT, project INTEGER)",
        f"CREATE TABLE IF NOT EXISTS expenses(id {pk}, d TEXT, crop TEXT, cat TEXT, label TEXT, amount {num}, author TEXT, project INTEGER)",
        f"CREATE TABLE IF NOT EXISTS activities(id {pk}, d TEXT, crop TEXT, text TEXT, author TEXT, project INTEGER)",
        f"CREATE TABLE IF NOT EXISTS incidents(id {pk}, d TEXT, crop TEXT, text TEXT, author TEXT, project INTEGER)",
        f"CREATE TABLE IF NOT EXISTS photos(id {pk}, project INTEGER, d TEXT, crop TEXT, ident TEXT, caption TEXT, author TEXT, thumb {blob}, img {blob})",
        f"CREATE TABLE IF NOT EXISTS messages(id {pk}, ts TEXT, author TEXT, text TEXT)",
        "CREATE TABLE IF NOT EXISTS members(email TEXT PRIMARY KEY, name TEXT, role TEXT, freq TEXT)",
        "CREATE TABLE IF NOT EXISTS logincodes(email TEXT PRIMARY KEY, code TEXT, expires TEXT, tries INTEGER, sent TEXT)",
        "CREATE TABLE IF NOT EXISTS devices(token TEXT PRIMARY KEY, email TEXT, created TEXT, expires TEXT, last_used TEXT)",
        f"CREATE TABLE IF NOT EXISTS users(email TEXT PRIMARY KEY, prenom TEXT, nom TEXT, pwd TEXT, photo {blob}, status TEXT, created TEXT, last_login TEXT, fails INTEGER, locked TEXT)",
    ):
        run(s_)
    for t in ("budgets", "expenses", "activities", "incidents"):
        for col, typ in (("author", "TEXT"), ("project", "INTEGER")):
            if use_pg():
                run(f"ALTER TABLE {t} ADD COLUMN IF NOT EXISTS {col} {typ}")
            elif col not in [r[1] for r in rows(f"PRAGMA table_info({t})")]:
                run(f"ALTER TABLE {t} ADD COLUMN {col} {typ}")
    if use_pg():
        run("ALTER TABLE messages ADD COLUMN IF NOT EXISTS email TEXT")
    elif "email" not in [r[1] for r in rows("PRAGMA table_info(messages)")]:
        run("ALTER TABLE messages ADD COLUMN email TEXT")
    if not rows("SELECT id FROM projects LIMIT 1"):
        run("INSERT INTO projects(name,site,descr,d_start,d_end,status) VALUES(?,?,?,?,?,?)",
            ("Projet principal", "", "", "", "", "actif"))
    d = rows("SELECT MIN(id) FROM projects")[0][0]
    for t in ("budgets", "expenses", "activities", "incidents"):
        run(f"UPDATE {t} SET project=? WHERE project IS NULL", (d,))
    for k in CR:
        for f in ("sow", "days"):
            old = get(f"{f}_{k}")
            if old and not get(f"{f}_{d}_{k}"):
                put(f"{f}_{d}_{k}", old)
    seed_members()
    _ready.add(key)


def get(k, default=""):
    r = rows("SELECT v FROM settings WHERE k=?", (k,))
    return r[0][0] if r else default


def put(k, v):
    run("INSERT INTO settings(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, str(v)))


def total(table, where="", args=()):
    return rows(f"SELECT COALESCE(SUM(amount),0) FROM {table} {where}", args)[0][0]


# ---------- utilitaires ----------
def money(x):
    return f"{x:,.0f}".replace(",", " ") + " FCFA"


def fdate(s):
    return date.fromisoformat(s).strftime("%d/%m/%Y") if s else "—"


def harvest(pid, k):
    sow = get(f"sow_{pid}_{k}")
    if not sow:
        return None
    return date.fromisoformat(sow) + timedelta(days=int(get(f"days_{pid}_{k}", DEF_DAYS[k])))


def projects(active_only=True):
    q = "SELECT id,name,site,descr,d_start,d_end,status FROM projects"
    if active_only:
        q += " WHERE status<>'archive'"
    return [{"id": i, "name": n or "", "site": si or "", "descr": de or "", "start": a or "", "end": b or "",
             "status": st or "actif"} for i, n, si, de, a, b, st in rows(q + " ORDER BY id")]


def get_project(pid):
    r = [p for p in projects(False) if p["id"] == pid]
    return r[0] if r else None


def pname(pid):
    p = get_project(pid)
    return p["name"] if p else "Projet"


def save_project(pid, name, site, descr, d_start, d_end, status="actif"):
    if pid:
        run("UPDATE projects SET name=?,site=?,descr=?,d_start=?,d_end=?,status=? WHERE id=?",
            (name.strip(), site.strip(), descr.strip(), d_start, d_end, status, pid))
        return pid
    run("INSERT INTO projects(name,site,descr,d_start,d_end,status) VALUES(?,?,?,?,?,?)",
        (name.strip(), site.strip(), descr.strip(), d_start, d_end, status))
    return rows("SELECT MAX(id) FROM projects")[0][0]


def ptotal(pid, table, crop=None):
    if crop:
        return total(table, "WHERE project=? AND crop=?", (pid, crop))
    return total(table, "WHERE project=?", (pid,))


def period(kind, ref):
    if kind == "Jour":
        return ref, ref
    if kind == "Semaine":
        s = ref - timedelta(days=ref.weekday())
        return s, s + timedelta(days=6)
    s = ref.replace(day=1)
    e = (s.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    return s, e


def alerts(pid):
    out = []
    for k, n in CR.items():
        h = harvest(pid, k)
        if h:
            d = (h - date.today()).days
            if 0 <= d <= 7:
                out.append(f"{n} : récolte probable dans {d} jour(s) ({h:%d/%m/%Y}).")
            elif d < 0:
                out.append(f"{n} : la date de récolte probable ({h:%d/%m/%Y}) est dépassée de {-d} jour(s).")
        b, sp = ptotal(pid, "budgets", k), ptotal(pid, "expenses", k)
        if b and sp > b:
            out.append(f"Budget {n} dépassé : {money(sp)} dépensés pour {money(b)} prévus.")
    tb, te = ptotal(pid, "budgets"), ptotal(pid, "expenses")
    if tb and te > tb:
        out.append(f"Budget global dépassé de {money(te - tb)}.")
    elif tb and (tb - te) < 0.1 * tb:
        out.append(f"Il ne reste que {money(tb - te)} sur le budget global (moins de 10 %).")
    return out


# ---------- photos ----------
def photo_code(i):
    return f"PH-{int(i):04d}"


def process_image(raw):
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")

    def jpg(img, size, q):
        c = img.copy()
        c.thumbnail((size, size))
        b = io.BytesIO()
        c.save(b, "JPEG", quality=q, optimize=True)
        return b.getvalue()
    return jpg(im, 1280, 80), jpg(im, 360, 72)


def add_photo(pid, d, crop, ident, caption, author, raw):
    img, th = process_image(raw)
    run("INSERT INTO photos(project,d,crop,ident,caption,author,thumb,img) VALUES(?,?,?,?,?,?,?,?)",
        (pid, d, crop, (ident or "").strip(), (caption or "").strip(), author, th, img))
    return rows("SELECT MAX(id) FROM photos")[0][0]


def list_photos(pid):
    return [{"id": i, "d": d, "crop": c, "ident": ident or "", "caption": cap or "", "author": au or "—"}
            for i, d, c, ident, cap, au in rows(
                "SELECT id,d,crop,ident,caption,author FROM photos WHERE project=? ORDER BY d DESC,id DESC", (pid,))]


def photo_thumbs(ids):
    if not ids:
        return {}
    q = ",".join("?" * len(ids))
    return {i: t for i, t in rows(f"SELECT id,thumb FROM photos WHERE id IN ({q})", tuple(ids))}


def get_photo(i):
    r = rows("SELECT img FROM photos WHERE id=?", (i,))
    return r[0][0] if r else None


def delete_photo(i):
    run("DELETE FROM photos WHERE id=?", (i,))


def photos_pdf(pid, photos, limit=60):
    from PIL import Image
    from reportlab.platypus import Image as RLImage
    sty = getSampleStyleSheet()
    cell = ParagraphStyle("cap", parent=sty["BodyText"], fontSize=8, leading=10)
    shown = photos[:limit]
    th = photo_thumbs([p["id"] for p in shown])
    cells = []
    for p in shown:
        im = Image.open(io.BytesIO(th[p["id"]]))
        w, h = im.size
        cap = (f"<b>{photo_code(p['id'])}</b> · {fdate(p['d'])} · {escape(PHOTO_CROPS.get(p['crop'], p['crop']))}"
               f"<br/>{escape(p['ident'] or '—')}<br/>{escape(p['caption'])} ({escape(p['author'])})")
        cells.append([RLImage(io.BytesIO(th[p["id"]]), width=230, height=230 * h / w), Paragraph(cap, cell)])
    grid = [cells[i:i + 2] for i in range(0, len(cells), 2)]
    if grid and len(grid[-1]) == 1:
        grid[-1].append("")
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=36, rightMargin=36, topMargin=36, bottomMargin=36)
    el = [Paragraph(f"SA-TH · {escape(pname(pid))} · Photos de terrain", sty["Title"]),
          Paragraph(f"Édité le {date.today():%d/%m/%Y} · {len(shown)} photo(s)"
                    + (f" sur {len(photos)}" if len(photos) > limit else ""), sty["Normal"]), Spacer(1, 10)]
    if grid:
        t = Table(grid, colWidths=[261, 261])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 0), (-1, -1), 10)]))
        el.append(t)
    else:
        el.append(Paragraph("Aucune photo.", sty["Normal"]))
    doc.build(el)
    return buf.getvalue()


# ---------- PDF ----------
def make_pdf(title, headers, data, foot=""):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=36, rightMargin=36, topMargin=36, bottomMargin=36)
    sty = getSampleStyleSheet()
    cell = ParagraphStyle("cell", parent=sty["BodyText"], fontSize=8.5, leading=10.5)
    el = [Paragraph(f"SA-TH · {escape(title)}", sty["Title"]),
          Paragraph(f"Édité le {date.today():%d/%m/%Y}", sty["Normal"]), Spacer(1, 12)]
    if data:
        tab = [[Paragraph(f"<b>{escape(h)}</b>", cell) for h in headers]]
        tab += [[Paragraph(escape(str(c)), cell) for c in r] for r in data]
        t = Table(tab, repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e3f1dc")),
                               ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9bb08f")),
                               ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        el.append(t)
    else:
        el.append(Paragraph("Aucune donnée.", sty["Normal"]))
    if foot:
        el += [Spacer(1, 10), Paragraph(f"<b>{escape(foot)}</b>", sty["Normal"])]
    doc.build(el)
    return buf.getvalue()


# ---------- rapports ----------
def report_data(kind, ref, pid):
    st_, e = period(kind, ref)
    si, ei = st_.isoformat(), e.isoformat()
    a = rows("SELECT d,crop,text,author FROM activities WHERE project=? AND d BETWEEN ? AND ? ORDER BY d", (pid, si, ei))
    x = rows("SELECT d,crop,cat,label,amount,author FROM expenses WHERE project=? AND d BETWEEN ? AND ? ORDER BY d", (pid, si, ei))
    i = rows("SELECT d,crop,text,author FROM incidents WHERE project=? AND d BETWEEN ? AND ? ORDER BY d", (pid, si, ei))
    ph = rows("SELECT id,d,crop,ident,caption,author FROM photos WHERE project=? AND d BETWEEN ? AND ? ORDER BY d,id", (pid, si, ei))
    data = ([["Activité", fdate(d), CR.get(c, c), t, au or "—"] for d, c, t, au in a]
            + [["Dépense", fdate(d), CROP_ALL.get(c, c), f"{ct} {lb} : {money(am)}".replace("  ", " "), au or "—"]
               for d, c, ct, lb, am, au in x]
            + [["Imprévu", fdate(d), CR.get(c, c), t, au or "—"] for d, c, t, au in i]
            + [["Photo", fdate(d), CROP_ALL.get(c, c), " · ".join(v for v in (photo_code(pi), idt, cap) if v), au or "—"]
               for pi, d, c, idt, cap, au in ph])
    return {"start": st_, "end": e, "a": a, "x": x, "i": i, "ph": ph, "spent": sum(r[4] for r in x), "data": data}


def report_pdf(kind, ref, pid):
    r = report_data(kind, ref, pid)
    title = f"{pname(pid)} · Rapport {kind.lower()} du {r['start']:%d/%m/%Y} au {r['end']:%d/%m/%Y}"
    tb, te = ptotal(pid, "budgets"), ptotal(pid, "expenses")
    foot = f"Dépenses de la période : {money(r['spent'])} · Solde du budget du projet : {money(tb - te)}"
    return title, make_pdf(title, REPORT_HEAD, r["data"], foot), r


# ---------- membres et identification ----------
def norm(e):
    return (e or "").strip().lower()


def valid_email(e):
    return bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", norm(e)))


def _split(v):
    return [norm(x) for x in re.split(r"[;,\s]+", v or "") if valid_email(x)]


def admin_emails():
    return set(_split(os.environ.get("ADMIN_EMAILS", "")))


def seed_members():
    """Ajoute les membres déclarés dans les Secrets (INITIAL_MEMBERS, ADMIN_EMAILS) s'ils sont absents."""
    for e in _split(os.environ.get("INITIAL_MEMBERS", "")):
        run("INSERT INTO members(email,name,role,freq) VALUES(?,?,?,?) ON CONFLICT(email) DO NOTHING",
            (e, "", "membre", "semaine"))
    for e in admin_emails():
        run("INSERT INTO members(email,name,role,freq) VALUES(?,?,?,?) ON CONFLICT(email) DO NOTHING",
            (e, "", "admin", "semaine"))


def members():
    return [{"email": e, "name": n or "", "role": r or "membre", "freq": f or ""}
            for e, n, r, f in rows("SELECT email,name,role,freq FROM members ORDER BY email")]


def get_member(email):
    r = rows("SELECT email,name,role,freq FROM members WHERE email=?", (norm(email),))
    return {"email": r[0][0], "name": r[0][1] or "", "role": r[0][2] or "membre", "freq": r[0][3] or ""} if r else None


def upsert_member(email, name, role, freq):
    run("INSERT INTO members(email,name,role,freq) VALUES(?,?,?,?) ON CONFLICT(email) DO UPDATE SET "
        "name=excluded.name, role=excluded.role, freq=excluded.freq", (norm(email), name.strip(), role, freq))


def delete_member(email):
    run("DELETE FROM members WHERE email=?", (norm(email),))
    run("DELETE FROM devices WHERE email=?", (norm(email),))


def is_admin(email):
    m = get_member(email)
    return norm(email) in admin_emails() or bool(m and m["role"] == "admin")


def is_preauthorized(email):
    """Adresse invitée par l'administrateur (ADMIN_EMAILS, INITIAL_MEMBERS ou liste des membres)."""
    return norm(email) in admin_emails() or get_member(email) is not None


def is_allowed(email):
    """Peut entrer : compte actif ET adresse présente dans la liste des membres."""
    u = get_user(email)
    return bool(u and u["status"] == "actif" and is_preauthorized(email))


def display_name(email):
    u = get_user(email)
    if u and (u["prenom"] or u["nom"]):
        return f"{u['prenom']} {u['nom']}".strip()
    m = get_member(email)
    return (m["name"] if m and m["name"] else norm(email).split("@")[0].replace(".", " ").title())


def enforcement_active():
    return (bool(admin_emails()) or rows("SELECT COUNT(*) FROM members")[0][0] > 0
            or rows("SELECT COUNT(*) FROM users")[0][0] > 0)


# ---------- comptes personnels ----------
PWD_MIN = 8
LOCK_MINUTES = 15
MAX_FAILS = 5


def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 200_000).hex()
    return f"{salt}${h}"


def check_pw(pw, stored):
    try:
        salt, h = stored.split("$")
        return hmac.compare_digest(hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 200_000).hex(), h)
    except Exception:
        return False


def avatar_image(raw):
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    w, h = im.size
    m = min(w, h)
    im = im.crop(((w - m) // 2, (h - m) // 2, (w - m) // 2 + m, (h - m) // 2 + m)).resize((256, 256))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=82, optimize=True)
    return b.getvalue()


def get_user(email):
    r = rows("SELECT email,prenom,nom,status,created,last_login,locked,fails FROM users WHERE email=?", (norm(email),))
    if not r:
        return None
    e, p, n, st_, c, ll, lk, f = r[0]
    return {"email": e, "prenom": p or "", "nom": n or "", "status": st_ or "attente", "created": c or "",
            "last_login": ll or "", "locked": lk or "", "fails": f or 0}


def user_photo(email):
    r = rows("SELECT photo FROM users WHERE email=?", (norm(email),))
    return r[0][0] if r and r[0][0] else None


def photos_by_email(emails):
    emails = [norm(e) for e in set(emails) if e]
    if not emails:
        return {}
    q = ",".join("?" * len(emails))
    return {e: p for e, p in rows(f"SELECT email,photo FROM users WHERE email IN ({q}) AND photo IS NOT NULL", tuple(emails)) if p}


def register_user(email, prenom, nom, password, photo=None):
    """Crée un compte. Retourne « actif » (adresse invitée) ou « attente » (à approuver par un administrateur)."""
    email = norm(email)
    if get_user(email):
        raise ValueError("compte existant")
    status = "actif" if is_preauthorized(email) else "attente"
    run("INSERT INTO users(email,prenom,nom,pwd,photo,status,created,fails) VALUES(?,?,?,?,?,?,?,?)",
        (email, prenom.strip(), nom.strip(), hash_pw(password), avatar_image(photo) if photo else None,
         status, _now().isoformat(), 0))
    if status == "actif" and not get_member(email):
        upsert_member(email, f"{prenom} {nom}".strip(), "admin" if email in admin_emails() else "membre", "semaine")
    return status


def login_user(email, password):
    """Retourne « ok », « bad », « locked », « pending » ou « noaccess »."""
    email = norm(email)
    u = get_user(email)
    if not u:
        hash_pw(password or "x")  # temps de réponse comparable
        return "bad"
    if u["locked"] and _now() < datetime.fromisoformat(u["locked"]):
        return "locked"
    stored = rows("SELECT pwd FROM users WHERE email=?", (email,))[0][0]
    if not check_pw(password or "", stored):
        fails = u["fails"] + 1
        if fails >= MAX_FAILS:
            run("UPDATE users SET fails=0, locked=? WHERE email=?",
                ((_now() + timedelta(minutes=LOCK_MINUTES)).isoformat(), email))
            return "locked"
        run("UPDATE users SET fails=? WHERE email=?", (fails, email))
        return "bad"
    if u["status"] != "actif":
        return "pending"
    if not is_preauthorized(email):
        return "noaccess"
    run("UPDATE users SET fails=0, locked=NULL, last_login=? WHERE email=?", (_now().isoformat(), email))
    return "ok"


def set_password(email, password):
    run("UPDATE users SET pwd=?, fails=0, locked=NULL WHERE email=?", (hash_pw(password), norm(email)))


def change_password(email, old, new):
    r = rows("SELECT pwd FROM users WHERE email=?", (norm(email),))
    if not r or not check_pw(old or "", r[0][0]):
        return False
    set_password(email, new)
    return True


def update_profile(email, prenom, nom, photo=None, remove_photo=False):
    run("UPDATE users SET prenom=?, nom=? WHERE email=?", (prenom.strip(), nom.strip(), norm(email)))
    if photo:
        run("UPDATE users SET photo=? WHERE email=?", (avatar_image(photo), norm(email)))
    elif remove_photo:
        run("UPDATE users SET photo=NULL WHERE email=?", (norm(email),))
    m = get_member(email)
    if m:
        upsert_member(email, f"{prenom} {nom}".strip(), m["role"], m["freq"])


def pending_users():
    return [{"email": e, "prenom": p or "", "nom": n or "", "created": c or ""}
            for e, p, n, c in rows("SELECT email,prenom,nom,created FROM users WHERE status='attente' ORDER BY created")]


def approve_user(email):
    u = get_user(email)
    if not u:
        return
    run("UPDATE users SET status='actif' WHERE email=?", (norm(email),))
    upsert_member(email, f"{u['prenom']} {u['nom']}".strip(), "membre", "semaine")


def reject_user(email):
    run("DELETE FROM users WHERE email=? AND status='attente'", (norm(email),))


def has_account(email):
    return get_user(email) is not None


def revoke_all_devices(email):
    run("DELETE FROM devices WHERE email=?", (norm(email),))


def notify_admins_new_user(email, prenom, nom):
    if not smtp_ready():
        return
    dest = admin_emails() | {m["email"] for m in members() if m["role"] == "admin"}
    corps = (f"{prenom} {nom} ({email}) demande l'accès à SA-TH.\n\n"
             "Ouvrez « Membres & rapports » pour approuver ou refuser cette demande."
             + (f"\n\n{os.environ['APP_URL']}" if os.environ.get("APP_URL") else ""))
    for a in dest:
        try:
            send_mail(a, "SA-TH · Nouvelle demande de compte", corps)
        except Exception:
            pass


def notify_user_approved(email):
    if not smtp_ready():
        return
    try:
        send_mail(norm(email), "SA-TH · Votre compte est approuvé",
                  "Votre compte SA-TH a été approuvé : vous pouvez vous connecter avec votre adresse e-mail et votre mot de passe."
                  + (f"\n\n{os.environ['APP_URL']}" if os.environ.get("APP_URL") else ""))
    except Exception:
        pass


# ---------- e-mails ----------
def smtp_ready():
    return all(os.environ.get(k) for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"))


def send_mail(to, subject, body, attachments=()):
    msg = EmailMessage()
    msg["From"] = os.environ.get("SMTP_FROM") or os.environ["SMTP_USER"]
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    for name, data in attachments:
        msg.add_attachment(data, maintype="application", subtype="pdf", filename=name)
    host, port = os.environ["SMTP_HOST"], int(os.environ.get("SMTP_PORT", "465"))
    ctx = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(host, port, context=ctx, timeout=30) as s:
            s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
            s.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=30) as s:
            s.starttls(context=ctx)
            s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
            s.send_message(msg)


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _hash(code, email):
    return hashlib.sha256(f"{code}|{email}|{os.environ.get('APP_SECRET', 'sath')}".encode()).hexdigest()


def request_code(email, purpose="reset"):
    """Envoie un code à 6 chiffres. purpose : « register » (nouvelle adresse) ou « reset » (compte existant).
    Retourne sent | throttled | unknown | error."""
    email = norm(email)
    if not valid_email(email) or (purpose == "register") == bool(get_user(email)):
        return "unknown"
    r = rows("SELECT sent FROM logincodes WHERE email=?", (email,))
    if r and r[0][0] and (_now() - datetime.fromisoformat(r[0][0])).total_seconds() < 60:
        return "throttled"
    code = f"{secrets.randbelow(10 ** 6):06d}"
    run("INSERT INTO logincodes(email,code,expires,tries,sent) VALUES(?,?,?,?,?) ON CONFLICT(email) DO UPDATE SET "
        "code=excluded.code, expires=excluded.expires, tries=0, sent=excluded.sent",
        (email, _hash(code, email), (_now() + timedelta(minutes=10)).isoformat(), 0, _now().isoformat()))
    try:
        send_mail(email, "SA-TH · Votre code de vérification",
                  f"Votre code de vérification SA-TH : {code}\n\nIl est valable 10 minutes. "
                  "Si vous n'êtes pas à l'origine de cette demande, ignorez ce message.")
    except Exception:
        return "error"
    return "sent"


def verify_code(email, code):
    email = norm(email)
    r = rows("SELECT code,expires,tries FROM logincodes WHERE email=?", (email,))
    if not r:
        return False
    h, exp, tries = r[0]
    if (tries or 0) >= 5 or _now() > datetime.fromisoformat(exp):
        return False
    run("UPDATE logincodes SET tries=COALESCE(tries,0)+1 WHERE email=?", (email,))
    if hmac.compare_digest(h, _hash((code or "").strip(), email)):
        run("DELETE FROM logincodes WHERE email=?", (email,))
        return True
    return False


# ---------- appareils de confiance (« rester connecté ») ----------
DEVICE_DAYS = 90


def _thash(t):
    return hashlib.sha256(f"tok|{t}|{os.environ.get('APP_SECRET', 'sath')}".encode()).hexdigest()


def create_device_token(email, days=DEVICE_DAYS):
    t = secrets.token_urlsafe(32)
    now = _now()
    run("DELETE FROM devices WHERE expires<?", (now.isoformat(),))
    run("INSERT INTO devices(token,email,created,expires,last_used) VALUES(?,?,?,?,?)",
        (_thash(t), norm(email), now.isoformat(), (now + timedelta(days=days)).isoformat(), now.isoformat()))
    return t


def check_device_token(t, days=DEVICE_DAYS):
    """Retourne l'e-mail du membre si le jeton est valide (et prolonge sa durée), sinon None."""
    if not t or len(t) < 20:
        return None
    r = rows("SELECT email,expires FROM devices WHERE token=?", (_thash(t),))
    if not r or _now() > datetime.fromisoformat(r[0][1]) or not is_allowed(r[0][0]):
        return None
    now = _now()
    run("UPDATE devices SET last_used=?, expires=? WHERE token=?",
        (now.isoformat(), (now + timedelta(days=days)).isoformat(), _thash(t)))
    return r[0][0]


def revoke_device_token(t):
    if t:
        run("DELETE FROM devices WHERE token=?", (_thash(t),))


# ---------- envoi des rapports ----------
def slug(t):
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()
    return re.sub(r"\W+", "_", t).strip("_") or "projet"


def send_report(kind, ref, recipients, pids=None, skip_empty=True):
    pids = pids or [p["id"] for p in projects()]
    atts, lines = [], []
    for pid in pids:
        title, pdf, r = report_pdf(kind, ref, pid)
        if skip_empty and not r["data"]:
            continue
        atts.append((f"SA-TH_{slug(pname(pid))}_rapport_{kind.lower()}_{r['start']}.pdf", pdf))
        lines += [pname(pid), f"  Activités : {len(r['a'])} · Dépenses : {money(r['spent'])} · "
                              f"Imprévus : {len(r['i'])} · Photos : {len(r['ph'])}", ""]
    if not atts:
        return 0, ["aucune donnée à envoyer"]
    st_, e = period(kind, ref)
    subject = f"SA-TH · Rapport {kind.lower()} du {st_:%d/%m/%Y} au {e:%d/%m/%Y}"
    body = "\n".join([subject, ""] + lines + ["Le détail figure dans le(s) PDF joint(s)."]
                      + ([f"", f"Ouvrir SA-TH : {os.environ['APP_URL']}"] if os.environ.get("APP_URL") else []))
    sent, errors = 0, []
    for to in recipients:
        try:
            send_mail(to, subject, body, atts)
            sent += 1
        except Exception as ex:
            errors.append(f"{to} : {ex}")
    return sent, errors


def target_period(kind, today):
    if kind == "jour":
        d = today - timedelta(days=1)
        return d, d
    if kind == "semaine":
        s = today - timedelta(days=today.weekday() + 7)
        return s, s + timedelta(days=6)
    e = today.replace(day=1) - timedelta(days=1)
    return e.replace(day=1), e


def send_due_reports(today=None):
    """Envoie les rapports dus (veille, semaine passée, mois passé) une seule fois, même si
    plusieurs processus appellent cette fonction en même temps. Retourne un journal en texte."""
    ensure_db()
    today = today or date.today()
    log = []
    for kind in ("jour", "semaine", "mois"):
        s, e = target_period(kind, today)
        key, end = f"sent_{kind}", e.isoformat()
        if run("INSERT INTO settings(k,v) VALUES(?,?) ON CONFLICT(k) DO NOTHING", (key, end)) == 1:
            log.append(f"{kind} : suivi initialisé, premier envoi à la prochaine période.")
            continue
        prev = get(key)
        if run("UPDATE settings SET v=? WHERE k=? AND v<?", (end, key, end)) != 1:
            continue
        rec = [m["email"] for m in members() if kind in m["freq"].split(",")]
        has = any(report_data(kind.capitalize(), s, p["id"])["data"] for p in projects())
        if not rec or not has:
            log.append(f"{kind} : rien à envoyer ({'aucun destinataire' if not rec else 'aucune donnée'}).")
            continue
        if not smtp_ready():
            put(key, prev)
            log.append(f"{kind} : envoi impossible, SMTP non configuré.")
            continue
        sent, errs = send_report(kind.capitalize(), s, rec)
        if not sent:
            put(key, prev)
        log.append(f"{kind} : {sent} e-mail(s) envoyé(s)" + (f", erreurs : {'; '.join(errs)}" if errs else "."))
    return log
