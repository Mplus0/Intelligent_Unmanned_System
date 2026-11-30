# 实验十运行与截图指南

本实验验证 SUPER 的感知、规划和执行闭环。按顺序完成环境检查、至少三次点击飞行、话题测量和正常退出，并将实测结果填入 [实验报告草稿](实验报告草稿.md)。下文中的频率是预期值，不能直接当作测量结果。

## 当前环境与执行位置

本仓库采用 Ubuntu 宿主机和 ROS 2 Humble Docker 环境。2026-11-30 检查时，本机存在 `super-humble:lab10` 镜像以及 SUPER 的 `build/`、`install/`，但 `super` 容器未运行。历史构建记录见 [Docker 说明](../../docker/README.md)，本次运行仍需验证。

宿主机仓库为 `/home/mplus0/workspace/Intelligent_Unmanned_System`；容器中 SUPER 路径为 `/workspace/SUPER`。不要照抄任务书中的 `~/SUPER`。当前已有 ROS 2 配置与编译修复，不要重复运行 `select_ros_version.sh`，该脚本会覆盖包根目录的构建配置。

以下只启动点击导航实验，不需要 FAST_LIO、实际雷达、航点任务或 Benchmark。

## 终端 A 进入环境并启动仿真

### 宿主机桌面终端

```bash
cd /home/mplus0/workspace/Intelligent_Unmanned_System
docker image inspect super-humble:lab10 --format '{{.Id}}'
echo "$DISPLAY"
bash docker/enter.sh
```

`enter.sh` 会准备镜像、配置 X11 授权并进入名为 `super` 的容器。保持此终端打开。显示问题应按本机 X11 和 NVIDIA 配置排查，不要直接套用 WSL 的 `DISPLAY=:0`。

### 进入容器后

```bash
cd /workspace/SUPER
source /opt/ros/humble/setup.bash
source install/setup.bash
mkdir -p super_planner/log/replan_logs super_planner/log/cmd_logs
ros2 pkg prefix super_planner
ros2 pkg prefix perfect_drone_sim
ros2 pkg prefix mission_planner
```

若加载失败、包不可见或需要重新确认构建，再执行以下构建命令；已有构建可正常运行时可以跳过。

```bash
CMAKE_BUILD_PARALLEL_LEVEL=2 MAKEFLAGS=-j2 colcon build --symlink-install \
  --base-paths mars_uav_sim rog_map super_planner mission_planner --executor sequential
source install/setup.bash
```

启动并把终端输出保存在宿主机可见的 `SUPER/log/` 中：

```bash
mkdir -p log/exp10
ros2 launch mission_planner click_demo.launch.py 2>&1 | tee log/exp10/click_demo.txt
```

每次执行以上命令会覆盖同名文本；重复实验时修改文件名保留各次记录。

预期启动仿真器、规划器和两个 RViz2 窗口。`top_down` 用于俯视操作，`fpv` 用于第一视角观察。初始位置配置为 `(0, 0, 1.5)`，因此不必出现从地面起飞的过程。点击前终端可能显示 `Wait for goal` 和 `INIT`，首个有效目标到来后才开始状态转换。

## 终端 B 进入同一个容器

在宿主机另开终端，不要再次运行 `enter.sh` 创建同名容器：

```bash
docker exec -it super bash
cd /workspace/SUPER
source /opt/ros/humble/setup.bash
source install/setup.bash
```

检查节点、话题和连接信息：

```bash
ros2 node list
ros2 topic list
ros2 topic info /goal_pose --verbose
ros2 topic info /cloud_registered --verbose
ros2 topic info /lidar_slam/odom --verbose
ros2 topic info /planning/pos_cmd --verbose
```

`/goal_pose` 应连接 RViz2 和规划器；点云、里程计连接仿真器和规划器；位置指令连接规划器和仿真器。按实际输出记录节点名称及连接数。

## 三次点击飞行

在 `top_down` 的工具栏选 `2D Goal Pose`，在可通行区域按下鼠标、拖动设置朝向并松开。先完成一个目标，再选择下一目标，便于逐次记录。

| 次数 | 建议选择 | 需要观察 |
| --- | --- | --- |
| 1 | 距离适中的开阔目标 | 是否收到目标、生成轨迹并到达 |
| 2 | 另一方向且直线路径附近有障碍的可达目标 | 轨迹是否绕开障碍，机体是否沿轨迹运动 |
| 3 | 与前两次不同方向的可达目标 | 连续执行任务是否正常，结束后是否返回等待状态 |

目标高度先被设为 1.5 m，再进行最近非占据栅格搜索；最终坐标以终端 `Get goal at` 和 `Receive click goal at` 为准，不能仅凭二维点击位置判断。目标距离当前机体不足 0.1 m 会被忽略。障碍内部目标在 3 m 搜索范围内若能找到非占据栅格，会调整位置；找不到则拒绝。

推荐额外做一次飞行中更新目标，记录新目标如何改变轨迹。此项是补充观察，不替代三次完整飞行。不要预设每次新目标都会切回 `GENERATE_TRAJ`，当前源码允许在 `FOLLOW_TRAJ` 内完成重规划。

## 测量频率与消息

在终端 B 逐条执行，每项等待约 10 秒，出现连续稳定统计后截图，再按 Ctrl+C 停止该项测量。测量结束后仿真仍应运行。

