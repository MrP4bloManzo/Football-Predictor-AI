from functools import lru_cache
from collections import defaultdict, deque
from datetime import date, datetime
from pathlib import Path
from typing import Literal
import os, secrets, time, json, logging
from fastapi import FastAPI, HTTPException, Depends, Request, Header, Body
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict
from storage import bridge, db, games, rows, MX, ingest, sync, now
from engine import day, analyze, train, before, summary, form, EVENTS, calibrated
from jobs import refresh

app = FastAPI(title="Football Predictor AI", version="2.0.2")
web = Path(__file__).parent / "web"
app.mount("/web", StaticFiles(directory=web))


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(web / "index.html")


limits = defaultdict(deque)


@app.middleware("http")
async def limit(req: Request, call_next):
    size = req.headers.get("content-length", "0")
    if (
        not size.isdigit()
        or len(size) > 9
        or int(size) > 3000000
        or "transfer-encoding" in req.headers
    ):
        return JSONResponse({}, 413)
    q = limits[req.client.host if req.client else "-"]
    t = time.monotonic()
    while q and q[0] < t - 60:
        q.popleft()
    if len(q) >= 90:
        return JSONResponse({"detail": "Límite por minuto"}, 429)
    q.append(t)
    return await call_next(req)


def admin(authorization: str = Header("")):
    token = os.getenv("ADMIN_TOKEN", "")
    if len(token) < 24 or not secrets.compare_digest(
        authorization.encode(), ("Bearer " + token).encode()
    ):
        raise HTTPException(403, "Se requiere token de administrador")


def connection():
    c = db()
    try:
        yield c
    finally:
        c.close()


C = Depends(connection)


@app.get("/providers")
def status(c=C):
    return dict(
        today=str(datetime.now(MX).date()),
        leagues=rows(
            c,
            "select league,country,count(*) n,min(case when status='scheduled' and kick>strftime('%Y-%m-%dT%H:%M:%S','now') then kick end) upcoming,max(kick) latest,max(updated) updated from matches join competitions on competitions.id=league group by league",
        ),
        sync=rows(c, "select * from sync order by id desc limit 25"),
        admin=len(os.getenv("ADMIN_TOKEN", "")) >= 24,
    )


@lru_cache(maxsize=12)
def historical_logs(path, revision, league, cutoff):
    # Revision advances after each committed import.
    import sqlite3

    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        return train(
            [m for m in games(conn, league) if m["h"] is not None and day(m) < cutoff]
        )
    finally:
        conn.close()


def cached(c, league, cutoff):
    path = c.execute("pragma database_list").fetchone()[2]
    revision = c.execute("select max(id) from sync").fetchone()[0]
    return historical_logs(path, revision, league, cutoff)


def assess(c, id):
    data, g = lookup(c, id)
    return analyze(data, g, cached(c, g["league"], day(g)))


@app.get("/matches")
def matches(date: date, league: str = "E0", market: str = "Local", team: str = "", c=C):
    data = games(c, league)
    out = []
    logs = None
    for g in data:
        if (
            day(g) != date
            or team.casefold() not in (g["home"] + " " + g["away"]).casefold()
        ):
            continue
        if logs is None:
            logs = cached(c, league, date)
        report = analyze(data, g, logs)
        out.append(
            dict(
                **g,
                analysis=report,
                probability=report.get("p", {}).get(
                    market, report.get("auxiliary", {}).get(market, {}).get("p")
                )
            )
        )
    return sorted(
        out,
        key=lambda r: r["probability"] if r["probability"] is not None else -1,
        reverse=True,
    )


def lookup(c, id):
    r = rows(c, "select league from matches where id=?", id)
    if not r:
        raise HTTPException(404, "Partido desconocido")
    data = games(c, r[0]["league"])
    return data, next(g for g in data if g["id"] == id)


@app.get("/analysis/{id}")
def analysis(id: int, c=C):
    data, g = lookup(c, id)
    hist = before(data, g)
    return dict(
        match=g,
        analysis=analyze(data, g, cached(c, g["league"], day(g))),
        teams={t: summary(form(hist, t)) for t in (g["home"], g["away"])},
        h2h=[m for m in hist if {m["home"], m["away"]} == {g["home"], g["away"]}][-10:],
    )


@app.get("/probabilities/{id}")
def probabilities(id: int, market: str, c=C):
    report = assess(c, id)
    if market in report.get("auxiliary", {}):
        return report["auxiliary"][market]
    if market not in report.get("p", {}):
        raise HTTPException(422, "Sin cobertura")
    return dict(
        p=report["p"][market],
        sensitivity=report["sensitivity"][market],
        quality=report["quality"],
    )


