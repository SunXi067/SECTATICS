"""SECTACTICS web app: upload any file, get an analysis, an interactive question dashboard and two reports.

    python app.py                       # http://127.0.0.1:5000
    SECTACTICS_ENV=production ...       # turns demo checkout off; needs RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET

State lives in memory per browser session (the uploaded data, the analyses) and in a private folder per session on disk
(generated reports; the upload itself is deleted as soon as it has been read). Idle sessions are purged.

The one exception is a signed-in person: their upload is also kept, encrypted, for 30 days so the analysis can be reopened (see
sectactics/accounts.py). People who are not signed in get nothing kept.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import shutil
import tempfile
import threading
import time
from pathlib import Path

from flask import Flask, abort, jsonify, make_response, render_template, request, send_file, session

import config as C
from sectactics import accounts as AC
from sectactics import briefing, ingest, reports
from sectactics import briefing_reports as BR
from sectactics.engine import assess
from sectactics.loader import DatasetError
from sectactics.payments import PaymentError, Payments
from sectactics.schema import data_dictionary

app = Flask(__name__, static_folder="static", template_folder="templates")
app.config.update(SECRET_KEY=C.secret_key(), MAX_CONTENT_LENGTH=C.MAX_UPLOAD_MB * 1024 * 1024, SESSION_COOKIE_HTTPONLY=True,
                  SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=(C.ENV == "production"), JSON_SORT_KEYS=False)

SESSIONS_DIR = C.WORKSPACE / "sessions"
SESSION_TTL_S = 4 * 3600
MAX_SESSIONS = 40
STATE: dict[str, dict] = {}
LOCK = threading.RLock()
PAY = Payments()
ACC = AC.Accounts() if AC.available() else None                      # None: saving is off rather than storing anything unencrypted
SAMPLE = C.DATA_DIR / "sectactics_incidents.csv"
SAMPLE_BIZ = C.DATA_DIR / "sample_business_orders.csv"


# --------------------------------------------------------------------------- session state
def _gc() -> None:
    now = time.time()
    with LOCK:
        for sid in [s for s, v in STATE.items() if now - v["seen"] > SESSION_TTL_S]:
            STATE.pop(sid, None)
            shutil.rmtree(SESSIONS_DIR / sid, ignore_errors=True)
        while len(STATE) > MAX_SESSIONS:                                  # evict least recently used
            sid = min(STATE, key=lambda s: STATE[s]["seen"])
            STATE.pop(sid, None)
            shutil.rmtree(SESSIONS_DIR / sid, ignore_errors=True)
    if SESSIONS_DIR.exists():                                              # folders left behind by a restart
        for d in SESSIONS_DIR.iterdir():
            if d.name not in STATE and now - d.stat().st_mtime > SESSION_TTL_S:
                shutil.rmtree(d, ignore_errors=True)


def _sid() -> str:
    if "sid" not in session:
        session["sid"] = secrets.token_hex(16)
        session["csrf"] = secrets.token_hex(16)
    return session["sid"]


def _state(create: bool = True) -> dict | None:
    sid = _sid()
    with LOCK:
        st = STATE.get(sid)
        if st is None and create:
            st = STATE[sid] = {"mode": None, "pr": None, "ing": None, "df": None, "tbl": None, "quality": None, "fp": None, "name": None, "is_sample": False, "cache": {}, "tcache": {}, "acache": {},
                               "bundles": {}, "seen": time.time(), "lock": threading.RLock(), "save_id": None, "save_uid": None}
            (SESSIONS_DIR / sid).mkdir(parents=True, exist_ok=True)
        if st:
            st["seen"] = time.time()
        return st


def _need_data() -> dict:
    st = _state()
    if st["mode"] is None:
        abort(make_response(jsonify(error="No data loaded. Upload a file or try a sample."), 409))
    return st


def _orgs(st: dict) -> list:
    return sorted(st["df"]["Organisation"].dropna().astype(str).unique()) if st["mode"] == "incident" else []


def _org(st: dict) -> str:
    if st["mode"] != "incident":
        return "All"
    org = request.values.get("org") or (request.get_json(silent=True) or {}).get("org") or "All"
    orgs = _orgs(st)
    if len(orgs) == 1:
        return orgs[0]
    if org != "All" and org not in orgs:
        abort(make_response(jsonify(error="Unknown organisation."), 400))
    return org


def _assessment(st: dict, org: str) -> dict:
    if st["mode"] != "incident":
        abort(make_response(jsonify(error="This data is shown as general data, so there is no security risk assessment. Use 'Analyse as security incidents' if it is an incident log."), 409))
    with st["lock"]:
        if org not in st["cache"]:
            st["cache"][org] = assess(st["df"], org=None if org == "All" else org, meta={"is_sample": st["is_sample"], "source": st["name"]},
                                      quality=st["quality"])
        return st["cache"][org]


def _report_id(st: dict, org: str) -> str:
    return hashlib.sha1(f'{st["fp"]}|{st["mode"]}|{org}'.encode()).hexdigest()[:12]


def _table(st: dict, org: str):
    """The typed table behind the question dashboard: the uploaded data itself, or the incident frame for one organisation."""
    if st["mode"] == "briefing":
        return st["tbl"]
    with st["lock"]:
        if org not in st["tcache"]:
            st["tcache"][org] = ingest.table_for_incidents(st["df"], org, source=st["name"] or "", fmt=(st["ing"].fmt if st["ing"] else ""))
        return st["tcache"][org]


def _analysis(st: dict, org: str, filters: dict | None) -> dict:
    key = (org, json.dumps(filters or {}, sort_keys=True))
    with st["lock"]:
        if key not in st["acache"]:
            if len(st["acache"]) > 40:
                st["acache"].clear()
            a = briefing.analyse(_table(st, org), filters)
            a["meta"]["is_sample"] = st["is_sample"]
            a["meta"]["mode"] = st["mode"]
            st["acache"][key] = a
        return st["acache"][key]


def _clean_filters(obj) -> dict:
    """Only the four filter shapes the analysis understands, with plain strings and numbers; anything else is dropped."""
    f = {}
    if not isinstance(obj, dict):
        return f
    d = obj.get("date")
    if isinstance(d, dict):
        f["date"] = {k: str(d[k])[:10] for k in ("from", "to") if isinstance(d.get(k), str) and d[k]}
    v = obj.get("values")
    if isinstance(v, dict):
        f["values"] = {str(k)[:120]: [str(x)[:120] for x in vals[:200]] for k, vals in list(v.items())[:12] if isinstance(vals, list) and vals}
    w = obj.get("weekday")
    if isinstance(w, list):
        days = sorted({x for x in w[:7] if isinstance(x, int) and not isinstance(x, bool) and 0 <= x <= 6})
        if days:
            f["weekday"] = days
    r = obj.get("range")
    if isinstance(r, dict):
        f["range"] = {str(k)[:120]: [x for x in rng[:2]] for k, rng in list(r.items())[:12] if isinstance(rng, list) and len(rng) == 2 and all(isinstance(x, (int, float)) or x is None for x in rng)}
    return f


def _bundle(st: dict, org: str) -> dict:
    """Generated report files for one data set (built once, then cached)."""
    if st["mode"] == "incident" and org == "All" and len(_orgs(st)) > 1:
        abort(make_response(jsonify(error="Choose one organisation: reports are written for a single organisation."), 400))
    rid = _report_id(st, org)
    with st["lock"]:
        b = st["bundles"].get(rid)
        if b:
            return b
        out = SESSIONS_DIR / _sid() / "reports" / rid
        with tempfile.TemporaryDirectory() as td:
            if st["mode"] == "incident":
                res = _assessment(st, org)
                std = reports.build_standard(res, td)
                pub = reports.build_public(reports.public_view(res))
            else:
                a = _analysis(st, "All", None)
                std = BR.build_standard(a, td)
                pub = BR.build_public(BR.public_view(a))
            std_files = reports.export(std, out, "SECTACTICS_Standard_Report")
        pub_files = reports.export(pub, out, "SECTACTICS_Public_Summary")
        b = {"rid": rid, "standard": std_files, "public": pub_files, "sections": [x["text"] for x in std.blocks if x["k"] == "h" and x["level"] == 1]}
        st["bundles"][rid] = b
        return b


# --------------------------------------------------------------------------- guards
_BUCKETS: dict[tuple, list] = {}


def _rate(name: str, limit: int, per_s: int) -> None:
    key = (name, request.remote_addr)
    now = time.time()
    with LOCK:
        hits = [t for t in _BUCKETS.get(key, []) if now - t < per_s]
        if len(hits) >= limit:
            abort(make_response(jsonify(error="Too many requests. Wait a moment and try again."), 429))
        hits.append(now)
        _BUCKETS[key] = hits


@app.before_request
def _before():
    if secrets.randbelow(20) == 0:
        _gc()
    if request.method == "POST" and request.endpoint != "pay_webhook":
        sent, have = request.headers.get("X-CSRF-Token", ""), session.get("csrf", "")
        if not have or not hmac.compare_digest(sent, have):
            abort(make_response(jsonify(error="Your session expired. Reload the page and try again."), 403))


@app.after_request
def _headers(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "same-origin"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    resp.headers["Content-Security-Policy"] = ("default-src 'self'; script-src 'self' https://checkout.razorpay.com; style-src 'self' 'unsafe-inline'; "
                                               "img-src 'self' data: https://*.razorpay.com; frame-src https://api.razorpay.com https://checkout.razorpay.com; "
                                               "connect-src 'self' https://*.razorpay.com; base-uri 'none'; form-action 'self'; object-src 'none'")
    if request.path.startswith("/api/") or request.path.startswith("/download/") or request.path.startswith("/report/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


@app.errorhandler(413)
def _too_big(_e):
    return jsonify(error=f"That file is larger than the {C.MAX_UPLOAD_MB} MB limit."), 413


@app.errorhandler(404)
def _nf(_e):
    return (jsonify(error="Not found."), 404) if request.path.startswith(("/api/", "/download/", "/report/")) else ("Not found", 404)


# --------------------------------------------------------------------------- pages and data
@app.get("/")
def index():
    _sid()
    return render_template("index.html", csrf=session["csrf"], project=C.PROJECT, tagline=C.TAGLINE, version=C.VERSION, max_mb=C.MAX_UPLOAD_MB)


@app.get("/api/state")
def api_state():
    st = _state()
    ing = st["ing"]
    loaded = st["mode"] is not None
    n = (int(len(st["df"])) if st["mode"] == "incident" else int(len(st["tbl"].df))) if loaded else 0
    saved = _saved_view(st) if loaded else None
    return jsonify(saved=saved, loaded=loaded, mode=st["mode"], source=st["name"], is_sample=st["is_sample"], rows=n, organisations=_orgs(st) if loaded else [], quality=st["quality"],
                   fmt=ing.fmt if ing else None, notes=ing.notes if ing else [], tables=ing.candidates if ing else [], chosen=ing.chosen if ing else None,
                   why=ing.why if ing else "", could_be_incident=bool(ing.could_be_incident) if ing else False, payments=PAY.public_config())


def _install(st: dict, pr, ing, is_sample: bool) -> None:
    with st["lock"]:
        st.update(pr=pr, ing=ing, mode=ing.mode, df=ing.df, tbl=ing.table, quality=ing.rep.to_dict() if ing.rep else None, name=ing.name, is_sample=is_sample,
                  cache={}, tcache={}, acache={}, bundles={})
        st["fp"] = hashlib.sha1(pd_hash(ing.df if ing.mode == "incident" else ing.raw)).hexdigest()
    _sync_saved(st)


def pd_hash(df) -> bytes:
    import pandas as pd
    return pd.util.hash_pandas_object(df.astype(str), index=False).values.tobytes()


def _load_ok(st: dict) -> dict:
    ing = st["ing"]
    return dict(ok=True, mode=ing.mode, rows=int(len(st["df"]) if ing.mode == "incident" else len(st["tbl"].df)), notes=ing.notes, tables=ing.candidates, chosen=ing.chosen)


@app.post("/api/load-sample")
def load_sample():
    _rate("load", 20, 60)
    kind = (request.get_json(silent=True) or {}).get("kind", "incidents")
    st = _state()
    if kind == "business":
        if not SAMPLE_BIZ.exists():
            from sectactics.generator import generate_business
            C.DATA_DIR.mkdir(parents=True, exist_ok=True)
            generate_business().to_csv(SAMPLE_BIZ, index=False)
        pr = ingest.prepare(SAMPLE_BIZ, "sample_business_orders.csv (fictional)")
    elif kind == "incidents":
        if not SAMPLE.exists():
            from sectactics.generator import generate
            C.DATA_DIR.mkdir(parents=True, exist_ok=True)
            generate().to_csv(SAMPLE, index=False)
        pr = ingest.prepare(SAMPLE, "sectactics_sample_incidents.csv (fictional)")
    else:
        return jsonify(error="Unknown sample."), 400
    st["save_id"] = st["save_uid"] = None                                 # samples are never saved
    _install(st, pr, ingest.build(pr), True)
    return jsonify(_load_ok(st))


@app.post("/api/upload")
def upload():
    _rate("upload", C.UPLOADS_PER_10_MIN, 600)
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify(error="Choose a file to upload."), 400
    suffix = Path(f.filename).suffix.lower()
    ext = suffix if re.fullmatch(r"\.[a-z0-9]{1,8}", suffix) else ""                    # only a tie-breaker: the content decides the format
    st = _state()
    user = _user()
    dest = SESSIONS_DIR / _sid() / f"upload_{secrets.token_hex(6)}{ext}"
    f.save(dest)
    name = re.sub(r"[^\w.\- ]", "_", Path(f.filename).name)[:80]
    try:
        raw = dest.read_bytes() if user else None                         # kept only for a signed-in person, and only to be saved encrypted
        pr = ingest.prepare(dest, name)
        ing = ingest.build(pr)
    except DatasetError as e:
        return jsonify(error=str(e)), 400
    except Exception:                                                     # a malformed file must not crash the session
        app.logger.exception("upload failed")
        return jsonify(error="That file could not be read. Check that it is a complete, valid export, or try saving it as CSV or Excel."), 400
    finally:
        dest.unlink(missing_ok=True)                                      # the parsed data is in memory; keep nothing raw on disk
    st["save_id"] = st["save_uid"] = None
    _install(st, pr, ing, False)
    out = _load_ok(st)
    if raw is not None:
        out["saved"] = _auto_save(st, user, raw, ext, name, out["rows"])
    return jsonify(out)


def _rebuild(table=None, force=None):
    st = _need_data()
    pr = st["pr"]
    try:
        ing = ingest.build(pr, table=table, force=force)
    except DatasetError as e:
        return jsonify(error=str(e)), 400
    _install(st, pr, ing, st["is_sample"])
    return jsonify(_load_ok(st))


@app.post("/api/use-table")
def use_table():
    _rate("load", 30, 60)
    st = _need_data()
    t = str((request.get_json(silent=True) or {}).get("table", ""))
    return _rebuild(table=t, force=st["mode"])


@app.get("/api/preview")
def api_preview():
    """The first rows and the type found for every column, with any choices already made."""
    st = _need_data()
    return jsonify(ingest.preview(st["pr"], st["ing"]))


@app.post("/api/columns")
def set_columns():
    """Apply the person's column choices (leave out, rename, set the type) and analyse again."""
    _rate("load", 30, 60)
    st = _need_data()
    pr, ing = st["pr"], st["ing"]
    cand = next(c for c in pr.cands if c["rt"].name == ing.chosen)
    before = dict(pr.overrides)
    try:
        pr.overrides = {**before, ing.chosen: ingest.clean_overrides(cand["raw"], (request.get_json(silent=True) or {}).get("columns"))}
        new = ingest.build(pr, table=ing.chosen, force=st["mode"])
    except DatasetError as e:
        pr.overrides = before                                            # a choice that does not work leaves everything as it was
        return jsonify(error=str(e)), 400
    except Exception:
        pr.overrides = before
        app.logger.exception("column choices failed")
        return jsonify(error="Those column choices could not be applied."), 400
    _install(st, pr, new, st["is_sample"])
    return jsonify(_load_ok(st))


