"""SA-TH : plateforme de suivi agricole (gombo et patate douce)."""
import hmac
import os
import threading
from datetime import date, datetime

import pandas as pd
import streamlit as st


def _ua_mobile():
    try:
        ua = st.context.headers.get("User-Agent", "")
    except Exception:
        ua = ""
    return any(x in ua for x in ("Mobi", "Android", "iPhone", "iPad"))


MOBILE_UA = _ua_mobile()
st.set_page_config(page_title="SA-TH · Suivi agricole", page_icon="🌱",
                   layout="centered" if MOBILE_UA else "wide",
                   initial_sidebar_state="collapsed" if MOBILE_UA else "auto")

for _k in ("DATABASE_URL", "SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM",
           "ADMIN_EMAILS", "INITIAL_MEMBERS", "ACCESS_CODE", "APP_SECRET", "APP_URL"):
    try:
        if _k in st.secrets:
            os.environ.setdefault(_k, str(st.secrets[_k]))
    except Exception:
        pass

import core as C  # noqa: E402
from core import CR, BUD_CROPS, EXP_CROPS, CROP_ALL, PHOTO_CROPS, CATS, FREQS  # noqa: E402
from core import run, rows, get, put, money, fdate  # noqa: E402

if "mobile" not in st.session_state:
    st.session_state.mobile = MOBILE_UA

LOGO = ('<svg width="46" height="46" viewBox="0 0 64 64"><circle cx="32" cy="32" r="30" fill="#2f7d32"/>'
        '<path d="M8 48h48v8H8z" fill="#7a4e2a" opacity=".9"/>'
        '<path d="M32 50V28" stroke="#fff" stroke-width="3" stroke-linecap="round"/>'
        '<path d="M32 34C32 22 22 16 12 18c0 11 8 17 20 16z" fill="#b6e388"/>'
        '<path d="M32 28c0-10 8-16 20-14 0 11-8 17-20 14z" fill="#e3f7c6"/>'
        '<circle cx="48" cy="14" r="5" fill="#f7c948"/></svg>')
MOBILE_CSS = """<style>
.block-container{padding:1rem .8rem 4rem!important}
.stButton>button,.stDownloadButton>button,[data-testid=stFormSubmitButton]>button{width:100%;min-height:50px;font-size:17px}
input,select,textarea{font-size:16px!important}
[data-testid=stMetricValue]{font-size:1.4rem}
</style>"""


# ---------- utilitaires d'interface ----------
def cols(spec):
    """Colonnes sur ordinateur, éléments empilés en mode mobile."""
    if st.session_state.get("mobile"):
        return [st.container() for _ in range(spec if isinstance(spec, int) else len(spec))]
    return st.columns(spec)


def PID():
    return st.session_state.pid


def me():
    u = st.session_state.get("user")
    if u:
        return u["name"]
    return (st.session_state.get("name") or "").strip() or "Anonyme"


def is_admin():
    u = st.session_state.get("user")
    return bool(u and u["admin"])


def brand():
    st.markdown(f'<div style="display:flex;align-items:center;gap:10px">{LOGO}<div><b style="font-size:24px;'
                f'color:#2f7d32">SA-TH</b><br><small>Suivi agricole · Gombo & Patate douce</small></div></div>',
                unsafe_allow_html=True)


def pdf_button(label, key, title, headers, data, foot=""):
    st.download_button(f"⬇ {label}", C.make_pdf(title, headers, data, foot),
                       file_name=f"SA-TH_{key}_{date.today()}.pdf", mime="application/pdf", key=f"pdf_{key}_{PID()}")


def table_with_delete(table, df, key):
    st.dataframe(df, hide_index=True, width="stretch")
    if len(df):
        c1, c2 = cols([3, 1])
        i = c1.selectbox("Supprimer la ligne n°", df["N°"], key=f"sel_{key}_{PID()}")
        if c2.button("Supprimer", key=f"del_{key}_{PID()}"):
            run(f"DELETE FROM {table} WHERE id=?", (int(i),))
            st.rerun()


def all_alerts():
    ps = C.projects()
    return [f"[{p['name']}] {a}" if len(ps) > 1 else a for p in ps for a in C.alerts(p["id"])]


