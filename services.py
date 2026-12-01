"""Business logic between the database and the ML code (predict.py / tariff.py)."""
import calendar
import json
import math
import re

import predict
from tariff import monthly_bill, units_from_bill

APPLIANCE_ORDER = ["TV", "AC", "Energy-saving light", "Tube light", "Fan", "Microwave", "Fridge"]
_CANON = {n.lower(): n for n in APPLIANCE_ORDER}
MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")

SAMPLE_APPLIANCES = [
    {"name": "TV", "units": 1, "watt": 100, "hours": 4},
    {"name": "AC", "units": 1, "watt": 1000, "hours": 6},
    {"name": "Energy-saving light", "units": 5, "watt": 10, "hours": 6},
    {"name": "Tube light", "units": 2, "watt": 20, "hours": 6},
    {"name": "Fan", "units": 2, "watt": 60, "hours": 10},
    {"name": "Microwave", "units": 1, "watt": 1200, "hours": 0.25},
    {"name": "Fridge", "units": 1, "watt": 150, "hours": 24},
]
SAMPLE_BILLS = [{"month": m, "kwh": k, "amount_bdt": None} for m, k in
                [("2026-04", 240), ("2026-05", 260), ("2026-06", 280), ("2026-07", 310), ("2026-08", 300), ("2026-09", 300)]]


class ValidationError(ValueError):
    pass


# ---------------------------------------------------------------- validation
def _num(v, name, lo, hi, allow_none=False):
    if v in (None, ""):
        if allow_none:
            return None
        raise ValidationError(f"{name} is required.")
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ValidationError(f"{name} must be a number.")
    if x != x or not (lo <= x <= hi):
        raise ValidationError(f"{name} must be between {lo:g} and {hi:g}.")
    return x


def clean_bills(rows):
    if not isinstance(rows, list):
        raise ValidationError("Bills must be a list.")
    if len(rows) > 24:
        raise ValidationError("Please keep at most 24 months.")
    out, seen = [], set()
    for r in rows:
        month = str(r.get("month", "")).strip()
        if not MONTH_RE.match(month):
            raise ValidationError("Every row needs a billing month.")
        if month in seen:
            raise ValidationError(f"{month} appears twice.")
        seen.add(month)
        amount = _num(r.get("amount_bdt"), "Billed amount", 1, 1_000_000, allow_none=True)
        kwh = _num(r.get("kwh"), "Energy (kWh)", 1, 5000, allow_none=True)
        if amount is None and kwh is None:
            raise ValidationError(f"{month}: enter the billed amount or the kWh.")
        out.append({"month": month, "amount_bdt": amount, "kwh": kwh})
    return sorted(out, key=lambda r: r["month"])


def clean_appliances(rows):
    if not isinstance(rows, list):
        raise ValidationError("Appliances must be a list.")
    out, seen = [], set()
    for r in rows:
        name = _CANON.get(str(r.get("name", "")).strip().lower())
        if not name:
            raise ValidationError("Unknown appliance: " + str(r.get("name")))
        if name in seen:
            raise ValidationError(f"{name} is listed twice.")
        seen.add(name)
        out.append({"name": name,
                    "units": int(_num(r.get("units"), f"{name} units", 0, 50)),
                    "watt": _num(r.get("watt"), f"{name} power", 0, 10000),
                    "hours": _num(r.get("hours"), f"{name} daily use", 0, 24)})
    return sorted(out, key=lambda a: APPLIANCE_ORDER.index(a["name"]))


# ---------------------------------------------------------------- database access
def load_household(conn, uid):
    user = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    s = conn.execute("SELECT * FROM settings WHERE user_id=?", (uid,)).fetchone()
    bills = [dict(r) for r in conn.execute(
        "SELECT month, amount_bdt, kwh FROM bills WHERE user_id=? ORDER BY month", (uid,))]
    apps = [dict(r) for r in conn.execute(
        "SELECT name, units, watt, hours FROM appliances WHERE user_id=?", (uid,))]
    apps.sort(key=lambda a: APPLIANCE_ORDER.index(a["name"]))
    return {
        "user": {"id": user["id"], "name": user["name"], "email": user["email"],
                 "meter_type": user["meter_type"], "meter_number": user["meter_number"],
                 "is_demo": bool(user["is_demo"])},
        "settings": {"rate_per_kwh": s["rate_per_kwh"], "occupants": s["occupants"],
                     "sanctioned_load_kw": s["sanctioned_load_kw"], "fridge_duty": s["fridge_duty"]},
        "bills": bills, "appliances": apps,
    }


def save_bills(conn, uid, rows):
    conn.execute("DELETE FROM bills WHERE user_id=?", (uid,))
    conn.executemany("INSERT INTO bills(user_id, month, amount_bdt, kwh) VALUES (?,?,?,?)",
                     [(uid, r["month"], r["amount_bdt"], r["kwh"]) for r in rows])


