import os, subprocess, sys, time
from datetime import datetime
from storage import MX


def run():
    today = datetime.now(MX)
    start = today.year - int(today.month < 7)
    env = dict(os.environ)
    env["SEASON"] = env.get("SEASON") or f"{start%100:02}{(start+1)%100:02}"
    for action in (["sync", "open"] if env.get("LEAGUE", "E0") == "E0" else ["sync"]):
        try:
            subprocess.run(
                [sys.executable, "jobs.py", action], env=env, timeout=1800, check=True
            )
        except subprocess.SubprocessError as error:
            print(error, file=sys.stderr)


if __name__ == "__main__":
    while True:
        run()
        time.sleep(21600)
