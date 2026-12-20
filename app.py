"""SA-TH : plateforme de suivi agricole (gombo et patate douce)."""
import hmac
import io
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta
from xml.sax.saxutils import escape

import pandas as pd
import streamlit as st
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

st.set_page_config(page_title="SA-TH · Suivi agricole", page_icon="🌱", layout="wide")

DB = "sath.db"
CR = {"gombo": "Gombo", "patate": "Patate douce"}
DEF_DAYS = {"gombo": 60, "patate": 120}
BUD_CROPS = {"global": "Global (toutes cultures)", **CR}
EXP_CROPS = {**CR, "commun": "Commun aux deux cultures"}
CROP_ALL = {**CR, "global": "Global", "commun": "Commun"}
CATS = ["Semences", "Main-d'œuvre", "Engrais", "Traitement", "Irrigation",
        "Transport", "Outillage", "Autre"]

LOGO = ('<svg width="46" height="46" viewBox="0 0 64 64"><circle cx="32" cy="32" r="30" fill="#2f7d32"/>'
        '<path d="M8 48h48v8H8z" fill="#7a4e2a" opacity=".9"/>'
        '<path d="M32 50V28" stroke="#fff" stroke-width="3" stroke-linecap="round"/>'
        '<path d="M32 34C32 22 22 16 12 18c0 11 8 17 20 16z" fill="#b6e388"/>'
        '<path d="M32 28c0-10 8-16 20-14 0 11-8 17-20 14z" fill="#e3f7c6"/>'
        '<circle cx="48" cy="14" r="5" fill="#f7c948"/></svg>')

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS budgets(id INTEGER PRIMARY KEY AUTOINCREMENT, d TEXT, crop TEXT, amount REAL, note TEXT, author TEXT);
CREATE TABLE IF NOT EXISTS expenses(id INTEGER PRIMARY KEY AUTOINCREMENT, d TEXT, crop TEXT, cat TEXT, label TEXT, amount REAL, author TEXT);
CREATE TABLE IF NOT EXISTS activities(id INTEGER PRIMARY KEY AUTOINCREMENT, d TEXT, crop TEXT, text TEXT, author TEXT);
CREATE TABLE IF NOT EXISTS incidents(id INTEGER PRIMARY KEY AUTOINCREMENT, d TEXT, crop TEXT, text TEXT, author TEXT);
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, author TEXT, text TEXT);
"""


# ---------- base de données ----------
def init_db():
    with closing(sqlite3.connect(DB)) as c:
        c.executescript(SCHEMA)
        for t in ("budgets", "expenses", "activities", "incidents"):
            cols = [r[1] for r in c.execute(f"PRAGMA table_info({t})")]
            if "author" not in cols:
                c.execute(f"ALTER TABLE {t} ADD COLUMN author TEXT")
        c.commit()


def run(sql, args=()):
    with closing(sqlite3.connect(DB)) as c:
        c.execute(sql, args)
        c.commit()


def rows(sql, args=()):
    with closing(sqlite3.connect(DB)) as c:
        return c.execute(sql, args).fetchall()


def get(k, default=""):
    r = rows("SELECT v FROM settings WHERE k=?", (k,))
    return r[0][0] if r else default


def put(k, v):
    run("INSERT INTO settings(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, str(v)))


def me():
    return (st.session_state.get("name") or "").strip() or "Anonyme"


def total(table, where="", args=()):
    return rows(f"SELECT COALESCE(SUM(amount),0) FROM {table} {where}", args)[0][0]


# ---------- utilitaires ----------
def money(x):
    return f"{x:,.0f}".replace(",", " ") + " FCFA"


def fdate(s):
    return date.fromisoformat(s).strftime("%d/%m/%Y") if s else "—"


def harvest(k):
    sow = get(f"sow_{k}")
    if not sow:
        return None
    return date.fromisoformat(sow) + timedelta(days=int(get(f"days_{k}", DEF_DAYS[k])))


def period(kind, ref):
    if kind == "Jour":
        return ref, ref
    if kind == "Semaine":
        s = ref - timedelta(days=ref.weekday())
        return s, s + timedelta(days=6)
    s = ref.replace(day=1)
    e = (s.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    return s, e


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


def pdf_button(label, key, title, headers, data, foot=""):
    st.download_button(f"⬇ {label}", make_pdf(title, headers, data, foot),
                       file_name=f"SA-TH_{key}_{date.today()}.pdf", mime="application/pdf", key=f"pdf_{key}")


def table_with_delete(table, df, key):
    st.dataframe(df, hide_index=True, width="stretch")
    if len(df):
        c1, c2 = st.columns([3, 1])
        i = c1.selectbox("Supprimer la ligne n°", df["N°"], key=f"sel_{key}")
        if c2.button("Supprimer", key=f"del_{key}"):
            run(f"DELETE FROM {table} WHERE id=?", (int(i),))
            st.rerun()


def alerts():
    out = []
    for k, n in CR.items():
        h = harvest(k)
        if h:
            d = (h - date.today()).days
            if 0 <= d <= 7:
                out.append(f"{n} : récolte probable dans {d} jour(s) ({h:%d/%m/%Y}).")
            elif d < 0:
                out.append(f"{n} : la date de récolte probable ({h:%d/%m/%Y}) est dépassée de {-d} jour(s).")
        b = total("budgets", "WHERE crop=?", (k,))
        s = total("expenses", "WHERE crop=?", (k,))
        if b and s > b:
            out.append(f"Budget {n} dépassé : {money(s)} dépensés pour {money(b)} prévus.")
    tb, te = total("budgets"), total("expenses")
    if tb and te > tb:
        out.append(f"Budget global dépassé de {money(te - tb)}.")
    elif tb and (tb - te) < 0.1 * tb:
        out.append(f"Il ne reste que {money(tb - te)} sur le budget global (moins de 10 %).")
    return out


def unread():
    me = st.session_state.get("name", "")
    return rows("SELECT COUNT(*) FROM messages WHERE id>? AND author<>?",
                (st.session_state.get("seen", 0), me or "Anonyme"))[0][0]


# ---------- pages ----------
def page_dashboard():
    st.header("Tableau de bord")
    tb, te = total("budgets"), total("expenses")
    a, b, c = st.columns(3)
    a.metric("Budget total", money(tb))
    b.metric("Dépenses", money(te))
    c.metric("Solde restant", money(tb - te))
    if tb:
        st.progress(min(te / tb, 1.0), text=f"{te / tb:.0%} du budget utilisé")
    else:
        st.info("Commencez par saisir votre budget dans « Budget & dépenses ».")
    for k, n in CR.items():
        st.subheader(n)
        h = harvest(k)
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Semis", fdate(get(f"sow_{k}")))
        c2.metric("Récolte probable", h.strftime("%d/%m/%Y") if h else "—")
        c3.metric("Jours restants", (h - date.today()).days if h else "—")
        c4.metric("Dépenses", money(total("expenses", "WHERE crop=?", (k,))))
    st.caption(f"{rows('SELECT COUNT(*) FROM activities')[0][0]} activité(s) notée(s) · "
               f"{rows('SELECT COUNT(*) FROM incidents')[0][0]} imprévu(s)")


def page_cultures():
    st.header("Cultures et imprévus")
    for k, n in CR.items():
        st.subheader(n)
        with st.form(f"form_{k}"):
            c1, c2 = st.columns(2)
            sow = get(f"sow_{k}")
            sd = c1.date_input("Date de semis", value=date.fromisoformat(sow) if sow else None,
                               format="DD/MM/YYYY", key=f"sd_{k}")
            days = c2.number_input("Cycle jusqu'à la récolte (jours)", 1, 400,
                                   int(get(f"days_{k}", DEF_DAYS[k])), key=f"dy_{k}")
            if st.form_submit_button("Enregistrer"):
                if sd:
                    put(f"sow_{k}", sd.isoformat())
                put(f"days_{k}", days)
                st.rerun()
        h = harvest(k)
        st.write(f"**Récolte probable :** {h:%d/%m/%Y}" if h else "Saisissez la date de semis.")
    st.subheader("Imprévus")
    with st.form("form_inc", clear_on_submit=True):
        c1, c2, c3 = st.columns([1, 1, 3])
        d = c1.date_input("Date", date.today(), format="DD/MM/YYYY")
        k = c2.selectbox("Culture", list(CR), format_func=CR.get)
        t = c3.text_input("Description (pluie, ravageurs, panne…)")
        if st.form_submit_button("Ajouter") and t.strip():
            run("INSERT INTO incidents(d,crop,text,author) VALUES(?,?,?,?)", (d.isoformat(), k, t.strip(), me()))
            st.rerun()
    r = rows("SELECT id,d,crop,text,author FROM incidents ORDER BY d DESC,id DESC")
    df = pd.DataFrame([(i, fdate(d), CR.get(c, c), t, au or "—") for i, d, c, t, au in r],
                      columns=["N°", "Date", "Culture", "Imprévu", "Saisi par"])
    table_with_delete("incidents", df, "inc")
    cult = [[CR[k], fdate(get(f"sow_{k}")), harvest(k).strftime("%d/%m/%Y") if harvest(k) else "—"] for k in CR]
    pdf_button("PDF cultures et imprévus", "cultures", "Cultures et imprévus", ["Culture", "Semis", "Récolte probable"],
               cult + [["—", "Imprévus", ""]] + [[x[1], x[2], x[3]] for x in df.values.tolist()])


def page_budget():
    st.header("Budget et dépenses")
    tb, te = total("budgets"), total("expenses")
    a, b, c = st.columns(3)
    a.metric("Budget total", money(tb))
    b.metric("Dépenses", money(te))
    c.metric("Solde restant", money(tb - te))
    st.subheader("Ajouter un budget")
    st.caption("Saisissez votre budget de départ, puis ajoutez d'autres montants quand vous recevez de nouveaux fonds.")
    with st.form("form_bud", clear_on_submit=True):
        c1, c2, c3, c4 = st.columns([1, 2, 1, 2])
        d = c1.date_input("Date", date.today(), format="DD/MM/YYYY")
        k = c2.selectbox("Affecté à", list(BUD_CROPS), format_func=BUD_CROPS.get)
        amt = c3.number_input("Montant (FCFA)", 0, step=500)
        note = c4.text_input("Note")
        if st.form_submit_button("Ajouter le budget") and amt > 0:
            run("INSERT INTO budgets(d,crop,amount,note,author) VALUES(?,?,?,?,?)", (d.isoformat(), k, amt, note.strip(), me()))
            st.rerun()
    r = rows("SELECT id,d,crop,amount,note,author FROM budgets ORDER BY d DESC,id DESC")
    dfb = pd.DataFrame([(i, fdate(d), CROP_ALL.get(c, c), money(a), n, au or "—") for i, d, c, a, n, au in r],
                       columns=["N°", "Date", "Affecté à", "Montant", "Note", "Saisi par"])
    table_with_delete("budgets", dfb, "bud")

    st.subheader("Nouvelle dépense")
    with st.form("form_exp", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        d = c1.date_input("Date", date.today(), format="DD/MM/YYYY", key="ed")
        k = c2.selectbox("Culture", list(EXP_CROPS), format_func=EXP_CROPS.get)
        cat = c3.selectbox("Catégorie", CATS)
        c4, c5 = st.columns([1, 3])
        amt = c4.number_input("Montant (FCFA)", 0, step=500, key="ea")
        lab = c5.text_input("Libellé")
        if st.form_submit_button("Ajouter la dépense") and amt > 0:
            run("INSERT INTO expenses(d,crop,cat,label,amount,author) VALUES(?,?,?,?,?,?)",
                (d.isoformat(), k, cat, lab.strip(), amt, me()))
            st.rerun()
    r = rows("SELECT id,d,crop,cat,label,amount,author FROM expenses ORDER BY d DESC,id DESC")
    dfe = pd.DataFrame([(i, fdate(d), CROP_ALL.get(c, c), ct, lb, money(a), au or "—") for i, d, c, ct, lb, a, au in r],
                       columns=["N°", "Date", "Culture", "Catégorie", "Libellé", "Montant", "Saisi par"])
    table_with_delete("expenses", dfe, "exp")
    foot = f"Budget total : {money(tb)} · Dépenses : {money(te)} · Solde : {money(tb - te)}"
    pdf_button("PDF des dépenses", "depenses", "Dépenses",
               ["Date", "Culture", "Catégorie", "Libellé", "Montant", "Saisi par"], dfe.drop(columns="N°").values.tolist(), foot)


def page_activites():
    st.header("Suivi des activités")
    with st.form("form_act", clear_on_submit=True):
        c1, c2, c3 = st.columns([1, 1, 3])
        d = c1.date_input("Date", date.today(), format="DD/MM/YYYY")
        k = c2.selectbox("Culture", list(CR), format_func=CR.get)
        t = c3.text_input("Ce qui a été fait (semis, désherbage, arrosage…)")
        if st.form_submit_button("Ajouter") and t.strip():
            run("INSERT INTO activities(d,crop,text,author) VALUES(?,?,?,?)", (d.isoformat(), k, t.strip(), me()))
            st.rerun()
    r = rows("SELECT id,d,crop,text,author FROM activities ORDER BY d DESC,id DESC")
    df = pd.DataFrame([(i, fdate(d), CR.get(c, c), t, au or "—") for i, d, c, t, au in r],
                      columns=["N°", "Date", "Culture", "Activité", "Saisi par"])
    table_with_delete("activities", df, "act")
    pdf_button("PDF du journal", "activites", "Journal des activités", ["Date", "Culture", "Activité", "Saisi par"],
               df.drop(columns="N°").values.tolist())


def page_rapports():
    st.header("Rapports")
    c1, c2 = st.columns(2)
    kind = c1.radio("Période", ["Jour", "Semaine", "Mois"], horizontal=True)
    ref = c2.date_input("Date de référence", date.today(), format="DD/MM/YYYY")
    s, e = period(kind, ref)
    st.caption(f"Du {s:%d/%m/%Y} au {e:%d/%m/%Y}")
    a = rows("SELECT d,crop,text,author FROM activities WHERE d BETWEEN ? AND ? ORDER BY d", (s.isoformat(), e.isoformat()))
    x = rows("SELECT d,crop,cat,label,amount,author FROM expenses WHERE d BETWEEN ? AND ? ORDER BY d", (s.isoformat(), e.isoformat()))
    i = rows("SELECT d,crop,text,author FROM incidents WHERE d BETWEEN ? AND ? ORDER BY d", (s.isoformat(), e.isoformat()))
    spent = sum(r[4] for r in x)
    m1, m2, m3 = st.columns(3)
    m1.metric("Activités", len(a))
    m2.metric("Dépenses", money(spent))
    m3.metric("Imprévus", len(i))
    data = ([["Activité", fdate(d), CR.get(c, c), t, au or "—"] for d, c, t, au in a]
            + [["Dépense", fdate(d), CROP_ALL.get(c, c), f"{ct} {lb} : {money(am)}".replace("  ", " "), au or "—"]
               for d, c, ct, lb, am, au in x]
            + [["Imprévu", fdate(d), CR.get(c, c), t, au or "—"] for d, c, t, au in i])
    if data:
        st.dataframe(pd.DataFrame(data, columns=["Type", "Date", "Culture", "Détail", "Saisi par"]), hide_index=True, width="stretch")
    else:
        st.info("Rien à signaler sur cette période.")
    pdf_button("PDF du rapport", "rapport", f"Rapport {kind.lower()} du {s:%d/%m/%Y} au {e:%d/%m/%Y}",
               ["Type", "Date", "Culture", "Détail", "Saisi par"], data, f"Dépenses de la période : {money(spent)}")


@st.fragment(run_every=5)
def chat_box():
    me = st.session_state.get("name") or "Anonyme"
    msgs = rows("SELECT id,ts,author,text FROM messages ORDER BY id DESC LIMIT 100")[::-1]
    box = st.container(height=420)
    with box:
        if not msgs:
            st.caption("Aucun message pour le moment.")
        for _, ts, au, tx in msgs:
            with st.chat_message("user" if au == me else "assistant", avatar="🧑‍🌾" if au == me else "🌱"):
                st.markdown(f"**{au}** · {ts}")
                st.write(tx)
    if msgs:
        st.session_state.seen = msgs[-1][0]


def page_discussion():
    st.header("Discussion")
    if not st.session_state.get("name"):
        st.info("Indiquez votre nom dans le menu de gauche pour signer vos messages.")
    chat_box()
    msg = st.chat_input("Écrire un message…")
    if msg and msg.strip():
        run("INSERT INTO messages(ts,author,text) VALUES(?,?,?)",
            (datetime.now().strftime("%d/%m %H:%M"), st.session_state.get("name") or "Anonyme", msg.strip()))
        st.rerun()


def page_notifications():
    st.header("Notifications")
    al = alerts()
    for t in al:
        st.warning(t, icon="🔔")
    n = unread()
    if n:
        st.info(f"{n} nouveau(x) message(s) dans la discussion.", icon="💬")
    if not al and not n:
        st.success("Aucune alerte pour le moment. Vous serez prévenu avant les récoltes et en cas de dépassement de budget.")


# ---------- application ----------
init_db()
if "seen" not in st.session_state:
    st.session_state.seen = rows("SELECT COALESCE(MAX(id),0) FROM messages")[0][0]

try:
    ACCESS_CODE = str(st.secrets.get("ACCESS_CODE", ""))
except Exception:
    ACCESS_CODE = ""
if ACCESS_CODE and not st.session_state.get("auth"):
    st.markdown(f'<div style="display:flex;align-items:center;gap:10px">{LOGO}<b style="font-size:26px;'
                f'color:#2f7d32">SA-TH</b></div>', unsafe_allow_html=True)
    pw = st.text_input("Code d'accès de la structure", type="password")
    if pw:
        if hmac.compare_digest(pw.encode(), ACCESS_CODE.encode()):
            st.session_state.auth = True
            st.rerun()
        st.error("Code incorrect.")
    st.stop()

PAGES = {"dashboard": ("🏠 Tableau de bord", page_dashboard), "cultures": ("🌿 Cultures", page_cultures),
         "budget": ("💰 Budget & dépenses", page_budget), "activites": ("📝 Activités", page_activites),
         "rapports": ("📊 Rapports", page_rapports), "discussion": ("💬 Discussion", page_discussion),
         "notifications": ("🔔 Notifications", page_notifications)}

with st.sidebar:
    st.markdown(f'<div style="display:flex;align-items:center;gap:10px">{LOGO}<div><b style="font-size:22px;'
                f'color:#2f7d32">SA-TH</b><br><small>Suivi agricole · Gombo & Patate douce</small></div></div>',
                unsafe_allow_html=True)
    st.text_input("Votre nom", key="name")
    if not st.session_state.get("name"):
        st.caption("⚠️ Indiquez votre nom : il sera associé à ce que vous saisissez.")
    nb_alerts, nb_msgs = len(alerts()), unread()

    def label(k):
        t = PAGES[k][0]
        if k == "notifications" and nb_alerts:
            t += f" ({nb_alerts})"
        if k == "discussion" and nb_msgs:
            t += f" ({nb_msgs})"
        return t

    page = st.radio("Menu", list(PAGES), format_func=label, label_visibility="collapsed")
    with st.expander("Sauvegarde des données"):
        with open(DB, "rb") as f:
            st.download_button("⬇ Sauvegarder (sath.db)", f.read(), "sath.db", "application/octet-stream")
        up = st.file_uploader("Restaurer une sauvegarde", type=["db"])
        if up is not None and st.button("Restaurer"):
            content = up.getvalue()
            if content.startswith(b"SQLite format 3"):
                with open(DB, "wb") as f:
                    f.write(content)
                st.rerun()
            else:
                st.error("Fichier invalide.")

shown = st.session_state.setdefault("toasted", set())
for a in alerts():
    if a not in shown:
        st.toast(a, icon="🔔")
        shown.add(a)

PAGES[page][1]()
