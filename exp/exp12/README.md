# 实验十二运行与截图指南

运行高速与密集两套自动航点场景，分别归档指令和耗时日志，再填写[综合报告草稿](综合实验报告草稿.md)。场景预设同时改变地图、感知和规划参数，因此适合比较整套场景表现，不能将差异单独归因于速度上限。

已完成的本机试跑、曲线和异常分析见[实测记录](实测记录.md)。

## 预检查

沿用[实验十一的环境和日志说明](../exp11/README.md)，进入容器并加载环境：

```bash
cd /workspace/SUPER
source /opt/ros/humble/setup.bash
source install/setup.bash
mkdir -p super_planner/log/cmd_logs super_planner/log/replan_logs
cat mission_planner/data/benchmark.txt
```

当前航点为 `(0, 50, 1.5)` 和 `(0, -50, 1.5)`，每行最后一列 `1` 是切换距离。机体初始位置为 `(0, -50, 1.5)`，不是从地面起飞；启动后约 3 秒自动触发。单程直线 100 m，往返约 200 m，实际路径受绕障与航点切换影响。末航点进入切换半径与规划器最后停稳是不同事件，报告需说明完成判据。

在宿主机仓库根目录核对配置，确保两个 `static_*.yaml` 中 `backup_traj_en: true`，实验十一的点击配置不参与本次 Benchmark：

```bash
git diff -- SUPER/super_planner/config/ SUPER/mission_planner/
RUN_ROOT="$(mktemp -d "$PWD/exp/exp12/runs_XXXXXXXX")"
printf '%s\n' "$RUN_ROOT" > /tmp/super_exp12_run_path
if test -f SUPER/super_planner/log/time_consuming.csv; then
  cp SUPER/super_planner/log/time_consuming.csv "$RUN_ROOT/time_before.csv"
fi
```

本实验无需为了输出 CSV 开启 `detailed_log_en`。如开启用于明细分析，两场景应采用同样设置并保留快照，完成后恢复。不要同时启动两个场景。

## 高速场景

宿主机保存输入与时间标记：

```bash
mkdir "$RUN_ROOT/high_speed"
cp SUPER/super_planner/config/static_high_speed.yaml "$RUN_ROOT/high_speed/planner.yaml"
cp SUPER/mars_uav_sim/perfect_drone_sim/config/high_speed.yaml "$RUN_ROOT/high_speed/simulator.yaml"
cp SUPER/mission_planner/data/benchmark.txt "$RUN_ROOT/high_speed/waypoints.txt"
cp SUPER/mission_planner/config/waypoint.yaml "$RUN_ROOT/high_speed/mission.yaml"
touch "$RUN_ROOT/high_speed/started"
```

容器内启动，注意文件名中的 `banchmark`：

```bash
mkdir -p log/exp12
ros2 launch mission_planner banchmark_high_speed.launch.py 2>&1 | tee log/exp12/high_speed.txt
```

观察首次向北飞行、北端切换航点、返回南端及最终停稳。保存任务过程、速度变化、备份段与异常事件。若未自动触发，检查 `waypoint_mission`、`/lidar_slam/odom` 与 `/planning/click_goal`；任务节点输出配置为 `log`，航点日志可能仅在 ROS 启动日志目录中。

任务结束后 Ctrl+C 正常退出并等统计输出。宿主机确认新生成的 CSV：

```bash
find SUPER/super_planner/log/cmd_logs -maxdepth 1 -name '*.csv' \
  -newer "$RUN_ROOT/high_speed/started" -print
```

替换实际文件名，核对本次指令 CSV 与耗时文件的修改时间后立即归档：

```bash
CMD_LOG=SUPER/super_planner/log/cmd_logs/替换为本次时间戳.csv
test "$CMD_LOG" -nt "$RUN_ROOT/high_speed/started" && \
test SUPER/super_planner/log/time_consuming.csv -nt "$RUN_ROOT/high_speed/started" && \
cp "$CMD_LOG" "$RUN_ROOT/high_speed/command.csv" && \
cp SUPER/super_planner/log/time_consuming.csv "$RUN_ROOT/high_speed/timing.csv" && \
cp SUPER/log/exp12/high_speed.txt "$RUN_ROOT/high_speed/terminal.txt"
```