def unread():
    return rows("SELECT COUNT(*) FROM messages WHERE id>? AND author<>?",
                (st.session_state.get("seen", 0), me()))[0][0]


# ---------- identification ----------
def do_login(email):
    st.session_state.user = {"email": email, "name": C.display_name(email), "admin": C.is_admin(email)}
    st.session_state.pop("otp_email", None)
    st.rerun()


def login_gate():
    if st.session_state.get("user"):
        return
    if not C.enforcement_active():
        code = os.environ.get("ACCESS_CODE", "")
        if code and not st.session_state.get("auth"):
            brand()
            with st.form("code_only"):
                pw = st.text_input("Code d'accès", type="password")
                ok = st.form_submit_button("Entrer")
            if ok:
                if hmac.compare_digest(pw.encode(), code.encode()):
                    st.session_state.auth = True
                    st.rerun()
                else:
                    st.error("Code incorrect.")
            st.stop()
        return
    brand()
    st.subheader("Connexion")
    if C.smtp_ready():
        pending = st.session_state.get("otp_email")
        if not pending:
            with st.form("ask_code"):
                em = st.text_input("Adresse e-mail")
                go = st.form_submit_button("Recevoir mon code par e-mail")
            if go and em.strip():
                if C.request_code(em) == "error":
                    st.error("Envoi impossible pour le moment. Contactez l'administrateur.")
                else:
                    st.session_state.otp_email = C.norm(em)
                    st.rerun()
        else:
            st.info(f"Si l'adresse {pending} est autorisée, un code à 6 chiffres vient de lui être envoyé "
                    "(valable 10 minutes).")
            with st.form("check_code"):
                code = st.text_input("Code reçu par e-mail")
                ok = st.form_submit_button("Valider")
            if ok:
                if C.verify_code(pending, code):
                    do_login(pending)
                else:
                    st.error("Code invalide ou expiré.")
            if st.button("Changer d'adresse e-mail"):
                st.session_state.pop("otp_email", None)
                st.rerun()
        st.stop()
    code = os.environ.get("ACCESS_CODE", "")
    if not code:
        st.error("Configuration incomplète : ajoutez SMTP_HOST, SMTP_USER et SMTP_PASSWORD "
                 "(ou ACCESS_CODE) dans les Secrets.")
        st.stop()
    with st.form("login_pw"):
        em = st.text_input("Adresse e-mail")
        pw = st.text_input("Code d'accès", type="password")
        ok = st.form_submit_button("Se connecter")
    if ok:
        if C.is_allowed(em) and hmac.compare_digest(pw.encode(), code.encode()):
            do_login(C.norm(em))
        else:
            st.error("Adresse non autorisée ou code incorrect.")
    st.stop()


# ---------- pages ----------
def page_dashboard():
    pid = PID()
    p = C.get_project(pid)
    st.header(p["name"])
    meta = " · ".join(x for x in [p["site"], f"{fdate(p['start'])} → {fdate(p['end'])}"
                                  if (p["start"] or p["end"]) else ""] if x)
    if meta:
        st.caption(meta)
    if p["descr"]:
        st.write(p["descr"])
    tb, te = C.ptotal(pid, "budgets"), C.ptotal(pid, "expenses")
    a, b, c = cols(3)
    a.metric("Budget total", money(tb))
    b.metric("Dépenses", money(te))
    c.metric("Solde restant", money(tb - te))
    if tb:
        st.progress(min(te / tb, 1.0), text=f"{te / tb:.0%} du budget utilisé")
    else:
        st.info("Commencez par saisir votre budget dans « Budget & dépenses ».")
    for k, n in CR.items():
        st.subheader(n)
        h = C.harvest(pid, k)
        c1, c2, c3, c4 = cols(4)
        c1.metric("Semis", fdate(get(f"sow_{pid}_{k}")))
        c2.metric("Récolte probable", h.strftime("%d/%m/%Y") if h else "—")
        c3.metric("Jours restants", (h - date.today()).days if h else "—")
        c4.metric("Dépenses", money(C.ptotal(pid, "expenses", k)))
    cnt = lambda t: rows(f"SELECT COUNT(*) FROM {t} WHERE project=?", (pid,))[0][0]  # noqa: E731
    st.caption(f"{cnt('activities')} activité(s) · {cnt('incidents')} imprévu(s) · {cnt('photos')} photo(s)")


