"""Offline first run using OpenFootball public domain data."""

from pathlib import Path
from storage import db, ingest
from jobs import refresh

if __name__ == "__main__":
    c = db()
    print(ingest(c, Path("tests/en.1.json").read_text(), "E0", "2425", "OpenFootball"))
    refresh(c, "OF-E0")
