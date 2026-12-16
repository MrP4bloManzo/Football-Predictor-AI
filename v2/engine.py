from collections import defaultdict
from datetime import datetime
from math import exp, log, sqrt
from statistics import mean
from functools import lru_cache
from storage import MX

VERSION = "2.0.2"
MAIN = ["Local", "Empate", "Visita"]


def day(g):
    return local_day(g["kick"])


@lru_cache(maxsize=30000)
def local_day(kick):
    return datetime.fromisoformat(kick).astimezone(MX).date()


def before(data, g):
    return [m for m in data if m["h"] is not None and day(m) < day(g)]


def form(history, t):
    out = []
    for m in history:
        if t not in (m["home"], m["away"]):
            continue
        i = int(t == m["away"])
        a, b = (m["a"], m["h"]) if i else (m["h"], m["a"])
        out.append(
            dict(
                date=str(day(m)),
                home=not i,
                gf=a,
                ga=b,
                points=3 if a > b else int(a == b),
                **m["stats"][i],
            )
        )
    return out


def summary(f):
    def aggregate(records):
        return dict(
            n=len(records),
            **{
                k: round(mean(r[k] for r in records), 3)
                for k in (
                    "gf",
                    "ga",
                    "points",
                    "mitad",
                    "tiros",
                    "puerta",
                    "corners",
                    "amarillas",
                    "rojas",
                )
                if records and all(k in r for r in records)
            },
        )

    return {
        **{str(n): aggregate(f[-n:]) for n in (5, 10, 20)},
        "local": aggregate([r for r in f if r["home"]]),
        "visita": aggregate([r for r in f if not r["home"]]),
        "recent": f[-5:],
    }


def poisson(x):
    p = [exp(-x)]
    for i in range(1, 17):
        p.append(p[-1] * x / i)
    return p


def grid(x, y, rho=0):
    p, q = poisson(x), poisson(y)
    correction = {
        (0, 0): 1 - x * y * rho,
        (0, 1): 1 + x * rho,
        (1, 0): 1 + y * rho,
        (1, 1): 1 - rho,
    }
    cells = {
        (i, j): u * v * correction.get((i, j), 1)
        for i, u in enumerate(p)
        for j, v in enumerate(q)
    }
    z = sum(cells.values())
    return {k: v / z for k, v in cells.items()}


def events(i, j):
    return {
        "Local": i > j,
        "Empate": i == j,
        "Visita": i < j,
        "1X": i >= j,
        "X2": i <= j,
        "12": i != j,
        "Ambos sí": min(i, j) > 0,
        "Ambos no": min(i, j) == 0,
        "Local anota": i > 0,
        "Visita anota": j > 0,
        **{
            f"{s} {k}.5": (i + j > k if s == "Más" else i + j <= k)
            for s in ("Más", "Menos")
            for k in range(5)
        },
    }


EVENTS = {(i, j): events(i, j) for i in range(17) for j in range(17)}


def market(cells):
    out = defaultdict(float)
    for k, v in cells.items():
        for name, yes in EVENTS[k].items():
            if yes:
                out[name] += v
    return dict(out)


def forecast(hist, g):
    home, away = g["home"], g["away"]
    f = [form(hist, t)[-20:] for t in (home, away)]
    n = min(map(len, f))
    if n < 5 or len(hist) < 30:
        return dict(reason="Historial insuficiente", n=n)
    rest = [(day(g) - datetime.fromisoformat(r[-1]["date"]).date()).days for r in f]
    if max(rest) > 45:
        return dict(reason="Historial desactualizado", n=n)
    rating = defaultdict(lambda: 1500.0)

    def expected(a, b):
        return 1 / (1 + 10 ** ((rating[b] - rating[a] - 60) / 400))

    for m in hist:
        a, b = m["home"], m["away"]
        delta = 20 * (
            (1 if m["h"] > m["a"] else 0.5 if m["h"] == m["a"] else 0) - expected(a, b)
        )
        rating[a] += delta
        rating[b] -= delta
    prior = [mean(m[k] for m in hist[-380:]) for k in ("h", "a")]
    avg = max(0.1, mean(prior))

    def strength(r, k):
        weights = [0.94**i for i in range(len(r))]
        return (
            (5 * avg + sum(w * m[k] for w, m in zip(weights, reversed(r))))
            / (5 + sum(weights))
            / avg
        )

    x, y = [
        min(5, max(0.1, prior[i] * strength(f[i], "gf") * strength(f[1 - i], "ga")))
        for i in range(2)
    ]
    draw = (1 + sum(m["h"] == m["a"] for m in hist)) / (3 + len(hist))
    win = expected(home, away)
    models = {
        "Poisson": market(grid(x, y)),
        "Dixon-Coles": market(grid(x, y, -0.06)),
        "Elo": dict(zip(MAIN, [(1 - draw) * win, draw, (1 - draw) * (1 - win)])),
        "Uniforme": dict.fromkeys(MAIN, 1 / 3),
    }
    return dict(
        models=models, n=n, rest=rest, rates=[x, y], elo=[rating[home], rating[away]]
    )


def loss(p, y):
    return -log(max(1e-15, p if y else 1 - p))


