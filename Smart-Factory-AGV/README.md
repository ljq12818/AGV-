# Smart Factory AGV — 智能工厂物流机器人数字孪生系统

> Webots 仿真 · FastAPI 后端 · Three.js 前端 · 四层架构数字孪生

![Python](https://img.shields.io/badge/python-3.10+-blue.svg)
![FastAPI](https://img.shields.io/badge/FastAPI-0.110+-green.svg)
![Webots](https://img.shields.io/badge/Webots-R2025b-yellow.svg)
![License](https://img.shields.io/badge/license-MIT-orange.svg)

## 🎯 项目简介

一个完整的 **AGV（自动导引车）数字孪生演示系统**。在 Webots 物理仿真器里构建了一个工业风工厂场景，运行一台 WALL-E 风格的物流小车，通过 **TCP + WebSocket + Modbus TCP** 三种协议与后端和前端实时双向通信，实现"仿真世界的每一个移动，同步反映在监控大屏上"。

核心演示能力：

- ✅ 仿真端自主导航、避障、视觉识别（绿/蓝/橙三色工位）
- ✅ 后端实时遥测采集（10 Hz）+ SQLite 存储 + Modbus TCP 从站
- ✅ 前端 Three.js 3D 可视化大屏 + 实时指令下发 + AI 语音控制
- ✅ AI Agent 自然语言 → PLC ST 程序 / AGV 任务脚本生成

## 🏗️ 架构概览

```
┌─────────────────────────────────────────────────────────────────┐
│                        前端 监控大屏                              │
│  Three.js 3D 孪生视图  ·  遥测面板  ·  指令下发  ·  AI 对话      │
│                           │ WebSocket                             │
├───────────────────────────┼─────────────────────────────────────┤
│                           ▼                                       │
│                    FastAPI 后端                                   │
│  ┌──────────┬───────────┬──────────┬──────────┐                  │
│  │ API 路由  │ AGV 链路   │ Modbus   │ 遥测存储  │   AI Agent     │
│  │ REST/WS  │ TCP 6000   │ TCP 1502 │ SQLite   │  程序生成/问答  │
│  └────┬─────┴─────┬─────┴──────────┴──────────┘                  │
│       │           │                                               │
└───────┼───────────┼──────────────────────────────────────────────┘
        │ TCP 6000  │ Modbus TCP
        ▼           ▼
┌──────────────────────────────────────────────────────────────────┐
│              Webots 仿真世界                                      │
│                                                                  │
│   感知层 ← 决策层 ← 执行层 → 交互层                                │
│   摄像头    状态机     双轮驱动    TCP 遥测                       │
│   GPS      运动学     避障逻辑    指令接收                        │
│   罗盘     视觉识别    LED 状态灯                                │
│   距离传感器                                                     │
│                                                                  │
│   🟢 GREEN 工位 (-4.5, 3.6)                                      │
│   🔵 BLUE  工位 ( 4.2, 3.6)                                      │
│   🟠 ORANGE 工位 ( 0.0, -3.8)                                    │
│                                                                  │
└──────────────────────────────────────────────────────────────────┘
```

四层架构详解见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

## 📁 目录结构

```
Smart-Factory-AGV/
├── backend/                      # FastAPI 后端（完整后端逻辑）
│   ├── main.py                   #    入口：启动 AGV 链路/Modbus/采集/WS
│   ├── config.py                 #    端口/路径/工位坐标等全局配置
│   ├── state.py                  #    实时状态单例
│   ├── api/
│   │   └── routes.py             #    REST + WebSocket API 路由
│   ├── comm/
│   │   ├── agv_link.py           #    AGV ↔ 后端 TCP 链路核心
│   │   ├── modbus_server.py      #    Modbus TCP 从站（寄存器映射）
│   │   └── device_manager.py     #    设备管理
│   ├── monitor/
│   │   ├── collector.py          #    遥测采集循环
│   │   ├── storage.py            #    SQLite 存储
│   │   └── diagnostics.py        #    诊断
│   └── agent/
│       ├── program_generator.py  #    AI 自然语言 → ST/AGV 脚本
│       └── qa.py                 #    AI 知识问答
├── controllers/
│   ├── smart_factory_agv/
│   │   └── smart_factory_agv.py  #    Webots Supervisor 控制器（核心）
│   └── tripod_cam/
│       └── tripod_cam.py         #    录像辅助相机控制器
├── frontend/
│   └── index.html                #    监控大屏（Three.js + WebSocket）
├── worlds/
│   └── smart_factory.wbt         #    Webots 世界文件（工业工厂场景）
├── docs/
│   ├── ARCHITECTURE.md           #    架构深度解读
│   └── screenshots/              #    截图与四层架构图
├── start_all.sh                  #    一键启动脚本（macOS）
├── start_walle.sh                #    仅启动 Webots
├── requirements.txt              #    Python 依赖
├── .gitignore
├── LICENSE
└── README.md
```

## 🚀 快速开始

### 环境要求

| 依赖 | 版本 | 说明 |
|------|------|------|
| **Python** | ≥ 3.10 | 后端运行时 |
| **Webots** | R2025b（推荐） | 物理仿真器，[官网下载](https://cyberbotics.com) |
| **操作系统** | macOS / Linux | `start_all.sh` 用了 `open -a` |

### 一键启动（macOS）

```bash
git clone https://github.com/your-name/Smart-Factory-AGV.git
cd Smart-Factory-AGV

# 安装后端依赖
pip install -r requirements.txt

# 一键启动：后端(8080) + Webots + 自动打开监控页
bash start_all.sh
```

启动成功后：
- 监控大屏：**http://localhost:8080/**
- Webots 自动加载 `worlds/smart_factory.wbt` 并启动控制器
- 后端自动在 TCP 6000 端口等待 AGV 控制器连接

### 分步启动

```bash
# 1. 仅启动后端
pip install -r requirements.txt
python3 -m uvicorn backend.main:app --host 0.0.0.0 --port 8080

# 2. 打开 Webots，File → Open → worlds/smart_factory.wbt
# 3. 在 Webots 中，选择控制器 smart_factory_agv，点击 Run

# 4. 浏览器打开 http://localhost:8080/
```

### 控制器快捷键

| 按键 | 功能 |
|------|------|
| `1` | 切换 **AUTO** 自动模式 |
| `2` | 切换 **MANUAL** 手动模式（WASD 驾驶） |
| `3` | 切换 **DEMO** 演示模式（自动循环三工位） |
| `G` / `B` / `O` | 锁定目标颜色：绿 / 蓝 / 橙 |
| `A` | 不挑颜色 |
| `C` | 手动切换载货状态 |
| `Space` | 暂停/继续 |

## 📡 API 接口一览

### REST API

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/state` | 获取 AGV 当前状态（位置/状态/载货...） |
| POST | `/api/cmd` | 下发指令（mode/mission/pause/resume/estop/cargo） |
| POST | `/api/ai/generate` | AI 生成 ST 程序或 AGV 任务脚本 |
| POST | `/api/ai/qa` | AI 知识问答 |
| GET | `/api/samples` | 遥测采样数据（分页） |
| GET | `/api/export.csv` | 导出遥测为 CSV |

### WebSocket

| 端点 | 说明 |
|------|------|
| `/ws` | 实时遥测推送（10 Hz）+ 双向指令通道 |

遥测消息格式（JSON，每行一条）：

```json
{
  "t": "tel",
  "ts": 42.156,
  "x": -1.423,
  "y": 0.356,
  "heading": 12.5,
  "speed": 1.6,
  "state": "DRIVE",
  "mode": "AUTO",
  "cargo": false,
  "deliveries": 0,
  "target": "green"
}
```

### Modbus TCP（端口 1502）

| 寄存器 | 含义 |
|--------|------|
| 保持寄存器 0-9 | AGV 状态映射（x, y, heading, state, cargo...） |
| 保持寄存器 100-102 | 控制字（任务指令 / 暂停继续 / 急停复位） |

## 🎨 仿真场景

工厂尺寸 16 m × 12 m，包含：
- 混凝土地面 + 黄色安全标线
- 四面工业风围墙 + 天花板横梁
- 左右两套木质货架 + 后方传送带平台
- **3 个彩色发光工位**（green / blue / orange）
- 散射式工业照明 + 投影阴影

## 🔧 核心控制器原理

Webots 控制器采用 **Supervisor API**，直接操控机器人的物理姿态（绕过电机动力学，保证导航精准）：

```
状态机：IDLE → PATROL → DRIVE → DOCK → RETURN → IDLE
```

- **运动学导航**：逐帧计算朝向误差 → 小角度转向 → 前行，支持原地旋转
- **视觉识别**：逐像素扫描摄像头画面，按 RGB 阈值分类目标颜色
- **反应式避障**：前/左/右三路距离传感器 → 原地转或减速侧偏绕行
- **双通信通道**：TCP 6000（JSON 遥测）+ Modbus 1502（工业协议兼容）

## 📸 截图

四层架构图（更多见 [docs/screenshots/](docs/screenshots/)）：

| 感知层 | 决策层 |
|--------|--------|
| ![感知层](docs/screenshots/01_感知层.jpg) | ![决策层](docs/screenshots/02_决策层.jpg) |
| 执行层 | 交互层 |
| ![执行层](docs/screenshots/03_执行层.jpg) | ![交互层](docs/screenshots/04_交互层.jpg) |

## 🤝 贡献

欢迎 Issue / PR！路线图：
- [ ] 多车协同调度
- [ ] SLAM 建图导航（替代预设坐标）
- [ ] 真实 PLC 对接（Siemens S7 / Mitsubishi）
- [ ] 更丰富的 AI 指令集

## 📄 License

MIT License — 自由使用、修改、分发，需保留版权声明。
