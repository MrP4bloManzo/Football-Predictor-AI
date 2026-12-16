import csv, io, json, os, re, sqlite3, time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import httpx

MX = ZoneInfo("America/Mexico_City")
LEAGUES = {
    "E0": "Inglaterra",
    "E1": "Inglaterra",
    "SC0": "Escocia",
    "SP1": "España",
    "D1": "Alemania",
    "I1": "Italia",
    "F1": "Francia",
}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def db():
    c = sqlite3.connect(os.getenv("DB", "football.db"), timeout=20)
    c.row_factory = sqlite3.Row
    c.execute("pragma foreign_keys=on")
    if not c.execute("pragma user_version").fetchone()[0]:
        c.executescript(Path(__file__).with_name("001.sql").read_text())
    return c


def rows(c, q, *args):
    return [dict(r) for r in c.execute(q, args)]


def games(c, league):
    out = rows(
        c,
        "select m.*,h,a from matches m left join results on match=m.id where league=? order by kick",
        league,
    )
    stats = {
        (r["match"], r["team"]): json.loads(r["data"])
        for r in rows(
            c,
            "select s.* from team_stats s join matches m on m.id=s.match where league=?",
            league,
        )
    }
    for g in out:
        g["stats"] = [stats.get((g["id"], g[k]), {}) for k in ("home", "away")]
    return out


def parse(raw, league):
    if raw.lstrip().startswith(("{", "[")):
        obj = json.loads(raw)
        if isinstance(obj, list):
            return obj
        if league != "E0" or "English Premier League" not in obj["name"]:
            raise ValueError()
        records = []
        for m in obj["matches"]:
            score = m.get("score", {})
            ft = score if isinstance(score, list) else score.get("ft", [])
            ht = [] if isinstance(score, list) else score.get("ht", [])
            if len(ft) not in (0, 2):
                raise ValueError()
            records.append(
                dict(
                    Div=league,
                    Date=datetime.fromisoformat(m["date"]).strftime("%d/%m/%Y"),
                    Time=m["time"],
                    HomeTeam=m["team1"],
                    AwayTeam=m["team2"],
                    **dict(zip(("FTHG", "FTAG"), ft)),
                    **dict(zip(("HTHG", "HTAG"), ht)),
                )
            )
        return records
    return csv.DictReader(io.StringIO(raw))


def count(v, limit=100):
    if not re.fullmatch("[0-9]{1,3}", str(v)) or int(v) > limit:
        raise ValueError()
    return int(v)


def check(league, year):
    if (
        league not in LEAGUES
        or not re.fullmatch("[0-9]{4}", year)
        or int(year[2:]) != int(year[:2]) + 1
    ):
        raise ValueError()


def ingest(c, raw, league, year, source="manual", url=None):
    check(league, year)
    stamp = now()
    key = ("OF-" if source == "OpenFootball" else "") + league
    n = 0
    with c:
        c.execute("insert or ignore into sources values(?)", (source,))
        c.execute("insert or ignore into countries values(?)", (LEAGUES[league],))
        c.execute(
            "insert or ignore into competitions(id,country) values(?,?)",
            (key, LEAGUES[league]),
        )
        c.execute("insert or ignore into seasons values(?,?)", (key, year))
        for r in parse(raw.lstrip("\ufeff"), league):
            if r["Div"] != league:
                continue
            dt = datetime.strptime(
                r["Date"] + " " + r["Time"], "%d/%m/%Y %H:%M"
            ).replace(tzinfo=ZoneInfo("Europe/London"))
            if source == "fixtures" and dt.year - int(dt.month < 7) != 2000 + int(
                year[:2]
            ):
                continue
            if dt.year - int(dt.month < 7) != 2000 + int(year[:2]):
                raise ValueError()
            kick = dt.astimezone(timezone.utc).isoformat()
            teams = [r[k].strip() for k in ("HomeTeam", "AwayTeam")]
            if teams[0] == teams[1] or any(not 1 <= len(t) <= 90 for t in teams):
                raise ValueError()
            c.executemany(
                "insert or ignore into teams values(?)", [(t,) for t in teams]
            )
            done = any(r.get(k) not in (None, "") for k in ("FTHG", "FTAG"))
            if done and kick >= stamp:
                raise ValueError()
            mid = c.execute(
                """insert into matches(league,year,kick,home,away,source,updated,status) values(?,?,?,?,?,?,?,?)
    on conflict(league,year,home,away) do update set kick=excluded.kick,source=excluded.source,updated=excluded.updated,status=excluded.status
    where matches.status='scheduled' or excluded.status='finished' returning id""",
                (
                    key,
                    year,
                    kick,
                    *teams,
                    source,
                    stamp,
                    "finished" if done else "scheduled",
                ),
            ).fetchone()
            if not mid:
                continue
            n += 1
            if done:
                for side in "HA":
                    if r.get("HT" + side + "G") not in (None, "") and count(
                        r["HT" + side + "G"]
                    ) > count(r["FT" + side + "G"]):
                        raise ValueError()
                    if (
                        r.get(side + "ST") not in (None, "")
                        and r.get(side + "S") not in (None, "")
                        and count(r[side + "ST"]) > count(r[side + "S"])
                    ):
                        raise ValueError()
                c.execute(
                    "insert or replace into results values(?,?,?)",
                    (mid[0], count(r["FTHG"], 25), count(r["FTAG"], 25)),
                )
                for side, t in zip("HA", teams):
                    fields = ["HT" + side + "G"] + [
                        side + k for k in ("S", "ST", "C", "Y", "R")
                    ]
                    data = {
                        k: count(r[f])
                        for k, f in zip(
                            (
                                "mitad",
                                "tiros",
                                "puerta",
                                "corners",
                                "amarillas",
                                "rojas",
                            ),
                            fields,
                        )
                        if r.get(f) not in ("", None)
                    }
                    c.execute(
                        "insert or replace into team_stats values(?,?,?)",
                        (mid[0], t, json.dumps(data)),
                    )
        if not n and source != "fixtures":
            raise ValueError()
        if url:
            c.execute("insert or replace into cache values(?,?)", (url, time.time()))
        c.execute(
            "insert into sync(source,updated,status,n) values(?,?,'validated',?)",
            (source, stamp, n),
        )
    return n


