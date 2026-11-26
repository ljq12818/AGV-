"""HTTP / WebSocket 接口。"""

import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.responses import Response

from ..comm import device_manager
from ..comm.agv_link import link
from ..state import state
from ..monitor.storage import storage
from ..agent import program_generator as agent
from ..agent import qa as qa_engine

router = APIRouter()


@router.get("/api/state")
async def get_state():
    snap = state.snapshot()
    snap["devices"] = device_manager.snapshot()
    snap["storage"] = storage.stats()
    return snap


@router.post("/api/command")
async def post_command(payload: dict):
    cmd = (payload.get("cmd") or "").lower()

    if cmd == "mission":
        state.task_seq += 1
        mission = {
            "cmd": "mission",
            "id": state.task_seq,
            "color": payload.get("color", "any"),
            "action": payload.get("action", "auto"),
        }
        ok = await link.send(mission)
        state.log(
            f"任务下发 #{mission['id']} 目标={mission['color']} 动作={mission['action']}"
            + ("" if ok else "（AGV 未连接）")
        )
        return {"ok": ok, "id": mission["id"]}

    if cmd in ("pause", "resume", "estop"):
        ok = await link.send({"cmd": cmd})
        state.log(f"指令：{cmd}" + ("" if ok else "（AGV 未连接）"))
        if cmd == "estop":
            state.raise_alarm("E301", 3, "远程急停已触发")
        return {"ok": ok}

    if cmd == "reset":
        for code in list(state.active_alarms):
            state.clear_alarm(code)
        await link.send({"cmd": "resume"})
        state.log("系统复位")
        return {"ok": True}

    if cmd == "mode":
        ok = await link.send({"cmd": "mode", "value": payload.get("value", "AUTO")})
        return {"ok": ok}

    if cmd == "motortest":
        ok = await link.send({
            "cmd": "motortest",
            "l": payload.get("l", 2.0),
            "r": payload.get("r", 2.0),
            "dur": payload.get("dur", 2.0),
        })
        state.log(f"电机自检 l={payload.get('l')} r={payload.get('r')}")
        return {"ok": ok}

    if cmd == "shot":
        path = payload.get("path") or "/tmp/agv_view.png"
        body = {"cmd": "shot", "path": path}
        if payload.get("cam"):
            body["cam"] = payload["cam"]
        ok = await link.send(body)
        return {"ok": ok, "path": path}

    return {"ok": False, "error": f"unknown cmd {cmd}"}


@router.get("/api/devices")
async def get_devices():
    return device_manager.snapshot()


@router.get("/api/alarms")
async def get_alarms():
    return {
        "level": state.alarm_level,
        "active": list(state.active_alarms.values()),
    }


@router.get("/api/samples")
async def get_samples(limit: int = 600):
    return storage.latest(limit=limit)


@router.get("/api/export.csv")
async def export_csv():
    data = storage.export_csv()
    return Response(
        content=data,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="telemetry.csv"'},
    )


# ── 模块1：工业控制 AI 智能体 ──────────────────────────────

@router.post("/api/agent/generate")
async def agent_generate(payload: dict):
    nl = payload.get("nl") or ""
    plc = payload.get("plc", "S7-1200")
    result = agent.generate(nl, plc_model=plc)
    state.log(f"AI智能体生成程序（{'通过' if result['ok'] else '未通过'}校验，"
              f"{result['elapsed_ms']:.0f}ms）：{result['meta']['from'].upper()}→{result['meta']['to'].upper()}")
    return result


@router.post("/api/agent/dispatch")
async def agent_dispatch(payload: dict):
    """把智能体生成结果直接转为 AGV 任务下发（模块1 → 模块3 → 数字孪生联动）"""
    color = payload.get("color", "any")
    action = payload.get("action", "auto")
    loop = int(payload.get("loop", 1))
    state.task_seq += 1
    mission = {"cmd": "mission", "id": state.task_seq, "color": color, "action": action}
    ok = await link.send(mission)
    state.log(f"AI智能体派单 #{mission['id']} 目标={color} 动作={action} 循环x{loop}"
              + ("" if ok else "（AGV 未连接）"))
    return {"ok": ok, "id": mission["id"]}


# ── 模块2：工业知识智能问答 ────────────────────────────────

@router.post("/api/qa")
async def qa_ask(payload: dict):
    return await qa_engine.answer(payload.get("q") or "")


@router.websocket("/ws")
async def ws_stream(ws: WebSocket):
    await ws.accept()
    try:
        while True:
            snap = state.snapshot()
            snap["devices"] = device_manager.snapshot()
            snap["storage"] = storage.stats()
            await ws.send_json(snap)
            await asyncio.sleep(0.1)
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
