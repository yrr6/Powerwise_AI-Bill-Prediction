"""End-to-end API tests for the website backend (auth, data, forecast, validation, isolation).  Run: python test_api.py"""
import os, tempfile
os.environ["POWERWISE_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")     # never touches the real database
from app import app

BILLS = [{"month": f"2026-{m:02d}", "kwh": k} for m, k in [(4, 240), (5, 260), (6, 280), (7, 310), (8, 300), (9, 300)]]
APPS = [{"name": "AC", "units": 1, "watt": 1000, "hours": 6}, {"name": "Fan", "units": 2, "watt": 60, "hours": 10},
        {"name": "Fridge", "units": 1, "watt": 150, "hours": 24}]
REG = {"name": "Tester", "email": "t@example.com", "password": "password123", "meter_type": "prepaid", "meter_number": "123"}


def client():
    return app.test_client()


a = client()
# --- auth -----------------------------------------------------------------------------------
assert a.get("/").status_code == 200 and b"Powerwise" in a.get("/").data
assert a.get("/api/me/forecast").status_code == 401 and a.get("/api/household").status_code == 401
assert a.post("/api/auth/register", json={**REG, "password": "short"}).status_code == 400
assert a.post("/api/auth/register", json={**REG, "email": "nope"}).status_code == 400
r = a.post("/api/auth/register", json=REG); assert r.status_code == 201 and r.json["user"]["name"] == "Tester"
assert "password_hash" not in r.json["user"]                                           # never leaked to the browser
assert a.post("/api/auth/register", json=REG).status_code == 409                       # duplicate email
assert a.get("/api/auth/me").json["user"]["email"] == "t@example.com"
b = client()
assert b.post("/api/auth/login", json={"email": "t@example.com", "password": "wrong"}).status_code == 401
assert b.post("/api/auth/login", json={"email": "T@Example.com", "password": "password123"}).status_code == 200
b.post("/api/auth/logout", json={}); assert b.get("/api/auth/me").json["user"] is None
print("auth              OK")

# --- data + validation ------------------------------------------------------------------------
assert a.get("/api/me/forecast").status_code == 400                                     # not enough data yet
assert a.put("/api/household/bills", json={"bills": BILLS[:2]}).status_code == 200      # saving 2 is allowed...
assert a.get("/api/me/forecast").status_code == 400                                     # ...forecasting needs 3
for bad in ([{"month": "2026-13", "kwh": 5}], [{"month": "2026-04"}], [{"month": "2026-04", "kwh": -5}],
            [{"month": "2026-04", "kwh": 5}, {"month": "2026-04", "kwh": 6}], [{"month": "2026-04", "kwh": "abc"}]):
    assert a.put("/api/household/bills", json={"bills": bad}).status_code == 400, bad
assert a.put("/api/household/appliances", json={"appliances": [{"name": "Toaster", "units": 1, "watt": 1, "hours": 1}]}).status_code == 400
assert a.put("/api/household/appliances", json={"appliances": [{"name": "AC", "units": 1, "watt": 1000, "hours": 30}]}).status_code == 400
assert a.put("/api/household/settings", json={"rate_per_kwh": -3}).status_code == 400
assert a.put("/api/household/bills", data="not json", content_type="text/plain").status_code == 400   # JSON content-type required
r = a.put("/api/household/bills", json={"bills": BILLS}); assert r.status_code == 200 and len(r.json["bills"]) == 6
r = a.put("/api/household/appliances", json={"appliances": APPS, "fridge_duty": 0.3333}); assert r.status_code == 200
assert abs(r.json["summary"]["totals"]["daily_kwh"] - (6 + 1.2 + 150 / 1000 * 24 * 0.3333)) < 0.01   # AC + fans + fridge
print("data+validation   OK")

# --- forecast ---------------------------------------------------------------------------------
f = a.get("/api/me/forecast"); assert f.status_code == 200, f.json
d = f.json
assert d["target_month"] == "2026-10" and d["planning_from"] == "2026-09-30" and len(d["history"]) == 6
lo, hi = d["next_month"]["likely_range_bdt"]; assert lo < d["next_month"]["predicted_bill_bdt"] < hi
assert d["next_week"]["predicted_kwh"] < d["next_month"]["predicted_kwh"] and d["chart"][-1]["kind"] == "estimate"
assert a.get("/api/me/forecast-history").json[0]["target_month"] == "2026-10"          # forecast saved to DB
i = a.get("/api/me/insights").json; assert abs(sum(x["share_pct"] for x in i["rows"]) - 100) < 0.5 and i["tips"]
# bills entered as amounts only (no kWh)
amounts = [{"month": x["month"], "amount_bdt": h["bill_bdt"]} for x, h in zip(BILLS, d["history"])]
a.put("/api/household/bills", json={"bills": amounts})
d2 = a.get("/api/me/forecast").json
assert abs(d2["next_month"]["predicted_kwh"] - d["next_month"]["predicted_kwh"]) < 15
print("forecast          OK ->", d["next_month"]["predicted_bill_bdt"], "BDT next month,", d["next_week"]["predicted_bill_bdt"], "BDT next week")

# --- users cannot see each other's data -------------------------------------------------------
c = client(); c.post("/api/auth/register", json={**REG, "email": "other@example.com"})
assert c.get("/api/household").json["bills"] == [] and c.get("/api/household").json["appliances"] == []
print("isolation         OK")

# --- demo + legacy endpoints ---------------------------------------------------------------------
dm = client(); assert dm.post("/api/auth/demo", json={}).json["user"]["is_demo"] is True
assert dm.get("/api/me/forecast").status_code == 200
assert client().get("/api/health").json["status"] == "ok" and "next_month" in client().get("/api/model-info").json
from predict import EXAMPLE
assert client().post("/api/forecast", json=EXAMPLE).status_code == 200
assert client().post("/api/forecast", json={"foo": 1}).status_code == 400
print("demo + open API   OK")
print("ALL API TESTS PASSED")
