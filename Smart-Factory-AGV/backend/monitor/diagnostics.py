"""基础诊断（P0）：通信中断、堵转、接近超时。"""

import time
from collections import deque
from math import hypot

from ..state import state

STALL_WINDOW_S = 2.0
STALL_DIST_M = 0.01
STALL_SPEED = 1.5
APPROACH_TIMEOUT_S = 20.0
COMM_TIMEOUT_S = 2.0


class Diagnostics:
    def __init__(self):
        self.hist = deque(maxlen=200)
        self._approach_since = None

    def check(self):
        now = time.monotonic()
        t = state.telemetry
        self.hist.append((now, t.get("x", 0.0), t.get("y", 0.0), abs(t.get("speed", 0.0))))

        # 1) 通信中断
        if (not state.agv_online) or (now - state.last_tel_mono > COMM_TIMEOUT_S):
            state.raise_alarm("E101", 2, "AGV 通信中断")
        else:
            state.clear_alarm("E101")

        # 2) 堵转：有速度指令但 2 秒内位移过小
        if state.agv_online and len(self.hist) > 5:
            window = [h for h in self.hist if now - h[0] <= STALL_WINDOW_S]
            if len(window) >= 5:
                first, last = window[0], window[-1]
                moved = hypot(last[1] - first[1], last[2] - first[2])
                avg_speed = sum(h[3] for h in window) / len(window)
                if avg_speed > STALL_SPEED and moved < STALL_DIST_M:
                    state.raise_alarm("E201", 2, "疑似堵转：轮速正常但位置不变")
                else:
                    state.clear_alarm("E201")

        # 3) 接近超时
        if t.get("state") == "APPROACH":
            if self._approach_since is None:
                self._approach_since = now
            elif now - self._approach_since > APPROACH_TIMEOUT_S:
                state.raise_alarm("E202", 1, "接近目标超时，已触发停靠兜底")
        else:
            self._approach_since = None
            state.clear_alarm("E202")


diagnostics = Diagnostics()
