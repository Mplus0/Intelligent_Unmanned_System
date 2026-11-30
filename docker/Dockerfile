FROM osrf/ros:humble-desktop-jammy

# 使用 HTTPS 避免 HTTP 中间缓存返回过期索引；保留基础镜像中的签名密钥。
ARG ROS_APT_MIRROR=https://mirrors.tuna.tsinghua.edu.cn/ros2/ubuntu
ARG UBUNTU_APT_MIRROR=https://mirrors.tuna.tsinghua.edu.cn/ubuntu
RUN for source_file in /etc/apt/sources.list /etc/apt/sources.list.d/*.list /etc/apt/sources.list.d/*.sources; do \
        if [ -f "$source_file" ]; then \
            sed -i \
                -e 's/^Types: deb deb-src$/Types: deb/' \
                -e '/^[[:space:]]*deb-src /d' \
                -e "s|http://packages.ros.org/ros2/ubuntu|${ROS_APT_MIRROR}|g" \
                -e "s|http://archive.ubuntu.com/ubuntu|${UBUNTU_APT_MIRROR}|g" \
                -e "s|http://security.ubuntu.com/ubuntu|${UBUNTU_APT_MIRROR}|g" \
                -e 's|http://ports.ubuntu.com/ubuntu-ports|https://ports.ubuntu.com/ubuntu-ports|g' \
                "$source_file"; \
        fi; \
    done

RUN rm -rf /var/lib/apt/lists/* \
    && apt-get -o Acquire::Retries=3 -o Acquire::http::No-Cache=true \
        -o Acquire::https::No-Cache=true -o APT::Update::Error-Mode=any update \
    && apt-get -o Acquire::Retries=3 install -y --no-install-recommends \
    build-essential cmake git python3-colcon-common-extensions \
    libglfw3-dev libglew-dev libncurses5-dev libncursesw5-dev \
    libeigen3-dev libdw-dev libyaml-cpp-dev libomp-dev libfmt-dev \
    ros-humble-pcl-ros ros-humble-pcl-conversions \
    ros-humble-tf2-eigen ros-humble-mavros-msgs \
    libgl1-mesa-dri mesa-utils \
    && ln -sfn /usr/include/eigen3/Eigen /usr/include/Eigen \
    && rm -rf /var/lib/apt/lists/*

# FAST_LIO 的 Livox 依赖固定到源码提交，随镜像保留。
ARG LIVOX_SDK2_REV=c0796f04c143143899c87a773d9f6b7136453c0b
ARG LIVOX_DRIVER2_REV=21445540f0d100dc86a7e6df312dd70bbdb4afdf
RUN apt-get -o Acquire::Retries=3 -o APT::Update::Error-Mode=any update \
    && apt-get -o Acquire::Retries=3 install -y --no-install-recommends \
        libapr1-dev ros-humble-ament-cmake-auto \
    && rm -rf /var/lib/apt/lists/*

RUN git init -q /tmp/Livox-SDK2 \
    && git -C /tmp/Livox-SDK2 remote add origin https://github.com/Livox-SDK/Livox-SDK2.git \
    && git -C /tmp/Livox-SDK2 fetch --depth 1 origin "${LIVOX_SDK2_REV}" \
    && git -C /tmp/Livox-SDK2 checkout --detach FETCH_HEAD \
    && cmake -S /tmp/Livox-SDK2 -B /tmp/Livox-SDK2/build -DCMAKE_BUILD_TYPE=Release \
    && cmake --build /tmp/Livox-SDK2/build --parallel 2 \
    && cmake --install /tmp/Livox-SDK2/build \
    && ldconfig \
    && rm -rf /tmp/Livox-SDK2

RUN git init -q /opt/livox_ws/src/livox_ros_driver2 \
    && git -C /opt/livox_ws/src/livox_ros_driver2 remote add origin https://github.com/Livox-SDK/livox_ros_driver2.git \
    && git -C /opt/livox_ws/src/livox_ros_driver2 fetch --depth 1 origin "${LIVOX_DRIVER2_REV}" \
    && git -C /opt/livox_ws/src/livox_ros_driver2 checkout --detach FETCH_HEAD \
    && cp /opt/livox_ws/src/livox_ros_driver2/package_ROS2.xml /opt/livox_ws/src/livox_ros_driver2/package.xml \
    && /bin/bash -c 'source /opt/ros/humble/setup.bash && cd /opt/livox_ws && CMAKE_BUILD_PARALLEL_LEVEL=2 MAKEFLAGS=-j2 colcon build --merge-install --cmake-args -DROS_EDITION=ROS2 -DDISTRO_ROS=humble -DBUILD_TESTING=OFF' \
    && rm -rf /opt/livox_ws/build /opt/livox_ws/log

ARG USER_UID=1000
ARG USER_GID=1000
RUN if ! getent group "${USER_GID}" >/dev/null; then \
        groupadd --gid "${USER_GID}" rosdev; \
    fi \
    && useradd --uid "${USER_UID}" --gid "${USER_GID}" \
        --create-home --shell /bin/bash rosdev

ENV HOME=/home/rosdev
USER rosdev
