# 实验十一运行与截图指南

本实验在同一地图、相同目标序列下比较备份轨迹开启的 A 组与关闭的 B 组。先完成飞行取证，再用明确指定的日志计算速度、备份比例和耗时，最后填写[报告草稿](实验报告草稿.md)。尚未采集的结果不得用配置上限或实验十数据代替。

修复后的有效 A/B 对照已完成，数据、曲线与限制见[实测记录](实测记录.md)。

## 备份开关修复

原源码只读取 `backup_traj_en`，没有在规划路径中使用它。初次对照中 B 组配置为 false，仍记录到 17 个备份样本以及非零备份优化耗时，证明该对照无效。现已在 `generateBackupTrajectory()` 入口接入开关：关闭时清空备份并返回 `FINISH`，使从静止规划和重规划两个调用方都提交新探索轨迹。这里不能返回 `NO_NEED`，因为当前重规划的该分支不会提交新轨迹。

首次使用本修复时，容器内加载 ROS 与工作空间环境后重新构建：

```bash
CMAKE_BUILD_PARALLEL_LEVEL=2 MAKEFLAGS=-j2 colcon build --symlink-install \
  --packages-select super_planner --executor sequential
source install/setup.bash
```

开关关闭会有意移除备份安全机制，仅用于本实验的理想仿真对照。

## 环境与原始数据保护

宿主机启动 `bash docker/enter.sh`，进入容器后执行：

```bash
cd /workspace/SUPER
source /opt/ros/humble/setup.bash
source install/setup.bash
mkdir -p super_planner/log/cmd_logs super_planner/log/replan_logs
ros2 pkg prefix super_planner
```

已有 `super` 容器时，其他终端用 `docker exec -it super bash` 进入并加载相同环境。当前采用 Ubuntu 桌面与 Docker，无需套用任务书中的 WSL 路径。已有 ROS 2 构建无需重复切换版本。

在**宿主机仓库根目录**先保存原始配置和已有耗时日志。所有 `runs/` 均为本地数据，已加入忽略规则：

```bash
RUN_ROOT="$(mktemp -d "$PWD/exp/exp11/runs_XXXXXXXX")"
printf '%s\n' "$RUN_ROOT" > /tmp/super_exp11_run_path
cp SUPER/super_planner/config/click_smooth_ros2.yaml "$RUN_ROOT/click_original.yaml"
if test -f SUPER/super_planner/log/time_consuming.csv; then
  cp SUPER/super_planner/log/time_consuming.csv "$RUN_ROOT/time_before.csv"
fi
```

后面的宿主机命令在同一终端执行；另开终端时可用 `RUN_ROOT="$(cat /tmp/super_exp11_run_path)"` 恢复路径。先停止上一轮 SUPER，再改配置。不要并行运行两组，它们会写同一个耗时文件。

## A 组配置与飞行

编辑 `SUPER/super_planner/config/click_smooth_ros2.yaml`，仅设置：

```yaml
super_planner:
  backup_traj_en: true
  detailed_log_en: true
```

保留其余配置，特别是 `traj_opt.boundary.max_vel: 5.0`。保存后无需编译，重新启动时读取。不要把上面的两行片段覆盖成整个 YAML。

宿主机保存本组实际配置并记录启动时间：

```bash
mkdir "$RUN_ROOT/A"
cp SUPER/super_planner/config/click_smooth_ros2.yaml "$RUN_ROOT/A/planner.yaml"
cp SUPER/mars_uav_sim/perfect_drone_sim/config/click.yaml "$RUN_ROOT/A/simulator.yaml"
touch "$RUN_ROOT/A/started"
```

容器中启动：

```bash
mkdir -p log/exp11
ros2 launch mission_planner click_demo.launch.py 2>&1 | tee log/exp11/group_A.txt
```

在俯视窗口用 `2D Goal Pose` 依次选择 3～5 个可达目标，让部分路径经过障碍附近。每次到达并返回等待状态后再下发下一目标。记录终端实际接受的目标坐标、朝向及顺序，保存轨迹、障碍、备份轨迹/走廊和终端截图。目标会经过高度设置与邻近非占据栅格搜索，因此不能只记录屏幕点击位置。

