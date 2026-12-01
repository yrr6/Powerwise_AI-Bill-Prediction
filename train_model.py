"""
Train, tune, test and evaluate the electricity prediction models.

Pipeline
  1. Load train / test / evaluation CSVs
  2. Build features (features.py)
  3. Predict kWh with supervised regression, convert to BDT with the real BD tariff (tariff.py)
  4. Select the best model with 5-fold cross-validation on the TRAIN set only
  5. Report on the TEST set  (model trained on train only)
  6. Refit on train+test, report once on the unseen EVALUATION set, save the final model
"""
import json, warnings
import joblib, numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import RidgeCV
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import GridSearchCV, KFold, cross_val_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.compose import TransformedTargetRegressor

from features import build_features
from tariff import monthly_bill, weekly_bill

warnings.filterwarnings("ignore")
SEED = 42
KF = KFold(5, shuffle=True, random_state=SEED)

train = pd.read_csv("data/electricity_train.csv")
test = pd.read_csv("data/electricity_test.csv")
evalu = pd.read_csv("data/electricity_evaluation.csv")

TASKS = {   # target column -> (bill column, bill function)
    "next_month_kwh": ("next_month_bill_bdt", monthly_bill),
    "next_week_kwh":  ("next_week_bill_bdt",  weekly_bill),
}


def metrics(y, p):
    return {"MAE": round(float(mean_absolute_error(y, p)), 2),
            "RMSE": round(float(np.sqrt(mean_squared_error(y, p))), 2),
            "R2": round(float(r2_score(y, p)), 4),
            "MAPE_%": round(float(np.mean(np.abs(y - p) / np.maximum(y, 1)) * 100), 2)}


def candidates():
    """Candidate models; targets are log-transformed because consumption is right-skewed."""
    log = lambda m: TransformedTargetRegressor(m, func=np.log1p, inverse_func=np.expm1)
    return {
        "Ridge": (log(make_pipeline(StandardScaler(), RidgeCV(alphas=np.logspace(-3, 3, 25)))), {}),
        "RandomForest": (log(RandomForestRegressor(random_state=SEED, n_jobs=-1)),
                         {"regressor__n_estimators": [300],
                          "regressor__max_depth": [6, 10, None],
                          "regressor__min_samples_leaf": [1, 3, 5]}),
        "GradientBoosting": (log(GradientBoostingRegressor(random_state=SEED)),
                             {"regressor__n_estimators": [150, 300],
                              "regressor__learning_rate": [0.03, 0.08],
                              "regressor__max_depth": [2, 3],
                              "regressor__subsample": [0.8]}),
    }


def bills(kwh, df, fn):
    return np.array([fn(k, s) for k, s in zip(kwh, df.sanctioned_load_kw)])


results, final = {}, {}
Xtr, Xte, Xev = build_features(train), build_features(test), build_features(evalu)
print(f"Features: {Xtr.shape[1]}  | train {len(train)}  test {len(test)}  evaluation {len(evalu)}\n")