@app.post("/api/set-mode")
def set_mode():
    _rate("load", 30, 60)
    st = _need_data()
    m = (request.get_json(silent=True) or {}).get("mode")
    if m not in ("incident", "briefing"):
        return jsonify(error="Unknown mode."), 400
    return _rebuild(table=st["ing"].chosen, force=m)


@app.get("/api/assessment")
def api_assessment():
    st = _need_data()
    org = _org(st)
    return jsonify(_assessment(st, org))


@app.get("/api/dictionary")
def api_dictionary():
    d = data_dictionary()
    return jsonify(columns=json.loads(d.to_json(orient="records")))


# --------------------------------------------------------------------------- accounts and saved analyses
def _user() -> dict | None:
    """The signed-in person, or None. A sign-in stops working if the account is deleted or its password was changed."""
    if ACC is None or "uid" not in session:
        return None
    u = ACC.user(session.get("uid"), session.get("ep"))
    if u is None:
        session.pop("uid", None)
        session.pop("ep", None)
    return u


def _sign_in(u: dict) -> None:
    session["uid"], session["ep"] = u["id"], u["epoch"]


def _need_accounts():
    if ACC is None:
        abort(make_response(jsonify(error="Accounts are not available on this server.", code="accounts_unavailable"), 503))


def _signed_in() -> dict:
    _need_accounts()
    u = _user()
    if u is None:
        abort(make_response(jsonify(error="Sign in to use your saved analyses.", code="signin"), 401))
    return u


