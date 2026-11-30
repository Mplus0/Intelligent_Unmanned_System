# SUPER 项目编码规范

## 编程语言与标准

- 使用 **C++17**，不使用 C++20 特性
- Python 脚本使用 **Python 3**
- Shell 脚本使用 **Bash**

## 文件命名

| 类型 | 规范 | 示例 |
|------|------|------|
| 核心类头文件 | `snake_case.h` | `super_planner.h`, `astar.h`, `rog_map.h` |
| 配置/工具头文件 | `snake_case.hpp` | `config.hpp`, `eigen_alias.hpp` |
| 源文件 | `snake_case.cpp` | `super_planner.cpp`, `fsm.cpp` |
| ROS 节点入口 | `{name}_ros1.cpp` / `{name}_ros2.cpp` | `fsm_node_ros1.cpp` |
| YAML 配置 | `snake_case.yaml` | `static_high_speed.yaml` |
| Launch (ROS1) | `snake_case.launch` | `click_demo.launch` |
| Launch (ROS2) | `snake_case.launch.py` | `click_demo.launch.py` |
| ROS 模板文件 | `ros1.CMakeLists.txt`, `ros1.package.xml` | 存放于 `ros/` 子目录 |

## 命名约定

### 命名空间
- 全小写 + 下划线：`super_planner`, `rog_map`, `fsm`, `path_search`

### 类名
- **PascalCase**：`SuperPlanner`, `ROGMap`, `ProbMap`, `YamlLoader`

### 成员变量
- **snake_case + 尾部下划线**：`cfg_`, `map_ptr_`, `robot_state_`, `resolution_`

### 函数/方法
- **camelCase**：`callPlanOnce()`, `updateROGMap()`, `isLineFree()`

### 局部变量/参数
- **snake_case**：`cfg_path`, `robot_r`, `goal_p`, `start_pt`

### 枚举值
- **ALL_CAPS**：`INIT`, `WAIT_GOAL`, `SUCCESS`, `FAILED`, `OCCUPIED`

### 宏
- **ALL_CAPS + 下划线**：`DEBUG_FILE_DIR(name)`, `SIGN(x)`, `USE_ROS1`

### 类型别名
- **PascalCase** 或 **snake_prefix**：`Vec3f`, `vec_Vec3f`, `PclPoint`

## Include Guards

优先使用 `#pragma once`。传统宏形式使用 `#ifndef PACKAGE_PATH_FILENAME_H` / `#define` / `#endif` 格式。

## 缩进与格式

- 使用 **4 空格** 缩进，不使用 Tab
- 类/函数左大括号**另起一行**
- if/for/while 左大括号**与关键字同行**
- 类定义结束 `};` 必须有分号

## 版权头部

每个新文件必须包含如下版权头部（继承自 GCOPTER 的文件保留其 MIT License）：

```cpp
/**
 * This file is part of SUPER
 *
 * Copyright 2025 Yunfan REN, MaRS Lab, University of Hong Kong, <mars.hku.hk>
 * Developed by Yunfan REN <renyf at connect dot hku dot hk>
 * for more information see <https://github.com/hku-mars/SUPER>.
 * If you use this code, please cite the respective publications as
 * listed on the above website.
 *
 * SUPER is free software: you can redistribute it and/or modify
 * it under the terms of the GNU Lesser General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 *
 * SUPER is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU Lesser General Public License
 * along with SUPER. If not, see <http://www.gnu.org/licenses/>.
 */
```

## 代码风格

### 成员初始化
- 优先使用 **C++11 类内初始化**：`bool flag_{false};`
- 构造函数使用**初始化列表**：`: cfg_(cfg), map_(map) {}`

### 智能指针
- 使用 `std::shared_ptr` 和 `std::make_shared`
- 为类定义 `using Ptr = std::shared_ptr<ClassName>;` 别名

### Eigen 类型
- 必须包含 `EIGEN_MAKE_ALIGNED_OPERATOR_NEW` 宏
- 使用项目自定义别名 (`Vec3f`, `vec_Vec3f` 等)，而非原始 Eigen 类型

### 注释
- 使用英文注释
- 文件头使用 Doxygen 风格 `/** ... */`
- 行内注释使用 `//`
- 日志输出格式：`fmt::print(fg(color), " -- [ClassName] message\n")`

## ROS1/ROS2 双平台

### 编译时条件
```cpp
#ifdef USE_ROS1
    // ROS1 代码
#elif defined(USE_ROS2)
    // ROS2 代码
#endif
```

### 文件组织
- ROS 入口文件命名 `*_ros1.cpp` / `*_ros2.cpp`
- ROS 适配层置于 `ros_interface/ros1/` 和 `ros_interface/ros2/`
- 消息定义分目录 `msg/` (ROS1) 和 `ros2_msg/` (ROS2)

### 构建模板
- `ros/ros1.CMakeLists.txt` 和 `ros/ros2.CMakeLists.txt`
- `ros/ros1.package.xml` 和 `ros/ros2.package.xml`
- 通过 `scripts/select_ros_version.sh ROS1` 或 `ROS2` 切换

## CMake 规范

- `cmake_minimum_required(VERSION 3.5)`
- C++ 标准：`set(CMAKE_CXX_STANDARD 17)`
- 编译模式：**Release**，标志 `-O3 -Wall -g -fPIC`
- 使用 `file(GLOB_RECURSE srcs ...)` 收集源文件
- 核心库编译为**静态库**：`add_library(name STATIC ...)`