for target, (bill_col, bill_fn) in TASKS.items():
    print("=" * 72, f"\nTARGET: {target}\n" + "=" * 72)
    ytr, yte, yev = train[target], test[target], evalu[target]
    res = {"cv": {}, "baselines": {}}

    # ---- naive baselines (what a simple rule would do) -----------------------------
    if target == "next_month_kwh":
        res["baselines"]["Last month's kWh"] = metrics(yte, test.kwh_m1)
        res["baselines"]["6-month average"] = metrics(yte, test.avg_kwh_6m)
    else:
        res["baselines"]["Last week's kWh"] = metrics(yte, test.week_kwh_w1)
        res["baselines"]["4-week average"] = metrics(yte, Xte.week_avg_4)

    # ---- model selection by cross-validation on TRAIN only -------------------------
    best_name, best_cv, best_est = None, -9, None
    for name, (est, grid) in candidates().items():
        if grid:
            gs = GridSearchCV(est, grid, cv=KF, scoring="r2", n_jobs=-1).fit(Xtr, ytr)
            est, cv_r2 = gs.best_estimator_, gs.best_score_
            print(f"{name:17s} CV R2 = {cv_r2:.4f}   best params: {gs.best_params_}")
        else:
            cv_r2 = cross_val_score(est, Xtr, ytr, cv=KF, scoring="r2").mean()
            est.fit(Xtr, ytr)
            print(f"{name:17s} CV R2 = {cv_r2:.4f}")
        res["cv"][name] = round(float(cv_r2), 4)
        if cv_r2 > best_cv:
            best_name, best_cv, best_est = name, cv_r2, est
    print(f"--> selected: {best_name}\n")

    # ---- STAGE A: train -> TEST ----------------------------------------------------
    p_tr, p_te = best_est.predict(Xtr), best_est.predict(Xte)
    res["model"] = best_name
    res["train_kwh"], res["test_kwh"] = metrics(ytr, p_tr), metrics(yte, p_te)
    res["test_bill_bdt"] = metrics(test[bill_col], bills(p_te, test, bill_fn))
    # alternative: predict the BILL directly (to show why kWh->tariff is better)
    from sklearn.base import clone
    direct = clone(best_est).fit(Xtr, train[bill_col])
    res["test_bill_direct_model"] = metrics(test[bill_col], direct.predict(Xte))
    print("TEST (train-only model)")
    print("  kWh :", res["test_kwh"]); print("  BDT :", res["test_bill_bdt"])
    print("  direct-bill model BDT:", res["test_bill_direct_model"])
    print("  baselines (kWh):", res["baselines"])
    gap = res["train_kwh"]["R2"] - res["test_kwh"]["R2"]
    print(f"  train R2 {res['train_kwh']['R2']}  vs test R2 {res['test_kwh']['R2']}  (gap {gap:.3f})")

    # ---- STAGE B: refit on train+test -> EVALUATION ----------------------------------
    from sklearn.base import clone
    deploy = clone(best_est).fit(pd.concat([Xtr, Xte]), pd.concat([ytr, yte]))
    p_ev = deploy.predict(Xev)
    res["evaluation_kwh"] = metrics(yev, p_ev)
    res["evaluation_bill_bdt"] = metrics(evalu[bill_col], bills(p_ev, evalu, bill_fn))
    print("EVALUATION (refit on train+test, unseen 50 households)")
    print("  kWh :", res["evaluation_kwh"]); print("  BDT :", res["evaluation_bill_bdt"], "\n")

    # typical relative error on the TEST set -> used to show a "likely range" around each prediction
    rel_err = np.abs(yte - p_te) / np.maximum(yte, 1)
    q80 = float(np.quantile(rel_err, 0.80))
    res["relative_error_80pct"] = round(q80, 4)
    print(f"  80% of test predictions are within +/-{q80*100:.1f}% of the actual value")
    joblib.dump({"model": deploy, "features": list(Xtr.columns), "name": best_name, "rel_err_q80": q80},
                f"models/{target}.joblib")
    results[target] = res
    final[target] = dict(p_te=p_te, yte=yte, p_ev=p_ev, yev=yev, model=deploy, names=list(Xtr.columns))

json.dump(results, open("reports/metrics.json", "w"), indent=2)

# ---------------------------- plots ---------------------------------------------------
fig, axes = plt.subplots(2, 2, figsize=(11, 9))
for r, (target, (bill_col, bill_fn)) in enumerate(TASKS.items()):
    f = final[target]
    for c, (df_, p, y, ttl) in enumerate([(test, f["p_te"], f["yte"], "TEST"), (evalu, f["p_ev"], f["yev"], "EVALUATION")]):
        ax = axes[r, c]
        ax.scatter(df_[bill_col], bills(p, df_, bill_fn), s=18, alpha=.7, color="#14532d")
        lim = [0, df_[bill_col].max() * 1.05]
        ax.plot(lim, lim, "--", color="#b45309")
        ax.set_title(f"{target.replace('_kwh','').replace('_',' ').title()} bill - {ttl}"
                     f"  (R²={r2_score(df_[bill_col], bills(p, df_, bill_fn)):.3f})")
        ax.set_xlabel("Actual bill (BDT)"); ax.set_ylabel("Predicted bill (BDT)")
plt.tight_layout(); plt.savefig("reports/predicted_vs_actual.png", dpi=130); plt.close()

fig, axes = plt.subplots(1, 2, figsize=(13, 6))
for ax, target in zip(axes, TASKS):
    m = final[target]["model"]
    est = m.regressor_ if hasattr(m, "regressor_") else m
    if hasattr(est, "feature_importances_"):
        imp = pd.Series(est.feature_importances_, final[target]["names"]).nlargest(12)[::-1]
        imp.plot.barh(ax=ax, color="#14532d"); ax.set_title(f"Top features - {target}")
    else:
        ax.text(.5, .5, "Linear model: no importances", ha="center")
plt.tight_layout(); plt.savefig("reports/feature_importance.png", dpi=130); plt.close()
print("Saved models/*.joblib, reports/metrics.json and reports/*.png")
