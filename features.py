"""Feature engineering shared by training and prediction (so both use identical logic)."""
import numpy as np
import pandas as pd

APPLIANCES = ["ac", "fan", "tube", "led", "tv", "mw", "fridge"]
KWH_LAGS = [f"kwh_m{j}" for j in range(6, 0, -1)]          # oldest -> newest
WEEK_LAGS = [f"week_kwh_w{w}" for w in range(4, 0, -1)]

# columns that are NOT inputs
DROP = ["household_id", "target_month", "meter_type",
        "next_week_kwh", "next_week_bill_bdt", "next_month_kwh", "next_month_bill_bdt",
        # bills are a deterministic function of kWh -> redundant, keep only aggregate
        *[f"bill_m{j}_bdt" for j in range(1, 7)]]


def declared_daily_kwh(df: pd.DataFrame) -> pd.DataFrame:
    """Declared daily kWh per appliance group (units x W / 1000 x hours)."""
    out = pd.DataFrame(index=df.index)
    out["d_ac"] = df.ac_units * df.ac_watt / 1000 * df.ac_hours_summer
    out["d_fan"] = df.fan_units * df.fan_watt / 1000 * df.fan_hours
    out["d_light"] = (df.tube_units * df.tube_watt / 1000 * df.tube_hours
                      + df.led_units * df.led_watt / 1000 * df.led_hours)
    out["d_tv"] = df.tv_units * df.tv_watt / 1000 * df.tv_hours
    out["d_mw"] = df.mw_units * df.mw_watt / 1000 * df.mw_hours
    out["d_fridge"] = df.fridge_units * df.fridge_watt / 1000 * 24 * df.fridge_duty
    return out


def build_features(df: pd.DataFrame) -> pd.DataFrame:
    X = df.drop(columns=[c for c in DROP if c in df.columns]).copy()
    X = pd.concat([X, declared_daily_kwh(df)], axis=1)

    X["prepaid"] = (df["meter_type"] == "prepaid").astype(int)
    hist = df[KWH_LAGS]
    X["kwh_last3_avg"] = hist[["kwh_m3", "kwh_m2", "kwh_m1"]].mean(axis=1)
    X["kwh_trend"] = df.kwh_m1 - df.kwh_m2
    X["kwh_std_6m"] = hist.std(axis=1)
    X["week_avg_4"] = df[WEEK_LAGS].mean(axis=1)
    X["week_trend"] = df.week_kwh_w1 - df.week_kwh_w4
    # seasonal position on a circle (December is next to January)
    X["month_sin"] = np.sin(2 * np.pi * df.target_month_num / 12)
    X["month_cos"] = np.cos(2 * np.pi * df.target_month_num / 12)
    # how much this home's real usage differs from what its appliances declare
    X["habit_ratio"] = df.avg_kwh_6m / df.est_monthly_kwh_from_appliances.replace(0, np.nan)
    X["habit_ratio"] = X["habit_ratio"].fillna(1.0)
    return X
