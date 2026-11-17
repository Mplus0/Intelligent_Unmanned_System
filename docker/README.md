# Docker 实验环境

当前配置服务于实验十的 SUPER 与 FAST_LIO：镜像基于 `osrf/ros:humble-desktop-jammy`，安装编译工具、PCL、Eigen、OpenGL、YAML 及 ROS 依赖。2026-11-17 已成功构建 `super-humble:lab10` 镜像，并完成容器内 SUPER（6 个包）、FAST_LIO（1 个包）编译；仿真与雷达运行待实际使用时验证。

ROS 2 环境不安装 `ros-humble-rosfmt`：当前软件源中没有该包，SUPER 的 ROS 2 构建配置也未声明该依赖。镜像安装 `libfmt-dev` 提供系统 fmt 头文件；部分模块还自带 fmt 代码。

APT 默认使用清华 ROS 2 与 Ubuntu HTTPS 镜像（Ubuntu ports 使用官方 HTTPS 源），保留基础镜像的签名密钥与完整性校验，并在更新前清理索引、启用下载重试。仅安装二进制包，因此关闭 `deb-src` 索引。这样可避开本机网络中 HTTP 缓存导致的 `File has unexpected size` 错误。需要更换镜像时，可在构建命令后添加 `--build-arg ROS_APT_MIRROR=https://你的镜像/ros2/ubuntu` 或 `--build-arg UBUNTU_APT_MIRROR=https://你的镜像/ubuntu`。

## 文件与目录

| 文件 | 用途 |
| --- | --- |
| `Dockerfile` | 系统与 ROS 2 Humble 依赖；依赖变动后重新构建镜像 |
| `compose.yaml` | `super` 服务、用户映射、源码挂载和图形环境变量 |
| `enter.sh` | 获取当前用户 UID/GID、使用构建缓存准备镜像、生成临时 X11 授权，启动交互容器并在退出后清理授权文件 |

构建上下文为 `docker/`，源码通过绑定挂载提供，无需复制进镜像。宿主机 `SUPER/` 映射为容器 `/workspace/SUPER`，`FAST_LIO/` 映射为 `/workspace/FAST_LIO`；源码修改与构建产物会保留在宿主机对应目录中。容器默认工作目录为 `/workspace/SUPER`，可用 `cd /workspace/FAST_LIO` 切换到 FAST_LIO。

## 构建与进入

在仓库根目录执行，要求宿主机已安装 Docker Engine 与 Compose 插件，且当前用户可以运行 Docker：

```bash
docker compose -f docker/compose.yaml build
bash docker/enter.sh
```

图形入口要求在 Ubuntu 本机桌面终端运行，`DISPLAY` 有效并已安装 `xauth`（缺少时执行 `sudo apt install xauth`）。脚本读取当前桌面的 X11 授权；Wayland 会话需提供可用的 XWayland 显示。当前启用本机 NVIDIA GPU，通过 `gpus: all`、NVIDIA graphics/display 能力和 PRIME render offload，为 RViz 与仿真器提供硬件 OpenGL 渲染；宿主机需已安装 NVIDIA 驱动和 NVIDIA Container Toolkit。

GPU 配置修改后退出旧容器，再运行 `bash docker/enter.sh` 创建新容器即可，无需重建镜像或重新编译工作空间。容器中执行 `glxinfo -B` 可查看实际渲染器。SUPER 规划、建图与 FAST_LIO 算法仍在 CPU 上计算。

服务配置 `ipc: host`，供 GLFW / Mesa 与宿主机 X11 共享内存。若仿真器报 `MIT-SHM` / `X_ShmPutImage BadValue` 并退出，RViz 会因缺少仿真数据而空白；修改 IPC 配置后需退出旧容器再通过入口脚本创建新容器，无需重建镜像。

容器名与主机名均为 `super`，用户名为 `rosdev`，终端显示为 `rosdev@super`。入口脚本把宿主机 UID/GID 传给镜像构建，使挂载目录的文件权限保持一致；已有依赖层会复用缓存。用户主目录为 `/home/rosdev`，退出后该目录中未挂载的文件会随临时容器删除。

仅进入命令行、无需 RViz 或图形仿真时：

```bash
SUPER_UID="$(id -u)" SUPER_GID="$(id -g)" \
  docker compose -f docker/compose.yaml run --build --rm --name super super bash
```

## 容器内构建与仿真

当前 SUPER 已有 ROS 2 配置和本地修复。以下命令在容器内执行：

```bash
cd /workspace/SUPER
source /opt/ros/humble/setup.bash
CMAKE_BUILD_PARALLEL_LEVEL=2 MAKEFLAGS=-j2 colcon build --symlink-install \
  --base-paths mars_uav_sim rog_map super_planner mission_planner --executor sequential
source install/setup.bash
ros2 launch mission_planner click_demo.launch.py
```

其他场景入口为 `benchmark_dense.launch.py` 和 `banchmark_high_speed.launch.py`（当前源码文件名为 `banchmark`）。使用 Ctrl+C 停止仿真，执行 `exit` 退出容器。重新进入容器后需再次加载 ROS 与工作空间环境。

SUPER 的 `scripts/select_ros_version.sh` 会覆盖各包根目录的 `CMakeLists.txt` 和 `package.xml`。当前已选择 ROS 2，保留本地修复时不要直接重复切换；需要切换版本时先检查差异。

### FAST_LIO

镜像从固定提交构建 Livox-SDK2（`/usr/local/lib`）和 `livox_ros_driver2`（`/opt/livox_ws/install`），无需在挂载的 FAST_LIO 源码中另放驱动。进入新镜像容器后，在独立终端执行：

```bash
source /opt/livox_ws/install/setup.bash
cd /workspace/FAST_LIO
CMAKE_BUILD_PARALLEL_LEVEL=2 MAKEFLAGS=-j2 colcon build --symlink-install \
  --base-paths . --executor sequential
source install/setup.bash
```

驱动工作空间的 `setup.bash` 会同时加载 ROS 2 Humble。启动 FAST_LIO 前也需加载该驱动环境和 FAST_LIO 的 `install/setup.bash`；雷达参数与启动方式见 [FAST_LIO 说明](../FAST_LIO/README.md)。

## 本机配置与后续接入

可在 `docker/.env` 设置 `SUPER_UID`、`SUPER_GID` 等 Compose 变量；该文件被忽略。`enter.sh` 会根据当前用户覆盖 UID/GID，并临时设置 `SUPER_XAUTH`。镜像中新增依赖后，重新执行构建命令。

构建阶段使用宿主机网络，并通过构建参数读取宿主机的 `HTTP_PROXY`、`HTTPS_PROXY`、`NO_PROXY`（兼容小写变量），方便访问 GitHub 和使用本机代理。这些代理参数不写入运行容器的环境变量；运行容器仍使用 Compose 默认网络。

当前 `super` 服务已同时挂载 `SUPER/` 与 `FAST_LIO/`，镜像包含 Livox 驱动依赖；雷达设备、跨容器 ROS 网络和数据回放待实际使用时配置。FAST_LIO 内部 `include/ikd-Tree` 子模块需保持完整。两个项目应在各自目录中独立构建。RDK X5 相机仍按 [板端说明](../rdk_x5_ws/README.md) 在开发板运行。

构建目录 `build/`、`install/`、`log/` 和运行数据不提交；SUPER 源码中的日志分析脚本与仿真地图保留。不要将宿主机旧环境的构建缓存混用于容器构建。
