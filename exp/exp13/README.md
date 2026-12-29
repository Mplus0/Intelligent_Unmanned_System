# 实验十三 FAST-LIO2 数据回放与建图验收

本实验使用仓库中的主楼室外 Livox 数据，在已有 ROS 2 Humble Docker 环境中完成定位、建图、地图保存与性能检查。不需要连接雷达。两份原始 Word 文档作为参考保留；本目录脚本和说明对应当前仓库的实际路径与配置。

## 一条命令验收

在仓库根目录执行：

```bash
bash exp/exp13/run.sh
```

默认完整回放约 2 分 21 秒，随后导出结果，成功打印 `PASS：实验十三验收通过` 并返回退出码 0；失败返回非零退出码。首次执行还需要转换数据，通常额外几十秒。依赖已有镜像 `super-humble:lab10`、Docker 运行权限，以及宿主机 Python 3、venv、flock；首次安装 Python 转换依赖需要联网，版本固定在 requirements.txt。

在本机图形终端中同步查看 RViz：

```bash
bash exp/exp13/run.sh --rviz
```

现有 `exp13.rviz` 已直接调整为参考图风格：黑底、X 坐标彩虹着色、1.5 像素点、斜侧视角，默认隐藏轨迹与坐标轴。启动仍使用上面的 `--rviz` 命令，不需要选择额外配置。回放和验收结束后保留窗口，可旋转、缩放和截图，直到手动关闭窗口或在终端按 Ctrl+C。

图形模式需要有效的 DISPLAY 和 xauth，使用软件 OpenGL，不依赖 NVIDIA 容器支持。配置使用世界坐标系 `camera_init`，固定 X=-10~80 m 的着色范围以避免逐帧变色；点云的 `Decay Time` 设为很大的正数以保留整段地图。RViz 中 0 表示仅显示最新一帧。在 Displays 中仍可启用 TF、Odometry 和 Path；需要按高度着色时将 Axis 改为 Z 并重新设定范围。

参考图窗口标题为 PCD viewer。单凭截图无法确定原程序选择了哪个坐标轴；当前配置按图中横向彩虹渐变采用 X 轴映射，不代表点云携带了真实 RGB 颜色。开始回放、完成初始化前没有 TF 属于等待状态。自动验收不代替对重影、局部结构和轨迹合理性的人工检查。

## 输入数据与适配

原始数据：`datasets/outdoor_Mainbuilding_10hz_2020-12-24-16-38-00.bag`，约 626 MiB，时长 141.29 秒。只有两路原始数据：

| 话题 | 原始消息类型 | 条数 | 平均频率 |
| --- | --- | ---: | ---: |
| `/livox/lidar` | `livox_ros_driver/CustomMsg` | 1414 | 10.01 Hz |
| `/livox/imu` | `sensor_msgs/Imu` | 28595 | 202.38 Hz |

适配方式：

1. 使用仓库现有 FAST_LIO 和镜像内的 Livox 驱动，无需再创建指导书中的 `~/FAST_LIO` 或 `~/fastlio_ws`。
2. 用 rosbags 0.10.11 将 ROS1 数据转换为 Humble 可读的 rosbag2 SQLite/v8；从 bag 中注册自定义消息定义，转换 ROS1 Header，并以 `livox_ros_driver2/msg/CustomMsg` 写出消息定义和类型。保留消息内容与记录时间戳，不通过直接修改数据库类型冒充转换。转换结果缓存在 `datasets/`，源文件大小与修改时间一致时复用。
3. 使用 `FAST_LIO/config/avia.yaml` 的 Livox 配置与外参，匹配 `/livox/lidar`、`/livox/imu`，不使用 Ouster 配置。bag 元数据不能独立证明外参正确，地图质量仍需观察。
4. 在每次结果目录生成独立配置，开启 `publish.path_en` 和运行耗时日志；输出经过 FAST-LIO 表面降采样的世界系点云，降低显示与保存开销，不改动通用配置。
5. 上游源码的 PCD 缓存累积逻辑被注释，因此关闭其内置保存，用独立订阅程序流式保存 `/cloud_registered` 为二进制 XYZ PCD，避免在内存中缓存完整地图。保存结果为累计配准帧，可能有重复点，不是去重后的 ikd-Tree 地图。
6. 启动专用容器，挂载源码、实验目录与数据；使用独立 ROS domain 113，等待算法话题就绪再回放。全流程加锁，防止同时运行造成日志互相覆盖。

转换实现参考 [Rosbags 转换文档](https://ternaris.gitlab.io/rosbags/topics/convert.html) 和 [类型系统文档](https://ternaris.gitlab.io/rosbags/topics/typesys.html)。

## 验收内容与结果

每次生成 `exp/exp13/runs/时间戳/`，`runs/latest/` 指向最近完成的一次运行。数据和运行结果均不纳入 Git。

| 文件 | 用途 |
| --- | --- |
| `summary.json` | 验收判定、输出帧数、频率、平均处理耗时、轨迹长度和端点距离 |
| `scans.pcd` | 二进制 XYZ 累计世界系点云，可用 PCL 或 CloudCompare 打开 |
| `trajectory.tum` | 时间戳、位置和四元数轨迹 |
| `trajectory.png` | 轨迹俯视图 |
| `map_xy.png` | 累计点云俯视预览，颜色表示高度 |
| `processing_time.csv` | FAST-LIO 原始逐帧处理耗时，时间单位为秒 |
| `mapping.log`、`playback.log` | 算法和回放日志 |
| `avia_exp13.yaml` | 本次实际使用的配置 |

通过条件：算法和回放正常结束；定位帧、点云帧及定位时间覆盖率均至少达到输入的 90%；定位数值有限且时间递增；输出坐标系正确；有轨迹输出；PCD 至少有一万个点；算法平均每帧处理时间小于 100 ms（10 Hz 帧周期）。处理时间统计来自 FAST-LIO 内部日志，不包含外部地图保存和 RViz 渲染开销。

输入无真值，因此不计算 ATE，也不把端点距离自动作为漂移。只有先确认路线确实回到起点，才可将端点偏差作为闭环漂移的近似；论文中的 0.14 m 不是这份数据的验收阈值。

课程交付包括：RViz/地图观察截图、地图与轨迹、实验记录表中的频率和耗时、精度评估的适用条件，以及指导书中的六道思考题。降采样参数 A/B 比较是选做项。

## 排查与重建

失败时先查看最近结果的 `summary.json`、`mapping.log` 和 `playback.log`。转换中断留下 `.partial` 目录时，检查并删除该未完成目录后重试，不删除原始 bag。首次运行若未编译，脚本自动构建 FAST_LIO；已有编译产物需要因源码修改重建时：

```bash
docker run --rm --user "$(id -u):$(id -g)" \
  -e EXP13_REBUILD=1 -e ROS_DOMAIN_ID=113 -e ROS_LOCALHOST_ONLY=1 \
  -v "$PWD/FAST_LIO:/workspace/FAST_LIO" \
  -v "$PWD/exp/exp13:/workspace/exp13" \
  -v "$PWD/datasets:/workspace/datasets" \
  super-humble:lab10 bash /workspace/exp13/container_run.sh
```

原始 Docker 构建与 Livox 依赖说明见 [docker/README.md](../../docker/README.md)。
