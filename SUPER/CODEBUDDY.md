# CODEBUDDY.md

This file provides guidance to CodeBuddy Code when working with code in this repository.

## Project Overview

SUPER is a safety-assured high-speed navigation system for Micro Aerial Vehicles (MAVs), published in *Science Robotics* (2025) by the HKU MaRS Lab. It implements a **dual-trajectory (express + backup) planning framework**: an aggressive express trajectory optimized within safe flight corridors (CIRI), and a short backup "safety net" trajectory that the drone can fall back to if replanning fails.

## Build Commands

### Switch ROS version (must run before building)
```bash
bash scripts/select_ros_version.sh ROS1   # for ROS1 Noetic (Tier 1)
bash scripts/select_ros_version.sh ROS2   # for ROS2 foxy (experimental)
```

This script copies `ros/ros1.*` or `ros/ros2.*` template files (`CMakeLists.txt`, `package.xml`) into each package root. The `USE_ROS1` / `USE_ROS2` compile-time macros are defined inside those copied `CMakeLists.txt` templates (not by the script itself) and select which code paths are active.

### Build (ROS1)
```bash
cd <workspace_root>   # parent of src/SUPER
catkin_make -DBUILD_TYPE=Release
```

### Build (ROS2)
```bash
cd <workspace_root>
colcon build --symlink-install
```

### Run simulation demos (ROS1)
```bash
source devel/setup.bash
roslaunch mission_planner benchmark_high_speed.launch   # high-speed nav
roslaunch mission_planner benchmark_dense.launch        # dense environment
roslaunch mission_planner click_demo.launch             # interactive click-and-go
```

### Run simulation demos (ROS2)
```bash
source install/local_setup.bash
ros2 launch mission_planner banchmark_high_speed.launch.py   # NOTE: filename has typo "banchmark" in repo
ros2 launch mission_planner benchmark_dense.launch.py
ros2 launch mission_planner click_demo.launch.py
```

## Architecture

### Package Structure and Dependencies

```
mars_quadrotor_msgs   → Custom ROS messages (PositionCommand, PolynomialTrajectory, etc.)
marsim_render         → OpenGL LiDAR renderer (simulated depth → point cloud)
perfect_drone_sim     → Perfect dynamics simulator (assumes drone follows commands exactly)
rog_map              → Robocentric occupancy grid map (probabilistic + inflation + ESDF)
super_planner        → Core planner: FSM, CIRI corridors, MINCO trajectory optimization
mission_planner      → Waypoint sequencer (publishes goal poses to super_planner)
```

`mars_quadrotor_msgs`, `marsim_render`, and `perfect_drone_sim` are grouped under `mars_uav_sim/`. The message package exposes its types as `quadrotor_msgs/...` on ROS1 and `mars_quadrotor_msgs/...` on ROS2 (the package name differs between `package.xml` templates); message definitions live in `msg/` (ROS1) and `ros2_msg/` (ROS2).

`mission_planner/Apps/` holds the waypoint sequencer entry points: `ros1_waypoint_mission.cpp` / `ros2_waypoint_mission.cpp`. Waypoint data files (`benchmark.txt`, `benchmark_dense.txt`) live in `mission_planner/data/`.

Data flow: `mission_planner` → publishes goal → `super_planner/fsm_node` consumes goal, subscribes to point cloud + odometry (via `rog_map`), plans trajectory → publishes PositionCommand + PolynomialTrajectory → `perfect_drone_sim` (or real drone) executes.

### super_planner — Core Modules

- **FSM** (`include/fsm/fsm.h`, `src/super_core/fsm.cpp`): State machine `INIT → WAIT_GOAL → GENERATE_TRAJ → FOLLOW_TRAJ → EMER_STOP`. Calls `PlanFromRest()` on new goal, `ReplanOnce()` at ~15 Hz during flight. Sends commands at 100 Hz.
- **SuperPlanner** (`include/super_core/super_planner.h`): Orchestrator holding A*, CIRI, express/backup/yaw trajectory optimizers, FOV checker. Implements the dual-trajectory framework.
- **CIRI** (`include/super_core/ciri.h`): Corridor Iterative Refinement with Inflation. Generates safe flight corridors in C-space via alternating ellipsoid/polytope optimization (RILS). Built on FIRI from GCOPTER.
- **CorridorGenerator** (`include/super_core/corridor_generator.h`): Chains CIRI corridors along A* path segments.
- **Express Traj Opt** (`include/traj_opt/exp_traj_optimizer_s4.h`): MINCO_S4 (minimum snap) trajectory optimization within corridor polytopes with flatness-based thrust/attitude constraints.
- **Backup Traj Opt** (`include/traj_opt/backup_traj_optimizer_s4.h`): Short safety-net trajectory within a single corridor polytope.
- **Yaw Traj Opt** (`include/traj_opt/yaw_traj_opt.h`): Yaw angle trajectory optimization.
- **A*** (`include/path_search/astar.h`): A* search on the occupancy grid for initial path seeds.
- **FOV Checker** (`include/super_core/fov_checker.h`): Cuts corridor polytopes by sensor FOV constraints.
- **ROS Interface** (`include/ros_interface/`): Abstract `RosInterface` base (`ros_interface.hpp`) with `ros1/` and `ros2/` subdirs each holding `{fsm_rosX.hpp, rosX_adapter.hpp, rosX_interface.hpp}`. Provides unified API for logging, timing, and visualization. Node entry points live in `super_planner/Apps/`: `fsm_node_ros1.cpp` / `fsm_node_ros2.cpp`.

### rog_map — Map Class Hierarchy

