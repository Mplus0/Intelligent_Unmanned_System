# SUPER 项目架构说明文档

## 1. 项目概述

**SUPER (Safety-assured High-speed Navigation for MAVs)** 是香港大学 MaRS 实验室开发的高性能无人机导航系统，发表于 *Science Robotics 2025*。该系统实现了安全保证的高速微型飞行器(MAV)导航，支持 ROS1 和 ROS2 双平台。

### 1.1 核心特性
- **高速导航**: 支持无人机在未知环境中的高速飞行
- **安全保证**: 双层轨迹优化框架（探索轨迹 + 备用轨迹）
- **多平台支持**: 同时支持 ROS1 (Noetic) 和 ROS2 (Foxy)
- **完整仿真**: 集成 MARSIM 仿真环境
- **实时建图**: 基于 ROG-Map 的高效概率占据网格地图

---

## 2. 项目结构

```
SUPER/
├── super_planner/          # 核心规划模块
├── rog_map/               # 高效建图模块
├── mission_planner/       # 任务规划与决策
├── mars_uav_sim/          # 仿真环境
│   ├── perfect_drone_sim/ # 理想无人机仿真
│   ├── marsim_render/     # MARSIM 渲染引擎
│   └── mars_quadrotor_msgs/ # 消息定义
├── misc/                  # 资源文件
├── scripts/               # 工具脚本
└── README.md
```

---

## 3. 核心模块详解

### 3.1 super_planner（核心规划器）

负责无人机的轨迹规划、状态机和决策逻辑。

#### 3.1.1 目录结构
```
super_planner/
├── include/
│   ├── fsm/              # 有限状态机
│   ├── super_core/        # 核心规划逻辑
│   ├── path_search/       # 路径搜索（A*）
│   ├── traj_opt/         # 轨迹优化
│   ├── data_structure/    # 数据结构
│   ├── utils/            # 工具库
│   ├── ros_interface/    # ROS 接口
│   ├── cereal/           # 序列化库
│   └── fmt/              # 格式化库
├── src/                  # 源文件实现
├── Apps/                 # 可执行节点
├── config/               # 配置文件
├── launch/               # 启动文件
└── log/                 # 日志输出
```

#### 3.1.2 核心组件

##### a) FSM（有限状态机）
**文件**: `include/fsm/fsm.h`

状态定义：
- `INIT`: 初始化状态
- `WAIT_GOAL`: 等待目标点
- `YAWING`: 调整偏航角
- `GENERATE_TRAJ`: 生成轨迹
- `FOLLOW_TRAJ`: 跟踪轨迹
- `EMER_STOP`: 紧急停止

主要接口：
```cpp
void callPlanOnce(const Vec3f &goal);  // 执行一次规划
void callReplanOnce();                  // 执行重规划
void updateROGMap(...);                // 更新地图
```

##### b) SuperPlanner（超级规划器）
**文件**: `include/super_core/super_planner.h`

核心规划逻辑，整合路径搜索、 corridor 生成、轨迹优化。

主要方法：
```cpp
RET_CODE PlanFromRest(...);   // 静止状态规划
RET_CODE ReplanOnce(...);     // 重规划（移动中）
void getOneCommandFromTraj(...); // 获取控制指令
```

关键成员：
- `exp_traj_opt_`: 探索轨迹优化器
- `back_traj_opt_`: 备用轨迹优化器
- `astar_ptr_`: A* 路径搜索
- `ciri_`: CIRI 安全走廊生成器
- `map_ptr_`: ROG-Map 地图接口

##### c) A* 路径搜索
**文件**: `include/path_search/astar.h`

特性：
- 支持概率地图和膨胀地图搜索
- 提供逃生路径搜索（escape path search）
- 可配置启发式函数（对角、曼哈顿、欧式）

主要接口：
```cpp
RET_CODE pointToPointPathSearch(...);  // 点对点路径搜索
RET_CODE escapePathSearch(...);        // 逃生路径搜索
```

##### d) CIRI（安全走廊生成）
**文件**: `include/super_core/ciri.h`

基于 FIRI 改进的安全飞行走廊生成算法，使用椭球体膨胀法生成凸优化约束。

核心算法：
```cpp
void findEllipsoid(...);              // 寻找最大内切椭球
RET_CODE comvexDecomposition(...);     // 凸分解
```

##### e) 轨迹优化
**文件**: `include/traj_opt/exp_traj_optimizer_s4.h`, `backup_traj_optimizer_s4.h`