def page_cultures():
    pid = PID()
    st.header("Cultures et imprévus")
    for k, n in CR.items():
        st.subheader(n)
        with st.form(f"form_{pid}_{k}"):
            c1, c2 = cols(2)
            sow = get(f"sow_{pid}_{k}")
            sd = c1.date_input("Date de semis", value=date.fromisoformat(sow) if sow else None,
                               format="DD/MM/YYYY", key=f"sd_{pid}_{k}")
            days = c2.number_input("Cycle jusqu'à la récolte (jours)", 1, 400,
                                   int(get(f"days_{pid}_{k}", C.DEF_DAYS[k])), key=f"dy_{pid}_{k}")
            if st.form_submit_button("Enregistrer"):
                if sd:
                    put(f"sow_{pid}_{k}", sd.isoformat())
                put(f"days_{pid}_{k}", days)
                st.rerun()
        h = C.harvest(pid, k)
        st.write(f"**Récolte probable :** {h:%d/%m/%Y}" if h else "Saisissez la date de semis.")
    st.subheader("Imprévus")
    with st.form(f"form_inc_{pid}", clear_on_submit=True):
        c1, c2, c3 = cols([1, 1, 3])
        d = c1.date_input("Date", date.today(), format="DD/MM/YYYY")
        k = c2.selectbox("Culture", list(CR), format_func=CR.get)
        t = c3.text_input("Description (pluie, ravageurs, panne…)")
        if st.form_submit_button("Ajouter") and t.strip():
            run("INSERT INTO incidents(d,crop,text,author,project) VALUES(?,?,?,?,?)",
                (d.isoformat(), k, t.strip(), me(), pid))
            st.rerun()
    r = rows("SELECT id,d,crop,text,author FROM incidents WHERE project=? ORDER BY d DESC,id DESC", (pid,))
    df = pd.DataFrame([(i, fdate(d), CR.get(c, c), t, au or "—") for i, d, c, t, au in r],
                      columns=["N°", "Date", "Culture", "Imprévu", "Saisi par"])
    table_with_delete("incidents", df, "inc")
    cult = [[CR[k], fdate(get(f"sow_{pid}_{k}")),
             C.harvest(pid, k).strftime("%d/%m/%Y") if C.harvest(pid, k) else "—"] for k in CR]
    pdf_button("PDF cultures et imprévus", "cultures", f"{C.pname(pid)} · Cultures et imprévus",
               ["Culture", "Semis", "Récolte probable"],
               cult + [["—", "Imprévus", ""]] + [[x[1], x[2], x[3]] for x in df.values.tolist()])