```
SlidingMap (base: coordinate transforms, hash indexing, map sliding)
  ├─ CounterMap (counts prob-map cells per inf-map cell; sibling of ProbMap)
  └─ ProbMap (probabilistic occupancy with raycasting)
       └─ ROGMap (full map: ProbMap + InfMap, provides isLineFree(), updateMap())
            └─ ROGMapROS (ROS wrapper: subscribes to /cloud_registered + /lidar_slam/odom)
```

**Critical**: ROG-Map does NOT use `frame_id` or `/tf`. All input point clouds must be in the **world frame**, not the body frame.

### ROS Version Support Pattern

Each package stores dual templates in `ros/`: `ros1.CMakeLists.txt` + `ros1.package.xml` and `ros2.CMakeLists.txt` + `ros2.package.xml`. The active files at the package root are copies selected by `select_ros_version.sh`. At code level:
- `#ifdef USE_ROS1` / `#ifdef USE_ROS2` guards select ROS version at compile time
- Separate node entry files: `fsm_node_ros1.cpp` vs `fsm_node_ros2.cpp`
- `mars_quadrotor_msgs` has `msg/` (ROS1) and `ros2_msg/` (ROS2) directories
- ROS1 uses `.launch` XML; ROS2 uses `.launch.py` Python files

### Configuration

Planner configs are YAML files in `super_planner/config/` with five sections: `fsm`, `super_planner`, `traj_opt`, `astar`, `rog_map`.

| Config | Scenario | Key characteristics |
|--------|----------|---------------------|
| `static_high_speed.yaml` | High-speed benchmark | 25 m/s max vel, 30m horizon, 0.3m resolution |
| `static_dense.yaml` | Dense obstacle env | 8 m/s max vel, 7m horizon, 0.05m resolution |
| `click_smooth_ros1.yaml` | Click demo (ROS1) | 5 m/s, map sliding enabled |
| `click_smooth_ros2.yaml` | Click demo (ROS2) | Same, different goal topic `/goal_pose` |

Simulator configs: `mars_uav_sim/perfect_drone_sim/config/` (PCD map, init pose, LiDAR). Waypoint data: `mission_planner/data/`.

Course experiment 11 fixes the previously unused `super_planner.backup_traj_en` flag in `generateBackupTrajectory()`. When disabled, return `FINISH` with an empty backup so both planning entry points commit the express trajectory alone; `NO_NEED` does not update the committed trajectory in `ReplanOnce()`. Rebuild `super_planner` after this source change. Disabling backup is intended for simulation comparisons. The `detailed_log_en` flag is currently read but otherwise unused; command CSV and timing logging are unconditional.

### Key ROS Topics

| Topic | Direction | Message Type |
|-------|-----------|-------------|
| `/cloud_registered` | sensor → rog_map | sensor_msgs/PointCloud2 |
| `/lidar_slam/odom` | sensor → rog_map | nav_msgs/Odometry |
| `/planning/click_goal` | mission_planner/RViz → fsm_node | geometry_msgs/PoseStamped |
| `/planning/pos_cmd` | fsm_node → drone | quadrotor_msgs/PositionCommand (ROS1) / mars_quadrotor_msgs/PositionCommand (ROS2) |
| `/planning_cmd/poly_traj` | fsm_node → drone | quadrotor_msgs/PolynomialTrajectory (ROS1) / mars_quadrotor_msgs/PolynomialTrajectory (ROS2) |

The planner also publishes a large family of `visualization/*` MarkerArray topics for RViz debugging (e.g. `visualization/goal`, `visualization/exp_traj`, `visualization/backup_traj`, `visualization/committed_traj`, `visualization/exp_sfc`, `visualization/backup_sfc`, `visualization/frontend_path`, `visualization/yaw_traj`, plus `astar_debug`, `ciri_debug_mkr`, `ciri_debug_pc`, `replan_log_pc`, `replan_log_mkr`). See `ros_interface/` for the full set.

## Logging

Logs are saved on Ctrl+C exit:
- Replan logs (binary/cereal): `super_planner/log/replan_logs/`
- Command logs (CSV): `super_planner/log/cmd_logs/`
- Time consuming: `super_planner/log/time_consuming.csv`

ROS 2 command CSVs default to timestamp-based filenames, not `super_latest_log.csv`. Timing rows are written during replanning, and the timing file is truncated at startup. Archive it before starting the next run. Timing CSV values are seconds; use `TOTAL_REPLAN * 1000` for milliseconds, without summing nested module columns. Course tools in `../exp/tools/` take explicit input files and can save plots without a display.

Plot / replay tools:
```bash
pip3 install numpy pandas matplotlib
python3 super_planner/log/cmd_logs/plotCmdLog.py   # plot command logs
python3 super_planner/log/plot_time.py              # plot per-stage timing
```

Advanced offline analysis of replan logs is in `super_planner/Apps/read_replan_log.cpp` and `super_planner/Apps/traj_opt_tuning.cpp`.

## Testing & Linting

There is **no automated test suite or CI** in this repo — no `gtest`/`rostest`, no `.github/workflows/`, no `.clang-format`/`.clang-tidy`. The only thing under any `test/` directory is `marsim_render/test/`, which is a renderer usage example, not unit tests. Treat validation as: build the workspace, run a simulation demo, and inspect RViz + log output.

## Git Tracking Notes

`.gitignore` excludes `**/build`, `**/devel`, `*.bag`, `*.ply`, and crucially `**.csv` and `**.bin` — so generated log artifacts (`replan_logs/`, `cmd_logs/`, `time_consuming.csv`) are **not** committed even though the `log/` directory and the `.py` plot scripts are tracked. Do not commit run logs.
