import os, json, logging
from datetime import datetime, timedelta, timezone
from storage import bridge, db, games, now, sync, rows
from engine import analyze, train, metrics, events, VERSION, day


def refresh(c, league):
    data = games(c, league)
    logs = train(data)
    with c:
        c.execute("delete from metrics where league=?", (league,))
        for (model, k), values in logs.items():
            v = model + "-" + VERSION
            c.execute("insert or ignore into models values(?)", (v,))
            c.execute("insert or ignore into markets values(?)", (k,))
            c.execute(
                "insert into metrics values(?,?,?,?,?)",
                (league, v, k, now(), json.dumps(metrics(values))),
            )
        c.execute("insert or ignore into models values(?)", (VERSION,))
        end = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
        for g in data:
            if now() < g["kick"] < end:
                report = analyze(
                    data,
                    g,
                    (
                        logs
                        if all(day(m) < day(g) for m in data if m["h"] is not None)
                        else None
                    ),
                )
                if "p" in report and now() < g["kick"]:
                    c.execute(
                        "insert or ignore into predictions values(?,?,?,?)",
                        (
                            g["id"],
                            VERSION,
                            now(),
                            json.dumps(dict(**report, kick=g["kick"])),
                        ),
                    )
        for r in rows(
            c,
            "select p.*,h,a,m.kick from predictions p join results using(match) join matches m on m.id=p.match where league=?",
            league,
        ):
            report = json.loads(r["data"])
            c.execute("delete from outcomes where match=? and model=?", (r["match"],r["model"]))
            if max(report["rest"]) > 45:
                continue
            if report["kick"] != r["kick"]:
                continue
            for k, y in events(r["h"], r["a"]).items():
                c.execute(
                    "insert or replace into outcomes values(?,?,?,?,?)",
                    (r["match"], r["model"], k, int(y), (report["p"][k] - y) ** 2),
                )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["train", "sync", "open"])
    args = parser.parse_args()
    c = db()
    league = os.getenv("LEAGUE", "E0")
    year = os.getenv("SEASON") or "2425"
    failed = False
    for provider in {
        "train": [],
        "sync": ["football-data", "fixtures"],
        "open": ["OpenFootball"],
    }[args.action]:
        try:
            print(provider, sync(c, league, year, provider))
        except Exception:
            logging.exception(provider)
            failed = True
    if league == "E0" and args.action != "train":
        print("calendar", bridge(c, year))
        if args.action == "open":
            refresh(c, "E0")
    refresh(c, ("OF-" if args.action == "open" else "") + league)
    if failed:
        raise SystemExit(1)