def page_budget():
    pid = PID()
    st.header("Budget et dépenses")
    tb, te = C.ptotal(pid, "budgets"), C.ptotal(pid, "expenses")
    a, b, c = cols(3)
    a.metric("Budget total", money(tb))
    b.metric("Dépenses", money(te))
    c.metric("Solde restant", money(tb - te))
    st.subheader("Ajouter un budget")
    st.caption("Saisissez votre budget de départ, puis ajoutez d'autres montants quand vous recevez de nouveaux fonds.")
    with st.form(f"form_bud_{pid}", clear_on_submit=True):
        c1, c2, c3, c4 = cols([1, 2, 1, 2])
        d = c1.date_input("Date", date.today(), format="DD/MM/YYYY")
        k = c2.selectbox("Affecté à", list(BUD_CROPS), format_func=BUD_CROPS.get)
        amt = c3.number_input("Montant (FCFA)", 0, step=500)
        note = c4.text_input("Note")
        if st.form_submit_button("Ajouter le budget") and amt > 0:
            run("INSERT INTO budgets(d,crop,amount,note,author,project) VALUES(?,?,?,?,?,?)",
                (d.isoformat(), k, amt, note.strip(), me(), pid))
            st.rerun()
    r = rows("SELECT id,d,crop,amount,note,author FROM budgets WHERE project=? ORDER BY d DESC,id DESC", (pid,))
    dfb = pd.DataFrame([(i, fdate(d), CROP_ALL.get(c, c), money(a), n, au or "—") for i, d, c, a, n, au in r],
                       columns=["N°", "Date", "Affecté à", "Montant", "Note", "Saisi par"])
    table_with_delete("budgets", dfb, "bud")

    st.subheader("Nouvelle dépense")
    with st.form(f"form_exp_{pid}", clear_on_submit=True):
        c1, c2, c3 = cols(3)
        d = c1.date_input("Date", date.today(), format="DD/MM/YYYY", key=f"ed_{pid}")
        k = c2.selectbox("Culture", list(EXP_CROPS), format_func=EXP_CROPS.get)
        cat = c3.selectbox("Catégorie", CATS)
        c4, c5 = cols([1, 3])
        amt = c4.number_input("Montant (FCFA)", 0, step=500, key=f"ea_{pid}")
        lab = c5.text_input("Libellé")
        if st.form_submit_button("Ajouter la dépense") and amt > 0:
            run("INSERT INTO expenses(d,crop,cat,label,amount,author,project) VALUES(?,?,?,?,?,?,?)",
                (d.isoformat(), k, cat, lab.strip(), amt, me(), pid))
            st.rerun()
    r = rows("SELECT id,d,crop,cat,label,amount,author FROM expenses WHERE project=? ORDER BY d DESC,id DESC", (pid,))
    dfe = pd.DataFrame([(i, fdate(d), CROP_ALL.get(c, c), ct, lb, money(a), au or "—") for i, d, c, ct, lb, a, au in r],
                       columns=["N°", "Date", "Culture", "Catégorie", "Libellé", "Montant", "Saisi par"])
    table_with_delete("expenses", dfe, "exp")
    foot = f"Budget total : {money(tb)} · Dépenses : {money(te)} · Solde : {money(tb - te)}"
    pdf_button("PDF des dépenses", "depenses", f"{C.pname(pid)} · Dépenses",
               ["Date", "Culture", "Catégorie", "Libellé", "Montant", "Saisi par"],
               dfe.drop(columns="N°").values.tolist(), foot)


def page_activites():
    pid = PID()
    st.header("Suivi des activités")
    with st.form(f"form_act_{pid}", clear_on_submit=True):
        c1, c2, c3 = cols([1, 1, 3])
        d = c1.date_input("Date", date.today(), format="DD/MM/YYYY")
        k = c2.selectbox("Culture", list(CR), format_func=CR.get)
        t = c3.text_input("Ce qui a été fait (semis, désherbage, arrosage…)")
        if st.form_submit_button("Ajouter") and t.strip():
            run("INSERT INTO activities(d,crop,text,author,project) VALUES(?,?,?,?,?)",
                (d.isoformat(), k, t.strip(), me(), pid))
            st.rerun()
    r = rows("SELECT id,d,crop,text,author FROM activities WHERE project=? ORDER BY d DESC,id DESC", (pid,))
    df = pd.DataFrame([(i, fdate(d), CR.get(c, c), t, au or "—") for i, d, c, t, au in r],
                      columns=["N°", "Date", "Culture", "Activité", "Saisi par"])
    table_with_delete("activities", df, "act")
    pdf_button("PDF du journal", "activites", f"{C.pname(pid)} · Journal des activités",
               ["Date", "Culture", "Activité", "Saisi par"], df.drop(columns="N°").values.tolist())


