"""SA-TH : plateforme de suivi agricole (gombo et patate douce)."""
import base64
import hmac
import html
import json
import os
import threading
from datetime import date, datetime

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components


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
           "ADMIN_EMAILS", "INITIAL_MEMBERS", "ACCESS_CODE", "APP_SECRET", "APP_URL", "PWA_ORIGIN"):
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
THEME_CSS = """<style>
:root{--g:#2f7d32;--gd:#1f5a23;--gs:#e3f1dc;--bg:#f4f8ef;--earth:#7a4e2a;--sun:#f7c948;--line:#dbe6d2;--tx:#1f2d1a;--mu:#6b7c63}
.stApp{background:var(--bg)}
[data-testid=stHeader]{background:transparent}
footer,[data-testid=stToolbar] [data-testid=stAppDeployButton]{visibility:hidden}
.block-container{padding-top:1rem;max-width:1220px}
h1{font-size:1.75rem!important;font-weight:750!important;color:var(--tx)!important;letter-spacing:-.01em}
h2,h3{color:var(--gd)!important;font-weight:700!important}
[data-testid=stVerticalBlockBorderWrapper]{background:#fff;border:1px solid var(--line)!important;border-radius:16px!important;box-shadow:0 1px 3px rgba(31,45,26,.05)}
[data-testid=stForm]{background:#fff;border:1px solid var(--line)!important;border-radius:16px!important;box-shadow:0 1px 3px rgba(31,45,26,.05)}
[data-testid=stMetricLabel]{color:var(--mu)} [data-testid=stMetricValue]{color:var(--gd);font-weight:750;font-size:1.55rem}
[data-testid=stMetricValue] div{white-space:normal!important;overflow:visible!important;text-overflow:clip!important}
[data-testid=stSidebar] [data-testid=stVerticalBlock]{gap:.4rem}
[data-testid=stExpander]{background:#fff;border:1px solid var(--line)!important;border-radius:14px!important}
[data-testid=stDataFrame]{border-radius:12px;overflow:hidden}
[data-testid=stBaseButton-primary]{background:var(--g);border-color:var(--g);border-radius:10px}
[data-testid=stBaseButton-secondary]{border-radius:10px;border-color:var(--line)}
[data-testid=stSidebar]{background:#fff;border-right:1px solid var(--line)}
[data-testid=stSidebar] .block-container,[data-testid=stSidebarUserContent]{padding-top:1rem}
[data-testid=stSidebar] [data-testid=stBaseButton-tertiary],[data-testid=stSidebar] [data-testid=stBaseButton-primary]{justify-content:flex-start;text-align:left;border-radius:10px;padding:.42rem .7rem;min-height:2.4rem;border:0}
[data-testid=stSidebar] [data-testid=stBaseButton-tertiary]{color:#44543d;font-weight:500;background:transparent}
[data-testid=stSidebar] [data-testid=stBaseButton-tertiary]:hover{background:#f0f6ea;color:var(--gd)}
[data-testid=stSidebar] [data-testid=stBaseButton-primary]{background:var(--gs);color:var(--gd);font-weight:700}
[data-testid=stSidebar] button div{justify-content:flex-start;text-align:left}
.navsec{font-size:.7rem;letter-spacing:.09em;color:#8a9a82;font-weight:700;padding:.9rem 0 .45rem .5rem}
.topbar{display:flex;justify-content:space-between;align-items:center;margin-bottom:.6rem;color:var(--mu);font-size:.9rem}
.topbar b{color:var(--tx)} .topbar .sep{margin:0 .35rem;opacity:.5}
.chip{display:inline-block;background:#fff;border:1px solid var(--line);border-radius:20px;padding:.18rem .7rem;margin-left:.4rem;color:var(--tx);font-size:.82rem}
.chip.alert{background:#fff4dc;border-color:#f1d79a}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:.7rem;margin:.2rem 0 .6rem}
.kpi{background:#fff;border:1px solid var(--line);border-radius:16px;padding:.8rem 1rem;box-shadow:0 1px 3px rgba(31,45,26,.05)}
.kpi span{display:block;color:var(--mu);font-size:.85rem}
.kpi b{display:block;color:var(--gd);font-size:1.4rem;font-weight:750;line-height:1.3}
.kpi small{color:var(--mu)}
.hello{font-size:1.9rem;font-weight:800;color:var(--tx);margin:0;letter-spacing:-.02em}
.sub{color:var(--mu);margin:.1rem 0 .8rem}
.cardtitle{font-weight:700;color:var(--tx);font-size:1rem;margin-bottom:.1rem}
.cardsub{color:var(--mu);font-size:.82rem;margin-bottom:.4rem}
.li{padding:.35rem 0;border-bottom:1px solid #eef3e9;font-size:.92rem} .li:last-child{border-bottom:0}
.li small{color:var(--mu)}
[data-testid=stProgress] > div > div > div > div{background-color:var(--g)}
</style>"""
MOBILE_CSS = """<style>
.block-container{padding:.8rem .8rem 4rem!important}
.stButton>button,.stDownloadButton>button,[data-testid=stFormSubmitButton]>button{width:100%;min-height:50px;font-size:17px}
input,select,textarea{font-size:16px!important}
[data-testid=stMetricValue]{font-size:1.4rem}
.hello{font-size:1.5rem}
</style>"""
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]
COL = {"Gombo": "#2F7D32", "Patate douce": "#D9822B", "Commun aux deux cultures": "#8FB996", "Commun": "#8FB996"}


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
    st.markdown(f'<div style="display:flex;align-items:center;gap:10px;padding-bottom:.8rem">{LOGO}<div style="line-height:1.15">'
                f'<b style="font-size:24px;color:#2f7d32">SA-TH</b><br><small style="color:#6b7c63">Suivi agricole</small></div></div>',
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
def bridge():
    """Garde le jeton « rester connecté » : cookie du site (accès direct) et message à l'application installée."""
    msg = st.session_state.get("bridge_msg")
    if msg:
        origin = os.environ.get("PWA_ORIGIN", "*")
        code = ("<script>(function(){var m=%s,o=%s;try{if(m.type==='sath_token'){document.cookie='sath_t='+m.token+"
                "'; max-age=7776000; path=/; Secure; SameSite=None';}else{document.cookie='sath_t=; max-age=0; path=/; "
                "Secure; SameSite=None';}}catch(e){}try{window.top.postMessage(m,o)}catch(e){}})();</script>"
                % (json.dumps(msg), json.dumps(origin)))
        if hasattr(st, "iframe"):
            st.iframe(code, height=1)
        else:
            components.html(code, height=0)


def set_user(email):
    st.session_state.user = {"email": email, "name": C.display_name(email), "admin": C.is_admin(email)}
    p = C.user_photo(email)
    st.session_state.avatar_b64 = base64.b64encode(p).decode() if p else ""


def avatar_html(size=30, email=None, name=None):
    u = st.session_state.get("user") or {}
    b64 = st.session_state.get("avatar_b64", "") if not email else ""
    if email:
        p = C.user_photo(email)
        b64 = base64.b64encode(p).decode() if p else ""
    name = name or u.get("name") or "?"
    if b64:
        return (f'<img src="data:image/jpeg;base64,{b64}" style="width:{size}px;height:{size}px;border-radius:50%;'
                f'object-fit:cover;vertical-align:middle">')
    ini = "".join(w[0] for w in name.split()[:2]).upper() or "?"
    return (f'<span style="display:inline-flex;width:{size}px;height:{size}px;border-radius:50%;background:#2f7d32;'
            f'color:#fff;align-items:center;justify-content:center;font-size:{int(size * .42)}px;font-weight:700;'
            f'vertical-align:middle">{html.escape(ini)}</span>')


def do_login(email, remember=True):
    set_user(email)
    for k in ("reg", "fg"):
        st.session_state.pop(k, None)
    if remember:
        t = C.create_device_token(email)
        st.session_state.device_token = t
        st.session_state.bridge_msg = {"type": "sath_token", "token": t}
    st.rerun()


def _code_ok(email, code):
    if C.smtp_ready():
        return C.verify_code(email, code)
    ac = os.environ.get("ACCESS_CODE", "")
    return bool(ac) and hmac.compare_digest((code or "").strip().encode(), ac.encode())


def _pw_problem(p1, p2):
    if len(p1) < C.PWD_MIN:
        return f"Le mot de passe doit contenir au moins {C.PWD_MIN} caractères."
    if p1 != p2:
        return "Les deux mots de passe ne correspondent pas."
    return None


def tab_login():
    with st.form("login_form"):
        em = st.text_input("Adresse e-mail")
        pw = st.text_input("Mot de passe", type="password")
        remember = st.checkbox("Rester connecté sur cet appareil", value=True)
        ok = st.form_submit_button("Se connecter", type="primary")
    if ok:
        r = C.login_user(em, pw)
        if r == "ok":
            do_login(C.norm(em), remember)
        elif r == "locked":
            st.error(f"Trop d'essais. Réessayez dans {C.LOCK_MINUTES} minutes.")
        elif r == "pending":
            st.warning("Votre compte attend l'approbation d'un administrateur.")
        elif r == "noaccess":
            st.error("Votre accès a été retiré. Contactez l'administrateur.")
        else:
            st.error("Adresse ou mot de passe incorrect.")
    with st.expander("Mot de passe oublié ?", expanded=bool(st.session_state.get("fg"))):
        fg = st.session_state.get("fg")
        if not C.smtp_ready():
            st.caption("Demandez à un administrateur de vous aider : l'envoi d'e-mails n'est pas configuré.")
        elif not fg:
            with st.form("fg1"):
                e2 = st.text_input("Adresse e-mail de votre compte")
                go = st.form_submit_button("Recevoir un code")
            if go and e2.strip():
                if C.request_code(e2, "reset") == "error":
                    st.error("Envoi impossible pour le moment. Contactez l'administrateur.")
                else:
                    st.session_state.fg = {"email": C.norm(e2)}
                    st.rerun()
        else:
            st.info(f"Si un compte existe pour {fg['email']}, un code vient d'être envoyé (valable 10 minutes).")
            with st.form("fg2"):
                code = st.text_input("Code reçu par e-mail")
                p1 = st.text_input("Nouveau mot de passe", type="password")
                p2 = st.text_input("Confirmer le mot de passe", type="password")
                go = st.form_submit_button("Changer le mot de passe")
            if go:
                pb = _pw_problem(p1, p2)
                if pb:
                    st.error(pb)
                elif not C.verify_code(fg["email"], code):
                    st.error("Code invalide ou expiré.")
                else:
                    C.set_password(fg["email"], p1)
                    st.session_state.pop("fg", None)
                    st.session_state.flash_login = "Mot de passe modifié. Vous pouvez vous connecter."
                    st.rerun()
            if st.button("Annuler", key="fg_cancel"):
                st.session_state.pop("fg", None)
                st.rerun()


def tab_register():
    reg = st.session_state.get("reg")
    if not reg:
        with st.form("reg1"):
            c1, c2 = st.columns(2)
            prenom = c1.text_input("Prénom")
            nom = c2.text_input("Nom")
            em = st.text_input("Adresse e-mail")
            go = st.form_submit_button("Continuer", type="primary")
        st.caption("Vous avez déjà un compte ? Utilisez l'onglet « Se connecter ».")
        if go:
            if not prenom.strip() or not nom.strip():
                st.error("Indiquez votre prénom et votre nom.")
            elif not C.valid_email(em):
                st.error("Adresse e-mail invalide.")
            elif not C.smtp_ready() and not os.environ.get("ACCESS_CODE"):
                st.error("Configuration incomplète : l'envoi d'e-mails n'est pas configuré.")
            elif C.smtp_ready() and C.request_code(em, "register") == "error":
                st.error("Envoi impossible pour le moment. Contactez l'administrateur.")
            else:
                st.session_state.reg = {"prenom": prenom.strip(), "nom": nom.strip(), "email": C.norm(em)}
                st.rerun()
        return
    if C.smtp_ready():
        st.info(f"Si l'adresse {reg['email']} peut créer un compte, un code à 6 chiffres vient de lui être envoyé "
                "(valable 10 minutes). Il ne vous sera demandé qu'une seule fois.")
    else:
        st.info("Saisissez le code d'invitation donné par l'administrateur.")
    with st.form("reg2"):
        code = st.text_input("Code de vérification" if C.smtp_ready() else "Code d'invitation")
        p1 = st.text_input("Choisissez votre mot de passe", type="password", help=f"{C.PWD_MIN} caractères minimum")
        p2 = st.text_input("Confirmez le mot de passe", type="password")
        photo = st.file_uploader("Photo de profil (facultatif)", type=["jpg", "jpeg", "png", "webp"])
        remember = st.checkbox("Rester connecté sur cet appareil", value=True)
        ok = st.form_submit_button("Créer mon compte", type="primary")
    if st.button("Modifier mes informations", key="reg_back"):
        st.session_state.pop("reg", None)
        st.rerun()
    if ok:
        pb = _pw_problem(p1, p2)
        if pb:
            st.error(pb)
        elif not _code_ok(reg["email"], code):
            st.error("Code invalide ou expiré.")
        else:
            try:
                status = C.register_user(reg["email"], reg["prenom"], reg["nom"], p1, photo.getvalue() if photo else None)
            except ValueError:
                st.error("Un compte existe déjà avec cette adresse : utilisez « Se connecter ».")
            except Exception:
                st.error("La photo n'a pas pu être lue. Essayez une autre image ou continuez sans photo.")
            else:
                if status == "actif":
                    do_login(reg["email"], remember)
                else:
                    C.notify_admins_new_user(reg["email"], reg["prenom"], reg["nom"])
                    st.session_state.pop("reg", None)
                    st.session_state.flash_login = ("Votre compte est créé. Un administrateur doit maintenant "
                                                    "l'approuver ; vous serez prévenu par e-mail.")
                    st.rerun()


def login_gate():
    if st.session_state.get("user"):
        return
    if C.enforcement_active():
        t = st.query_params.get("t")
        if not t:
            try:
                t = st.context.cookies.get("sath_t")
            except Exception:
                t = None
        if t:
            email = C.check_device_token(t)
            if email:
                set_user(email)
                st.session_state.device_token = t
                st.session_state.bridge_msg = {"type": "sath_token", "token": t}
                return
    bridge()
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
    if st.session_state.get("flash_login"):
        st.success(st.session_state.pop("flash_login"))
    t1, t2 = st.tabs(["Se connecter", "Créer un compte"])
    with t1:
        tab_login()
    with t2:
        tab_register()
    st.stop()


# ---------- pages ----------
def kpis(items):
    h = "".join(f'<div class="kpi"><span>{html.escape(a)}</span><b>{html.escape(b)}</b>'
                f'{"<small>" + html.escape(c) + "</small>" if c else ""}</div>' for a, b, c in items)
    st.markdown(f'<div class="kpis">{h}</div>', unsafe_allow_html=True)


def expense_chart(pid, mode):
    r = rows("SELECT d,crop,amount FROM expenses WHERE project=?", (pid,))
    if not r:
        st.caption("Aucune dépense enregistrée pour le moment.")
        return
    df = pd.DataFrame(r, columns=["d", "crop", "amount"])
    df["d"] = pd.to_datetime(df["d"])
    per = {"Jour": "D", "Semaine": "W", "Mois": "M"}[mode]
    df["start"] = df["d"].dt.to_period(per).dt.start_time
    pv = df.pivot_table(index="start", columns="crop", values="amount", aggfunc="sum", fill_value=0).sort_index()
    pv = pv.tail({"Jour": 14, "Semaine": 12, "Mois": 12}[mode])
    pv = pv.rename(columns=lambda c: EXP_CROPS.get(c, c))
    st.bar_chart(pv, color=[COL.get(c, "#8FB996") for c in pv.columns], stack=True, height=280)


def crop_card(pid, k):
    h = C.harvest(pid, k)
    sow = get(f"sow_{pid}_{k}")
    with st.container(border=True):
        st.markdown(f'<div class="cardtitle">🌱 {CR[k]}</div>', unsafe_allow_html=True)
        if sow and h:
            total = max((h - date.fromisoformat(sow)).days, 1)
            el = (date.today() - date.fromisoformat(sow)).days
            st.progress(min(max(el / total, 0.0), 1.0), text=f"Jour {max(el, 0)} sur {total}")
            c1, c2, c3 = st.columns(3)
            c1.caption("Semis")
            c1.write(fdate(sow))
            c2.caption("Récolte probable")
            c2.write(h.strftime("%d/%m/%Y"))
            c3.caption("Reste")
            c3.write(f"{(h - date.today()).days} j")
        else:
            st.caption("Date de semis non renseignée : ouvrez « Cultures ».")
        st.caption(f"Dépenses : {money(C.ptotal(pid, 'expenses', k))}")


def page_dashboard():
    pid = PID()
    p = C.get_project(pid)
    today = date.today()
    prenom = me().split()[0] if me() != "Anonyme" else ""
    st.markdown(f'<p class="hello">Bonjour{" " + html.escape(prenom) if prenom else ""} 👋</p>', unsafe_allow_html=True)
    meta = " · ".join(x for x in [p["site"], f"{fdate(p['start'])} → {fdate(p['end'])}"
                                  if (p["start"] or p["end"]) else ""] if x)
    st.markdown(f'<p class="sub">{JOURS[today.weekday()].capitalize()} {today.day} {MOIS[today.month - 1]} {today.year}'
                f' · {html.escape(p["name"])}{" · " + html.escape(meta) if meta else ""}</p>', unsafe_allow_html=True)
    if p["descr"]:
        st.caption(p["descr"])
    for t in all_alerts():
        st.warning(t, icon="🔔")
    tb, te = C.ptotal(pid, "budgets"), C.ptotal(pid, "expenses")
    cnt = lambda t: rows(f"SELECT COUNT(*) FROM {t} WHERE project=?", (pid,))[0][0]  # noqa: E731
    kpis([("Budget total", money(tb), ""), ("Dépenses", money(te), f"{te / tb:.0%} du budget" if tb else ""),
          ("Solde restant", money(tb - te), "dépassement" if tb - te < 0 else ""),
          ("Activités · Photos", f"{cnt('activities')} · {cnt('photos')}", "")])
    if tb:
        st.progress(min(te / tb, 1.0), text=f"{te / tb:.0%} du budget utilisé")
    else:
        st.info("Commencez par saisir votre budget dans « Budget & dépenses ».")

    left, right = cols([2, 1])
    with left:
        with st.container(border=True):
            h1, h2 = st.columns([2, 1])
            h1.markdown('<div class="cardtitle">Dépenses dans le temps</div><div class="cardsub">Par culture</div>',
                        unsafe_allow_html=True)
            mode = h2.segmented_control("Période", ["Jour", "Semaine", "Mois"], default="Semaine",
                                        key=f"dash_mode_{pid}", label_visibility="collapsed") or "Semaine"
            expense_chart(pid, mode)
    with right:
        with st.container(border=True):
            st.markdown('<div class="cardtitle">Répartition par catégorie</div><div class="cardsub">Total des dépenses</div>',
                        unsafe_allow_html=True)
            cat = rows("SELECT cat, SUM(amount) FROM expenses WHERE project=? GROUP BY cat ORDER BY SUM(amount) DESC", (pid,))
            if cat:
                st.bar_chart(pd.DataFrame({"Montant": [float(v) for _, v in cat]}, index=[c or "Autre" for c, _ in cat]),
                             horizontal=True, color="#2F7D32", height=280)
            else:
                st.caption("Aucune dépense enregistrée.")

    c1, c2 = cols(2)
    with c1:
        crop_card(pid, "gombo")
    with c2:
        crop_card(pid, "patate")

    a1, a2 = cols([1, 1])
    with a1:
        with st.container(border=True):
            st.markdown('<div class="cardtitle">Activités récentes</div>', unsafe_allow_html=True)
            ra = rows("SELECT d,crop,text,author FROM activities WHERE project=? ORDER BY d DESC,id DESC LIMIT 5", (pid,))
            ri = rows("SELECT d,crop,text,author FROM incidents WHERE project=? ORDER BY d DESC,id DESC LIMIT 2", (pid,))
            if not ra and not ri:
                st.caption("Rien pour le moment.")
            for d, c, t, au in ra:
                st.markdown(f'<div class="li">{fdate(d)} · <b>{CR.get(c, c)}</b> · {html.escape(t)} '
                            f'<small>({html.escape(au or "—")})</small></div>', unsafe_allow_html=True)
            for d, c, t, au in ri:
                st.markdown(f'<div class="li">⚠️ {fdate(d)} · <b>{CR.get(c, c)}</b> · {html.escape(t)}</div>',
                            unsafe_allow_html=True)
    with a2:
        with st.container(border=True):
            st.markdown('<div class="cardtitle">Dernières photos</div>', unsafe_allow_html=True)
            ph = C.list_photos(pid)[:4]
            if not ph:
                st.caption("Aucune photo pour le moment.")
            else:
                th = C.photo_thumbs([x["id"] for x in ph])
                for col, x in zip(st.columns(len(ph)), ph):
                    col.image(th[x["id"]], caption=f"{C.photo_code(x['id'])} · {x['ident'] or '—'}")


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
        use_cam = t1.toggle("Activer l'appareil photo", key=f"camon_{n}")
        shot = t1.camera_input("Prendre une photo", key=f"cam_{n}") if use_cam else None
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
    msgs = rows("SELECT id,ts,author,text,email FROM messages ORDER BY id DESC LIMIT 100")[::-1]
    av = C.photos_by_email([m[4] for m in msgs])
    with st.container(height=420):
        if not msgs:
            st.caption("Aucun message pour le moment.")
        for _, ts, au, tx, em in msgs:
            mine = au == me()
            with st.chat_message("user" if mine else "assistant",
                                 avatar=av.get(C.norm(em)) or ("🧑‍🌾" if mine else "🌱")):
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
        run("INSERT INTO messages(ts,author,text,email) VALUES(?,?,?,?)",
            (datetime.now().strftime("%d/%m %H:%M"), me(), msg.strip(),
             (st.session_state.get("user") or {}).get("email", "")))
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


def page_profil():
    st.header("Mon profil")
    u = st.session_state.get("user")
    usr = C.get_user(u["email"]) if u else None
    if not usr:
        st.info("Les profils sont disponibles quand l'identification par compte est activée.")
        return
    st.markdown(f'<div style="display:flex;align-items:center;gap:14px;margin-bottom:.6rem">{avatar_html(84)}'
                f'<div><b style="font-size:1.2rem">{html.escape(u["name"])}</b><br>'
                f'<span style="color:#6b7c63">{html.escape(u["email"])}</span></div></div>', unsafe_allow_html=True)
    with st.form("form_profile"):
        c1, c2 = cols(2)
        prenom = c1.text_input("Prénom", usr["prenom"])
        nom = c2.text_input("Nom", usr["nom"])
        photo = st.file_uploader("Nouvelle photo de profil", type=["jpg", "jpeg", "png", "webp"])
        rm = st.checkbox("Supprimer ma photo actuelle")
        if st.form_submit_button("Enregistrer le profil", type="primary"):
            if not prenom.strip() or not nom.strip():
                st.error("Indiquez votre prénom et votre nom.")
            else:
                try:
                    C.update_profile(u["email"], prenom, nom, photo.getvalue() if photo else None, rm)
                except Exception:
                    st.error("La photo n'a pas pu être lue.")
                else:
                    set_user(u["email"])
                    st.rerun()
    st.subheader("Mes rapports par e-mail")
    m = C.get_member(u["email"]) or {"role": "admin" if u["admin"] else "membre", "freq": ""}
    with st.form("form_me_reports"):
        fr = st.multiselect("Je souhaite recevoir", list(FREQS), format_func=FREQS.get,
                            default=[f for f in m["freq"].split(",") if f in FREQS])
        if st.form_submit_button("Enregistrer mes rapports"):
            C.upsert_member(u["email"], u["name"], m["role"], ",".join(fr))
            st.success("Préférences enregistrées.")
    st.subheader("Changer mon mot de passe")
    with st.form("form_pwd", clear_on_submit=True):
        old = st.text_input("Mot de passe actuel", type="password")
        p1 = st.text_input("Nouveau mot de passe", type="password", help=f"{C.PWD_MIN} caractères minimum")
        p2 = st.text_input("Confirmer le nouveau mot de passe", type="password")
        if st.form_submit_button("Changer le mot de passe"):
            pb = _pw_problem(p1, p2)
            if pb:
                st.error(pb)
            elif not C.change_password(u["email"], old, p1):
                st.error("Le mot de passe actuel est incorrect.")
            else:
                st.success("Mot de passe modifié.")
    st.subheader("Sécurité")
    st.caption("Déconnecte tous vos appareils, y compris celui-ci : le code sera redemandé partout.")
    if st.button("Déconnecter tous mes appareils", key="logout_all"):
        C.revoke_all_devices(u["email"])
        for k_ in ("user", "device_token", "avatar_b64"):
            st.session_state.pop(k_, None)
        st.session_state.bridge_msg = {"type": "sath_forget"}
        st.rerun()


def page_membres():
    st.header("Membres et rapports par e-mail")
    a, b, c = cols(3)
    a.metric("Envoi d'e-mails", "Prêt" if C.smtp_ready() else "Non configuré")
    b.metric("Base de données", "Partagée (PostgreSQL)" if C.use_pg() else "Locale (SQLite)")
    c.metric("Membres", len(C.members()))
    u = st.session_state.get("user")
    if not u:
        st.info("L'identification n'est pas activée. Ajoutez ADMIN_EMAILS (et INITIAL_MEMBERS) dans les Secrets "
                "pour que chaque membre crée son compte (voir le README).")
        return
    if not u["admin"]:
        st.info("Cette page est réservée aux administrateurs. Vos rapports se règlent dans « Mon profil ».")
        return
    if not C.smtp_ready():
        st.warning("Les e-mails ne partiront qu'après l'ajout de SMTP_HOST, SMTP_USER et SMTP_PASSWORD dans les Secrets.")
    pend = C.pending_users()
    if pend:
        st.subheader(f"Demandes de compte en attente ({len(pend)})")
        for p in pend:
            with st.container(border=True):
                c1, c2, c3 = cols([3, 1, 1])
                c1.markdown(f"**{p['prenom']} {p['nom']}**  \n{p['email']}")
                if c2.button("Approuver", key=f"ap_{p['email']}", type="primary"):
                    C.approve_user(p["email"])
                    C.notify_user_approved(p["email"])
                    st.rerun()
                if c3.button("Refuser", key=f"rf_{p['email']}"):
                    C.reject_user(p["email"])
                    st.rerun()
    st.subheader("Membres de la structure")
    st.caption("Les adresses de cette liste peuvent créer leur compte et entrer tout de suite. Une autre adresse "
               "peut aussi demander un compte : vous l'approuvez ici.")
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
    st.dataframe(pd.DataFrame([(x["email"], x["name"], x["role"], x["freq"] or "—",
                                "oui" if C.has_account(x["email"]) else "pas encore") for x in ms],
                              columns=["E-mail", "Nom", "Rôle", "Rapports", "Compte créé"]),
                 hide_index=True, width="stretch")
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
st.markdown(THEME_CSS, unsafe_allow_html=True)
if st.session_state.get("mobile"):
    st.markdown(MOBILE_CSS, unsafe_allow_html=True)

PAGES = {
    "dashboard": ("Tableau de bord", ":material/home:", page_dashboard),
    "projets": ("Projets", ":material/folder_open:", page_projets),
    "cultures": ("Cultures", ":material/eco:", page_cultures),
    "activites": ("Activités", ":material/edit_note:", page_activites),
    "photos": ("Photos", ":material/photo_camera:", page_photos),
    "budget": ("Budget & dépenses", ":material/payments:", page_budget),
    "rapports": ("Rapports", ":material/bar_chart:", page_rapports),
    "discussion": ("Discussion", ":material/forum:", page_discussion),
    "notifications": ("Notifications", ":material/notifications:", page_notifications),
    "profil": ("Mon profil", ":material/account_circle:", page_profil),
    "membres": ("Membres & rapports", ":material/group:", page_membres),
}
NAV = [("PRINCIPAL", ["dashboard", "projets"]), ("TERRAIN", ["cultures", "activites", "photos"]),
       ("FINANCES", ["budget", "rapports"]), ("ÉQUIPE", ["discussion", "notifications", "profil", "membres"])]


def visible(k):
    """La page des membres n'est proposée qu'aux administrateurs quand l'identification est active."""
    u = st.session_state.get("user")
    return not (k == "membres" and u and not u["admin"])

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


def topbar(page):
    p = C.get_project(PID())
    chips = (f'<span class="chip alert">🔔 {nb_alerts}</span>' if nb_alerts else "") + \
            f'<span class="chip">{avatar_html(20) if st.session_state.get("user") else "👤"} {html.escape(me())}</span>'
    st.markdown(f'<div class="topbar"><div>SA-TH<span class="sep">/</span>{html.escape(p["name"])}'
                f'<span class="sep">/</span><b>{PAGES[page][0]}</b></div><div>{chips}</div></div>',
                unsafe_allow_html=True)


if "page" not in st.session_state or st.session_state.page not in PAGES:
    st.session_state.page = "dashboard"

with st.sidebar:
    brand()
    if not st.session_state.get("mobile"):
        project_picker()
        for section, keys in NAV:
            st.markdown(f'<div class="navsec">{section}</div>', unsafe_allow_html=True)
            for k in [x for x in keys if visible(x)]:
                if st.button(label(k), key=f"nav_{k}", icon=PAGES[k][1], width="stretch",
                             type="primary" if st.session_state.page == k else "tertiary"):
                    st.session_state.page = k
                    st.rerun()
    st.markdown('<div class="navsec">COMPTE</div>', unsafe_allow_html=True)
    u = st.session_state.get("user")
    if u:
        st.markdown(f'<div style="display:flex;align-items:center;gap:10px;padding:.2rem 0 .4rem">{avatar_html(38)}'
                    f'<div style="line-height:1.2"><b>{html.escape(u["name"])}</b><br>'
                    f'<small style="color:#6b7c63">{html.escape(u["email"])}</small></div></div>', unsafe_allow_html=True)
        if st.button("Se déconnecter", icon=":material/logout:", type="tertiary", width="stretch"):
            C.revoke_device_token(st.session_state.get("device_token"))
            for k_ in ("user", "otp_email", "auth", "device_token", "avatar_b64"):
                st.session_state.pop(k_, None)
            st.session_state.bridge_msg = {"type": "sath_forget"}
            st.rerun()
    else:
        st.text_input("Votre nom", key="name")
        if not st.session_state.get("name"):
            st.caption("⚠️ Indiquez votre nom : il sera associé à ce que vous saisissez.")
    st.toggle("📱 Mode mobile", key="mobile")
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
    opts = [k for k in PAGES if visible(k)]
    page = st.selectbox("Menu", opts, format_func=label, key="nav_m",
                        index=opts.index(st.session_state.page) if st.session_state.page in opts else 0)
    st.session_state.page = page
else:
    page = st.session_state.page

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

topbar(page)
PAGES[page][2]()
bridge()
