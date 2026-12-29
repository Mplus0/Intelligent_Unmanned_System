# 实验十四：真实地图导入、闭环导航与 ROG-Map 分辨率对照

复用实验十三 FAST-LIO2 导出的真实世界系点云，完成裁剪、体素降采样、仿真 LiDAR 感知、SUPER 导航及 0.10/0.05 m 两组对照。原 Word 任务书保留，本文命令对应当前仓库；任务书中的“实验四/实验五”对应这里的建图前置和本实验。

## 一条命令验收

在宿主机仓库根目录、有效桌面会话中执行：

```bash
bash exp/exp14/run.sh
```

成功打印 `PASS：实验十四验收通过`，退出码 0。默认不打开 RViz，自动先后运行两组相同航点，约一分钟；仿真 LiDAR 仍使用隐藏的 OpenGL 窗口，因此需要 DISPLAY/X11。依赖 Docker 权限、已有 `super-humble:lab10` 镜像、已编译的 SUPER、`xauth`、`flock`，Python 依赖使用镜像内的 numpy/scipy/PyYAML/matplotlib 和 ROS 2，无需额外联网安装。

若尚无源地图，先完成实验十三：

```bash
bash exp/exp13/run.sh
```

带窗口的自动验收：

```bash
bash exp/exp14/run.sh --rviz
```

脚本会在每组完成后自动关闭 RViz，再启动下一组。运行期间不要手动关闭窗口；提前关闭、节点异常或目标超时都会判失败。需要自己点击目标并保留窗口观察时：

```bash
bash exp/exp14/run.sh --interactive --resolution 0.1
# 第一组观察结束后 Ctrl+C，再执行第二组：
bash exp/exp14/run.sh --interactive --resolution 0.05
```

交互模式在 RViz 选择 **2D Goal Pose**；Ctrl+C 后归档，但不冒充自动验收通过。已有 `exp14.rviz` 使用 `world` 固定坐标系，显示当前传感器点云、ROG 占据格、地图边界、机体及轨迹；可勾选 **ROG Inflation**、**Express Corridor** 观察膨胀和走廊，可在 Sensing 中勾选 GlobalCloud 看完整场景。截图时记录组名、目标、障碍边缘及局部地图边界。完成后可查看保存的 `flight_xy.png` 和占据格对照图。

## 输入与固定条件

- 默认输入：`exp/exp13/runs/latest/scans.pcd`，开始时固定解析到具体运行目录，并保存源文件 SHA-256。它是累计配准帧，包含重复点，并非直接遍历 ikd-Tree 导出的去重地图。
- 默认裁剪：X=[-20,30]、Y=[-20,20]、Z=[-2,8] m；先裁剪再以 0.1 m 体素求 XYZ 质心。地图无平移、旋转或单位变换；FAST-LIO 的 `camera_init` 坐标数值作为仿真 `world`。
- 起点 `(0,0,1.5)`；目标依次为 `(-5,0,1.5)`、`(-5,5,1.5)`、`(0,5,1.5)`、`(0,0,1.5)`。这是约 20 m 的局部闭环，不是回放 141 m 的全部采集轨迹。
- 起点和各目标须在裁剪后地图包围盒内，且距最近静态点 >0.6 m；该预检查不能替代路径规划。点击场景固定飞行高度 1.5 m，自定义 JSON 中 z 必须保持该值。
- 每组从相同起点重新启动，只有 `rog_map.resolution` 在 0.10/0.05 m 间改变。保留原点击场景的 50×50×6 m 地图尺寸、0.2 m 膨胀网格、2 步膨胀、0.2 m 机体半径、速度上限 5 m/s 和滑动阈值 0.3 m。仿真点云降采样分辨率固定 0.1 m，因此不能声称细分辨率恢复了输入中已丢失的细节。
- 不修改 SUPER 的通用 YAML、launch 或 PCD 目录。每次生成独立配置，利用现有节点的 `config_name` 加载；绕过原 `click_demo.launch.py` 中没有接到节点的同名 launch 参数。
- 独立 ROS domain 114，加锁阻止两个 exp14 同时运行；不要同时运行其他 SUPER 场景，它们仍共享源码目录中的日志路径。启动前备份被覆盖的三份通用统计日志，结束后按新鲜度立即归档。

自定义输入时使用容器可见路径（宿主机 `exp/` 挂到 `/workspace/exp/`，`datasets/` 挂到 `/workspace/datasets/`）：

```bash
bash exp/exp14/run.sh --source /workspace/exp/exp13/runs/latest/scans.pcd \
  --goals /workspace/exp/exp14/goals.json --crop -20 30 -20 20 -2 8 --leaf 0.1
```