def page_photos():
    pid = PID()
    st.header("Photos de terrain")
    if st.session_state.get("flash"):
        st.success(st.session_state.pop("flash"))
    n = st.session_state.setdefault("upk", 0)
    with st.expander("➕ Ajouter des photos", expanded=True):
        c1, c2 = cols(2)
        d = c1.date_input("Date", date.today(), format="DD/MM/YYYY", key=f"ph_d_{pid}")
        crop = c2.selectbox("Culture", list(PHOTO_CROPS), format_func=PHOTO_CROPS.get, key=f"ph_c_{pid}")
        known = sorted({p["ident"] for p in C.list_photos(pid) if p["ident"]})
        ident = st.text_input("Identifiant de parcelle ou repère (ex. P1, Planche A2)", key=f"ph_i_{pid}")
        if known:
            st.caption("Déjà utilisés : " + ", ".join(known))
        cap = st.text_input("Légende (facultatif)", key=f"ph_l_{pid}")
        t1, t2 = st.tabs(["📷 Prendre une photo", "🖼️ Importer depuis l'appareil"])
        shot = t1.camera_input("Prendre une photo", key=f"cam_{n}")
        files = t2.file_uploader("Choisir une ou plusieurs photos", type=["jpg", "jpeg", "png", "webp"],
                                 accept_multiple_files=True, key=f"up_{n}")
        if st.button("Enregistrer les photos", key=f"ph_save_{pid}"):
            imgs = ([shot.getvalue()] if shot else []) + [f.getvalue() for f in (files or [])]
            if not imgs:
                st.warning("Ajoutez au moins une photo.")
            else:
                ids = []
                for b in imgs:
                    try:
                        ids.append(C.add_photo(pid, d.isoformat(), crop, ident, cap, me(), b))
                    except Exception:
                        st.error("Une image n'a pas pu être lue.")
                if ids:
                    st.session_state.upk = n + 1
                    st.session_state.flash = "Enregistré : " + ", ".join(C.photo_code(i) for i in ids)
                    st.rerun()

    st.subheader("Galerie")
    allp = C.list_photos(pid)
    idents = sorted({p["ident"] for p in allp if p["ident"]})
    f1, f2, f3 = cols(3)
    fc = f1.selectbox("Culture", ["toutes"] + list(PHOTO_CROPS), key=f"fc_{pid}",
                      format_func=lambda x: "Toutes" if x == "toutes" else PHOTO_CROPS[x])
    fi = f2.selectbox("Identifiant", ["Tous"] + idents, key=f"fi_{pid}")
    q = f3.text_input("Code (ex. PH-0012)", key=f"fq_{pid}").strip().upper()
    ph = [p for p in allp if (fc == "toutes" or p["crop"] == fc) and (fi == "Tous" or p["ident"] == fi)
          and (not q or q in C.photo_code(p["id"]))]
    st.caption(f"{len(ph)} photo(s)")
    big = st.session_state.get("ph_big")
    if big and any(p["id"] == big for p in allp):
        p = next(p for p in allp if p["id"] == big)
        raw = C.get_photo(big)
        st.image(raw, caption=f"{C.photo_code(big)} · {fdate(p['d'])} · {PHOTO_CROPS.get(p['crop'], p['crop'])}"
                              f" · {p['ident'] or '—'} · {p['caption']} ({p['author']})")
        b1, b2, b3 = cols(3)
        b1.download_button("⬇ Télécharger", raw, f"{C.photo_code(big)}.jpg", "image/jpeg", key=f"dl_{big}")
        if (p["author"] == me() or is_admin()) and b2.button("🗑 Supprimer", key=f"rm_{big}"):
            C.delete_photo(big)
            st.session_state.pop("ph_big", None)
            st.rerun()
        if b3.button("Fermer", key=f"close_{big}"):
            st.session_state.pop("ph_big", None)
            st.rerun()
    lim = st.session_state.setdefault("ph_limit", 12)
    shown = ph[:lim]
    th = C.photo_thumbs([p["id"] for p in shown])
    per = 2 if st.session_state.get("mobile") else 4
    for i in range(0, len(shown), per):
        for col, p in zip(st.columns(per), shown[i:i + per]):
            with col:
                st.image(th[p["id"]])
                st.caption(f"**{C.photo_code(p['id'])}** · {fdate(p['d'])} · {PHOTO_CROPS.get(p['crop'], p['crop'])}"
                           f"\n\n{p['ident'] or '—'} {p['caption']}")
                if st.button("🔍 Agrandir", key=f"big_{p['id']}"):
                    st.session_state.ph_big = p["id"]
                    st.rerun()
    if len(ph) > lim and st.button("Afficher plus", key=f"more_{pid}"):
        st.session_state.ph_limit = lim + 12
        st.rerun()
    if ph:
        st.download_button("⬇ PDF des photos (filtre actuel)", C.photos_pdf(pid, ph), f"SA-TH_photos_{date.today()}.pdf",
                           "application/pdf", key=f"pdf_ph_{pid}")