def metrics(records):
    bins = defaultdict(list)
    for p, y in records:
        bins[min(9, int(p * 10))].append((p, y))

    def brier(r):
        return mean((p - y) ** 2 for p, y in r)

    return dict(
        n=len(records),
        brier=brier(records),
        logloss=mean(loss(p, y) for p, y in records),
        drift=len(records) >= 100
        and brier(records[-50:]) > brier(records[:-50]) + 0.05,
        calibration=[
            dict(
                bin=k, n=len(v), p=mean(p for p, y in v), observed=mean(y for p, y in v)
            )
            for k, v in sorted(bins.items())
        ],
    )


def train(data):
    previous = None
    logs = defaultdict(list)
    for g in data:
        if g["h"] is None:
            continue
        hist = before(data, g)
        result = forecast(hist, g)
        if "models" in result:
            truth_aux = indicators(g)
            for k, v in empirical(hist, g).items():
                if k in truth_aux:
                    logs["Frecuencia", k].append((v["p"], truth_aux[k]))
            if day(g) != previous:
                selected, w = fit(logs)
                previous = day(g)
            probs = result["models"][selected]
            for k in MAIN:
                logs["Adaptativo", k].append(
                    (w * probs[k] + (1 - w) / 3, int(events(g["h"], g["a"])[k]))
                )
        truth = events(g["h"], g["a"])
        for model, probs in result.get("models", {}).items():
            for k, p in probs.items():
                logs[model, k].append((p, int(truth[k])))
    return logs


def fit(logs):
    # Only compare full score distributions, preserving coherence across markets.
    candidates = ["Poisson", "Dixon-Coles"]
    if len(logs.get(("Poisson", "Local"), [])) < 60:
        return "Poisson", 1

    def score(option):
        model, w = option
        return sum(
            (w * p + (1 - w) / 3 - y) ** 2 for k in MAIN for p, y in logs[model, k]
        )

    return min(((m, w) for m in candidates for w in (1, 0.95, 0.9, 0.8)), key=score)


def analyze(data, g, logs=None):
    hist = before(data, g)
    result = forecast(hist, g)
    if "models" not in result:
        return result
    if logs is None:
        logs = train(hist)
    model, w = fit(logs)
    x, y = result["rates"]
    result.pop("models")
    cells = calibrated(x, y, model, w)
    p = market(cells)
    alternate = market(calibrated(0.85 * x, 1.15 * y, model, w))
    spread = {k: abs(p[k] - v) for k, v in alternate.items()}
    sample = logs.get((model, "Local"), [])
    brier = mean((v - y) ** 2 for v, y in sample) if sample else None
    quality = round(
        40 * result["n"] / 20
        + 20 * max(0, 1 - max(result["rest"]) / 90)
        + 20 * min(1, len(sample) / 100)
        + 20 * max(0, 1 - 4 * brier if brier is not None else 0)
    )
    intervals = {}
    for k, v in p.items():
        neighbors = [
            y for pred, y in logs.get((model, k), []) if int(pred * 10) == int(v * 10)
        ]
        if len(neighbors) >= 30:
            intervals[k] = wilson(len(neighbors), sum(neighbors))
    return dict(
        **result,
        intervals=intervals,
        auxiliary=empirical(hist, g),
        version=VERSION,
        model=model,
        weight=w,
        validation=len(sample),
        quality=quality,
        p=p,
        sensitivity=spread,
        exact={
            f"{i}-{j}": v
            for (i, j), v in sorted(cells.items(), key=lambda item: -item[1])[:10]
        },
    )


def wilson(n, hits):
    p = hits / n
    z = 1.96
    center = p + z * z / (2 * n)
    radius = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [(center + s * radius) / (1 + z * z / n) for s in (-1, 1)]


def indicators(g):
    a, b = g["stats"]
    result = {}
    for k, cut in [
        ("corners", 9.5),
        ("puerta", 8.5),
        ("amarillas", 3.5),
        ("mitad", 0.5),
    ]:
        if k not in a or k not in b:
            continue
        total = a[k] + b[k]
        result[f"{k} > {cut}"] = int(total > cut)
        if k == "mitad":
            result["segunda mitad > 0.5"] = int(g["h"] + g["a"] > total)
        if k == "corners":
            result["corners local > 4.5"] = int(a[k] > 4.5)
            result["corners visita > 4.5"] = int(b[k] > 4.5)
    return result


def empirical(hist, g):
    # Deduplicate shared matches and require recent coverage for both teams.
    groups = [
        [m for m in hist if t in (m["home"], m["away"])][-20:]
        for t in (g["home"], g["away"])
    ]
    out = {}
    if min(map(len, groups)) < 15:
        return out
    sample = {m["id"]: indicators(m) for group in groups for m in group}
    for k in sorted(set.intersection(*(set(x) for x in sample.values()))):
        n = len(sample)
        hits = sum(r[k] for r in sample.values())
        out[k] = dict(p=(hits + 1) / (n + 2), n=n, interval=wilson(n, hits))
    return out


def calibrated(x, y, model, w):
    cells = grid(x, y, -0.06 if model == "Dixon-Coles" else 0)
    probs = market(cells)
    for i, j in cells:
        group = MAIN[0 if i > j else 1 if i == j else 2]
        cells[i, j] *= w + (1 - w) / (3 * probs[group])
    return cells
