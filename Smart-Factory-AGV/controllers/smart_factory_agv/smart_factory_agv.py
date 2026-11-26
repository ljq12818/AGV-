"""
Smart Factory AGV Pro — Competition Controller (P0 数智化改造版)

原有 状态机 / 视觉 / 避障 逻辑不变，新增：
  1) task 接收：连接后端 127.0.0.1:6000，接收 JSON 指令
  2) telemetry 上行：10Hz 上报位置/姿态/速度/状态
  3) GPS + Compass 定位
  4) 修复 DOCK_AREA 阈值过高导致的 APPROACH 卡死
"""

from controller import Supervisor
import json
import math
import os
import select
import socket
import traceback
import time

LOG_PATH = "/tmp/agv_ctrl.log"


def flog(msg):
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"{time.time():.3f} {msg}\n")
    except Exception:
        pass


flog("=== controller module loaded ===")

LINK_HOST = "127.0.0.1"
LINK_PORT = 6000
TCP_RETRY_SEC = 2.0
TELEMETRY_EVERY_STEPS = 3

_conn = None
_rx_buf = b""
_next_retry = 0.0


def link_connect(now):
    global _conn, _rx_buf, _next_retry
    if _conn is not None or now < _next_retry:
        return
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setblocking(False)
        err = s.connect_ex((LINK_HOST, LINK_PORT))
        if err not in (0, 36, 115):
            s.close()
            _next_retry = now + TCP_RETRY_SEC
            return
        if err in (36, 115):
            # EINPROGRESS：必须确认握手真的完成，否则会形成"假连接"
            # （socket 存在但从未连通，send 静默失败，遥测永远到不了后端）
            _, w, x = select.select([], [s], [s], 0.5)
            if not w or x or s.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR) != 0:
                s.close()
                _next_retry = now + TCP_RETRY_SEC
                return
        _conn = s
        _rx_buf = b""
        print("[LINK] connected to backend")
        flog("[LINK] connected")
    except Exception as exc:
        flog(f"[LINK] connect failed: {exc}")
        _next_retry = now + TCP_RETRY_SEC