def page_rapports():
    pid = PID()
    st.header("Rapports")
    c1, c2 = cols(2)
    kind = c1.radio("Période", ["Jour", "Semaine", "Mois"], horizontal=True)
    ref = c2.date_input("Date de référence", date.today(), format="DD/MM/YYYY")
    title, pdf, r = C.report_pdf(kind, ref, pid)
    st.caption(f"{C.pname(pid)} · du {r['start']:%d/%m/%Y} au {r['end']:%d/%m/%Y}")
    m1, m2, m3, m4 = cols(4)
    m1.metric("Activités", len(r["a"]))
    m2.metric("Dépenses", money(r["spent"]))
    m3.metric("Imprévus", len(r["i"]))
    m4.metric("Photos", len(r["ph"]))
    if r["data"]:
        st.dataframe(pd.DataFrame(r["data"], columns=C.REPORT_HEAD), hide_index=True, width="stretch")
    else:
        st.info("Rien à signaler sur cette période.")
    st.download_button("⬇ PDF du rapport", pdf, f"SA-TH_rapport_{kind.lower()}_{r['start']}.pdf",
                       "application/pdf", key=f"pdf_rapport_{pid}")
    u = st.session_state.get("user")
    if u and C.smtp_ready() and st.button("📧 Me l'envoyer par e-mail", key=f"mailme_{pid}"):
        sent, errs = C.send_report(kind, ref, [u["email"]], [pid], skip_empty=False)
        if sent:
            st.success(f"Rapport envoyé à {u['email']}.")
        else:
            st.error("Envoi impossible : " + "; ".join(errs))


def page_projets():
    st.header("Projets")
    st.caption("Choisissez le projet sur lequel vous travaillez dans le menu : budget, dépenses, activités, "
               "photos et rapports sont séparés par projet.")
    allp = C.projects(False)
    st.subheader("Nouveau projet")
    with st.form("form_newproj", clear_on_submit=True):
        c1, c2 = cols(2)
        name = c1.text_input("Nom du projet")
        site = c2.text_input("Lieu / site")
        descr = st.text_area("Description")
        c3, c4 = cols(2)
        ds = c3.date_input("Début", value=None, format="DD/MM/YYYY", key="np_s")
        de = c4.date_input("Fin prévue", value=None, format="DD/MM/YYYY", key="np_e")
        if st.form_submit_button("Créer le projet"):
            if not name.strip():
                st.error("Indiquez un nom.")
            elif any(p["name"].lower() == name.strip().lower() for p in allp):
                st.error("Ce nom existe déjà.")
            else:
                st.session_state.pid_next = C.save_project(None, name, site, descr,
                                                           ds.isoformat() if ds else "", de.isoformat() if de else "")
                st.rerun()
    st.subheader("Modifier un projet")
    sel = st.selectbox("Projet", [p["id"] for p in allp], key="edit_proj",
                       format_func=lambda i: next(p["name"] + (" (archivé)" if p["status"] == "archive" else "")
                                                  for p in allp if p["id"] == i))
    p = C.get_project(sel)
    with st.form(f"form_editproj_{sel}"):
        c1, c2 = cols(2)
        name = c1.text_input("Nom", p["name"])
        site = c2.text_input("Lieu / site", p["site"])
        descr = st.text_area("Description", p["descr"])
        c3, c4, c5 = cols(3)
        ds = c3.date_input("Début", value=date.fromisoformat(p["start"]) if p["start"] else None,
                           format="DD/MM/YYYY", key=f"ep_s_{sel}")
        de = c4.date_input("Fin prévue", value=date.fromisoformat(p["end"]) if p["end"] else None,
                           format="DD/MM/YYYY", key=f"ep_e_{sel}")
        stt = c5.selectbox("Statut", ["actif", "archive"], index=0 if p["status"] != "archive" else 1,
                           format_func=lambda x: "En cours" if x == "actif" else "Archivé", key=f"ep_t_{sel}")
        if st.form_submit_button("Enregistrer"):
            if not name.strip():
                st.error("Indiquez un nom.")
            else:
                C.save_project(sel, name, site, descr, ds.isoformat() if ds else "", de.isoformat() if de else "", stt)
                st.rerun()


@st.fragment(run_every=5)
def chat_box():
    msgs = rows("SELECT id,ts,author,text FROM messages ORDER BY id DESC LIMIT 100")[::-1]
    with st.container(height=420):
        if not msgs:
            st.caption("Aucun message pour le moment.")
        for _, ts, au, tx in msgs:
            mine = au == me()
            with st.chat_message("user" if mine else "assistant", avatar="🧑‍🌾" if mine else "🌱"):
                st.markdown(f"**{au}** · {ts}")
                st.write(tx)
    if msgs:
        st.session_state.seen = msgs[-1][0]


