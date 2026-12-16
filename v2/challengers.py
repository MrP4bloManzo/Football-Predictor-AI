"""Optional expanding-window model comparison. Never promotes candidates automatically."""

import os, json, math
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
from storage import db, games
from engine import before, forecast, metrics, day, MAIN, grid


def bivariate(x, y, shared=0.08):
    # Adding the same Poisson component to both scores preserves their difference.
    p = grid(x - shared, y - shared)
    return [
        sum(v for (i, j), v in p.items() if fn(i, j))
        for fn in (lambda i, j: i > j, lambda i, j: i == j, lambda i, j: i < j)
    ]


def compare(data):
    samples = []
    for g in data:
        if g["h"] is None:
            continue
        r = forecast(before(data, g), g)
        if "rates" not in r:
            continue
        x, y = r["rates"]
        target = 0 if g["h"] > g["a"] else 1 if g["a"] == g["h"] else 2
        samples.append(
            (
                day(g),
                [x, y, *r["elo"], *r["rest"], r["n"]],
                target,
                [r["models"]["Poisson"][k] for k in MAIN],
            )
        )
    if len(samples) < 250:
        return {"reason": "Menos de 250 partidos evaluables"}
    dates, X, Y, base = map(np.array, zip(*samples))
    models = {
        "Logística": LogisticRegression(max_iter=1000),
        "RF": RandomForestClassifier(
            n_estimators=100, min_samples_leaf=15, random_state=7
        ),
        "GB": GradientBoostingClassifier(n_estimators=40, max_depth=2, random_state=7),
    }
    if len(samples) >= 2000:
        from xgboost import XGBClassifier

        models["XGB"] = XGBClassifier(
            n_estimators=60, max_depth=3, random_state=7, n_jobs=1
        )
    results = {k: [] for k in [*models, "Poisson", "Bivariado", "Monte Carlo"]}
    rng = np.random.default_rng(7)
    for period in sorted(set(str(d)[:7] for d in dates)):
        train = np.array([str(d)[:7] < period for d in dates])
        test = np.array([str(d)[:7] == period for d in dates])
        if train.sum() < 200 or len(set(Y[train])) < 3:
            continue
        mu = X[train].mean(0)
        z = (X - mu) / np.maximum(X[train].std(0), 1e-6)
        for k, model in models.items():
            model.fit(z[train], Y[train])
            results[k].extend(zip(model.predict_proba(z[test]), Y[test]))
        results["Poisson"].extend(zip(base[test], Y[test]))
        for (x, y, *_), t in zip(X[test], Y[test]):
            results["Bivariado"].append((bivariate(x, y), t))
            h, a = rng.poisson([x, y], (20000, 2)).T
            results["Monte Carlo"].append(
                ([(h > a).mean(), (h == a).mean(), (h < a).mean()], t)
            )
    return {
        k: dict(
            n=len(v),
            brier=float(
                np.mean(
                    [sum((p[i] - int(t == i)) ** 2 for i in range(3)) for p, t in v]
                )
            ),
            logloss=float(np.mean([-math.log(max(1e-15, p[t])) for p, t in v])),
        )
        for k, v in results.items()
        if v
    }


if __name__ == "__main__":
    print(
        json.dumps(
            compare(games(db(), os.getenv("LEAGUE", "E0"))),
            indent=2,
            ensure_ascii=False,
        )
    )
