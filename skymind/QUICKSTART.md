# SkyMind | Ubuntu 24.04 启动手册

仅用于本课程的独立仿真；不连接真实无人机或硬件。Ubuntu 原生 Gazebo GUI 未实测，Mac Docker Gazebo 后端已实测。推荐把仓库克隆到英文路径。

## 1. 检出项目并准备依赖

```bash
git clone https://github.com/Mplus0/Intelligent_Unmanned_System.git
cd Intelligent_Unmanned_System/skymind
sudo apt update
sudo apt install -y python3-venv curl libgl1
bash setup.sh
# 使用 MCP 时另装
bash setup_mcp.sh
```

Gazebo Harmonic 使用与 Ubuntu 24.04 对应的 OSRF 官方软件仓库。按 [Gazebo 官方安装说明](https://gazebosim.org/docs/harmonic/install_ubuntu/) 配好 apt 源后安装：

```bash
sudo apt install -y gz-harmonic libgz-physics7-dartsim python3-gz-transport13 python3-gz-msgs10 python3-protobuf
```

安装脚本首次会下载 MediaPipe 手势识别模型。旧的本机虚拟环境、GGUF 权重、录像和日志不在 Git 中。

## 2. Gazebo 原生窗口（终端 A）

```bash
cd Intelligent_Unmanned_System/skymind
python3 -m gazebo.trainer > /tmp/skymind-trainer.sdf
gz sim -r /tmp/skymind-trainer.sdf
```

外观采用 SUPER 的 yunque-M 模型及原始纹理，碰撞体与底层运动学保持原样。若默认 DART 引擎没有加载，请检查已安装的 DARTSim 插件，使用实际版本化库路径作为 Gazebo 的 --physics-engine 参数。注意 Gazebo 自己的场景窗口与 OpenCV/只读轨迹监控器不同。

## 3. 选择演示入口（终端 B，勿同时开启多个）

```bash
cd Intelligent_Unmanned_System/skymind
.venv/bin/python app.py --backend gazebo
# 没有摄像头时（键盘/鼠标）
.venv/bin/python app.py --backend gazebo --keyboard
# 贪吃蛇（手势 / WASD）
.venv/bin/python snake_app.py --backend gazebo
.venv/bin/python snake_app.py --backend gazebo --keyboard
```

具体操作见 [答辩操作卡](答辩操作卡.md)。没有 Gazebo 时可选择 app.py --backend kinematic 或 snake_app.py --backend mock；务必说明它们是运动学 mock。

## 4. MCP / Qwen 本地模型（可选）

安装 llama.cpp 的 llama-server（[官方发行包](https://github.com/ggml-org/llama.cpp/releases)）。首次联网下载约 2.5 GB 权重：

```bash
# 终端 C（在 skymind/ 下）
bash setup_local_llm.sh
# 终端 B（退出其他控制客户端后）
export SKYMIND_LLM_BASE_URL=http://127.0.0.1:8080/v1
export SKYMIND_LLM_MODEL=skymind-local
export SKYMIND_LLM_TIMEOUT=300
.venv-mcp/bin/python mission_host.py --backend gazebo --llm --visual
```

没有模型时可运行 .venv-mcp/bin/python mission_host.py --backend gazebo；这是离线模板，不是 LLM。如需摄像头确认可追加 --camera 0。任务提交和本地执行确认分离。详情见 [MCP 说明](MCP_README.md)。

## 5. Docker 备选

`gazebo/Dockerfile` 保留独立 Ubuntu 24.04 Gazebo 后端配置；Docker headless 模式只有轨迹监控窗口，不是 Gazebo 原生 GUI。原生 Ubuntu 演示推荐按第 2 节运行。

## 6. 回归测试

```bash
.venv-mcp/bin/python -m unittest discover -v
```

此前 Mac 59 项回归通过；实际 Gazebo、Qwen + MCP 及手势样图验收已完成。新外观 SDF 静态校验通过，Ubuntu 原生窗口与现场相机需本人实测。
