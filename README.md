# 智能无人系统课程项目

本仓库汇总智能无人系统课程实验资料与代码，包括 FAST_LIO 雷达惯性里程计、SUPER 自主导航与仿真，以及独立的 RDK X5 板端相机工作空间。ROS 2 Humble Docker 镜像已成功构建，SUPER 与 FAST_LIO 均已在容器内编译通过；仿真与雷达运行待实际使用时验证。

## 仓库结构

```text
Intelligent_Unmanned_System/
├── README.md
├── .gitignore
├── FAST_LIO/                  # ROS 2 雷达惯性里程计源码
├── SUPER/                     # 自主导航、轨迹规划与无人机仿真源码
├── docker/                    # ROS 2 Humble 实验环境配置
│   ├── Dockerfile
│   ├── compose.yaml
│   ├── enter.sh
│   └── README.md
├── exp/
│   ├── exp1/
│   ├── exp2/
│   ├── exp8/
│   ├── exp9/
│   ├── exp10/
│   ├── exp11/
│   ├── exp12/
│   ├── exp13/                 # FAST-LIO2 数据适配、回放建图与一键验收
│   ├── exp14/                 # 真实地图后处理、闭环导航与分辨率 A/B 验收
│   └── tools/                 # SUPER 日志分析工具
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
| [exp/exp10](exp/exp10/) | 本次实验：仿真环境构建、自主导航基础验证及 SUPER 编译修复记录；源码见 `SUPER/`、`FAST_LIO/` |
| [exp/exp11](exp/exp11/README.md) | 双轨迹安全机制 A/B 对照、日志归档与飞行数据分析 |
| [exp/exp12](exp/exp12/README.md) | 高速及密集场景自动航点评测与三次实验综合报告 |
| [exp/exp13](exp/exp13/README.md) | Livox 数据转换、FAST-LIO2 定位建图、PCD 导出与一键验收 |
| [exp/exp14](exp/exp14/README.md) | 真实地图裁剪降采样、SUPER 闭环导航、ROG-Map 分辨率对照与一键验收 |

## 本次实验源码与 Docker 环境

| 目录 | 用途与当前状态 |
| --- | --- |
| [FAST_LIO](FAST_LIO/README.md) | 当前为 ROS 2 分支，提供 LiDAR 与 IMU 融合定位、点云建图；依赖 `livox_ros_driver2` 和 `include/ikd-Tree` 子模块 |
| [SUPER](SUPER/README.md) | 包含 `super_planner`、`rog_map`、`mission_planner` 和 `mars_uav_sim`；当前包配置已选择 ROS 2，并保留本地编译修复 |
| [docker](docker/README.md) | 基于 Ubuntu 22.04 / ROS 2 Humble 的 SUPER 环境，提供 Compose 服务和 X11 图形界面入口 |

在仓库根目录构建镜像并进入图形实验环境：

```bash
docker compose -f docker/compose.yaml build
bash docker/enter.sh
```

`enter.sh` 需要 Ubuntu 本机桌面会话、X11 授权及 `xauth`。两份源码分别挂载到容器内 `/workspace/SUPER` 和 `/workspace/FAST_LIO`，构建产物保存在宿主机对应目录下。镜像包含 Livox-SDK2 与 `livox_ros_driver2`，FAST_LIO 编译前需加载 `/opt/livox_ws/install/setup.bash`。容器内构建和仿真命令、无图形模式及当前限制见 [Docker 环境说明](docker/README.md)。

### 源码版本管理

`FAST_LIO/` 与 `SUPER/` 以普通源码目录纳入课程仓库，包含本次实验的 ROS 2 编译修复；FAST_LIO 的 `include/ikd-Tree` 也随源码保存。克隆本课程仓库即可取得完整源码，无需额外初始化子模块。各项目原有许可证与说明保留。

导入来源：FAST_LIO 为 `https://github.com/hku-mars/FAST_LIO` 的 ROS2 分支，基于提交 `a4743b095409588842a5b30ddfa27e29d2f99164`；SUPER 为 `https://github.com/hku-mars/SUPER`，基于提交 `2ad3419c127a617c6d7df6925e81a14175a9c096`；ikd-Tree 基于提交 `e2e3f4e9d3b95a9e66b1ba83dc98d4a05ed8a3c4`。本次导入时原嵌套仓库 Git 元数据已在本机仓库外备份。

### 生成文件管理

`.gitignore` 排除构建产物、运行日志、rosbag、FAST_LIO 生成点云以及本机 Docker 配置。实验二已有结果、SUPER 仿真地图和日志分析脚本保留；Dockerfile、Compose 配置和脚本应纳入版本管理。本机变量可写入 `docker/.env`，授权文件由入口脚本临时生成并自动清理。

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
