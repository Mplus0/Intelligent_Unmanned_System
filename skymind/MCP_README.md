# SkyMind | MCP 自然语言仿真任务

仅用于仿真；不连接真机、PX4 或任意 ROS 指令。需要 Python 3.10+、MCP Python SDK 1.x（本项目原有相机依赖另行安装）。

```bash
bash setup_mcp.sh
.venv-mcp/bin/python mission_host.py --backend mock
```

带摄像头手势二次确认：`python mission_host.py --backend mock --camera 0`（须已运行 setup.sh 并授权摄像头）。MCP 选择 fresh_thumb_up 时，键入 /confirm <id> 只会进入手势等待，不会起飞。画面先保持张掌或握拳 150ms，再竖拇指稳定 350ms 后才开始。持续竖拇指、旧动作或识别中断不会自动开始；Q 退出并取消。

默认是明确标注的**离线模板解析**（不是 LLM），输入「起飞，悬停三秒，再降落」，或输入 JSON steps。预览会显示计划、实际世界坐标路径，submit 只进入待确认区。复制实际 mission_id 输入 `/confirm mission_...` 才执行；用 `/status mission_...` 查看基于仿真反馈的进度。可用 `/cancel <id>` 或 `/stop`。运行独立固定示范：`python mission_host.py --demo`（该参数明确确认起飞-悬停-降落测试）。

修改未执行的计划：`/replace plan_... 起飞，悬停五秒，再降落`，旧确认会失效。已执行任务先取消并等待确认。MCP 客户端可接入 `mcp_server.py`，其五个公开工具遵循 `spec/MCP工具定义.json`；确认入口通过 terminal host 的独立本地控制通道，未注册为模型工具。单独运行 server 没有本地确认通道，因此不能执行。

在线模型（自行提供模型及授权的 API 凭据；无需把 key 存入仓库）：

```bash
export SKYMIND_LLM_BASE_URL='https://api.openai.com/v1'
export SKYMIND_LLM_MODEL='<支持工具调用的模型标识>'
export SKYMIND_LLM_API_KEY='<你的密钥>' # 本地兼容服务无密钥时可不设
export SKYMIND_LLM_TIMEOUT=90 # CPU 模型可适当增大
.venv-mcp/bin/python mission_host.py --llm --visual
```

使用 MCP SDK 自动发现的原始 JSON Schema 转为 OpenAI-compatible function tools；模型决定语义动作及参数，收到实际 MCP 执行结果。轻量模型提前停止时，用户明确要求“提交”才由 Host 将已校验的预览提交到等待区，日志标 HOST MCP；不授权执行，也可手动 /submit plan_id。长轨迹在模型上下文中仅保留采样数及端点，面板和日志仍保留完整轨迹。无需自动执行权限；用户本地 /confirm。不同供应商工具 schema 支持有差异。可选 `--visual` 面板同时显示原始画作、冻结后的计划路径、实际里程计轨迹；终端保留 MCP 调用日志和确认。使用本地兼容模型无需 API key，详见 QUICKSTART。未提供 API 凭据时不向网络发请求，远程 API 供应商未做实测；本地 Qwen 在 Mac Docker Gazebo 中已完成闭环验收。

Gazebo 使用 QUICKSTART 中的 trainer 启动步骤，再 `python mission_host.py --backend gazebo --backend-python /usr/bin/python3`。Mock 与 Gazebo 使用同一任务执行器；不得同时开启其他客户端控制同一 Gazebo 仿真。

- `--drawing path.json` 导入本地像素点数组（或 {"points": [...] }）；默认自动读取 drawings/latest.json，支持 drawing_id；示例画作 demo_arrow 和 demo_L 明确标注为预定义。
- 独立贪吃蛇任务在悬停时提交确认，返回实际启动后可用 `/turn w/a/s/d`；GUI 可使用独立 snake_app.py，不要同时控制同一实例。工具 get_context 返回已完成的 trace mission ID，可作为 snake 的 trail_id；后端尝试栅格化实际路径作为初始蛇身，无法形成合法蛇身则明确使用默认蛇身。
- fresh_thumb_up 由 `--camera 0` 启用（需要本地识别器）；不启动摄像头的终端仅提供 operator。手势去抖与确认状态机已用合成标签测试，实际摄像头需现场测试。
- 已实测 Mac Docker Gazebo 运动学后端；未实测 Ubuntu 原生 GUI、HITL 或真机。

自动测试：`python -m unittest test_mission`；`python test_mcp_integration.py`；`python test_llm_integration.py`（仅 localhost HTTP fixture，验证真实 MCP 工具映射与请求响应格式，不代表真实大模型理解能力）。
