"""Bangladesh LT-A (Residential) tariff, effective June 2026 billing month (DPDC/BERC)."""
import math

LIFELINE_RATE = 4.63          # BDT/kWh, only when the whole month is <= 50 units
SLABS = [(75, 5.26), (200, 8.50), (300, 9.10), (400, 9.62), (600, 15.01), (math.inf, 17.35)]
DEMAND_CHARGE = 42.00         # BDT per kW of sanctioned load per month
VAT = 0.05                    # 5 % VAT (assumption - not printed in the tariff PDF)


def energy_charge(units: float) -> float:
    """Progressive slab billing for the energy part only."""
    if units <= 50:
        return units * LIFELINE_RATE
    total, lower = 0.0, 0
    for upper, rate in SLABS:
        if units > lower:
            total += (min(units, upper) - lower) * rate
        lower = upper
    return total


def monthly_bill(units: float, sanctioned_kw: float = 1.0) -> float:
    """Total monthly bill in BDT = (energy + demand charge) + VAT."""
    return (energy_charge(units) + DEMAND_CHARGE * sanctioned_kw) * (1 + VAT)


def weekly_bill(week_units: float, sanctioned_kw: float = 1.0) -> float:
    """Weekly cost = 7/30 of the bill for the monthly-equivalent usage."""
    return monthly_bill(week_units * 30 / 7, sanctioned_kw) * 7 / 30


def units_from_bill(bill_bdt: float, sanctioned_kw: float = 1.0) -> float:
    """Invert monthly_bill() by bisection - used when a user types a bill but not the kWh."""
    lo, hi = 0.0, 5000.0
    if bill_bdt <= monthly_bill(0, sanctioned_kw):
        return 0.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if monthly_bill(mid, sanctioned_kw) < bill_bdt:
            lo = mid
        else:
            hi = mid
    return round((lo + hi) / 2, 1)
