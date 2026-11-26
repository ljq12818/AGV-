"""设备管理：维护接入设备清单与在线状态（P0 为 1 台 AGV + 2 台 PLC + 1 个网关）。"""

from ..state import state

DEVICES = [
    {"id": "AGV-01", "name": "AGV 移动机器人", "type": "AGV", "protocol": "TCP 6000"},
    {"id": "PLC-ST-01", "name": "工位 PLC #1", "type": "PLC", "protocol": "Modbus TCP"},
    {"id": "PLC-ST-02", "name": "工位 PLC #2", "type": "PLC", "protocol": "Modbus TCP"},
    {"id": "GW-SENSOR", "name": "传感器网关", "type": "Gateway", "protocol": "Modbus TCP"},
]


def snapshot():
    devices = []
    for d in DEVICES:
        if d["type"] == "AGV":
            online = state.agv_online
        else:
            online = state.modbus_running
        devices.append({**d, "online": online})
    return {
        "devices": devices,
        "online": sum(1 for d in devices if d["online"]),
        "total": len(devices),
    }