```bash
ros2 topic hz /cloud_registered
```

```bash
ros2 topic hz /lidar_slam/odom
```

```bash
ros2 topic hz /planning/pos_cmd
```

第三项必须在飞行期间测量。建议先运行测量命令，再到 RViz2 选择较远且可达的目标；若很快到达，可继续下发目标并选取连续飞行时段的数据。等待目标时没有持续的指令输出属于当前实现的正常行为。

同样在飞行时查看位置指令：

```bash
ros2 topic type /planning/pos_cmd
ros2 topic echo /planning/pos_cmd --once
ros2 topic echo /lidar_slam/odom --once
```

`PositionCommand` 应包含 `position`、`velocity`、`acceleration`、`yaw`、`yaw_dot`、`trajectory_id`、`trajectory_flag` 等字段。截图时保留关键字段；通过终端滚动或拆成两张截图保证文字可读。

频率预期为点云约 10 Hz、里程计约 100 Hz、飞行期间指令约 100 Hz。`ros2 topic hz` 测得的是该订阅端接收频率，受渲染、CPU、消息传输和终端负载影响。出现偏差应记录实际值并分析，不要修改为预期值。

## 正常退出与统计

先停止终端 B 的测量，再回到终端 A 按 Ctrl+C，等待节点退出。保留以下统计行的截图：

```text
Total replan num: ..., total length: ..., average computation time: ... ms
```

可在容器终端查看保存结果：

```bash
rg 'change state|Get goal|Receive click goal|Traj finish|Total replan num' log/exp10/click_demo.txt
ls -lt super_planner/log/replan_logs super_planner/log/cmd_logs
```

退出打印的 `total length` 按保留的有效规划记录中的位置采样累计，不能当作高精度完整轨迹积分值；`Total replan num` 也不是所有定时器回调次数。报告应标注为“程序输出统计”。若正常退出没有统计行，应保留退出日志排查，不自行填数。

## 截图清单

以下为按任务要求整理的建议取证清单，任务书没有规定固定截图数量。截图存放到宿主机 `exp/exp10/screenshots/`，按表中名称保存便于写报告。

| 图号与文件名 | 截图时机 | 画面必须包含 | 支持的报告内容 |
| --- | --- | --- | --- |
| 图1 `01_environment.png` | 加载容器环境后 | ROS 版本信息和三个包前缀；若重新构建，另截 `6 packages finished` 汇总 | 环境与构建验证 |
| 图2 `02_simulation.png` | 首次点击前 | top_down 与 fpv 的地图、机体，尽可能保留 RViz 状态 | 仿真启动成功 |
| 图3 `03_flight_1.png` | 第一次飞行途中或到达后 | 机体、目标与规划轨迹或历史路径 | 第一次导航 |
| 图4 `04_flight_2.png` | 第二次绕障飞行 | 障碍、目标及绕行轨迹 | 避障观察 |
| 图5 `05_flight_3.png` | 第三次飞行 | 与前两次不同方向的目标和轨迹 | 连续任务验证 |
| 图6 `06_fsm.png` | 飞行后整理终端输出 | 收到目标、状态切换、轨迹结束或返回等待的日志 | FSM 过程 |
| 图7 `07_topics.png` | 系统运行时 | 核心话题列表及必要的连接信息 | 数据流验证 |
| 图8 `08_cloud_hz.png` | 点云统计稳定后 | 命令、话题名、`average rate` 和统计窗口 | 点云频率实测 |
| 图9 `09_odom_hz.png` | 里程计统计稳定后 | 命令、话题名和频率统计 | 里程计频率实测 |
| 图10 `10_cmd_hz.png` | 连续飞行期间 | 命令、话题名和频率统计 | 指令频率实测 |
| 图11 `11_position_command.png` | 飞行期间 | 消息类型及位置、速度、加速度、偏航等内容 | 控制指令解释 |
| 图12 `12_summary.png` | Ctrl+C 正常退出后 | 重规划记录数、采样累计路程和平均计算耗时 | 运行汇总 |

环境图可补充执行 `cat /etc/os-release`、`printenv ROS_DISTRO` 和 `glxinfo -B`。若版面受限，可合并话题频率图，但每项数值都必须清晰。架构图应自行绘制，见报告草稿；它不是运行截图。

截图时不要仅截空地图、空终端或命令输入行。轨迹颜色以 RViz 的 Displays 配置为准；短备份轨迹不易看清时可调整视角或展开对应显示项，不能据此直接判断备份机制失效。

## 与任务书的实现差异

当前枚举包含 `INIT`、`WAIT_GOAL`、`YAWING`、`GENERATE_TRAJ`、`FOLLOW_TRAJ`、`EMER_STOP`。但 `super_planner/src/super_core/fsm.cpp` 的主状态机没有 `YAWING` 分支，常见实际流程为：

```text
INIT → WAIT_GOAL → GENERATE_TRAJ → FOLLOW_TRAJ → WAIT_GOAL
```

`EMER_STOP` 是异常分支。报告应同时说明指导书的概念流程与当前代码的差异，不要为符合示意图而补写未观察到的状态。首次点击前仍处于 `INIT` 也符合源码的 `started_` 条件。