def save_appliances(conn, uid, rows):
    conn.execute("DELETE FROM appliances WHERE user_id=?", (uid,))
    conn.executemany("INSERT INTO appliances(user_id, name, units, watt, hours) VALUES (?,?,?,?,?)",
                     [(uid, a["name"], a["units"], a["watt"], a["hours"]) for a in rows])


def load_sample(conn, uid):
    save_bills(conn, uid, SAMPLE_BILLS)
    save_appliances(conn, uid, SAMPLE_APPLIANCES)
    conn.execute("UPDATE settings SET rate_per_kwh=10.63, occupants=4, sanctioned_load_kw=2.0, fridge_duty=0.3333 "
                 "WHERE user_id=?", (uid,))


# ---------------------------------------------------------------- calculations
def appliance_table(apps, fridge_duty, rate):
    """Per-appliance daily/monthly kWh and cost (flat rate) - same formula as the setup page."""
    rows = []
    for a in apps:
        factor = fridge_duty if a["name"] == "Fridge" else 1.0
        daily = a["units"] * a["watt"] / 1000 * a["hours"] * factor
        rows.append({**a, "daily_kwh": round(daily, 4), "monthly_kwh": round(daily * 30, 2),
                     "cost_bdt": round(daily * 30 * rate, 2)})
    total = sum(r["monthly_kwh"] for r in rows) or 1
    for r in rows:
        r["share_pct"] = round(r["monthly_kwh"] / total * 100, 1)
    return rows


def _household_totals(h):
    rows = appliance_table(h["appliances"], h["settings"]["fridge_duty"], h["settings"]["rate_per_kwh"])
    daily = sum(r["daily_kwh"] for r in rows)
    return rows, {
        "daily_kwh": round(daily, 2),
        "month_kwh": round(daily * 30, 2),
        "month_cost_bdt": round(daily * 30 * h["settings"]["rate_per_kwh"]),
        "units": sum(r["units"] for r in rows),
        "categories": sum(1 for r in rows if r["units"] > 0),
    }


def _last_day(ym):
    y, m = map(int, ym.split("-"))
    return f"{y}-{m:02d}-{calendar.monthrange(y, m)[1]:02d}"


def _short_month(ym):
    y, m = map(int, ym.split("-"))
    return calendar.month_abbr[m]


def _label(pct):
    if pct >= 10: return "high", "High vs usual"
    if pct >= 2: return "slightly_high", "Slightly high vs usual"
    if pct <= -10: return "low", "Much lower than usual"
    if pct <= -2: return "slightly_low", "Slightly lower than usual"
    return "normal", "In line with usual"


def build_payload(h):
    s = h["settings"]
    apps = []
    for a in h["appliances"]:
        if a["units"] <= 0:
            continue
        item = dict(a)
        if a["name"] == "Fridge":
            item["hours"], item["duty_cycle"] = 24, s["fridge_duty"]
        apps.append(item)
    payload = {"meter_type": h["user"]["meter_type"], "occupants": s["occupants"], "appliances": apps,
               "history": [{"month": b["month"], "kwh": b["kwh"], "bill": b["amount_bdt"]} for b in h["bills"]]}
    if s["sanctioned_load_kw"]:
        payload["sanctioned_load_kw"] = s["sanctioned_load_kw"]
    return payload


def compute_forecast(h):
    if len(h["bills"]) < 3:
        raise ValidationError("Add at least 3 previous monthly bills to build a forecast.")
    if not any(a["units"] * a["watt"] * a["hours"] > 0 for a in h["appliances"]):
        raise ValidationError("Add at least one appliance with power and daily use.")

    res = predict.forecast(build_payload(h))
    kw = res["sanctioned_load_kw"]

    history = []
    for b in h["bills"][-6:]:
        kwh = b["kwh"] if b["kwh"] else units_from_bill(b["amount_bdt"], kw)
        bill = b["amount_bdt"] if b["amount_bdt"] else round(monthly_bill(kwh, kw))
        history.append({"month": b["month"], "label": _short_month(b["month"]), "kwh": round(kwh, 1),
                        "bill_bdt": round(bill), "bill_entered": b["amount_bdt"] is not None})
    avg_bill = sum(x["bill_bdt"] for x in history) / len(history)
    avg_kwh = sum(x["kwh"] for x in history) / len(history)
    last = history[-1]

    nm, nw = res["next_month"], res["next_week"]
    nm["vs_last_pct"] = round((nm["predicted_kwh"] - last["kwh"]) / last["kwh"] * 100, 1)
    nm["vs_last_label"] = last["label"]
    pct = (nm["predicted_bill_bdt"] - avg_bill) / avg_bill * 100
    level, text = _label(pct)

    season_note = None                        # explain big seasonal swings so a large change is not a surprise
    ty, tm = map(int, res["target_month"].split("-"))
    ly, lm = map(int, history[-1]["month"].split("-"))
    has_ac = any(a["name"] == "AC" and a["units"] and a["hours"] for a in h["appliances"])
    dt = predict.TEMP[tm] - predict.TEMP[lm]
    if has_ac and abs(dt) >= 3:
        season_note = (f"{calendar.month_name[tm]} is typically about {abs(dt):.0f}°C {'cooler' if dt < 0 else 'warmer'} than "
                       f"{calendar.month_name[lm]} in Dhaka, so air-conditioner use is expected to "
                       f"{'fall' if dt < 0 else 'rise'}, which {'lowers' if dt < 0 else 'raises'} this forecast.")

    chart = [{"month": x["month"], "label": x["label"], "bill_bdt": x["bill_bdt"], "kind": "actual"} for x in history]
    chart.append({"month": res["target_month"], "label": _short_month(res["target_month"]) + " est.",
                  "bill_bdt": nm["predicted_bill_bdt"], "low": nm["likely_range_bdt"][0],
                  "high": nm["likely_range_bdt"][1], "kind": "estimate"})

    return {
        "target_month": res["target_month"],
        "planning_from": _last_day(history[-1]["month"]),
        "basis": {"months": len(history), "categories": sum(1 for a in h["appliances"] if a["units"] > 0)},
        "next_month": nm, "next_week": nw,
        "comparison": {"level": level, "label": text, "pct": round(pct, 1),
                       "diff_bdt": round(nm["predicted_bill_bdt"] - avg_bill),
                       "predicted_bill_bdt": nm["predicted_bill_bdt"], "avg_bill_bdt": round(avg_bill)},
        "history": history, "avg_kwh": round(avg_kwh, 2), "avg_bill_bdt": round(avg_bill),
        "season_note": season_note, "chart": chart, "appliance_breakdown": res["appliance_breakdown"], "tip": res["tip"],
        "sanctioned_load_kw": kw,
    }