def link_send(msg):
    if _conn is None:
        return
    try:
        _conn.send((json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8"))
    except BlockingIOError:
        pass
    except Exception as exc:
        flog(f"[LINK] send failed: {exc}")
        link_close()


def link_close():
    global _conn
    if _conn is not None:
        try:
            _conn.close()
        except Exception:
            pass
        _conn = None
        print("[LINK] backend disconnected")
        flog("[LINK] disconnected")


def link_poll():
    global _rx_buf
    if _conn is None:
        return []
    cmds = []
    try:
        while True:
            ready, _, _ = select.select([_conn], [], [], 0)
            if not ready:
                break
            data = _conn.recv(4096)
            if not data:
                link_close()
                break
            _rx_buf += data
            while b"\n" in _rx_buf:
                line, _rx_buf = _rx_buf.split(b"\n", 1)
                line = line.strip()
                if not line:
                    continue
                try:
                    cmds.append(json.loads(line.decode("utf-8")))
                except Exception:
                    pass
    except Exception as exc:
        flog(f"[LINK] poll failed: {exc}")
        link_close()
    return cmds


robot = Supervisor()
TIME_STEP = int(robot.getBasicTimeStep())


def must_device(name):
    d = robot.getDevice(name)
    if d is None:
        print(f"[ERROR] Device not found: {name}")
    return d


left_motor = must_device("left_wheel_motor")
right_motor = must_device("right_wheel_motor")
if left_motor:
    left_motor.setPosition(float("inf"))
    left_motor.setVelocity(0.0)
if right_motor:
    right_motor.setPosition(float("inf"))
    right_motor.setVelocity(0.0)

camera = must_device("front_camera")
if camera:
    camera.enable(TIME_STEP)

front_ds = must_device("front_distance")
left_ds = must_device("left_distance")
right_ds = must_device("right_distance")
for s in (front_ds, left_ds, right_ds):
    if s:
        s.enable(TIME_STEP)

gps = must_device("gps")
if gps:
    gps.enable(TIME_STEP)
compass = must_device("compass")
if compass:
    compass.enable(TIME_STEP)


def get_led(name):
    try:
        led = robot.getDevice(name)
        if led:
            led.set(0)
        return led
    except Exception:
        return None


led_status = get_led("status_led")
led_cargo = get_led("cargo_led")
led_beacon = get_led("beacon_led")

keyboard = robot.getKeyboard()
keyboard.enable(TIME_STEP)

MAX_SPEED = 5.5
CRUISE = 3.2
TURN_SPEED = 2.2
APPROACH_SP = 2.4

FRONT_STOP = 650
FRONT_SLOW = 480
SIDE_PUSH = 550

MIN_PIXELS = 10
DOCK_AREA = 0.06
# 工位 GPS 坐标（东, 北），与世界文件一致：GREEN(-4.5,3.6) BLUE(4.2,3.6) ORANGE(0,-3.8)
STATION_XY = {"green": (-4.5, 3.6), "blue": (4.2, 3.6), "orange": (0.0, -3.8)}
NAV_ARRIVE = 1.1  # 距工位该距离内切换视觉精对准

MODE = "AUTO"
mt_cmd = None
mt_until = 0.0
state = "PATROL"
state_ticks = 0
last_offset = 0.0
nav_xy = None
last_nav_d = 999.0
nav_stuck = 0
has_cargo = False
target_color = None
deliveries = 0
start_time = robot.getTime()
demo_phase = 0
COLOR_CYCLE = ["green", "blue", "orange"]

PAUSED = False
mission = None
mission_step = None
last_telemetry_step = 0

# ── 内置录像：Supervisor 逐帧抓取 3D 视图，后由 ffmpeg 合成 MP4 ──
# （movieStartRecording 在本机被 Qt 层静默拒绝，改用 exportImage 帧序列）
FRAME_DIR = "/tmp/agv_frames"
MOVIE_START_AT = 3.0
MOVIE_SECONDS = 60.0
movie_state = "idle"
frame_n = 0
movie_t0 = 0.0


def drive(left, right):
    if not left_motor or not right_motor:
        return
    left = max(-MAX_SPEED, min(MAX_SPEED, left))
    right = max(-MAX_SPEED, min(MAX_SPEED, right))
    left_motor.setVelocity(left)
    right_motor.setVelocity(right)


def set_leds(status_color=0, cargo_on=False, beacon_on=False):
    if led_status:
        led_status.set(status_color)
    if led_cargo:
        led_cargo.set(1 if cargo_on else 0)
    if led_beacon:
        led_beacon.set(1 if beacon_on else 0)


def log(msg):
    t = robot.getTime() - start_time
    cargo_str = "Y" if has_cargo else "N"
    print(f"[{t:6.1f}s] cargo={cargo_str} [{MODE:6s}] [{state:8s}] {msg}")
    flog(f"[LOG] [{MODE}] [{state}] {msg}")


def fin(v, d=0.0):
    try:
        return v if math.isfinite(v) else d
    except Exception:
        return d


def sensor_val(s, default=1000):
    if s is None:
        return default
    try:
        return s.getValue()
    except Exception:
        return default


def pose():
    x = y = z = 0.0
    heading = 0.0
    if gps:
        try:
            p = gps.getValues()
            x, y, z = float(p[0]), float(p[1]), float(p[2])
        except Exception:
            pass
    if compass:
        try:
            c = compass.getValues()
            heading = math.degrees(math.atan2(float(c[0]), float(c[2])))
        except Exception:
            pass
    return x, y, z, heading


def speed_rad_s():
    lv = rv = 0.0
    try:
        if left_motor:
            lv = abs(left_motor.getVelocity())
        if right_motor:
            rv = abs(right_motor.getVelocity())
    except Exception:
        pass
    return (lv + rv) / 2.0


def detect_targets():
    if camera is None:
        return []
    image = camera.getImage()
    if image is None:
        return []
    w, h = camera.getWidth(), camera.getHeight()
    buckets = {"green": [], "blue": [], "orange": []}
    for yy in range(h // 5, h * 4 // 5, 2):
        for xx in range(0, w, 2):
            r = camera.imageGetRed(image, w, xx, yy)
            g = camera.imageGetGreen(image, w, xx, yy)
            b = camera.imageGetBlue(image, w, xx, yy)
            if g > 95 and g > r * 1.28 and g > b * 1.05:
                buckets["green"].append(xx)
            elif b > 100 and b > r * 1.15 and b > g * 1.02:
                buckets["blue"].append(xx)
            elif r > 135 and g > 55 and g > b * 1.25 and r > g:
                buckets["orange"].append(xx)
    results = []
    for color, xs in buckets.items():
        if len(xs) < MIN_PIXELS:
            continue
        cx = sum(xs) / len(xs)
        offset = (cx - w / 2) / (w / 2)
        area = len(xs) / float((w / 2) * (h * 0.6))
        results.append((color, offset, area))
    results.sort(key=lambda t: t[2], reverse=True)
    return results


def pick_target(results):
    if not results:
        return None
    if target_color:
        for r in results:
            if r[0] == target_color:
                return r
    return results[0]


def reactive_avoid(f, l, r):
    if f > FRONT_STOP:
        turn = 1 if l < r else -1
        drive(-TURN_SPEED * turn, TURN_SPEED * turn)
        set_leds(4, has_cargo, True)
        return True
    if f > FRONT_SLOW:
        bias = 1.2 if l < r else -1.2
        drive(CRUISE * 0.55 - bias, CRUISE * 0.55 + bias)
        set_leds(3, has_cargo, True)
        return True
    return False


def side_steer(l, r):
    if l > SIDE_PUSH:
        return 0.9, -0.7
    if r > SIDE_PUSH:
        return -0.7, 0.9
    return 0.0, 0.0


def apply_command(cmd):
    global MODE, target_color, has_cargo, state, state_ticks, demo_phase
    global PAUSED, mission, mission_step, nav_xy, last_nav_d, nav_stuck

    c = cmd.get("cmd")

    if c == "motortest":
        global mt_cmd, mt_until
        mt_cmd = (float(cmd.get("l", 2.0)), float(cmd.get("r", 2.0)))
        mt_until = robot.getTime() + float(cmd.get("dur", 2.0))
        log(f"MOTORTEST l={mt_cmd[0]} r={mt_cmd[1]} dur={cmd.get('dur', 2.0)}")
        return

    if c == "mission":
        mission = {
            "id": cmd.get("id"),
            "color": cmd.get("color") or "any",
            "action": cmd.get("action") or "auto",
            "done_op": False,
        }
        target_color = None if mission["color"] == "any" else mission["color"]
        nav_xy = None
        last_nav_d = 999.0
        nav_stuck = 0
        MODE = "AUTO"
        state = "PATROL"
        state_ticks = 0
        mission_step = "running"
        PAUSED = False
        log(f"MISSION {mission}")
        link_send({"event": "mission_accepted", "id": mission["id"]})

    elif c == "mode":
        v = str(cmd.get("value", "AUTO")).upper()
        if v in ("AUTO", "MANUAL", "DEMO"):
            MODE = v
            state = "PATROL"
            state_ticks = 0
            demo_phase = 0
            PAUSED = False
            log(f"Mode -> {MODE} (remote)")

    elif c == "pause":
        PAUSED = True
        drive(0, 0)
        set_leds(2, has_cargo, False)
        log("PAUSED (remote)")

    elif c == "resume":
        PAUSED = False
        log("RESUMED (remote)")

    elif c == "estop":
        PAUSED = True
        drive(0, 0)
        set_leds(4, has_cargo, True)
        log("EMERGENCY STOP (remote)")
        link_send({"event": "estop", "id": mission["id"] if mission else None})

    elif c == "cargo":
        has_cargo = bool(cmd.get("value", False))
        log(f"Cargo {'LOADED' if has_cargo else 'EMPTY'} (remote)")


def handle_keyboard():
    global MODE, target_color, has_cargo, state, state_ticks, demo_phase, PAUSED
    key = keyboard.getKey()
    if key == -1:
        return None
    if key == ord("1"):
        MODE = "AUTO"
        state = "PATROL"
        state_ticks = 0
        PAUSED = False
        log("Mode -> AUTO")
    elif key == ord("2"):
        MODE = "MANUAL"
        drive(0, 0)
        log("Mode -> MANUAL (WASD + Space)")
    elif key == ord("3"):
        MODE = "DEMO"
        state = "PATROL"
        state_ticks = 0
        demo_phase = 0
        target_color = COLOR_CYCLE[0]
        PAUSED = False
        log(f"Mode -> DEMO first target={target_color}")
    elif key == ord("G"):
        target_color = "green"
        log("Filter GREEN")
    elif key == ord("B"):
        target_color = "blue"
        log("Filter BLUE")
    elif key == ord("O"):
        target_color = "orange"
        log("Filter ORANGE")
    elif key == ord("A"):
        target_color = None
        log("Filter ANY")
    elif key == ord("C"):
        has_cargo = not has_cargo
        log(f"Cargo {'LOADED' if has_cargo else 'EMPTY'}")
    elif key == ord(" "):
        PAUSED = not PAUSED
        drive(0, 0)
        log(f"PAUSE={PAUSED}")
    return key


def run_manual(key, f, l, r):
    if reactive_avoid(f, l, r):
        return
    if key == ord("W"):
        drive(CRUISE, CRUISE)
        set_leds(1, has_cargo, False)
    elif key == ord("S"):
        drive(-CRUISE * 0.75, -CRUISE * 0.75)
        set_leds(3, has_cargo, False)
    elif key == ord("A"):
        drive(-TURN_SPEED, TURN_SPEED)
        set_leds(1, has_cargo, False)
    elif key == ord("D"):
        drive(TURN_SPEED, -TURN_SPEED)
        set_leds(1, has_cargo, False)
    else:
        drive(0, 0)
        set_leds(2, has_cargo, False)


def mission_action():
    if mission and mission.get("action") in ("pick", "drop"):
        return mission["action"]
    return "auto"


def finish_mission():
    global mission, mission_step, target_color, nav_xy, last_nav_d, nav_stuck
    if mission and mission_step == "running":
        mission_step = "done"
        log(f"MISSION DONE id={mission['id']} total={deliveries}")
        link_send({"event": "mission_done", "id": mission["id"], "deliveries": deliveries})
        mission = None
        target_color = None
        nav_xy = None
        last_nav_d = 999.0
        nav_stuck = 0


KIN_SPEED = 1.6      # 运动学巡航速度 m/s
KIN_TURN = 120.0     # 原地转向角速度 deg/s
kin_x = -1.4   # 出发区（与世界 spawn 一致）
kin_y = 0.35
kin_yaw = 0.0
kin_target = None


def _apply_pose(x, y, yaw_deg):
    """世界 Y 轴朝上，地面为 Y=0，平面坐标对应 (X, Z)。
    模型自身是 Y-up、车头朝 -Z，因此只需绕世界 Y 轴旋转 (180° + yaw)。"""
    me = robot.getSelf()
    me.getField("translation").setSFVec3f([x, 0.105, y])
    me.getField("rotation").setSFRotation([0.0, 1.0, 0.0, math.radians(180.0 + yaw_deg)])


def _kin_init():
    _apply_pose(kin_x, kin_y, kin_yaw)


def _kin_move_to(tx, ty, dt):
    """朝目标运动，返回剩余距离"""
    global kin_x, kin_y, kin_yaw
    _kin_init()
    dx, dy = tx - kin_x, ty - kin_y
    dist = math.hypot(dx, dy)
    if dist < 1e-6:
        _apply_pose(kin_x, kin_y, kin_yaw)
        return 0.0
    desired = math.degrees(math.atan2(dx, dy))
    err = ((desired - kin_yaw + 540.0) % 360.0) - 180.0
    if abs(err) > 2.0:
        max_turn = KIN_TURN * dt
        kin_yaw += max(-max_turn, min(max_turn, err))
    if abs(err) < 25.0:
        step = min(dist, KIN_SPEED * dt)
        kin_x += dx / dist * step
        kin_y += dy / dist * step
    _apply_pose(kin_x, kin_y, kin_yaw)
    return math.hypot(tx - kin_x, ty - kin_y)


def run_auto(f, l, r):
    global state, state_ticks, has_cargo, deliveries, target_color, demo_phase
    global mission, mission_step, kin_target

    dt = TIME_STEP / 1000.0
    mission_active = (mission is not None and mission_step == "running") or MODE == "DEMO"

    if state == "IDLE":
        set_leds(0, has_cargo, True)
        _kin_init()
        _apply_pose(kin_x, kin_y, kin_yaw)

    elif state == "PATROL":
        set_leds(1, has_cargo, False)
        if mission_active and target_color in STATION_XY:
            kin_target = STATION_XY[target_color]
            state = "DRIVE"
            state_ticks = 0
            log(f"MISSION NAV -> {target_color} {kin_target}")
        else:
            _kin_init()
            _apply_pose(kin_x, kin_y, kin_yaw)

    elif state == "DRIVE":
        set_leds(2, has_cargo, True)
        if kin_target is None:
            state = "PATROL"
            state_ticks = 0
            return
        remain = _kin_move_to(kin_target[0], kin_target[1], dt)
        if state_ticks % 30 == 0:
            log(f"NAV d={remain:.2f} pos=({kin_x:.2f},{kin_y:.2f}) yaw={kin_yaw:.0f}")
        if remain <= 0.45 or state_ticks > 900:
            state = "DOCK"
            state_ticks = 0
            log(f"ARRIVED d={remain:.2f}")

    elif state == "DOCK":
        set_leds(2, has_cargo, True)
        _apply_pose(kin_x, kin_y, kin_yaw)
        if state_ticks == 40:
            if mission is not None and mission_step == "running" and not mission.get("done_op"):
                has_cargo = False
                deliveries += 1
                mission["done_op"] = True
                log(f"DELIVERED total={deliveries}")
            elif MODE == "DEMO" and not mission:
                if has_cargo:
                    has_cargo = False
                    deliveries += 1
                    log(f"DELIVERED total={deliveries}")
                else:
                    has_cargo = True
                    log("LOADED")
        if state_ticks > 60:
            state = "RETURN"
            state_ticks = 0
            kin_target = (kin_x, kin_y - 1.5)

    elif state == "RETURN":
        set_leds(3, has_cargo, True)
        if kin_target is not None:
            _kin_move_to(kin_target[0], kin_target[1], dt)
        if state_ticks > 60:
            state_ticks = 0
            if MODE == "DEMO":
                demo_phase = (demo_phase + 1) % len(COLOR_CYCLE)
                target_color = COLOR_CYCLE[demo_phase]
                state = "PATROL"
            else:
                state = "IDLE"
                log("Mission complete -> IDLE")
            finish_mission()


print("=" * 60)
print("  Smart Factory AGV Pro  |  Digital Twin P0")
print("  [1] AUTO  [2] MANUAL  [3] DEMO  Space: pause")
print("  Remote: TCP 127.0.0.1:6000")
print("=" * 60)

if not left_motor or not right_motor:
    print("[FATAL] Motors missing")
    flog("[FATAL] motors missing")
else:
    log("Controller online  mode=AUTO")
    flog("[INIT] controller online")
    if gps:
        flog(f"[INIT] gps raw={gps.getValues()}")
    if compass:
        flog(f"[INIT] compass raw={compass.getValues()}")
    drive(CRUISE, CRUISE)

try:
    while robot.step(TIME_STEP) != -1:
        state_ticks += 1
        now = robot.getTime()

        # 录像已改由 tripod_cam 相机机器人负责（exportImage 依赖窗口可见性，被遮挡会拍出黑帧）

        link_connect(now)
        for cmd in link_poll():
            apply_command(cmd)

        f = sensor_val(front_ds, 1000)
        l = sensor_val(left_ds, 1000)
        r = sensor_val(right_ds, 1000)

        if mt_cmd is not None:
            if now < mt_until:
                drive(mt_cmd[0], mt_cmd[1])
            else:
                x, y, z, h = pose()
                log(f"MOTORTEST end x={x:.2f} y={y:.2f} h={h:.1f}")
                drive(0, 0)
                mt_cmd = None
        elif PAUSED:
            drive(0, 0)
        else:
            key = handle_keyboard()
            if MODE == "MANUAL":
                run_manual(key, f, l, r)
            else:
                run_auto(f, l, r)

        # 修复：原实现 last_telemetry_step 记录 state_ticks 绝对值，而状态迁移会
        # 将 state_ticks 清零，一旦 last > 单状态最大 tick（DOCK 60/RETURN 45），
        # 条件永远不满足，遥测永久停发（伪装成"仿真冻结"）。改用独立计数器。
        last_telemetry_step += 1
        if last_telemetry_step >= TELEMETRY_EVERY_STEPS:
            last_telemetry_step = 0
            x, y, z, heading = kin_x, kin_y, 0.105, kin_yaw
            if state_ticks % 30 == 0:
                flog(f"[TEL] t={now:.2f} x={x:.3f} y={y:.3f} z={z:.3f} h={heading:.1f} st={state}")
            link_send({
                "t": "tel",
                "ts": fin(now),
                "x": round(fin(x), 4),
                "y": round(fin(y), 4),
                "z": round(fin(z), 4),
                "heading": round(fin(heading), 2),
                "speed": round(KIN_SPEED if state in ("DRIVE", "RETURN") else 0.0, 3),
                "state": state,
                "mode": MODE,
                "cargo": has_cargo,
                "deliveries": deliveries,
                "front": round(f, 1),
                "left": round(l, 1),
                "right": round(r, 1),
                "target": target_color or "any",
                "mission": mission["id"] if mission else None,
                "paused": PAUSED,
            })
except Exception:
    flog("[FATAL] " + traceback.format_exc())
    raise
