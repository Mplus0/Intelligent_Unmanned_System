# SkyMind | 无人机多模态交互仿真

统一 Web 控制台支持手势直控、鼠标与隔空画轨、中文语音、三维航线和 MCP 独立授权，接入开源室内仓库 Gazebo Harmonic 场景与课程已编译的 SUPER 平滑轨迹规划器。参见[启动手册](QUICKSTART.md)。

智能无人系统课程期末项目。支持手势、空中绘画与 MCP 自然语言任务；支持 `--backend gazebo_super`（仓库 Gazebo + SUPER 规划器）、`--backend gazebo`（独立仓库运动学仿真）和 `--backend mock`（本地快速验证）。仅用于仿真，不接入真实无人机或飞控。

- [Ubuntu 启动手册](QUICKSTART.md)
- [MCP 说明](MCP_README.md)
- [答辩操作卡](答辩操作卡.md)

## 验收范围

仓库 SDF（内置离线 AWS RoboMaker 货架与托盘车网格 + SUPER `yunque-M` 外观）与 SUPER 桥接逻辑已通过本地单元测试与静态校验。Ubuntu 24.04 原生 Gazebo + `super` 容器 `fsm_node` + 实时摄像头端到端联调需在 Ubuntu 本机按 [QUICKSTART.md](QUICKSTART.md) 实飞验收。当前为运动学跟踪仿真，不模拟旋翼动力学或 PX4。

源码、依赖声明、模型素材和回归测试保留；本地 Python 环境、下载权重、录像、日志与验收产物不提交。模型权重由安装脚本按需下载。