需要自动航点原始日志时，另保存本次 ROS launch 日志目录（启动终端首段会显示路径）。不得用过往运行的 CSV 代替未生成的本次数据。

## 密集场景

将上面宿主机归档步骤中的组名改为 `dense`，规划配置改为 `static_dense.yaml`，仿真配置改为 `dense.yaml`。保留同一份 `benchmark.txt`。完成快照和 `started` 时间标记后，在容器执行：

```bash
ros2 launch mission_planner benchmark_dense.launch.py 2>&1 | tee log/exp12/dense.txt
```

记录密集障碍附近的减速、绕行与备份段；返回南端停稳后正常退出，按相同步骤立即归档到 `$RUN_ROOT/dense/`。如果失败或中断，保存最后位置、持续时间、状态及终端提示，不能将其记成成功。

## 生成图表与指标

在宿主机仓库根目录执行：

```bash
python3 exp/tools/analyze_flight.py --cmd "$RUN_ROOT/high_speed/command.csv" \
  --timing "$RUN_ROOT/high_speed/timing.csv" --out "$RUN_ROOT/high_speed/analysis" --plots
python3 exp/tools/analyze_flight.py --cmd "$RUN_ROOT/dense/command.csv" \
  --timing "$RUN_ROOT/dense/timing.csv" --out "$RUN_ROOT/dense/analysis" --plots
```

保存 JSON、指令范数曲线和统一 ms 单位的耗时图。指标定义与[实验十一](../exp11/README.md#数据分析)一致：备份比例是样本比例，均速和峰值来自指令日志，`TOTAL_REPLAN` 才是本表采用的规划总耗时。任务是否到达、是否碰撞需结合里程计、仿真画面和终端证据，分析工具不会自动判成功。

## 当前参数与实现核对

| 项目 | 点击 ROS 2 | 密集 | 高速 |
| --- | --- | --- | --- |
| 规划 YAML | `click_smooth_ros2.yaml` | `static_dense.yaml` | `static_high_speed.yaml` |
| 仿真 YAML | `click.yaml` | `dense.yaml` | `high_speed.yaml` |
| 速度上限 m/s | 5 | 8 | 25 |
| 加速度上限 m/s² | 5 | 15 | 20 |
| 规划视距 m | 7 | 7 | 30 |
| ROG 栅格分辨率 m | 0.1 | 0.05 | 0.3 |
| 仿真 LiDAR 感知距离 m | 70 | 15 | 70 |
| 规划目标话题 | `/goal_pose` | `/planning/click_goal` | `/planning/click_goal` |
| 地图 PCD | 见 `click.yaml` | `random_map_2_26609.pcd` | `random_map_24_6635.pcd` |

当前两个 ROS 2 Benchmark launch 实际都打开 `fpv.rviz`，与任务书所述的 `benchmark.rviz` 不同。若视角不利于展示赛道，可在 RViz 中切换视角并保存截图，不能仅凭窗口名字判断场景配置。

launch 中存在重复的 `config_name` 参数声明，但节点参数使用写死的 Python 变量，`config_name:=...` 和 `data_name:=...` 并没有接到相应节点配置。按本指南使用原入口和原航点即可；自定义航点时先备份再编辑实际数据文件，不要假定命令行覆盖已生效。

## 取证清单

| 建议文件名 | 内容 |
| --- | --- |
| `01_precheck.png` | 航点、配置及包可见性 |
| `02_high_speed_outbound.png` | 高速场景地图、向北飞行及轨迹 |
| `03_high_speed_return.png` | 折返或南端终点与终端统计 |
| `04_high_speed_metrics.png` | 峰值、均速、备份比例、耗时 |
| `05_dense_flight.png` | 密集地图、绕障与备份轨迹 |
| `06_dense_finish.png` | 终点或中断位置及统计 |
| `07_dense_metrics.png` | 密集场景曲线与指标 |
| `08_comparison.png` | 综合表格和统一单位的耗时对比 |

只完成这两个固定场景，属于仓库预设复现，不能声称复现了论文全部随机地图与速度组合，也不能把论文中的成功率作为本机实测成功率。选做改变航点到地图之外时，应独立保存配置、设定超时与完成判据，并记录目标调整、拒绝或停滞的实际行为；越界本身并不保证重现论文定义的 `unfinished`。
