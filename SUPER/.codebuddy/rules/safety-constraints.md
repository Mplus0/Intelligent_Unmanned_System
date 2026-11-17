# SUPER 项目安全约束

## 编译安全

- 编译标志包含 `-Werror=return-type`, `-Werror=unused-variable`, `-Werror=unused-but-set-variable`
- 所有函数必须显式处理返回值，不允许隐式丢弃
- 未使用的变量会导致编译失败，需要删除或使用 `(void)var` 标记

## 内存安全

- 使用 `std::shared_ptr` 管理动态资源，避免裸指针所有权传递
- 包含 Eigen 类型的类必须添加 `EIGEN_MAKE_ALIGNED_OPERATOR_NEW` 宏
- STL 容器存储 Eigen 类型时使用 `Eigen::aligned_allocator<T>`（项目已提供 `vec_E<T>` 别名）

## 无人机安全

- 轨迹规划必须包含**备用轨迹**（Backup Trajectory），确保探索轨迹失败时有安全回退
- 碰撞检测使用膨胀地图（`InfMap`），膨胀半径需大于机器人实际半径
- FSM 状态机必须保留 `EMER_STOP` 紧急停止状态作为最终安全兜底

## ROS 通信安全

- ROS1/ROS2 条件编译使用 `#ifdef USE_ROS1` / `#elif defined(USE_ROS2)`，不可混用
- 话题命名遵循 ROS 规范：全小写 + 下划线，以 `/` 开头
- 日志消息必须通过 `RosInterface` 抽象层输出，不直接使用 `std::cout`

## 文件操作安全

- 配置文件加载失败时必须有明确的错误提示和默认值回退
- 日志文件写入路径通过 `LOG_FILE_DIR` 宏获取，不使用硬编码路径
- `.gitignore` 已排除 `build/`, `devel/`, `*.bag`, `*.csv`, `*.bin`, `*.zip`, `*.ply`