仅跑一组可加 `--resolution 0.1` 或 `--resolution 0.05`，输出仅表示该组的验证结果，不代表完整 A/B。

## 输出与验收判据

每次生成 `runs/时间戳/`，结束时 `runs/latest` 指向最近一次，包括失败运行。原始地图、日志及运行目录不纳入 Git；实测摘要及图表保存在 [results](results/)，分析见 [实测记录与思考题](实测记录与思考题.md)。

| 文件 | 内容 |
| --- | --- |
| `summary.json` | 总判定、各组目标到达、路径与净空、地图和规划耗时 |
| `map.pcd`、`map.json` | 二进制 XYZ 地图；原始/裁剪/降采样点数、范围及哈希 |
| `goals.json`、`resolution_*_*.yaml` | 实际航点、每组仿真与规划配置快照 |
| `flight_xy.png` | 真实地图障碍高度切片及两组实际里程计轨迹 |
| `timing_comparison.png` | 地图更新与重规划平均耗时对照，单位 ms |
| `occupancy_comparison.png` | 两组起点静止预热后的占据格高度切片 |
| `resolution_*/events.json` | 到达记录、局部地图滑动证据、判定或错误原因 |
| `resolution_*/odometry.csv` | 独立订阅的实际位置与速度 |
| `resolution_*/command.csv`、`command_summary.json` | 本次指令日志及有限数值、递增时间等检查 |
| `resolution_*/time_consuming.csv` | 规划器原始耗时 |
| `resolution_*/rm_performance_log.csv`、`rm_info_log.csv` | ROG-Map 原生耗时和地图尺寸/配置 |
| `resolution_*/local_map_origins.json` | `/rog_map/map_bound` 中 Local Map Origin 的实测位置 |
| `resolution_*/occupied_initial.pcd`、`inflated_initial.pcd` | 初始占据格及膨胀格可视化快照 |
| `resolution_*/*.log`、`previous_logs/` | 本次节点日志及运行前统计日志备份 |

自动通过要求：节点正常运行；接收到非空世界系点云和有限里程计；每个目标在 90 s 内满足距离 ≤0.35 m、速度 ≤0.15 m/s，持续 1 s；实际采样位置距后处理静态点云 >0.2 m；观测到多个局部地图中心及非空占据/膨胀快照；本次指令和两类耗时 CSV 有效。失败退出非零，并保存错误原因。净空检查仅覆盖离散里程计与后处理点云，不证明连续运动、未知区域或真实机体绝对无碰撞。

地图耗时使用 `rm_performance_log.csv` 的 **Total**；规划总耗时使用 `time_consuming.csv` 的 **TOTAL_REPLAN**，两者原始单位均为秒，汇总乘 1000。子项存在包含关系，不能相加。统计保留启动与滑动开销，给出均值、P95、最大值；不要求细分辨率一定更慢，也不因一次耗时尖峰直接判导航失败。

当前点击配置 `raycasting.enable: false`，所以本次展示点命中占据、增量膨胀和滑动地图，**不能作为 miss 清空或动态障碍消失的验证**。不要把 70 m LiDAR 感知距离、50×50×6 m 局部地图和 15×15×4 m 可视化范围混为一谈。

## 地图处理与离线检查

宿主机已装 numpy 时可单独处理地图（无需 ROS）：

```bash
python3 exp/exp14/pcd_tools.py exp/exp13/runs/latest/scans.pcd /tmp/my_map.pcd \
  --leaf 0.1 --crop -20 30 -20 20 -2 8
python3 -m unittest discover -s exp/exp14 -p 'test_*.py' -v
bash -n exp/exp14/run.sh exp/exp14/container_run.sh
```

支持 ASCII 和未压缩 binary PCD，按 `FIELDS/SIZE/TYPE/COUNT` 解析，允许附加字段、不同字段顺序与数据类型；去除非有限 XYZ，输出仅保留 XYZ。明确拒绝 `binary_compressed`、截断载荷及空裁剪。无需任务书中非标准的 `POINT_SIZE`，也不会把强度或 padding 误当坐标。

失败先检查 `runs/latest/summary.json`、组内 `events.json` 及节点日志。目标净空不足时调整航点；目标超时不要扩大到达阈值来冒充成功。显存/CPU 紧张时优先不打开 RViz；0.05 m 的主栅格数量约为 0.1 m 的八倍，内存和滑动开销会显著增加。缺少 DISPLAY/X11 的纯 SSH 环境需要先提供可用的图形服务，本脚本不自动安装或配置 X server。