基于 MINCO (Minimum Control) 的轨迹优化：
- **探索轨迹优化**: 生成最优探索轨迹
- **备用轨迹优化**: 生成安全备用轨迹

优化框架：
```cpp
static double costFunctional(...);      // 代价函数
static void constraintsFunctional(...); // 约束函数
```

#### 3.1.3 数据流

```
[目标点输入] → [FSM状态机] → [A*路径搜索] → [CIRI生成走廊]
                                                   ↓
[ROG-Map地图] → [SuperPlanner] → [轨迹优化(MINCO)] → [输出控制指令]
```

---

### 3.2 rog_map（ROG-Map 建图模块）

高效的概率占据网格地图，支持大规模、高分辨率 LiDAR 建图。

#### 3.2.1 目录结构
```
rog_map/
├── include/
│   ├── rog_map/           # 核心地图类
│   ├── rog_map_ros/       # ROS 接口封装
│   ├── super_utils/       # 工具函数
│   └── fmt/               # 格式化库
├── src/                   # 源文件
├── config/                # 配置参数
└── log/                   # 日志
```

#### 3.2.2 核心类

##### a) ROGMap（主地图类）
**文件**: `include/rog_map/rog_map.h`

继承自 `ProbMap`，提供高级地图查询接口。

核心方法：
```cpp
void updateMap(cloud, pose);          // 更新地图
bool isLineFree(start, end);         // 射线碰撞检测
RobotState getRobotState();           // 获取机器人状态
```

##### b) ProbMap（概率地图）
**文件**: `include/rog_map/prob_map.h`

实现基于概率的占据网格地图，包含：
- `InfMap`: 膨胀地图（用于碰撞检测）
- `FreeCntMap`: 自由计数地图
- `ESDFMap`: ESDF 距离场地图

地图更新流程：
```
[点云输入] → [RayCaster 射线投射] → [概率更新] → [膨胀处理] → [ESDF 计算]
```

##### c) 地图查询
- `isOccupied(pos)`: 判断是否被占据
- `isUnknown(pos)`: 判断是否未知
- `isKnownFree(pos)`: 判断是否为已知自由空间
- `isLineFree(a, b)`: 判断线段是否无碰撞

---

### 3.3 mission_planner（任务规划器）

负责高层任务决策，如航点任务、点击任务等。

#### 3.3.1 目录结构
```
mission_planner/
├── Apps/
│   ├── ros1_waypoint_mission.cpp  # ROS1 航点任务
│   └── ros2_waypoint_mission.cpp  # ROS2 航点任务
├── include/                        # 头文件
├── config/                         # 配置
├── data/                           # 数据文件
└── launch/                         # 启动文件
```

#### 3.3.2 启动文件
- `benchmark_high_speed.launch`: 高速导航测试
- `benchmark_dense.launch`: 密集环境敏捷飞行测试
- `click_demo.launch`: 点击目标演示

---

### 3.4 mars_uav_sim（仿真环境）

基于 MARSIM 的无人机仿真环境。

#### 3.4.1 子模块

##### a) perfect_drone_sim（理想无人机仿真）
- 提供理想的无人机动力学仿真
- 支持自定义 .pcd 地图加载
- 配置路径: `perfect_drone_sim/config/`

##### b) marsim_render（渲染引擎）
- 基于 OpenGL 的高性能渲染
- 支持深度图、点云等传感器仿真

##### c) mars_quadrotor_msgs（消息定义）
- 定义无人机相关的 ROS 消息类型
- 包括状态、指令、传感器数据等

---

## 4. 依赖关系

```
super_planner
    ├── rog_map           (地图模块)
    ├── quadrotor_msgs    (消息类型)
    ├── Eigen3            (线性代数)
    ├── PCL               (点云处理)
    └── yaml-cpp          (配置文件)

rog_map
    ├── Eigen3
    ├── PCL
    └── yaml-cpp

mission_planner
    ├── roscpp
    ├── quadrotor_msgs
    └── visualization_msgs

mars_uav_sim
    ├── GLFW              (窗口管理)
    ├── GLEW              (OpenGL扩展)
    └── ncurses           (终端UI)
```

---

## 5. 编译与部署

### 5.1 环境选择脚本

**文件**: `scripts/select_ros_version.sh`

用于切换 ROS1/ROS2 编译配置：

```bash
# 使用 ROS1
bash scripts/select_ros_version.sh ROS1

# 使用 ROS2
bash scripts/select_ros_version.sh ROS2
```

该脚本会自动为每个 package 复制对应的 `CMakeLists.txt` 和 `package.xml`。

### 5.2 编译命令