def _account_view(u: dict | None) -> dict:
    if ACC is None:
        return {"available": False}
    if not u:
        return {"available": True, "signed_in": False, "save_days": ACC.days}
    return {"available": True, "signed_in": True, "email": u["email"], "save_days": ACC.days, "max_saved": ACC.max_saved, "saved": ACC.list_saved(u["id"])}


def _drop_data() -> None:
    """Forget this browser session's data and generated reports (used when signing out, so the next person on a shared computer sees nothing)."""
    sid = session.get("sid")
    with LOCK:
        STATE.pop(sid, None)
    if sid:
        shutil.rmtree(SESSIONS_DIR / sid, ignore_errors=True)


def _saved_view(st: dict) -> dict | None:
    sid, uid = st.get("save_id"), st.get("save_uid")
    if not sid or ACC is None:
        return None
    m = ACC.get(uid, sid)
    if m is None:                                                         # deleted, or its days are over
        st["save_id"] = st["save_uid"] = None
        return None
    return {"id": m["id"], "expires_at": m["expires_at"], "days_left": m["days_left"]}


def _sync_saved(st: dict) -> None:
    """Keep the saved record's reading of the file (mode, table, column choices) in step with what the person is looking at."""
    sid, uid = st.get("save_id"), st.get("save_uid")
    if sid and uid and ACC is not None and st.get("ing") is not None:
        try:
            ACC.update(uid, sid, mode=st["mode"], table=st["ing"].chosen, overrides=st["pr"].overrides)
        except Exception:
            app.logger.exception("could not update the saved analysis")


