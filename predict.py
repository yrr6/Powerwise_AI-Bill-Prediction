"""
Prediction service: turns what a user enters on the website into next-week / next-month forecasts.

    from predict import forecast
    result = forecast(payload)          # payload format: see example at the bottom
"""
import calendar
import os
import subprocess
import sys
from functools import lru_cache
import joblib
import numpy as np
import pandas as pd

from features import build_features
from tariff import monthly_bill, weekly_bill, units_from_bill

# Dhaka-like monthly climate (used when the website does not supply a weather forecast)
TEMP = {1: 19, 2: 22.5, 3: 26.5, 4: 29, 5: 29.8, 6: 29.5, 7: 29.3, 8: 29.4, 9: 29, 10: 27.5, 11: 23.5, 12: 19.8}
HUM = {1: 72, 2: 66, 3: 63, 4: 68, 5: 75, 6: 82, 7: 84, 8: 84, 9: 83, 10: 79, 11: 73, 12: 73}

# website appliance name -> model column prefix
NAME_MAP = {"tv": "tv", "ac": "ac", "air conditioner": "ac", "energy-saving light": "led", "energy light": "led",
            "led": "led", "tube light": "tube", "fan": "fan", "microwave": "mw", "fridge": "fridge",
            "refrigerator": "fridge"}


BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def retrain():
    """Re-create models/*.joblib from the CSVs (used when a saved model was built with another scikit-learn version)."""
    print("[predict] (re)training models - this takes about a minute ...", flush=True)
    subprocess.run([sys.executable, "train_model.py"], cwd=BASE_DIR, check=True, stdout=subprocess.DEVNULL)


@lru_cache(maxsize=None)
def _load(target):
    path = os.path.join(BASE_DIR, "models", f"{target}.joblib")
    try:
        return joblib.load(path)
    except Exception as exc:               # missing file / incompatible pickle -> self-heal once
        print(f"[predict] could not load {target}: {exc.__class__.__name__}", flush=True)
        retrain()
        return joblib.load(path)


def ensure_models():
    """Call once at start-up so the first web request is not slow."""
    _load("next_month_kwh"); _load("next_week_kwh")


def _prev_month(ym, k):
    y, m = map(int, ym.split("-"))
    m += k
    return y + (m - 1) // 12, (m - 1) % 12 + 1


def _row_from_payload(p):
    """Convert the website payload into ONE row with the same columns as the training data."""
    row = {c: 0 for c in ["ac", "fan", "tube", "led", "tv", "mw", "fridge"]}
    r = {}
    for pre in row:
        r.update({f"{pre}_units": 0, f"{pre}_watt": 0})
    r.update({"ac_hours_summer": 0.0, "fan_hours": 0.0, "tube_hours": 0.0, "led_hours": 0.0,
              "tv_hours": 0.0, "mw_hours": 0.0, "fridge_duty": 0.0})

    for a in p["appliances"]:
        pre = NAME_MAP[a["name"].strip().lower()]
        r[f"{pre}_units"] = int(a["units"]); r[f"{pre}_watt"] = float(a["watt"])
        if pre == "ac":
            r["ac_hours_summer"] = float(a["hours"])
        elif pre == "fridge":
            r["fridge_duty"] = float(a.get("duty_cycle", 1 / 3))
        else:
            r[f"{pre}_hours"] = float(a["hours"])

    connected = sum(r[f"{x}_units"] * r[f"{x}_watt"] for x in ["ac", "fan", "tube", "led", "tv", "mw", "fridge"]) / 1000
    kw = float(p.get("sanctioned_load_kw") or max(1.0, np.ceil(connected * 0.6 * 2) / 2))
    kw = min(kw, 7.5)

    # --- 6 months of history (bill and/or kWh; kWh is derived from the bill when missing) ---
    hist = sorted(p["history"], key=lambda h: h["month"])[-6:]
    kwh = []
    for h in hist:
        k = h.get("kwh")
        if k in (None, "", 0):
            k = units_from_bill(float(h["bill"]), kw)
        kwh.append(float(k))
    if len(kwh) < 3:
        raise ValueError("Please provide at least 3 previous months.")
    while len(kwh) < 6:                       # pad older months with the average of what we have
        kwh.insert(0, float(np.mean(kwh)))
    last_month = hist[-1]["month"]
    target_month = p.get("target_month") or "%d-%02d" % _prev_month(last_month, 1)
    ty, tm = map(int, target_month.split("-"))

    for j in range(6):                        # kwh_m6 ... kwh_m1
        r[f"kwh_m{6 - j}"] = kwh[j]
        r[f"bill_m{6 - j}_bdt"] = monthly_bill(kwh[j], kw)

    ly, lm = _prev_month(target_month, -1)
    wk = p.get("last_4_weeks_kwh") or [kwh[-1] * 7 / calendar.monthrange(ly, lm)[1]] * 4
    for w in range(1, 5):                     # list is oldest -> newest
        r[f"week_kwh_w{w}"] = float(wk[4 - w])

    est = sum(r[f"{x}_units"] * r[f"{x}_watt"] / 1000 * r[f"{x}_hours"] for x in ["fan", "tube", "led", "tv", "mw"])
    est += r["ac_units"] * r["ac_watt"] / 1000 * r["ac_hours_summer"]
    est += r["fridge_units"] * r["fridge_watt"] / 1000 * 24 * r["fridge_duty"]

    r.update({"meter_type": p.get("meter_type", "postpaid"), "occupants": int(p.get("occupants", 4)),
              "sanctioned_load_kw": kw, "avg_kwh_6m": float(np.mean(kwh)),
              "avg_bill_6m_bdt": float(np.mean([monthly_bill(k, kw) for k in kwh])),
              "est_monthly_kwh_from_appliances": est * 30,
              "target_month": target_month, "target_month_num": tm,
              "target_avg_temp_c": float(p.get("avg_temp_c", TEMP[tm])),
              "target_humidity_pct": float(p.get("humidity_pct", HUM[tm]))})
    return pd.DataFrame([r]), kw, target_month