def page_discussion():
    st.header("Discussion")
    if not st.session_state.get("user") and not st.session_state.get("name"):
        st.info("Indiquez votre nom dans le menu de gauche pour signer vos messages.")
    chat_box()
    msg = st.chat_input("Écrire un message…")
    if msg and msg.strip():
        run("INSERT INTO messages(ts,author,text) VALUES(?,?,?)",
            (datetime.now().strftime("%d/%m %H:%M"), me(), msg.strip()))
        st.rerun()


def page_notifications():
    st.header("Notifications")
    al = all_alerts()
    for t in al:
        st.warning(t, icon="🔔")
    n = unread()
    if n:
        st.info(f"{n} nouveau(x) message(s) dans la discussion.", icon="💬")
    if not al and not n:
        st.success("Aucune alerte pour le moment. Vous serez prévenu avant les récoltes et en cas de dépassement de budget.")


def page_membres():
    st.header("Membres et rapports par e-mail")
    a, b, c = cols(3)
    a.metric("Envoi d'e-mails", "Prêt" if C.smtp_ready() else "Non configuré")
    b.metric("Base de données", "Partagée (PostgreSQL)" if C.use_pg() else "Locale (SQLite)")
    c.metric("Membres", len(C.members()))
    u = st.session_state.get("user")
    if not u:
        st.info("L'identification n'est pas activée. Ajoutez ADMIN_EMAILS (et INITIAL_MEMBERS) dans les Secrets "
                "pour que chaque membre s'identifie avec son adresse e-mail (voir le README).")
        return
    if not C.smtp_ready():
        st.warning("Les e-mails ne partiront qu'après l'ajout de SMTP_HOST, SMTP_USER et SMTP_PASSWORD dans les Secrets.")
    st.subheader("Mon compte")
    m = C.get_member(u["email"]) or {"name": "", "role": "admin" if u["admin"] else "membre", "freq": ""}
    with st.form("form_me"):
        name = st.text_input("Nom affiché", u["name"])
        fr = st.multiselect("Je souhaite recevoir par e-mail", list(FREQS), format_func=FREQS.get,
                            default=[f for f in m["freq"].split(",") if f in FREQS])
        if st.form_submit_button("Enregistrer"):
            C.upsert_member(u["email"], name, m["role"], ",".join(fr))
            st.session_state.user["name"] = name.strip() or u["name"]
            st.rerun()
    if not u["admin"]:
        return
    st.subheader("Membres de la structure")
    with st.form("form_member", clear_on_submit=True):
        c1, c2 = cols(2)
        em = c1.text_input("Adresse e-mail")
        nm = c2.text_input("Nom")
        c3, c4 = cols(2)
        role = c3.selectbox("Rôle", ["membre", "admin"])
        fr = c4.multiselect("Rapports", list(FREQS), format_func=lambda x: x.capitalize(), default=["semaine"])
        if st.form_submit_button("Ajouter / mettre à jour"):
            if C.valid_email(em):
                C.upsert_member(em, nm, role, ",".join(fr))
                st.rerun()
            else:
                st.error("Adresse e-mail invalide.")
    ms = C.members()
    st.dataframe(pd.DataFrame([(x["email"], x["name"], x["role"], x["freq"] or "—") for x in ms],
                              columns=["E-mail", "Nom", "Rôle", "Rapports"]), hide_index=True, width="stretch")
    if ms:
        c1, c2 = cols([3, 1])
        who = c1.selectbox("Retirer un membre", [x["email"] for x in ms], key="rm_member")
        if c2.button("Retirer", key="rm_member_btn"):
            C.delete_member(who)
            st.rerun()
    st.subheader("Envoyer un rapport maintenant")
    c1, c2, c3 = cols(3)
    kind = c1.selectbox("Période", ["Jour", "Semaine", "Mois"], key="snd_k")
    ref = c2.date_input("Date de référence", date.today(), format="DD/MM/YYYY", key="snd_d")
    scope = c3.radio("Projets", ["Projet en cours", "Tous les projets"], key="snd_s")
    who = st.radio("Destinataires", ["Moi seul", "Tous les membres abonnés à cette période", "Tous les membres"],
                   key="snd_w")
    if st.button("📧 Envoyer", disabled=not C.smtp_ready(), key="snd_btn"):
        rec = ([u["email"]] if who == "Moi seul" else
               [x["email"] for x in ms if who == "Tous les membres" or kind.lower() in x["freq"].split(",")])
        pids = [PID()] if scope == "Projet en cours" else None
        sent, errs = C.send_report(kind, ref, rec, pids, skip_empty=False)
        if sent:
            st.success(f"{sent} e-mail(s) envoyé(s).")
            for e in errs:
                st.warning(e)
        else:
            st.error("Aucun envoi : " + "; ".join(errs))
    if st.button("Lancer l'envoi des rapports automatiques dus", disabled=not C.smtp_ready(), key="snd_due"):
        for line in C.send_due_reports():
            st.write("• " + line)