def _auto_save(st: dict, user: dict, raw: bytes, ext: str, name: str, rows: int) -> dict:
    try:
        m = ACC.save(user["id"], raw, name, ext, st["mode"], st["ing"].chosen, st["pr"].overrides, rows)
    except AC.AccountError as e:
        return {"ok": False, "reason": str(e)}
    except Exception:
        app.logger.exception("save failed")
        return {"ok": False, "reason": "This analysis could not be saved. It is still open for this visit."}
    st["save_id"], st["save_uid"] = m["id"], user["id"]
    return {"ok": True, "id": m["id"], "expires_at": m["expires_at"], "days_left": m["days_left"]}


def _auth_call(fn):
    try:
        return fn()
    except AC.AccountError as e:
        return jsonify(error=str(e)), 400


@app.get("/api/account")
def account_info():
    return jsonify(_account_view(_user()))


@app.post("/api/account/signup")
def account_signup():
    _rate("signup", 6, 3600)
    _need_accounts()
    d = request.get_json(silent=True) or {}

    def go():
        u = ACC.signup(d.get("email"), d.get("password"))
        _sign_in(u)
        return jsonify(ok=True, recovery_code=u["recovery_code"], **_account_view(u))
    return _auth_call(go)


@app.post("/api/account/login")
def account_login():
    _rate("login", 20, 600)
    _need_accounts()
    d = request.get_json(silent=True) or {}

    def go():
        u = ACC.login(d.get("email"), d.get("password"))
        _sign_in(u)
        return jsonify(ok=True, **_account_view(u))
    return _auth_call(go)


