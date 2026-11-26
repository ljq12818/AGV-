"""采集任务：10Hz 采样入库 + 诊断 + 报警落库。"""

import asyncio
import time

from ..state import state
from .diagnostics import diagnostics
from .storage import storage


async def run_collector():
    last_purge = time.monotonic()
    while True:
        if state.agv_online:
            storage.insert_sample(state.telemetry)

        before = set(state.active_alarms)
        diagnostics.check()
        after = set(state.active_alarms)
        for code in after - before:
            alarm = state.active_alarms[code]
            storage.insert_alarm(alarm["level"], code, alarm["message"])

        now = time.monotonic()
        if now - last_purge > 3600:
            storage.purge(days=7)
            last_purge = now

        await asyncio.sleep(0.1)
