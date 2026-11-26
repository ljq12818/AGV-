"""数据存储：SQLite 采样与报警记录，保留 7 天，支持 CSV 导出。"""

import csv
import io
import sqlite3
import time

from .. import config


class Storage:
    def __init__(self, path=config.DB_PATH):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path), check_same_thread=False)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute(
            """CREATE TABLE IF NOT EXISTS samples (
                   ts REAL, x REAL, y REAL, heading REAL, speed REAL,
                   state TEXT, cargo INTEGER, deliveries INTEGER)"""
        )
        self.conn.execute(
            """CREATE TABLE IF NOT EXISTS alarms (
                   ts REAL, level INTEGER, code TEXT, message TEXT)"""
        )
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_samples_ts ON samples(ts)")
        self.conn.commit()
        self.purge(days=7)

    def insert_sample(self, t: dict):
        self.conn.execute(
            "INSERT INTO samples VALUES (?,?,?,?,?,?,?,?)",
            (
                time.time(),
                t.get("x", 0.0),
                t.get("y", 0.0),
                t.get("heading", 0.0),
                t.get("speed", 0.0),
                t.get("state", "OFFLINE"),
                1 if t.get("cargo") else 0,
                t.get("deliveries", 0),
            ),
        )
        self.conn.commit()

    def insert_alarm(self, level: int, code: str, message: str):
        self.conn.execute(
            "INSERT INTO alarms VALUES (?,?,?,?)", (time.time(), level, code, message)
        )
        self.conn.commit()

    def purge(self, days: int = 7):
        cutoff = time.time() - days * 86400
        self.conn.execute("DELETE FROM samples WHERE ts < ?", (cutoff,))
        self.conn.execute("DELETE FROM alarms WHERE ts < ?", (cutoff,))
        self.conn.commit()

    def stats(self):
        cur = self.conn.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM samples")
        count, first, last = cur.fetchone()
        return {"samples": count, "since": first, "last": last}

    def latest(self, limit: int = 600):
        cur = self.conn.execute(
            "SELECT ts,x,y,heading,speed,state,cargo,deliveries "
            "FROM samples ORDER BY ts DESC LIMIT ?",
            (limit,),
        )
        rows = cur.fetchall()
        rows.reverse()
        keys = ["ts", "x", "y", "heading", "speed", "state", "cargo", "deliveries"]
        return [dict(zip(keys, r)) for r in rows]

    def export_csv(self) -> bytes:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["ts", "x", "y", "heading", "speed", "state", "cargo", "deliveries"])
        for r in self.conn.execute(
            "SELECT ts,x,y,heading,speed,state,cargo,deliveries FROM samples ORDER BY ts"
        ):
            writer.writerow(r)
        return buf.getvalue().encode("utf-8-sig")


storage = Storage()