为减少 B 组点击误差，可在第二个容器终端按记录逐个发布相同目标；每次到达再发布下一条。以下仅为格式，坐标、四元数需替换为 A 组实际值：

```bash
ros2 topic pub --once /goal_pose geometry_msgs/msg/PoseStamped \
  '{header: {frame_id: world}, pose: {position: {x: 8.0, y: 5.0, z: 1.5}, orientation: {w: 1.0}}}'
```

如果采用发布目标方式，A/B 两组应统一采用该方式、相同目标和朝向。建议先试飞选定序列，再重新启动正式 A 组。至少有一组记录备份段执行证据；若备份比例为零，应据实说明本次目标和感知条件下未观测到执行，不能据此断言机制失效。

## 正常退出并立即归档

在启动终端按 Ctrl+C，等规划器退出并打印 `Total replan num` 后，回到宿主机：

```bash
find SUPER/super_planner/log/cmd_logs -maxdepth 1 -name '*.csv' \
  -newer "$RUN_ROOT/A/started" -print
```

应只有本次新产生的时间戳 CSV。核对后将下面文件名替换成实际名称；如果没有新文件，不要拿旧日志继续分析。

```bash
CMD_LOG=SUPER/super_planner/log/cmd_logs/替换为本次时间戳.csv
test "$CMD_LOG" -nt "$RUN_ROOT/A/started" && \
test SUPER/super_planner/log/time_consuming.csv -nt "$RUN_ROOT/A/started" && \
cp "$CMD_LOG" "$RUN_ROOT/A/command.csv" && \
cp SUPER/super_planner/log/time_consuming.csv "$RUN_ROOT/A/timing.csv" && \
cp SUPER/log/exp11/group_A.txt "$RUN_ROOT/A/terminal.txt"
```

如需重规划二进制明细，也把本次新产生的 `replan_logs/*.bin` 复制到组目录。指令 CSV 在析构时保存；耗时 CSV 在启动时截断、运行中逐行写入，所以必须在下一组启动前归档。

## B 组与恢复配置

只将 `backup_traj_en` 改为 `false`，保持 `detailed_log_en: true` 和其他参数一致。重新启动仿真以重置机体及地图状态。把上面的组目录、时间标记、配置快照和终端文件名由 `A` 换为 `B`，重复完全相同的目标序列、观察和归档步骤。保存 A/B 参数差异截图：

```bash
diff -u "$RUN_ROOT/A/planner.yaml" "$RUN_ROOT/B/planner.yaml"
```

差异应只有备份开关。B 组备份比例通常应为 0；若不是，先检查配置快照和日志配对。关闭备份后失去已知自由空间内的备份减速保证，但不代表一定发生碰撞。

完成实验并停止节点后恢复原配置：

```bash
cp "$RUN_ROOT/click_original.yaml" SUPER/super_planner/config/click_smooth_ros2.yaml
git diff -- SUPER/super_planner/config/click_smooth_ros2.yaml
```

## 数据分析

在宿主机仓库根目录执行，统计本身只依赖 Python 标准库；`--plots` 需要 matplotlib。输出目录必须尚不存在，避免覆盖结果：

```bash
python3 exp/tools/analyze_flight.py --cmd "$RUN_ROOT/A/command.csv" \
  --timing "$RUN_ROOT/A/timing.csv" --out "$RUN_ROOT/A/analysis" --plots
python3 exp/tools/analyze_flight.py --cmd "$RUN_ROOT/B/command.csv" \
  --timing "$RUN_ROOT/B/timing.csv" --out "$RUN_ROOT/B/analysis" --plots
```

每组输出 `summary.json`、`command_norms.png`、`timing_ms.png`。原脚本 `plotCmdLog.py` 按当前目录的 CSV 修改时间选文件，容易选错组；新工具必须显式指定路径。原 `plot_time.py` 终端均值乘以 1000 后为 ms，但箱线图使用秒；新图统一用 ms。

