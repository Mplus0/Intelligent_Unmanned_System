FROM ubuntu:24.04
COPY gazebo.gpg /usr/share/keyrings/gazebo.gpg
RUN export DEBIAN_FRONTEND=noninteractive && apt-get update && apt-get install -y --no-install-recommends ca-certificates && \
    echo "deb [signed-by=/usr/share/keyrings/gazebo.gpg] https://packages.osrfoundation.org/gazebo/ubuntu-stable noble main" >/etc/apt/sources.list.d/gazebo.list && \
    apt-get update && apt-get install -y --no-install-recommends gz-sim8-cli libgz-sim8-plugins libgz-physics7-dartsim python3-gz-transport13 python3-gz-msgs10 python3-protobuf && rm -r /var/lib/apt/lists/*
WORKDIR /sim
