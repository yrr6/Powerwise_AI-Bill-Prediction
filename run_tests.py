"""Quick automated checks: tariff maths, prediction output, API, error handling."""
import json
from tariff import monthly_bill, energy_charge, units_from_bill
from predict import EXAMPLE, forecast, check_anomaly
from app import app

# 1. tariff checks (hand-calculated)
assert abs(energy_charge(40) - 40 * 4.63) < 1e-9                           # lifeline
assert abs(energy_charge(200) - (75 * 5.26 + 125 * 8.50)) < 1e-9           # two slabs
assert abs(energy_charge(350) - (75*5.26 + 125*8.5 + 100*9.10 + 50*9.62)) < 1e-9
assert abs(monthly_bill(100, 2) - (energy_charge(100) + 84) * 1.05) < 1e-9
assert abs(units_from_bill(monthly_bill(275.5, 2), 2) - 275.5) < 0.2       # inverse works
print("tariff            OK")

# 2. forecast output is sane
r = forecast(EXAMPLE)
assert 150 < r["next_month"]["predicted_kwh"] < 500 and r["next_week"]["predicted_kwh"] < r["next_month"]["predicted_kwh"]
lo, hi = r["next_month"]["likely_range_bdt"]; assert lo < r["next_month"]["predicted_bill_bdt"] < hi
print("forecast          OK ->", r["next_month"]["predicted_kwh"], "kWh,", r["next_month"]["predicted_bill_bdt"], "BDT")

# 3. weather sensitivity: a hot month should cost more than a cold month for an AC home
hot = forecast({**EXAMPLE, "target_month": "2027-05"})["next_month"]["predicted_kwh"]
cold = forecast({**EXAMPLE, "target_month": "2027-01"})["next_month"]["predicted_kwh"]
assert hot > cold; print(f"seasonality       OK -> May {hot} kWh > Jan {cold} kWh")

# 4. bills only (no kWh) as on the website
bills_only = {**EXAMPLE, "history": [{"month": h["month"], "bill": round(monthly_bill(h["kwh"], 2))} for h in EXAMPLE["history"]]}
b = forecast(bills_only)["next_month"]["predicted_kwh"]
assert abs(b - r["next_month"]["predicted_kwh"]) < 10; print("bill-only input   OK")

# 5. API
c = app.test_client()
assert c.get("/api/health").json["status"] == "ok"
assert c.post("/api/forecast", json=EXAMPLE).status_code == 200
assert c.post("/api/forecast", json={"foo": 1}).status_code == 400
assert c.post("/api/anomaly", json={"actual_kwh": 450, "predicted_kwh": 288}).json["flag"] == "HIGH"
print("API               OK")
print("ALL TESTS PASSED")
