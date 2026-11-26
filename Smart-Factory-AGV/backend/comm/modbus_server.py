"""Modbus TCP 从站：把 AGV 运行数据映射为保持寄存器，并接收写入指令。

寄存器映射（保持寄存器，zero_mode）：
  0  AGV 状态码        1  模式码          2  载货标志
  3  X 坐标(cm+1000)   4  Y 坐标(cm+1000) 5  速度(x100)
  6  配送次数          7  前向距离        8  航向角(deg+180)
  9  任务中            10 报警级别        11 心跳
  12 绿工位占用        13 蓝工位占用      14 橙工位占用
  15 急停/暂停
  100 控制字(写)       101 目标颜色       102 任务号
控制字：1=下发任务 2=暂停 3=继续 4=急停 5=复位
目标颜色：0=任意 1=绿 2=蓝 3=橙
"""

import asyncio

from pymodbus.datastore import (
    ModbusSequentialDataBlock,
    ModbusServerContext,
    ModbusSlaveContext,
)
from pymodbus.server import StartAsyncTcpServer

from .. import config
from ..state import MODE_CODES, STATE_CODES, state
from .agv_link import link

REG_COUNT = 200
CMD_REG = 100
COLOR_MAP = {0: "any", 1: "green", 2: "blue", 3: "orange"}

_store = ModbusSlaveContext(
    hr=ModbusSequentialDataBlock(0, [0] * REG_COUNT),
    zero_mode=True,
)
_context = ModbusServerContext(slaves=_store, single=True)


def _to_u16(v):
    return max(0, min(65535, int(round(v))))


def _write_registers():
    t = state.telemetry
    values = [
        STATE_CODES.get(t.get("state"), 0),
        MODE_CODES.get(t.get("mode"), 0),
        1 if t.get("cargo") else 0,
        _to_u16(t.get("x", 0.0) * 100 + 1000),
        _to_u16(t.get("y", 0.0) * 100 + 1000),
        _to_u16(abs(t.get("speed", 0.0)) * 100),
        _to_u16(t.get("deliveries", 0)),
        _to_u16(t.get("front", 0.0)),
        _to_u16(t.get("heading", 0.0) + 180),
        1 if t.get("mission") else 0,
        _to_u16(state.alarm_level),
        _to_u16(state.heartbeat),
        1 if state.station_occupied.get("green") else 0,
        1 if state.station_occupied.get("blue") else 0,
        1 if state.station_occupied.get("orange") else 0,
        1 if t.get("paused") else 0,
    ]
    _store.setValues(3, 0, values)


async def _updater():
    while True:
        _write_registers()
        await asyncio.sleep(0.1)


async def _command_poller():
    while True:
        try:
            cmd, color, _task = _store.getValues(3, CMD_REG, 3)
        except Exception:
            cmd = 0
        if cmd:
            if cmd == 1:
                state.task_seq += 1
                mission = {
                    "cmd": "mission",
                    "id": state.task_seq,
                    "color": COLOR_MAP.get(color, "any"),
                    "action": "auto",
                }
                ok = await link.send(mission)
                state.log(
                    f"Modbus 下发任务 #{state.task_seq} 目标={COLOR_MAP.get(color, 'any')}"
                    + ("" if ok else "（AGV 未连接）")
                )
            elif cmd == 2:
                await link.send({"cmd": "pause"})
                state.log("Modbus 指令：暂停")
            elif cmd == 3:
                await link.send({"cmd": "resume"})
                state.log("Modbus 指令：继续")
            elif cmd == 4:
                await link.send({"cmd": "estop"})
                state.raise_alarm("E301", 3, "远程急停已触发")
            elif cmd == 5:
                for code in list(state.active_alarms):
                    state.clear_alarm(code)
                await link.send({"cmd": "resume"})
                state.log("Modbus 指令：复位")

            # 清控制字，避免重复执行
            _store.setValues(3, CMD_REG, [0, 0, 0])

        await asyncio.sleep(0.2)


async def start_modbus():
    asyncio.create_task(_updater())
    asyncio.create_task(_command_poller())
    state.modbus_running = True
    state.log(f"Modbus TCP 从站已启动 {config.MODBUS_HOST}:{config.MODBUS_PORT}")
    await StartAsyncTcpServer(
        context=_context,
        address=(config.MODBUS_HOST, config.MODBUS_PORT),
    )