def save_forecast(conn, uid, result):
    nm, nw = result["next_month"], result["next_week"]
    conn.execute("INSERT INTO forecasts(user_id, target_month, month_kwh, month_bill_bdt, week_kwh, week_bill_bdt, result_json)"
                 " VALUES (?,?,?,?,?,?,?)",
                 (uid, result["target_month"], nm["predicted_kwh"], nm["predicted_bill_bdt"],
                  nw["predicted_kwh"], nw["predicted_bill_bdt"], json.dumps(result)))


def compute_insights(h):
    rows, totals = _household_totals(h)
    rate = h["settings"]["rate_per_kwh"]
    ranked = sorted(rows, key=lambda r: -r["monthly_kwh"])
    tips = []
    if ranked and ranked[0]["monthly_kwh"] > 0:
        top = ranked[0]
        tips.append(f"Your {top['name']} is the biggest contributor: {top['share_pct']}% of monthly use. "
                    "Start with a lower-use routine, without compromising comfort or health.")
    savings = []
    for r in rows:
        if r["name"] == "Fridge" or r["units"] == 0 or r["hours"] < 1:
            continue
        kwh = r["units"] * r["watt"] / 1000 * 30
        savings.append((kwh, r["name"]))
    for kwh, name in sorted(savings, reverse=True)[:2]:
        tips.append(f"Using your {name if len(name) <= 3 else name.lower()} 1 hour less each day would save about {kwh:.0f} kWh "
                    f"(≈ {kwh * rate:,.0f} BDT) a month at your flat rate.")
    if any(r["name"] == "Fridge" and r["units"] for r in rows):
        tips.append("Keep fridge door seals clean and the unit away from heat sources so the compressor runs less often.")
    bills_kwh = [b["kwh"] for b in h["bills"] if b["kwh"]]
    note = None
    if bills_kwh and totals["month_kwh"]:
        avg = sum(bills_kwh) / len(bills_kwh)
        gap = (totals["month_kwh"] - avg) / avg * 100
        if abs(gap) >= 20:
            word = "below" if gap < 0 else "above"
            note = (f"Your appliance inputs add up to {totals['month_kwh']:.0f} kWh/month, {abs(gap):.0f}% {word} "
                    f"your billed average of {avg:.0f} kWh. Check hours and wattage for the biggest appliances.")
    return {"rows": rows, "totals": totals, "rate_per_kwh": rate, "tips": tips, "note": note,
            "top": ranked[0]["name"] if ranked else None}


def effective_kw(h):
    """Sanctioned load used by the model: the user's value, else estimated from connected appliances (as predict.py does)."""
    if h["settings"]["sanctioned_load_kw"]:
        return min(float(h["settings"]["sanctioned_load_kw"]), 7.5)
    connected = sum(a["units"] * a["watt"] for a in h["appliances"]) / 1000
    return min(max(1.0, math.ceil(connected * 0.6 * 2) / 2), 7.5)


def summary(h):
    rows, totals = _household_totals(h)
    last = h["bills"][-1] if h["bills"] else None
    prev_bill = None
    if last:
        prev_bill = round(last["amount_bdt"] or monthly_bill(last["kwh"], effective_kw(h)))
    return {"rows": rows, "totals": totals, "previous_bill_bdt": prev_bill}