@app.get("/teams")
@app.get("/compare")
def compare(team: str, date: date, league: str = "E0", other: str = "", c=C):
    hist = [g for g in games(c, league) if day(g) < date and g["h"] is not None]
    return {t: summary(form(hist, t)) for t in (team, other) if t}


@app.get("/history")
def history(c=C):
    return [
        dict(
            **r,
            excluded=max(json.loads(r["data"])["rest"]) > 45
            or json.loads(r["data"])["kick"] != r["kick"],
            forecast=json.loads(r["data"])
        )
        for r in rows(
            c,
            "select p.*,home,away,kick,h,a from predictions p join matches m on m.id=p.match left join results using(match) order by created desc limit 500",
        )
    ]


@app.get("/metrics")
def performance(league: str = "E0", market: str = "Local", c=C):
    return dict(
        backtest=[
            dict(model=r["model"], updated=r["updated"], **json.loads(r["data"]))
            for r in rows(
                c, "select * from metrics where league=? and market=?", league, market
            )
        ],
        live=rows(
            c,
            "select o.model,count(*) n,avg(loss) brier from outcomes o join matches m on m.id=o.match where league=? and market=? group by model",
            league,
            market,
        ),
    )


@app.get("/export")
def export(league: str = "E0", c=C):
    return games(c, league)


@app.post("/update", dependencies=[Depends(admin)])
def update(
    league: str,
    year: str,
    provider: Literal["football-data", "fixtures", "OpenFootball"],
    c=C,
):
    try:
        n = sync(c, league, year, provider)
    except Exception:
        logging.exception("sync")
        raise HTTPException(502, "Error de proveedor o parámetros")
    if league == "E0" and bridge(c, year) and provider == "OpenFootball":
        refresh(c, "E0")
    refresh(c, ("OF-" if provider == "OpenFootball" else "") + league)
    return dict(n=n)


@app.post("/import", dependencies=[Depends(admin)])
def upload(league: str, year: str, raw: bytes = Body(media_type="text/plain"), c=C):
    try:
        n = ingest(c, raw.decode("utf-8-sig"), league, year)
    except Exception:
        logging.exception("import")
        raise HTTPException(422, "Formato inválido o temporada incompatible")
    refresh(c, league)
    return dict(n=n)


@app.post("/backtest", dependencies=[Depends(admin)])
def backtest(league: str, c=C):
    refresh(c, league)
    return performance(league, "Local", c)


class Slip(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False, extra="forbid")
    match: int
    markets: list[str] = Field(min_length=1, max_length=10)
    odds: float = Field(gt=1, le=1000000)
    multiplier: float = Field(gt=0, le=1000000)
    target: float = Field(default=1, gt=0)
    minimum: int = Field(default=1, ge=1)
    allowed: list[str] = Field(default_factory=list, max_length=30)
    promotion: str = Field(default="", max_length=500)


@app.post("/calculator")
def calculator(s: Slip, c=C):
    r = assess(c, s.match)
    if len(set(s.markets)) != len(s.markets) or any(
        k not in r.get("p", {}) for k in s.markets
    ):
        raise HTTPException(422, "Selección repetida o sin cobertura")

    def joint(x, y):
        cells = calibrated(x, y, r["model"], r["weight"])
        return sum(
            v for ij, v in cells.items() if all(EVENTS[ij][k] for k in s.markets)
        )

    x, y = r["rates"]
    p = joint(x, y)
    return dict(
        implied=1 / s.odds,
        estimated=p,
        difference=p - 1 / s.odds,
        fair=1 / p if p else None,
        sensitivity=abs(p - joint(0.85 * x, 1.15 * y)),
        count=len(s.markets),
        eligible=bool(
            p
            and s.multiplier >= s.target
            and len(s.markets) >= s.minimum
            and (not s.allowed or set(s.markets) <= set(s.allowed))
        ),
        dependence="Distribución conjunta del mismo partido",
        terms=s.model_dump(),
    )


@app.get("/standings")
def standings(league: str, year: str, date: date, c=C):
    table = {}
    for m in games(c, league):
        if m["year"] != year or m["h"] is None or day(m) > date:
            continue
        for team, a, b in [(m["home"], m["h"], m["a"]), (m["away"], m["a"], m["h"])]:
            t = table.setdefault(
                team, dict(team=team, played=0, points=0, difference=0, goals=0)
            )
            t["played"] += 1
            t["points"] += 3 if a > b else int(a == b)
            t["difference"] += a - b
            t["goals"] += a
    return sorted(
        table.values(),
        key=lambda r: (r["points"], r["difference"], r["goals"]),
        reverse=True,
    )
