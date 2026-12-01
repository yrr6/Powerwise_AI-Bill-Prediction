# Powerwise – AI Electricity Bill Prediction (TEAM 5, ULAB)

A complete web app: **front end + Flask backend + SQLite database + the ML models**.
Predicts **next-week** and **next-month** electricity use (kWh) and converts it to **BDT** with the Bangladesh LT-A residential tariff.

## Run it
```bash
pip install -r requirements.txt
python app.py            # open http://127.0.0.1:5000
```
That's all: the same Flask server serves the website *and* the API. The database file (`powerwise.db`) is created automatically.
On the landing page, **Explore a sample** logs you into a demo household with the design's sample data.

If the saved models in `models/` were created with a different scikit-learn version, the app retrains them automatically
from `data/*.csv` on first start (about a minute). You can also do it manually: `python train_model.py`.

Optional settings (environment variables): `PORT` (default 5000), `SECRET_KEY` (session signing; a random one is generated into `.secret_key` otherwise), `POWERWISE_DB` (database path).

## Tests
```bash
python run_tests.py      # tariff maths + ML forecast (original)
python test_api.py       # accounts, validation, saved data, forecast, user isolation, demo
```

## How the pieces connect
```
Browser (frontend/)  ──fetch JSON──▶  app.py (Flask routes)  ──▶  services.py ──▶ predict.py ──▶ models/*.joblib
  hash-routed SPA                      sessions + validation          │               tariff.py / features.py
                                                                      ▼
                                                                  db.py → powerwise.db (SQLite)
```
| Screen (route) | What it does | API used |
|---|---|---|
| Landing `#/` | Hero, how it works, live model accuracy | `/api/model-info`, `/api/auth/demo` |
| Log in / Create account `#/login` `#/signup` | Account + meter type | `/api/auth/*` |
| Step 2 – Previous bills `#/setup/bills` | Bills (amount and/or kWh), CSV upload, flat-rate card | `PUT /api/household/bills`, `/settings` |
| Step 3 – Appliances `#/setup/appliances` | Units / watts / hours, fridge duty cycle, live totals | `PUT /api/household/appliances` |
| Step 4 – Forecast `#/forecast` | Next month + next week, range, vs-average, chart | `GET /api/me/forecast` |
| Appliance insights `#/insights` | Breakdown, cost, share, saving tips | `GET /api/me/insights` |

## Database (`schema.sql`; MySQL version in `schema_mysql.sql`)
`users` · `settings` (flat rate, occupants, sanctioned load, fridge duty cycle) · `bills` · `appliances` · `forecasts` (every forecast is saved with its full JSON).
Passwords are stored hashed (Werkzeug); sessions are signed HttpOnly cookies; every query is scoped to the logged-in user.

## API
Auth: `POST /api/auth/register | login | demo | logout`, `GET /api/auth/me`
Data: `GET /api/household`, `PUT /api/household/bills | appliances | settings`
Forecast: `GET /api/me/forecast`, `GET /api/me/insights`, `GET /api/me/forecast-history`
Open (no login, from the original project): `POST /api/forecast`, `POST /api/anomaly`, `GET /api/health`, `GET /api/model-info`

## Files
| File | Purpose |
|---|---|
| `app.py` | Flask app: serves the website, auth, household data, forecast routes |
| `services.py` | Validation, builds the model payload from DB rows, forecast + insights logic |
| `db.py`, `schema.sql`, `schema_mysql.sql` | Database layer |
| `frontend/` | `index.html`, `css/style.css`, `js/app.js`, `img/` |
| `tariff.py`, `features.py`, `predict.py`, `train_model.py` | ML + tariff (original, `predict.py` now self-heals model loading) |
| `data/`, `models/`, `reports/` | Datasets, trained models, metrics and plots |

## Method (unchanged)
Ridge / Random Forest / Gradient Boosting compared with 5-fold CV on train only; Gradient Boosting selected for both targets.
Next month: R² 0.971 (evaluation set), MAE ≈ 265 BDT. Next week: R² 0.958, MAE ≈ 80 BDT.
The forecast is kWh → BDT through the slab tariff, so it is always tariff-consistent.

## Things to know (put these in your report)
* **Synthetic training data.** High scores show the model learns the simulated patterns, not that it is proven on real meters. Retrain with real bills using the same CSV columns.
* **Two prices on screen.** Appliance pages use the editable *flat* rate (design's 10.63 BDT) for quick cost estimates; the forecast uses the real LT-A slab tariff + demand charge + assumed 5 % VAT.
* **Seasonality.** The target month's typical Dhaka temperature is a model input. Forecasts for a cool month (e.g. November) can be much lower than hot-season bills for homes with an AC; the forecast page explains this when it happens.
* **Bill upload** accepts CSV (`month, amount, kWh`). Reading photos/PDFs of bills (OCR) is not implemented.
* **Forgot password** has no email service behind it; it shows a notice.
* Built-in Flask server is for development/demo. For deployment use a production server (e.g. `gunicorn app:app`) behind HTTPS and set `SECRET_KEY`.
