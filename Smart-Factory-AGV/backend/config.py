"""全局配置（P0）。"""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "data"
FRONTEND_DIR = BASE_DIR / "frontend"
DB_PATH = DATA_DIR / "telemetry.db"

# 服务端口
API_HOST = "0.0.0.0"
API_PORT = 8080
AGV_HOST = "0.0.0.0"
AGV_PORT = 6000          # AGV 控制器 TCP 遥测/任务通道
MODBUS_HOST = "0.0.0.0"
MODBUS_PORT = 1502       # 标准 502 需要 root，本地演示用 1502

# 工位坐标（与 smart_factory.wbt 一致）
STATIONS = {
    "green": (-4.5, 3.6),
    "blue": (4.2, 3.6),
    "orange": (0.0, -3.8),
}
STATION_RADIUS_M = 1.3