@app.post("/api/account/logout")
def account_logout():
    _drop_data()
    session.pop("uid", None)
    session.pop("ep", None)
    return jsonify(ok=True, **_account_view(None))


@app.post("/api/account/reset")
def account_reset():
    _rate("reset", 10, 600)
    _need_accounts()
    d = request.get_json(silent=True) or {}

    def go():
        u = ACC.reset_password(d.get("email"), d.get("code"), d.get("password"))
        _sign_in(u)
        return jsonify(ok=True, recovery_code=u["recovery_code"], **_account_view(u))
    return _auth_call(go)


@app.post("/api/account/password")
def account_password():
    _rate("login", 20, 600)
    u = _signed_in()
    d = request.get_json(silent=True) or {}

    def go():
        u2 = ACC.change_password(u["id"], d.get("current"), d.get("password"))
        _sign_in(u2)
        return jsonify(ok=True, **_account_view(u2))
    return _auth_call(go)


@app.post("/api/account/delete")
def account_delete():
    _rate("login", 20, 600)
    u = _signed_in()
    d = request.get_json(silent=True) or {}

    def go():
        n = ACC.delete_user(u["id"], d.get("password"))
        _drop_data()
        session.pop("uid", None)
        session.pop("ep", None)
        return jsonify(ok=True, deleted=n, **_account_view(None))
    return _auth_call(go)


