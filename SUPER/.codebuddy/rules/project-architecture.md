# SUPER 项目架构规则

## 项目概述

SUPER 是香港大学 MaRS Lab 的高性能无人机导航系统，包含四大模块。

## 模块划分

### 1. super_planner — 核心规划器
- **路径**: `super_planner/`
- **职责**: FSM 状态机、A* 路径搜索、CIRI 安全走廊、MINCO 轨迹优化
- **关键类**: `Fsm`, `SuperPlanner`, `AStar`, `CIRI`, `ExpTrajOptimizer`, `BackupTrajOptimizer`
- **依赖**: `rog_map`, `Eigen3`, `PCL`, `yaml-cpp`

### 2. rog_map — 建图模块
- **路径**: `rog_map/`
- **职责**: 概率占据网格地图、ESDF 距离场、碰撞检测
- **关键类**: `ROGMap`, `ProbMap`, `SlidingMap`
- **依赖**: `Eigen3`, `PCL`, `yaml-cpp`

### 3. mission_planner — 任务规划
- **路径**: `mission_planner/`
- **职责**: 航点任务、点击任务、高层决策
- **依赖**: `roscpp`, `quadrotor_msgs`

### 4. mars_uav_sim — 仿真环境
- **路径**: `mars_uav_sim/`
- **子模块**: `perfect_drone_sim/`, `marsim_render/`, `mars_quadrotor_msgs/`
- **依赖**: `GLFW`, `GLEW`, `ncurses`

## 数据流

```
目标点 → FSM 状态机 → A* 路径搜索 → CIRI 安全走廊 → MINCO 轨迹优化 → 控制指令
                                      ↑
                                 ROG-Map 地图
```

## 目录结构模板

```
package/
├── include/
│   └── package_name/
│       └── sub_module/
│           ├── class.h          # 核心类声明
│           └── config.hpp       # 配置类
├── src/
│   └── sub_module/
│       └── class.cpp           # 实现
├── Apps/                        # 可执行入口
├── config/                      # YAML 配置
├── launch/                      # ROS launch 文件
├── ros/                         # ROS 版本构建模板
├── CMakeLists.txt
└── package.xml
```

## 关键依赖

- **Eigen3**: 线性代数
- **PCL**: 点云处理
- **yaml-cpp**: 配置解析
- **{fmt}**: 格式化输出（header-only 模式）
- **cereal**: 二进制序列化（内置）
- **backward-cpp**: 调用栈追踪（内置）

## 修改约束

- 不要修改 `ros/` 目录下的模板文件，除非需要变更构建依赖
- 不要删除 `.githooks/` 目录下的 Git hooks
- `scripts/select_ros_version.sh` 是构建前置脚本，不可删除
- 第三方库（`cereal/`, `fmt/`, `glm/`, `backward-cpp/`）保持内置版本不变