def appliance_breakdown(row):
    """Share of the declared monthly kWh per appliance group - basis for saving tips."""
    from features import declared_daily_kwh
    d = (declared_daily_kwh(row).iloc[0] * 30).to_dict()
    names = {"d_ac": "Air conditioner", "d_fan": "Fans", "d_light": "Lights", "d_tv": "TV",
             "d_mw": "Microwave", "d_fridge": "Fridge"}
    total = sum(d.values()) or 1
    out = sorted(({"appliance": names[k], "kwh_per_month": round(v, 1), "share_pct": round(v / total * 100, 1)}
                  for k, v in d.items() if v > 0), key=lambda x: -x["kwh_per_month"])
    return out


def forecast(payload):
    row, kw, target_month = _row_from_payload(payload)
    X = build_features(row)
    result = {"target_month": target_month, "sanctioned_load_kw": kw}
    for key, fn, label in [("next_month_kwh", monthly_bill, "next_month"), ("next_week_kwh", weekly_bill, "next_week")]:
        art = _load(key)
        pred = float(art["model"].predict(X[art["features"]])[0])
        q = art["rel_err_q80"]
        result[label] = {
            "predicted_kwh": round(pred, 1),
            "predicted_bill_bdt": round(fn(pred, kw)),
            "likely_range_bdt": [round(fn(pred * (1 - q), kw)), round(fn(pred * (1 + q), kw))],
            "likely_range_kwh": [round(pred * (1 - q), 1), round(pred * (1 + q), 1)],
        }
    result["appliance_breakdown"] = appliance_breakdown(row)
    top = result["appliance_breakdown"][0]
    result["tip"] = (f"{top['appliance']} uses about {top['share_pct']}% of your declared electricity "
                     f"({top['kwh_per_month']} kWh/month). Reducing its daily hours is the quickest way to cut your bill.")
    return result


def check_anomaly(actual_kwh, predicted_kwh, rel_err_q80=0.18):
    """Objective 2: flag a bill that is far above what the model expected."""
    ratio = actual_kwh / max(predicted_kwh, 1e-6)
    if ratio > 1 + 2 * rel_err_q80:
        return {"flag": "HIGH", "message": f"Actual usage is {ratio:.0%} of the predicted value - unusually high."}
    if ratio < 1 - 2 * rel_err_q80:
        return {"flag": "LOW", "message": f"Actual usage is {ratio:.0%} of the predicted value - unusually low."}
    return {"flag": "NORMAL", "message": "Usage is within the expected range."}


# Example payload (matches the website screens: 6 bills + appliance table) ------------------
EXAMPLE = {
    "meter_type": "prepaid", "occupants": 4, "sanctioned_load_kw": 2.0,
    "appliances": [
        {"name": "TV", "units": 1, "watt": 100, "hours": 4},
        {"name": "AC", "units": 1, "watt": 1000, "hours": 6},
        {"name": "Energy-saving light", "units": 5, "watt": 10, "hours": 6},
        {"name": "Tube light", "units": 2, "watt": 20, "hours": 6},
        {"name": "Fan", "units": 2, "watt": 60, "hours": 10},
        {"name": "Microwave", "units": 1, "watt": 1200, "hours": 0.25},
        {"name": "Fridge", "units": 1, "watt": 150, "hours": 24, "duty_cycle": 0.33},
    ],
    "history": [{"month": m, "kwh": k} for m, k in
                [("2026-04", 240), ("2026-05", 260), ("2026-06", 280), ("2026-07", 310), ("2026-08", 300), ("2026-09", 300)]],
}

if __name__ == "__main__":
    import json
    print(json.dumps(forecast(EXAMPLE), indent=2))