@app.post("/api/saved/<sid>/open")
def saved_open(sid: str):
    """Reopen a saved analysis: the stored file is read again with the person's earlier column choices, mode and table."""
    _rate("load", 30, 60)
    u = _signed_in()
    st = _state()
    try:
        rec = ACC.load(u["id"], sid)
    except AC.AccountError as e:
        return jsonify(error=str(e)), 404
    dest = SESSIONS_DIR / _sid() / f"restore_{secrets.token_hex(6)}{rec['ext']}"
    try:
        dest.write_bytes(rec["raw"])
        pr = ingest.prepare(dest, rec["name"])
        try:
            pr.overrides = rec["overrides"]
            ing = ingest.build(pr, table=rec["table"] or None, force=rec["mode"])
        except Exception:                                                 # a choice that no longer applies must not lock the person out of their data
            pr.overrides = {}
            ing = ingest.build(pr, table=None, force=None)
    except DatasetError as e:
        return jsonify(error=str(e)), 400
    except Exception:
        app.logger.exception("reopening a saved analysis failed")
        return jsonify(error="This saved analysis could not be reopened."), 400
    finally:
        dest.unlink(missing_ok=True)
    st["save_id"] = st["save_uid"] = None
    _install(st, pr, ing, False)
    st["save_id"], st["save_uid"] = sid, u["id"]
    out = _load_ok(st)
    out["saved"] = {"ok": True, "id": sid, "expires_at": rec["expires_at"], "days_left": rec["days_left"]}
    return jsonify(out)


@app.post("/api/saved/<sid>/delete")
def saved_delete(sid: str):
    u = _signed_in()
    st = _state()
    if not ACC.delete(u["id"], sid):
        return jsonify(error="That saved analysis was not found."), 404
    if st.get("save_id") == sid:
        st["save_id"] = st["save_uid"] = None
    return jsonify(ok=True, **_account_view(u))


def _sweep_forever() -> None:
    while True:
        time.sleep(3600)
        try:
            if ACC is not None:
                ACC.purge_expired()
        except Exception:
            app.logger.exception("clearing expired analyses failed")


if ACC is not None:
    try:
        ACC.purge_expired()                                               # anything that expired while the server was off
    except Exception:
        app.logger.exception("clearing expired analyses failed")
    threading.Thread(target=_sweep_forever, name="expired-analyses", daemon=True).start()


# --------------------------------------------------------------------------- reports
def _paid_for(rid: str) -> bool:
    return any(PAY.is_paid(o, rid) for o in session.get("orders", []))


@app.get("/api/report")
def api_report():
    st = _need_data()
    org = _org(st)
    b = _bundle(st, org)
    return jsonify(report_id=b["rid"], organisation=org, mode=st["mode"], sections=b["sections"], paid=_paid_for(b["rid"]), payments=PAY.public_config(),
                   public_formats=sorted(b["public"]), standard_formats=sorted(b["standard"]), is_sample=st["is_sample"],
                   public_policy={k: v for k, v in C.PUBLIC_POLICY.items() if k.startswith("show_")})


def _file_suffix(fmt: str) -> str:
    """The data packs are named <report>_data.py / <report>_data.R, which is what their own header comment tells people to import or source."""
    return {"py": "_data.py", "r": "_data.R"}.get(fmt, "." + fmt)


def _send_report(path, fmt: str, name: str, attachment: bool = True):
    """The data packs are plain text scripts; the written reports keep their own types. Everything is a download except an HTML page."""
    kw = {"mimetype": "text/plain; charset=utf-8"} if fmt in ("py", "r") else {}
    return send_file(path, as_attachment=attachment and fmt != "html", download_name=name, **kw)


@app.get("/report/public.<fmt>")
def public_download(fmt: str):
    fmt = fmt.lower()
    if fmt not in C.REPORT_FORMATS:
        abort(404)
    st = _need_data()
    b = _bundle(st, _org(st))
    return _send_report(b["public"][fmt], fmt, f"SECTACTICS_Public_Summary{_file_suffix(fmt)}")


