"""
Powerwise - Flask backend + website.

Run:   python app.py        ->  http://127.0.0.1:5000   (website AND API on the same address)

Auth      POST /api/auth/register | /api/auth/login | /api/auth/demo | /api/auth/logout    GET /api/auth/me
Household GET  /api/household            -> user, settings, bills, appliances, calculated summary
          PUT  /api/household/bills       PUT /api/household/appliances      PUT /api/household/settings
Forecast  GET  /api/me/forecast          -> next-week + next-month forecast for the logged-in user (saved in DB)
          GET  /api/me/insights          -> per-appliance breakdown + saving tips
Open API  POST /api/forecast  /api/anomaly   GET /api/health  /api/model-info     (stateless, no login)
"""
import json
import os
import re
import secrets
from datetime import timedelta
from functools import wraps

from flask import Flask, g, jsonify, request, send_from_directory, session
from werkzeug.security import check_password_hash, generate_password_hash

import db
import services
from predict import check_anomaly, ensure_models, forecast
from services import ValidationError

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
DEMO_EMAIL = "demo@powerwise.app"


def _secret_key():
    key = os.environ.get("SECRET_KEY")
    if key:
        return key
    path = os.path.join(BASE_DIR, ".secret_key")          # generated once, kept between restarts
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(secrets.token_hex(32))
    return open(path).read().strip()


app = Flask(__name__, static_folder=os.path.join(BASE_DIR, "frontend"), static_url_path="")
app.config.update(SECRET_KEY=_secret_key(), SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  PERMANENT_SESSION_LIFETIME=timedelta(days=30), MAX_CONTENT_LENGTH=1_000_000)
db.init_db()


# ------------------------------------------------------------------ helpers
def conn():
    if "db" not in g:
        g.db = db.connect()
    return g.db


@app.teardown_appcontext
def _close(_):
    c = g.pop("db", None)
    if c is not None:
        c.close()


def body():
    data = request.get_json(silent=True)          # requires Content-Type: application/json (blocks cross-site form posts)
    if not isinstance(data, dict):
        raise ValidationError("Request body must be a JSON object.")
    return data


def login_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if not session.get("uid"):
            return jsonify(error="Please log in."), 401
        return fn(*a, **kw)
    return wrapper


@app.errorhandler(ValidationError)
def _validation(e):
    return jsonify(error=str(e)), 400


@app.errorhandler(404)
def _404(e):
    if request.path.startswith("/api/"):
        return jsonify(error="Not found."), 404
    return send_from_directory(app.static_folder, "index.html")


@app.errorhandler(Exception)
def _500(e):
    from werkzeug.exceptions import HTTPException
    if isinstance(e, HTTPException):
        return jsonify(error=e.description), e.code
    app.logger.exception("Unhandled error")
    return jsonify(error="Something went wrong on the server."), 500


def household():
    h = services.load_household(conn(), session["uid"])
    h["summary"] = services.summary(h)          # appliance totals + previous bill, shown on the setup pages
    return h


def start_session(uid, remember=False):
    session.clear()
    session["uid"] = uid
    session.permanent = bool(remember)


def create_user(name, email, password, meter_type="prepaid", meter_number=None, is_demo=0):
    c = conn()
    cur = c.execute("INSERT INTO users(name, email, password_hash, meter_type, meter_number, is_demo) VALUES (?,?,?,?,?,?)",
                    (name, email, generate_password_hash(password), meter_type, meter_number, is_demo))
    c.execute("INSERT INTO settings(user_id) VALUES (?)", (cur.lastrowid,))
    c.commit()
    return cur.lastrowid


# ------------------------------------------------------------------ website
@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


# ------------------------------------------------------------------ auth
@app.post("/api/auth/register")
def register():
    d = body()
    name, email = str(d.get("name", "")).strip(), str(d.get("email", "")).strip().lower()
    password, meter = str(d.get("password", "")), d.get("meter_type", "prepaid")
    number = str(d.get("meter_number") or "").strip()[:64] or None
    if not name:
        raise ValidationError("Please enter your full name.")
    if not EMAIL_RE.match(email):
        raise ValidationError("Please enter a valid email address.")
    if len(password) < 8:
        raise ValidationError("Password must be at least 8 characters.")
    if meter not in ("prepaid", "postpaid"):
        raise ValidationError("Choose how your household is metered.")
    if conn().execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
        return jsonify(error="An account with this email already exists. Try logging in."), 409
    uid = create_user(name[:120], email, password, meter, number)
    start_session(uid, True)
    return jsonify(household()), 201


@app.post("/api/auth/login")
def login():
    d = body()
    email = str(d.get("email", "")).strip().lower()
    row = conn().execute("SELECT id, password_hash, is_demo FROM users WHERE email=?", (email,)).fetchone()
    if not row or not check_password_hash(row["password_hash"], str(d.get("password", ""))):
        return jsonify(error="Email or password is incorrect."), 401
    start_session(row["id"], d.get("remember"))
    return jsonify(household())


