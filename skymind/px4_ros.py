"""Runs only inside the matching SITL container via docker exec."""
import json
import select
import sys
import rclpy
from rclpy.qos import QoSProfile, DurabilityPolicy, qos_profile_sensor_data
from drone_city_nav.msg import VehicleNavigationState, ObstacleMemoryStatus
from std_msgs.msg import String

def main():
    rclpy.init()
    node = rclpy.create_node('skymind_observer')
    data = {}
    qos = QoSProfile(depth=10, durability=DurabilityPolicy.TRANSIENT_LOCAL)
    cmd = node.create_publisher(String, '/drone_city_nav/operator_command', qos)

    def state(s):
        if s.position_valid and s.velocity_valid:
            data.update(pos=[s.position.x,s.position.y,s.position.z],
                        velocity=[s.velocity.x,s.velocity.y,s.velocity.z],
                        sim_s=s.stamp.sec+s.stamp.nanosec/1e9, armed=s.armed,
                        airborne=s.airborne, landing=s.landing)

    def tick():
        if select.select([sys.stdin], [], [], 0)[0]:
            line = sys.stdin.readline()
            if not line:
                raise SystemExit
            if line.strip() in ('home','stop','land'):
                cmd.publish(String(data=line.strip()))
        print(json.dumps(data),flush=True)
        data.pop('sim_s',None)

    node.create_subscription(VehicleNavigationState,'/drone_city_nav/vehicle_state',state,qos_profile_sensor_data)
    node.create_subscription(ObstacleMemoryStatus,'/drone_city_nav/obstacle_memory_status',
                             lambda s:data.update(cells=s.occupied_cell_count),qos_profile_sensor_data)
    node.create_timer(.1,tick)
    rclpy.spin(node)

if __name__ == '__main__':
    main()