@app.post("/api/pay/create")
def pay_create():
    _rate("pay", 10, 600)
    st = _need_data()
    b = _bundle(st, _org(st))
    try:
        return jsonify(PAY.create_order(b["rid"]))
    except PaymentError as e:
        return jsonify(error=str(e)), 400


def _remember(order_id: str) -> None:
    orders = session.get("orders", [])
    if order_id not in orders:
        session["orders"] = (orders + [order_id])[-20:]


@app.post("/api/pay/verify")
def pay_verify():
    _rate("pay", 30, 600)
    d = request.get_json(silent=True) or {}
    try:
        s = PAY.verify_checkout(str(d.get("razorpay_order_id", "")), str(d.get("razorpay_payment_id", "")), str(d.get("razorpay_signature", "")))
    except PaymentError as e:
        return jsonify(error=str(e)), 400
    _remember(s["order_id"])
    return jsonify(s)


@app.post("/api/pay/demo")
def pay_demo():
    _rate("pay", 30, 600)
    try:
        s = PAY.demo_complete(str((request.get_json(silent=True) or {}).get("order_id", "")))
    except PaymentError as e:
        return jsonify(error=str(e)), 400
    _remember(s["order_id"])
    return jsonify(s)


@app.post("/api/pay/webhook", endpoint="pay_webhook")
def pay_webhook():
    try:
        out = PAY.handle_webhook(request.get_data(), request.headers.get("X-Razorpay-Signature", ""))
    except PaymentError as e:
        return jsonify(error=str(e)), 400
    return jsonify(ok=True, **out)


@app.get("/api/pay/status")
def pay_status():
    st = _need_data()
    b = _bundle(st, _org(st))
    return jsonify(paid=_paid_for(b["rid"]), report_id=b["rid"])


@app.get("/api/download-link")
def download_link():
    st = _need_data()
    b = _bundle(st, _org(st))
    fmt = request.args.get("fmt", "pdf").lower()
    if fmt not in b["standard"]:
        return jsonify(error="Unknown format."), 400
    order = next((o for o in session.get("orders", []) if PAY.is_paid(o, b["rid"])), None)
    if not order:
        return jsonify(error="Payment is required before downloading the standard report."), 402
    return jsonify(url=f"/download/standard.{fmt}?t={PAY.issue_token(order, fmt, bind=_sid())}&org={request.args.get('org', 'All')}")


@app.get("/download/standard.<fmt>")
def standard_download(fmt: str):
    fmt = fmt.lower()
    if fmt not in C.REPORT_FORMATS:
        abort(404)
    st = _need_data()
    b = _bundle(st, _org(st))
    try:
        rid = PAY.redeem_token(request.args.get("t", ""), fmt, bind=_sid())
    except PaymentError as e:
        return jsonify(error=str(e)), 402
    if rid != b["rid"]:
        return jsonify(error="This download link belongs to a different report."), 403
    return _send_report(b["standard"][fmt], fmt, f"SECTACTICS_Standard_Report{_file_suffix(fmt)}", attachment=True)


# --------------------------------------------------------------------------- question dashboard
@app.post("/api/analysis")
def api_analysis():
    """Ready-made questions with computed answers for the whole data set, or for the part chosen with filters."""
    _rate("analysis", 120, 300)
    st = _need_data()
    d = request.get_json(silent=True) or {}
    try:
        return jsonify(_analysis(st, _org(st), _clean_filters(d.get("filters"))))
    except ValueError as e:
        return jsonify(error=str(e)), 400


@app.get("/api/explore/schema")
def explore_schema():
    st = _need_data()
    return jsonify(briefing.explore_schema(_table(st, _org(st))))


@app.post("/api/explore")
def api_explore():
    """Build-your-own question: one measure by one grouping, with the same filters."""
    _rate("explore", 240, 300)
    st = _need_data()
    d = request.get_json(silent=True) or {}
    try:
        return jsonify(briefing.explore(_table(st, _org(st)), str(d.get("measure", "count"))[:200], str(d.get("by", ""))[:200], _clean_filters(d.get("filters")), d.get("top", 10)))
    except ValueError as e:
        return jsonify(error=str(e)), 400


if __name__ == "__main__":
    import os
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "5000")), debug=False, threaded=True)