@app.post("/api/auth/demo")
def demo():
    """'Explore a sample' - a shared demo household that is reset to the sample data every time."""
    c = conn()
    row = c.execute("SELECT id FROM users WHERE email=?", (DEMO_EMAIL,)).fetchone()
    uid = row["id"] if row else create_user("Alex Sample", DEMO_EMAIL, secrets.token_urlsafe(24), "prepaid", None, 1)
    services.load_sample(c, uid)
    c.commit()
    start_session(uid)
    return jsonify(household())


@app.post("/api/auth/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


@app.get("/api/auth/me")
def me():
    if not session.get("uid"):
        return jsonify(user=None)
    try:
        return jsonify(household())
    except TypeError:                      # user was deleted -> stale cookie
        session.clear()
        return jsonify(user=None)


# ------------------------------------------------------------------ household data
@app.get("/api/household")
@login_required
def get_household():
    return jsonify(household())


@app.put("/api/household/bills")
@login_required
def put_bills():
    rows = services.clean_bills(body().get("bills"))
    services.save_bills(conn(), session["uid"], rows)
    conn().commit()
    return jsonify(household())


@app.put("/api/household/appliances")
@login_required
def put_appliances():
    d = body()
    rows = services.clean_appliances(d.get("appliances"))
    c = conn()
    services.save_appliances(c, session["uid"], rows)
    if d.get("fridge_duty") is not None:
        duty = services._num(d["fridge_duty"], "Fridge duty cycle", 0.05, 1)
        c.execute("UPDATE settings SET fridge_duty=? WHERE user_id=?", (duty, session["uid"]))
    c.commit()
    return jsonify(household())


@app.put("/api/household/settings")
@login_required
def put_settings():
    d, c = body(), conn()
    cur = household()["settings"]
    rate = services._num(d.get("rate_per_kwh", cur["rate_per_kwh"]), "Energy rate", 0.5, 200)
    occ = int(services._num(d.get("occupants", cur["occupants"]), "Occupants", 1, 30))
    kw = services._num(d.get("sanctioned_load_kw", cur["sanctioned_load_kw"]), "Sanctioned load", 0.5, 20, allow_none=True)
    c.execute("UPDATE settings SET rate_per_kwh=?, occupants=?, sanctioned_load_kw=? WHERE user_id=?",
              (rate, occ, kw, session["uid"]))
    c.commit()
    return jsonify(household())


# ------------------------------------------------------------------ forecasts
@app.get("/api/me/forecast")
@login_required
def my_forecast():
    result = services.compute_forecast(household())
    services.save_forecast(conn(), session["uid"], result)
    conn().commit()
    return jsonify(result)


@app.get("/api/me/insights")
@login_required
def my_insights():
    return jsonify(services.compute_insights(household()))


@app.get("/api/me/forecast-history")
@login_required
def forecast_history():
    rows = conn().execute("SELECT created_at, target_month, month_kwh, month_bill_bdt, week_kwh, week_bill_bdt "
                          "FROM forecasts WHERE user_id=? ORDER BY id DESC LIMIT 20", (session["uid"],))
    return jsonify([dict(r) for r in rows])


# ------------------------------------------------------------------ open, stateless API (from the original project)
@app.get("/api/health")
def health():
    return jsonify(status="ok")


@app.get("/api/model-info")
def model_info():
    with open(os.path.join(BASE_DIR, "reports", "metrics.json")) as f:
        m = json.load(f)
    pick = lambda k: {"model": m[k]["model"], "r2_test": m[k]["test_kwh"]["R2"], "r2_evaluation": m[k]["evaluation_kwh"]["R2"],
                      "mae_bdt_evaluation": m[k]["evaluation_bill_bdt"]["MAE"]}
    return jsonify(next_month=pick("next_month_kwh"), next_week=pick("next_week_kwh"),
                   training_data="synthetic households (200 train / 100 test / 50 evaluation)")


@app.route("/api/forecast", methods=["POST", "OPTIONS"])
def api_forecast():
    if request.method == "OPTIONS":
        return "", 204
    try:
        return jsonify(forecast(request.get_json(force=True)))
    except (KeyError, ValueError, TypeError) as e:
        return jsonify(error=f"Invalid input: {e}"), 400


@app.route("/api/anomaly", methods=["POST", "OPTIONS"])
def api_anomaly():
    if request.method == "OPTIONS":
        return "", 204
    d = request.get_json(force=True)
    return jsonify(check_anomaly(float(d["actual_kwh"]), float(d["predicted_kwh"])))


ensure_models()

if __name__ == "__main__":
    app.run(debug=False, host="127.0.0.1", port=int(os.environ.get("PORT", 5000)))
