# SkyMind × PX4 自主导航

本机 Ubuntu 24.04，Docker + NVIDIA RTX 4060 Laptop，ROS 2 Jazzy、Gazebo Harmonic、PX4 SITL v1.17.0。仅用于仿真。导航项目位于课程仓库旁的 [px4-ros2-drone-nav](https://github.com/formiat/px4-ros2-drone-nav/tree/18e9b34f)。本机已构建完成。需要换路径时设置 `SKYMIND_NAV_ROOT`。

## 在本机演示

当前 Qwen 在 8080，新控制台在 [127.0.0.1:8001](http://127.0.0.1:8001)。已有服务时直接打开。手动启动前先用 `systemctl --user stop skymind-nav` 停止本次临时 Web 服务。

1. 如 8080 没有运行模型，在第一个终端从课程仓库启动本地 Qwen。此次让模型走 CPU，给 Gazebo 和 GPU MPPI 留显存。

   ```bash
   cd skymind
   PATH="$PWD/.tools/llama-b13368:$PATH" LLAMA_ARG_DEVICE=none LLAMA_ARG_N_GPU_LAYERS=0 bash setup_local_llm.sh
   ```

2. 第二个终端从课程仓库启动 Web。若要竖拇指确认，先让原控制台释放相机，再追加 `--camera 0`。可用原来的 SKYMIND_LLM_* 指定其他 OpenAI 兼容服务。

   ```bash
   cd skymind
   .venv-mcp/bin/python web_app.py --backend px4_nav --llm --port 8001
   ```

3. 输入或录音说“飞到 B 点，自动降落，提交等待我确认”。核对坐标和任务卡，若仅生成草稿则点提交，再点确认执行，或启用手势确认后张掌再竖拇指。授权有效期 5 分钟。确认前显示场景起点，不产生仿真飞行。请勿同时手动运行原生脚本。
4. 每次确认启动一轮 Urban LiDAR GUI。冷启动约一分钟，原生 sim_pilot 负责 OFFBOARD 和解锁。RViz 显示地图及规划轨迹，激光模式下 Gazebo 室内较暗。Web 橙线连接目标点，青线是实飞采样，偏离草图可能源于绕障。到达后自动着陆并停止容器。
5. 飞行中可点返航，或点中止并降落。需要强制结束仿真时运行下列命令，强制停止不代表安全着陆。

   ```bash
   cd ~/workspace/px4-ros2-drone-nav
   ./scripts/stop_sim.sh
   ```

## 任务范围

- `fly_to` 用 map XYZ 米，如 B 点 [63.009487152, 23.856639862, 12.592997551]。多点通过 `MISSION_GOALS_XYZ_M` 交给原生规划器。
- `move_relative` 以本轮起飞参考点 [0.74932, 21.24698, 9.74] 或上一目标为基准，沿地图轴平移。各轮从相同停机坪开始。
- `patrol` 按给定三维航点顺序巡逻一次。计划末尾的 `return_home` 追加起点上方航点。飞行中的返航按钮则发送原生 home。
- `survey` 单独使用，启动上游 Urban 默认探索区域 [-32,0,0] 至 [20,46,16]，完成后返航。未开放自定义区域。
- MCP 仍为五个 stdio 工具，独立 operator 负责确认。cancel_mission 和网页中止在等待时取消，飞行时经原生 land 请求就地降落。无姿态、电机、速度接口。语音仍需本地 faster-whisper 模型。

## 核对和复现

本机已执行以下流程。首次构建若 GitHub latest API 返回 403，可在外部仓库的开发镜像构建中固定 ros_apt_source_version=1.3.0，并确保安装 ros-jazzy-rviz2。本机通过临时 Dockerfile 和已校验的资源缓存完成，外部仓库无源码改动。

```bash
cd ~/workspace
# 以下 clone 和 checkout 只在新环境执行
git clone https://github.com/formiat/px4-ros2-drone-nav.git
cd px4-ros2-drone-nav
git checkout 18e9b34f
FLIGHT_CPUSET=0-5 ./scripts/bootstrap.sh --no-run
# 仅独立验飞时使用，原生脚本会自动解锁
REAL_TIME_FACTOR=0.6 ENABLE_RVIZ=true ./scripts/sim_urban_point_to_point_lidar_gui.sh
# 另一个终端停止
cd ~/workspace/px4-ros2-drone-nav
./scripts/stop_sim.sh
```

已在运行容器用 ros2 topic list -t、info -v 和 echo 核实。桥接只对匹配工作目录和运行 ID 的容器执行 docker exec，Python 环境独立。

| 话题 | 消息与用途 |
|---|---|
| /drone_city_nav/vehicle_state | VehicleNavigationState，map 位置、速度、飞行状态，best effort |
| /drone_city_nav/lidar_inertial_odometry/pose | geometry_msgs/PoseStamped，map |
| /drone_city_nav/obstacle_memory_status | ObstacleMemoryStatus，占用体素数 |
| /fmu/out/vehicle_local_position_v1、/fmu/out/vehicle_status_v1 | px4_msgs 的 VehicleLocalPosition（本地 NED）、VehicleStatus |
| /drone_city_nav/operator_command、/drone_city_nav/mission_events | std_msgs/String，可靠、transient local |
| /drone_city_nav/vehicle_destroyed | VehicleDestroyed，物理碰撞判定 |

## 实测记录

外部目录 `log/runs/sky-native-02/` 的 manifest 确认 lidar_inertial、静态地图关闭、实时倍率 0.6。原生 B 点飞行在仿真 17.280 秒解锁，最近目标距离 0.07 m，任务监控均速 2.21 m/s，达到目标后 6 秒确认降落，221.872 秒解除武装。接触检测为 VEHICLE_LANDED，无 VEHICLE_DESTROYED。按 mppi/mppi_track.jsonl 的 p 三维折线累计 446.38 m，样本时间均速 2.19 m/s，和任务监控统计区间不同。

`sky-bridge-smoke` 实测 SkyMind 桥启动、接收实时状态与体素、空中中止、降落和解除武装。Qwen + Web + MCP 单独验证至 WAITING_CONFIRMATION。尚未执行同一轮网页人工确认至 B 点全程、巡逻、探索、语音及手势实飞。上游会清理超过七天的未保留日志。