**ROS1**:
```bash
catkin_make -DBUILD_TYPE=Release
```

**ROS2**:
```bash
colcon build --symlink-install
```

---

## 6. 配置文件说明

### 6.1 super_planner 配置

位于 `super_planner/config/`：

- `static_high_speed.yaml`: 高速导航参数
- `static_dense.yaml`: 密集环境参数
- `click_smooth_ros1.yaml` / `click_smooth_ros2.yaml`: 点击模式参数

主要配置项：
```yaml
robot_radius: 0.5        # 机器人半径
max_vel: 5.0             # 最大速度
max_acc: 10.0            # 最大加速度
backup_traj_en: true     # 是否启用备用轨迹
```

### 6.2 rog_map 配置

位于 `rog_map/config/`：

```yaml
resolution: 0.2          # 地图分辨率
inf_resolution: 0.4      # 膨胀地图分辨率
l_free: 0.4              # 自由概率阈值
l_occ: 0.6               # 占据概率阈值
local_map_size: [50,50,20] # 局部地图大小
```

---

## 7. 核心算法流程

### 7.1 规划主循环

```
┌─────────────────────────────────────────────────────────┐
│                    FSM 主循环                           │
├─────────────────────────────────────────────────────────┤
│  1. 等待目标点 (WAIT_GOAL)                             │
│  2. 调整偏航 (YAWING)                                  │
│  3. 生成轨迹 (GENERATE_TRAJ)                           │
│     ├─ A* 路径搜索                                     │
│     ├─ CIRI 生成安全走廊                                │
│     ├─ MINCO 轨迹优化 (探索轨迹)                        │
│     └─ MINCO 轨迹优化 (备用轨迹)                        │
│  4. 跟踪轨迹 (FOLLOW_TRAJ)                             │
│     └─ 定时重规划                                       │
│  5. 到达目标 / 紧急停止                                 │
└─────────────────────────────────────────────────────────┘
```

### 7.2 双层轨迹优化框架

SUPER 采用 **FASTER** 提出的双层轨迹优化框架：

1. **探索轨迹 (Exploration Trajectory)**:
   - 目标: 快速到达目标点
   - 优化: 时间短、平滑性好
   - 约束: 在安全走廊内

2. **备用轨迹 (Backup Trajectory)**:
   - 目标: 安全停止或撤退
   - 优化: 安全优先
   - 触发: 当探索轨迹优化失败时

---

## 8. 消息流与话题

### 8.1 输入话题
- `/livox/lidar`: LiDAR 点云数据
- `/mavros/imu/data`: IMU 数据
- `/mavros/local_position/pose`: 位姿估计
- `/move_base_simple/goal`: 目标点 (RViz 点击)

### 8.2 输出话题
- `/traj_vis`: 轨迹可视化
- `/cmd/position`: 位置控制指令
- `/planetary_imu`: IMU 数据转发
- `/laser_cloud_surround`: 周围点云

---

## 9. 日志系统

SUPER 内置日志系统，记录每次运行数据：

- `super_planner/log/cmd_logs/`: 控制指令日志
- `super_planner/log/replan_logs/`: 重规划日志

日志分析工具：
```bash
python3 plotCmdLog.py        # 绘制控制指令
```

---

## 10. 扩展与二次开发

### 10.1 添加自定义地图
将 `.pcd` 文件放入 `mars_uav_sim/perfect_drone_sim/pcd/`，并修改对应 YAML 配置中的 `pcd_name` 参数。

### 10.2 自定义规划器
继承 `SuperPlanner` 类，重写轨迹优化方法。

### 10.3 自定义状态机
继承 `fsm::Fsm` 类，实现 `publishPolyTraj()` 等纯虚函数。

---

## 11. 相关论文

如果在学术项目中使用 SUPER，请引用以下论文：

```tex
@article{ren2025safety,
  title={Safety-assured high-speed navigation for MAVs},
  author={Ren, Yunfan and Zhu, Fangcheng and Lu, Guozheng and Cai, Yixi and Yin, Longji and Kong, Fanze and Lin, Jiarong and Chen, Nan and Zhang, Fu},
  journal={Science Robotics},
  volume={10},
  number={98},
  pages={eado6187},
  year={2025},
  publisher={American Association for the Advancement of Science}
}
```

---

## 12. 联系与贡献

- **项目地址**: https://github.com/hku-mars/SUPER
- **Issue 追踪**: https://github.com/hku-mars/SUPER/issues
- **维护团队**: 香港大学 MaRS 实验室

---

*文档生成时间: 2025年*
*项目版本: Science Robotics 2025*
