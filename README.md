# 智能无人系统课程项目

本仓库汇总课程实验资料与代码，板端相机功能位于独立的 RDK X5 ROS 2 工作空间中。

## 仓库结构

```text
Intelligent_Unmanned_System/
├── README.md
├── .gitignore
├── exp/
│   ├── exp1/
│   ├── exp2/
│   ├── exp8/
│   ├── exp9/
│   └── exp10/
└── rdk_x5_ws/
    ├── README.md
    ├── IPCONFIG.md
    ├── src/
    │   └── camera/
    └── verify_camera.py
```

## 课程实验

| 目录 | 内容 |
| --- | --- |
| [exp/exp1](exp/exp1/) | 基于 Python 实现循环队列；[MNIST 队列程序说明](exp/exp1/mnist_queue/README.md) |
| [exp/exp2](exp/exp2/) | PyTorch 神经网络手写数字识别；[运行说明](exp/exp2/README.md) |
| [exp/exp8](exp/exp8/) | ROS 图像传输与视觉巡线实验资料 |
| [exp/exp9](exp/exp9/) | AI 深度学习视觉巡线实验资料 |
| [exp/exp10](exp/exp10/) | 仿真环境构建、自主导航基础验证及 SUPER 编译修复记录 |

## RDK X5 板端工作空间

[rdk_x5_ws/README.md](rdk_x5_ws/README.md) 提供相机包的构建、启动、参数配置、浏览器预览和硬件验证说明；网络与 SSH 配置见 [rdk_x5_ws/IPCONFIG.md](rdk_x5_ws/IPCONFIG.md)。

在开发板上构建与启动：

```bash
cd ~/workspace/Intelligent_Unmanned_System/rdk_x5_ws
source /opt/ros/humble/setup.bash
colcon build --symlink-install
source install/setup.bash
ros2 launch camera camera.launch.py
```

请在 `rdk_x5_ws/` 中执行 ROS 2 构建与验证命令。各实验的依赖和运行方式见对应实验说明。
