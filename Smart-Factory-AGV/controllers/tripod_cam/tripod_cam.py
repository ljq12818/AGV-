"""三脚架相机：离屏渲染拍工厂全景，窗口被遮挡也不影响。

t=3s 开始抓帧，60s 后停止（每 3 tick 一帧 ≈ 10fps），
帧序列由 Webots 自带 ffmpeg 合成 1280x720 MP4。
"""

from controller import Supervisor
import traceback

FRAME_DIR = "/tmp/agv_frames"
START_AT = 3.0
SECONDS = 60.0
EVERY_N_TICKS = 3

robot = Supervisor()
TIME_STEP = int(robot.getBasicTimeStep())
cam = robot.getDevice("tripod_cam")
cam.enable(TIME_STEP)

frame_n = 0
save_i = 0
started = False
t0 = 0.0
dead = False


def flog(msg):
    try:
        import time
        with open("/tmp/agv_ctrl.log", "a", encoding="utf-8") as f:
            f.write(f"{time.time():.3f} [CAM] {msg}\n")
    except Exception:
        pass


flog(f"tripod online ts={TIME_STEP}")
try:
    self_obj = robot.getSelf()
    p = self_obj.getPosition()
    o = self_obj.getOrientation()
    flog(f"pose pos=({p[0]:.2f},{p[1]:.2f},{p[2]:.2f})")
    flog(f"orient rows: ({o[0]:.2f},{o[1]:.2f},{o[2]:.2f}) / ({o[3]:.2f},{o[4]:.2f},{o[5]:.2f}) / ({o[6]:.2f},{o[7]:.2f},{o[8]:.2f})")
    flog(f"cam {cam.getWidth()}x{cam.getHeight()} fov={cam.getFov():.2f} near={cam.getNear():.2f} far={cam.getFar():.1f}")
except Exception:
    flog("probe fail " + traceback.format_exc())

try:
    while robot.step(TIME_STEP) != -1:
        now = robot.getTime()
        if not started and now >= START_AT:
            import os
            os.makedirs(FRAME_DIR, exist_ok=True)
            for fn in os.listdir(FRAME_DIR):
                os.remove(os.path.join(FRAME_DIR, fn))
            started = True
            t0 = now
            frame_n = 0
            flog("capture started")
        elif started and now - t0 < SECONDS:
            if frame_n % EVERY_N_TICKS == 0:
                if cam.saveImage(f"{FRAME_DIR}/f_{save_i:05d}.jpg", 90) < 0:
                    flog(f"saveImage failed at {save_i}")
                    dead = True
                save_i += 1
            frame_n += 1
        elif started and now - t0 >= SECONDS:
            flog(f"capture done frames={save_i}")
            started = False
            if dead:
                break
except Exception:
    flog("FATAL " + traceback.format_exc())
    raise
