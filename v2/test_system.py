import json, os, tempfile, unittest, sqlite3
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from storage import db, ingest, games, rows
from engine import forecast, analyze, before, train, metrics
from api import app
from jobs import refresh

raw = Path("tests/en.1.json").read_text()


class System(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.env = patch.dict(
            os.environ, DB=cls.tmp.name + "/test.db", ADMIN_TOKEN="x" * 32
        )
        cls.env.start()
        cls.c = db()
        ingest(cls.c, raw, "E0", "2425", "OpenFootball")
        cls.data = games(cls.c, "OF-E0")
        cls.api = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        cls.c.close()
        cls.env.stop()
        cls.tmp.cleanup()

    def test_data(self):
        self.assertEqual(ingest(self.c, raw, "E0", "2425", "OpenFootball"), 380)
        self.assertEqual(len(games(self.c, "OF-E0")), 380)
        self.assertEqual(self.data[0]["h"], 1)

    def test_rollback(self):
        obj = json.loads(raw)
        obj["matches"][1]["score"]["ft"] = [-1, 0]
        with self.assertRaises(ValueError):
            ingest(self.c, json.dumps(obj), "E0", "2425")
        self.assertFalse(games(self.c, "E0"))

    def test_empty(self):
        self.assertIn("reason", forecast([], self.data[0]))

    def test_time(self):
        g = self.data[-1]
        h = before(self.data, g)
        self.assertEqual(len(h), 370)
        self.assertEqual(forecast(h, g), forecast(h, dict(g, h=24, a=24)))

    def test_metrics(self):
        log = train(self.data)
        self.assertEqual(len(log["Poisson", "Local"]), 330)
        self.assertLess(
            metrics(log["Poisson", "Local"])["brier"],
            metrics(log["Uniforme", "Local"])["brier"],
        )

    def test_calendar(self):
        r = self.api.get("/matches?date=2025-05-25&league=OF-E0").json()
        self.assertEqual(len(r), 10)
        p = r[0]["analysis"]["p"]
        self.assertAlmostEqual(p["Local"] + p["Empate"] + p["Visita"], 1)
        self.assertAlmostEqual(p["Más 2.5"] + p["Menos 2.5"], 1)

    def test_security(self):
        self.assertEqual(self.api.post("/backtest?league=E0").status_code, 403)
        self.assertEqual(
            self.api.post("/calculator", json={"odds": 1}).status_code, 422
        )
        self.assertEqual(self.api.get("/openapi.json").status_code, 200)

    def test_joint(self):
        s = dict(
            match=self.data[-1]["id"], markets=["Local", "Visita"], odds=2, multiplier=3
        )
        r = self.api.post("/calculator", json=s).json()
        self.assertEqual(r["estimated"], 0)
        self.assertFalse(r["eligible"])
        self.assertEqual(r["implied"], 0.5)

    def test_prospective(self):
        # Replay with a frozen clock, hiding scores of the last matchday.
        with tempfile.TemporaryDirectory() as t, patch.dict(
            os.environ, DB=t + "/test.db"
        ):
            c = db()
            obj = json.loads(raw)
            for m in obj["matches"][-10:]:
                m.pop("score")
            ingest(c, json.dumps(obj), "E0", "2425", "OpenFootball")
            with patch("jobs.now", return_value="2025-05-24T00:00:00+00:00"), patch(
                "jobs.datetime"
            ) as clock:
                from datetime import datetime, timezone

                clock.now.return_value = datetime(2025, 5, 24, tzinfo=timezone.utc)
                refresh(c, "OF-E0")
            snapshots = rows(c, "select * from predictions")
            self.assertEqual(len(snapshots), 10)
            ingest(c, raw, "E0", "2425", "OpenFootball")
            refresh(c, "OF-E0")
            self.assertEqual(rows(c, "select * from predictions"), snapshots)
            self.assertEqual(
                len(rows(c, "select * from outcomes where market='Local'")), 10
            )
            with self.assertRaises(sqlite3.IntegrityError):
                c.execute("update predictions set data='{}'")
            c.close()
