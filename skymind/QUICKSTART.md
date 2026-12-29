# SkyMind 本地控制台 · Ubuntu 24.04

控制台只监听本机，采用 **开源室内仓库 Gazebo Harmonic 场景 + 课程已编译 SUPER 规划器 + 统一 Web 控制台（手势、画轨、语音与 MCP 独立授权）**。也保留不依赖 Docker 的独立 `--backend gazebo` 与 `--backend mock` 模式。请先关闭旧版 `app.py` 或 `mission_host.py`，避免抢占相机或仿真控制权。

## 首次准备

已有环境只需补装依赖。新环境先配置 Gazebo Harmonic 和 Python 的 `gz.transport13`、`gz.msgs10` 绑定。使用 ROS Jazzy 的 Gazebo 时先加载 `/opt/ros/jazzy/setup.bash`。纯 mock 不需要 Gazebo。

```bash
cd skymind
bash setup_mcp.sh
# 可选语音输入
.venv-mcp/bin/python -m pip install -r requirements-voice.txt
# 联网预缓存一次，之后网页只从本机读取
.venv-mcp/bin/python -c "from faster_whisper import WhisperModel; WhisperModel('base', device='cpu', compute_type='int8')"
```

本机已下载模型到 `.models/whisper-base`，无需重复下载。缺少依赖、权重或麦克风时可用文字。MediaRecorder 录音发到本机转写，只将文本送给配置的模型。

## 三终端启动（室内仓库 Gazebo + SUPER 规划器 + Web 控制台）

**终端 1 · 启动开源室内仓库 Gazebo Harmonic 场景**

```bash
cd skymind
bash start_warehouse.sh
```

内置离线缓存的 AWS RoboMaker 仓库货架、托盘车、大厅结构、停机坪与 `yunque-M` 无人机模型，中央保留开阔飞行区，无需联网即可启动。

**终端 2 · 启动 SUPER 规划器（复用 `super-humble:lab10` Docker 容器）**

```bash
cd skymind
bash start_super.sh
```

只启动容器内的 `super_planner/fsm_node` 做实时平滑轨迹生成（不修改已编译 SUPER 源码和原配置文件），不启动 RViz 或重型点云仿真。

**终端 3 · 启动统一 Web 控制台**

```bash
cd skymind
source /opt/ros/jazzy/setup.bash
export GZ_PARTITION=skymind_local
.venv-mcp/bin/python web_app.py --backend gazebo_super --llm --camera 0
```

打开 [127.0.0.1:8000](http://127.0.0.1:8000)，确认顶栏显示 `WAREHOUSE · SUPER`、`遥测在线` 与 `SUPER 在线`。

- 不启动 SUPER 容器时，可改用 `--backend gazebo`（仅需终端 1 与终端 3，直接走本地运动学跟踪，同样加载室内仓库场景）。
- 终端 1 与终端 3 的 `GZ_PARTITION` 必须一致（默认 `skymind_local`）。使用独立安装的 Gazebo 时可跳过 ROS 环境加载；使用其他 Python 绑定可传 `--backend-python /path/to/python`。

- 本机 Qwen 服务使用 `http://127.0.0.1:8080/v1`，别名 `skymind-local`。若重启后服务未运行，在终端 2 启动网页前执行 `systemd-run --user --collect --unit=skymind-qwen "$PWD/.tools/start-qwen"`。该脚本和权重仅在本机。其他机器安装 llama.cpp 的 `llama-server` 后可用 `bash setup_local_llm.sh > qwen.log 2>&1 &` 下载、校验并运行。等待 `curl -fsS http://127.0.0.1:8080/health` 返回 ok。
- 可用 `SKYMIND_LLM_BASE_URL`、`SKYMIND_LLM_MODEL`、`SKYMIND_LLM_API_KEY` 和 `SKYMIND_LLM_TIMEOUT` 配置 OpenAI 兼容服务。去掉 `--llm` 使用离线模板，去掉 `--camera 0` 使用鼠标画轨、快捷按钮及网页确认。
- 无任何外设的单终端演示可直接在 skymind 目录运行 `.venv-mcp/bin/python web_app.py --backend mock`。页面标注 MOCK，MCP 仍经真实 stdio 启动。
- Ctrl+C 退出 Web Host 可释放相机和适配器。关闭浏览器标签页不会关闭后端。

## 操作和坐标

按[答辩操作卡](答辩操作卡.md)演示。模型只能预览、提交、查询和撤销任务。网页确认和相机确认均通过独立 operator 通道。手势直控在有活动任务时锁定，急停保持可用。

世界坐标 +X 向右、+Y 向前、+Z 向上，单位米。起飞目标 1.5 m，仓库安全高度范围统一为 0.3–4.2 m（预览与执行一致）。相对移动使用 dx、dy、dz。图形以当前位置为起点，半径 0.5–4 m，可指定圈数和全程高度变化。螺旋带高度变化时按定半径升降，否则在平面展开。在 `--backend gazebo_super` 下，手势指向与 MCP 轨迹航点会抽稀后经 `/goal_pose` 交由 SUPER 实时生成 `/planning/pos_cmd` 平滑轨迹。画作通过 `drawings/latest.json` 供 MCP 即时读取。平均误差为实测三维采样点到最近计划线段的距离均值，单位 cm，不衡量时间延迟。

## 验证

```bash
.venv-mcp/bin/python -m unittest discover -v
.venv-mcp/bin/python test_mcp_integration.py
.venv-mcp/bin/python test_gesture_mcp.py
.venv-mcp/bin/python test_llm_integration.py
```

最后一项使用本机 HTTP 测试服务检查工具协议。真实模型请用网页生成计划，核对步骤与参数后再确认。
