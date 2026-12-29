# SkyMind | 无人机多模态交互仿真

统一 Web 控制台支持手势直控、鼠标与隔空画轨、中文语音、三维航线和 MCP 独立授权。参见[两终端启动说明](QUICKSTART.md)。

智能无人系统课程期末项目。支持手势、空中绘画与 MCP 自然语言任务；独立 Gazebo Harmonic 运动学仿真，支持无 Gazebo 的本地 mock。仅用于仿真，不接入真实无人机或飞控。

- [Ubuntu 启动手册](QUICKSTART.md)
- [MCP 说明](MCP_README.md)
- [答辩操作卡](答辩操作卡.md)

## 验收范围

已在 Mac Docker 中验证 Gazebo 后端、手势样图回放、绘画以及真实本地 Qwen + MCP 闭环。SUPER 的 yunque-M 外观网格和纹理已接入，SDF 静态校验通过。Ubuntu 24.04 已验证原生 Gazebo 窗口和摄像头接入。当前为运动学模型，不模拟旋翼动力学或 PX4。

源码、依赖声明、模型素材和回归测试保留；本地 Python 环境、下载权重、录像、日志与验收产物不提交。模型权重由安装脚本按需下载。
