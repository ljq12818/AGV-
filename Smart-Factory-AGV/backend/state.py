"""运行时共享状态：AGV 遥测、设备在线、报警、事件日志。"""

import time
from collections import deque

from . import config

STATE_CODES = {
    "PATROL": 1,
    "APPROACH": 2,
    "DOCK": 3,
    "RETURN": 4,
    "MANUAL": 5,
}
MODE_CODES = {"AUTO": 1, "MANUAL": 2, "DEMO": 3}
LEVEL_NAMES = {1: "提示", 2: "警告", 3: "紧急"}


class RuntimeState:
    def __init__(self):
        self.telemetry = {
            "x": 0.0, "y": 0.0, "z": 0.0, "heading": 0.0, "speed": 0.0,
            "state": "OFFLINE", "mode": "AUTO", "cargo": False,
            "deliveries": 0, "front": 0.0, "left": 0.0, "right": 0.0,
            "target": "any", "mission": None, "paused": False, "ts": 0.0,
        }
        self.last_tel_mono = 0.0
        self.last_tel_wall = 0.0
        self.agv_online = False
        self.modbus_running = False
        self.active_alarms = {}            # code -> dict
        self.events = deque(maxlen=200)    # 日志
        self.alarm_level = 0
        self.station_occupied = {k: False for k in config.STATIONS}
        self.heartbeat = 0
        self.task_seq = 0

    # ---- AGV 数据 ----
    def update_telemetry(self, tel: dict):
        self.telemetry.update({k: tel.get(k, self.telemetry.get(k)) for k in self.telemetry})
        self.telemetry["ts"] = tel.get("ts", time.time())
        self.last_tel_mono = time.monotonic()
        self.last_tel_wall = time.time()
        self.agv_online = True
        self.heartbeat = (self.heartbeat + 1) % 60000
        self._update_stations()

    def mark_agv_offline(self):
        self.agv_online = False
        self.telemetry["state"] = "OFFLINE"

    def _update_stations(self):
        for name, (sx, sy) in config.STATIONS.items():
            dx = self.telemetry.get("x", 0.0) - sx
            dy = self.telemetry.get("y", 0.0) - sy
            self.station_occupied[name] = (dx * dx + dy * dy) ** 0.5 <= config.STATION_RADIUS_M

    # ---- 事件/报警 ----
    def log(self, message: str, kind: str = "info"):
        self.events.append({
            "ts": time.time(),
            "kind": kind,
            "message": message,
        })

    def raise_alarm(self, code: str, level: int, message: str):
        existing = self.active_alarms.get(code)
        if existing and existing["level"] == level and existing["message"] == message:
            return
        self.active_alarms[code] = {
            "code": code,
            "level": level,
            "message": message,
            "ts": time.time(),
        }
        self.alarm_level = max([a["level"] for a in self.active_alarms.values()], default=0)
        self.log(f"[{LEVEL_NAMES.get(level, level)}] {message}", "alarm")

    def clear_alarm(self, code: str):
        if code in self.active_alarms:
            msg = self.active_alarms.pop(code)["message"]
            self.alarm_level = max([a["level"] for a in self.active_alarms.values()], default=0)
            self.log(f"报警解除：{msg}", "info")

    def snapshot(self):
        return {
            "agv": self.telemetry,
            "agv_online": self.agv_online,
            "modbus_running": self.modbus_running,
            "alarm_level": self.alarm_level,
            "alarms": list(self.active_alarms.values()),
            "stations": self.station_occupied,
            "events": list(self.events)[-40:],
        }


state = RuntimeState()