# ---------- application ----------
C.ensure_db()
login_gate()
if "seen" not in st.session_state:
    st.session_state.seen = rows("SELECT COALESCE(MAX(id),0) FROM messages")[0][0]
if st.session_state.get("mobile"):
    st.markdown(MOBILE_CSS, unsafe_allow_html=True)

PAGES = {"dashboard": ("🏠 Tableau de bord", page_dashboard), "cultures": ("🌿 Cultures", page_cultures),
         "budget": ("💰 Budget & dépenses", page_budget), "activites": ("📝 Activités", page_activites),
         "photos": ("📷 Photos", page_photos), "rapports": ("📊 Rapports", page_rapports),
         "projets": ("📁 Projets", page_projets), "discussion": ("💬 Discussion", page_discussion),
         "notifications": ("🔔 Notifications", page_notifications), "membres": ("👥 Membres & rapports", page_membres)}

nb_alerts, nb_msgs = len(all_alerts()), unread()


def label(k):
    t = PAGES[k][0]
    if k == "notifications" and nb_alerts:
        t += f" ({nb_alerts})"
    if k == "discussion" and nb_msgs:
        t += f" ({nb_msgs})"
    return t


def project_picker():
    ps = C.projects()
    ids = [p["id"] for p in ps]
    if "pid_next" in st.session_state:
        st.session_state.pid = st.session_state.pop("pid_next")
    if st.session_state.get("pid") not in ids:
        st.session_state.pid = ids[0]
    names = {p["id"]: p["name"] for p in ps}
    st.selectbox("📁 Projet en cours", ids, format_func=names.get, key="pid")


with st.sidebar:
    brand()
    u = st.session_state.get("user")
    if u:
        st.caption(f"👤 {u['name']} · {u['email']}")
        if st.button("Se déconnecter"):
            for k_ in ("user", "otp_email", "auth"):
                st.session_state.pop(k_, None)
            st.rerun()
    else:
        st.text_input("Votre nom", key="name")
        if not st.session_state.get("name"):
            st.caption("⚠️ Indiquez votre nom : il sera associé à ce que vous saisissez.")
    st.toggle("📱 Mode mobile", key="mobile")
    if not st.session_state.get("mobile"):
        project_picker()
        page = st.radio("Menu", list(PAGES), format_func=label, label_visibility="collapsed", key="nav_d")
    if not C.use_pg():
        with st.expander("Sauvegarde des données"):
            with open(C.DB, "rb") as f:
                st.download_button("⬇ Sauvegarder (sath.db)", f.read(), "sath.db", "application/octet-stream")
            up = st.file_uploader("Restaurer une sauvegarde", type=["db"])
            if up is not None and st.button("Restaurer"):
                content = up.getvalue()
                if content.startswith(b"SQLite format 3"):
                    with open(C.DB, "wb") as f:
                        f.write(content)
                    st.rerun()
                else:
                    st.error("Fichier invalide.")

if st.session_state.get("mobile"):
    project_picker()
    page = st.selectbox("Menu", list(PAGES), format_func=label, key="nav_m")

if C.smtp_ready() and not st.session_state.get("autosend"):
    st.session_state.autosend = True

    def _auto():
        try:
            C.send_due_reports()
        except Exception:
            pass
    threading.Thread(target=_auto, daemon=True).start()

shown = st.session_state.setdefault("toasted", set())
for a_ in all_alerts():
    if a_ not in shown:
        st.toast(a_, icon="🔔")
        shown.add(a_)

PAGES[page][1]()