| 指标 | 本仓库口径 |
| --- | --- |
| 平均速度 | CSV 各条指令的三维速度范数算术平均，与原脚本一致；不是平均速度向量的模 |
| 峰值速度 | 指令速度范数最大值，不是速度配置上限，也不是实测里程计速度 |
| 备份比例 | `backup == 2` 的指令样本数 / 有效指令样本数 × 100%；100 Hz 均匀采样时近似时间比例 |
| `command_span_s` | 首末指令时间差；含多目标等待间隔，不能直接填写“总飞行时间” |
| 总飞行/任务时间 | 用终端或录屏记录统一起止事件，并说明是否包含目标间等待 |
| 平均规划耗时 | `TOTAL_REPLAN` 列均值 × 1000，单位 ms；不是退出终端摘要的同义量 |

`EPX_TRAJ_FRONTEND`（源码原拼写）与 `EXP_TRAJ_OPT` 是探索部分子项，`GENERATE_EXP_TRAJ` 是更外层统计；备份部分同理。`TOTAL_REPLAN` 为 `ReplanOnce` 的计时，不能把全部列相加当作规划总耗时。CSV 主要对应飞行中重规划，不覆盖全部初始化与从静止规划。耗时包含零值时保留零值，表示该次未执行该子模块等情况；如另算非零样本均值，需单独标注。

## 截图与提交材料

| 建议文件名 | 内容 |
| --- | --- |
| `01_A_config.png` | A 组开关、详细日志、速度上限 |
| `02_A_flight.png` | 障碍、探索与备份轨迹/走廊、机体 |
| `03_A_summary.png` | 正常退出统计与本次 CSV 文件名 |
| `04_A_curves.png` | 指令范数曲线、橙色备份样本区域和 JSON 指标 |
| `05_B_config_flight.png` | B 组配置及同一路径飞行 |
| `06_B_summary_curves.png` | B 组统计与备份比例 |
| `07_timing_comparison.png` | 两组耗时图及 ms 均值 |

截图放入本实验 `screenshots/`；目标表、异常事件和结论填写报告草稿。若选择速度扩展实验，在备份开启时依次测试 3、5、7 m/s，逐次单独归档，最后恢复原配置。

## 与任务书的实现差异

当前 ROS 2 的 `FsmRos2::saveReplanLogToFile()` 默认保存时间戳命名的 CSV，不生成固定 `super_latest_log.csv`；`time_consuming.csv` 仍会被下一次启动覆盖。当前 `detailed_log_en` 也仅被读取，没有被后续运行逻辑引用；按任务书设置并保留快照即可，但不能声称该参数改变了日志内容。CSV 指令与耗时记录不依赖它。以当前源码和实际输出为准。

## 可重复的仿真目标序列

`../tools/run_click_sequence.py` 可在已加载 ROS 2 环境的 SUPER 工作空间中启动点击仿真并依次发布目标，便于 A/B 复现。它不修改配置。将工具和目标 JSON 放入已挂载的 `SUPER/log/exp11/` 后，在容器执行：

宿主机仓库根目录准备工具和本次已验证的目标：

```bash
mkdir -p SUPER/log/exp11
cp exp/tools/run_click_sequence.py exp/exp11/goals.json SUPER/log/exp11/
```

停止其他 SUPER 仿真，设置并保存本组配置及启动时间标记后，在容器运行：

```bash
python3 log/exp11/run_click_sequence.py --goals log/exp11/goals.json \
  --out log/exp11/A_sequence
```

目标文件格式为 `[[10,10,1.5],[-10,10,1.5],[0,0,1.5]]`，朝向统一为零。到达判据为里程计距原目标不超过 0.35 m、速度不超过 0.15 m/s，持续 1 s；默认每个目标超时 90 s。输出 `events.json` 和启动终端日志，随后仍需按上文归档规划器 CSV。目标被调整超过 0.35 m 时可能触发超时，应检查接受坐标而非放宽判据掩盖问题。该脚本只用于 `perfect_drone_sim`，没有碰撞判定功能。