def sync(c, league, year, provider):
    check(league, year)
    if provider == "OpenFootball" and league != "E0":
        raise ValueError()
    url = {
        "OpenFootball": f"https://raw.githubusercontent.com/openfootball/football.json/master/20{year[:2]}-{year[2:]}/en.1.json",
        "football-data": f"https://football-data.co.uk/mmz4281/{year}/{league}.csv",
        "fixtures": "https://football-data.co.uk/fixtures.csv",
    }[provider]
    cache = url + league + year
    if rows(
        c, "select 1 from cache where url=? and updated>?", cache, time.time() - 21600
    ):
        return "cache"
    try:
        for i in range(3):
            try:
                resp = httpx.get(url, timeout=15)
                resp.raise_for_status()
                break
            except httpx.HTTPError as error:
                if (
                    i == 2
                    or isinstance(error, httpx.HTTPStatusError)
                    and error.response.status_code < 500
                ):
                    raise
                time.sleep(2**i)
        return ingest(
            c,
            resp.content.decode("utf-8-sig", errors="strict"),
            league,
            year,
            provider,
            cache,
        )
    except Exception as e:
        with c:
            c.execute("insert or ignore into sources values(?)", (provider,))
            c.execute(
                "insert into sync(source,updated,status,n) values(?,?,?,0)",
                (provider, now(), type(e).__name__),
            )
        raise


def bridge(c, year):
    """Import only future fixtures after checking team identities against played fixtures."""
    aliases = {
        "Arsenal FC": "Arsenal",
        "Hull City AFC": "Hull",
        "Ipswich Town FC": "Ipswich",
        "Nottingham Forest FC": "Nott'm Forest",
        "Everton FC": "Everton",
        "Brentford FC": "Brentford",
        "Manchester City FC": "Man City",
        "Brighton & Hove Albion FC": "Brighton",
        "Newcastle United FC": "Newcastle",
        "Fulham FC": "Fulham",
        "Crystal Palace FC": "Crystal Palace",
        "Liverpool FC": "Liverpool",
        "AFC Bournemouth": "Bournemouth",
        "Coventry City FC": "Coventry",
        "Tottenham Hotspur FC": "Tottenham",
        "Sunderland AFC": "Sunderland",
        "Chelsea FC": "Chelsea",
        "Leeds United FC": "Leeds",
        "Manchester United FC": "Man United",
        "Aston Villa FC": "Aston Villa",
    }
    finished = {
        (m["home"], m["away"]): m
        for m in games(c, "E0")
        if m["year"] == year and m["h"] is not None
    }
    verified = set()
    pending = []
    for m in games(c, "OF-E0"):
        if m["year"] != year or not {m["home"], m["away"]} <= aliases.keys():
            continue
        pair = aliases[m["home"]], aliases[m["away"]]
        if pair in finished:
            ref = finished[pair]
            if m["h"] is not None and (m["h"], m["a"], m["kick"][:10]) == (
                ref["h"],
                ref["a"],
                ref["kick"][:10],
            ):
                verified.update(pair)
        elif m["kick"] > now():
            dt = datetime.fromisoformat(m["kick"]).astimezone(ZoneInfo("Europe/London"))
            pending.append(
                dict(
                    Div="E0",
                    HomeTeam=pair[0],
                    AwayTeam=pair[1],
                    Date=dt.strftime("%d/%m/%Y"),
                    Time=dt.strftime("%H:%M"),
                )
            )
    payload = [m for m in pending if {m["HomeTeam"], m["AwayTeam"]} <= verified]
    return (
        ingest(c, json.dumps(payload), "E0", year, "OpenFootball-calendar")
        if payload
        else 0
    )
