"""AGV 数据链路：TCP 行协议，接收遥测，向所有已接入控制器广播指令。

修复：原实现只保存最后一个 writer，旧连接（被 kill 的仿真实例）残留时会吞掉
指令，表现为"任务下发 ok 但机器人不执行"。改为多连接集合 + 广播。
"""

import asyncio
import json

from .. import config
from ..state import state


class AgvLink:
    def __init__(self):
        self._writers = set()
        self._server = None

    async def start(self):
        self._server = await asyncio.start_server(
            self._handle, config.AGV_HOST, config.AGV_PORT
        )
        state.log(f"AGV 数据链路已监听 {config.AGV_HOST}:{config.AGV_PORT}")

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        peer = writer.get_extra_info("peername")
        self._writers.add(writer)
        state.agv_online = True
        state.log(f"AGV 控制器已接入：{peer}（当前 {len(self._writers)} 路）")

        try:
            while True:
                line = await reader.readline()
                if not line:
                    break
                line = line.strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line.decode("utf-8"))
                except Exception:
                    continue

                if msg.get("t") == "tel":
                    state.update_telemetry(msg)
                elif msg.get("event") == "mission_done":
                    state.log(f"任务完成 id={msg.get('id')} 累计配送={msg.get('deliveries')}")
                elif msg.get("event") == "estop":
                    state.log("AGV 上报急停", "alarm")
                elif msg.get("event") == "mission_accepted":
                    state.log(f"任务已接受 id={msg.get('id')}")
        except Exception as exc:
            state.log(f"AGV 链路异常：{exc}", "alarm")
        finally:
            self._writers.discard(writer)
            if not self._writers:
                state.mark_agv_offline()
                state.log("AGV 控制器已全部断开")
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass

    async def send(self, cmd: dict) -> bool:
        if not self._writers:
            return False
        payload = (json.dumps(cmd, ensure_ascii=False) + "\n").encode("utf-8")
        ok = False
        dead = []
        for w in list(self._writers):
            try:
                w.write(payload)
                await w.drain()
                ok = True
            except Exception:
                dead.append(w)
        for w in dead:
            self._writers.discard(w)
            try:
                w.close()
            except Exception:
                pass
        if dead and not self._writers:
            state.mark_agv_offline()
        return ok

    def stop(self):
        if self._server:
            self._server.close()


link = AgvLink()
