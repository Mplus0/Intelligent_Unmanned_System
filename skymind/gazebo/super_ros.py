"""Runs under Humble in the SUPER container. One line per odometry tick."""
import json
import math
import struct
import sys
import time
import rclpy
from geometry_msgs.msg import PoseStamped
from mars_quadrotor_msgs.msg import PositionCommand
from nav_msgs.msg import Odometry
from sensor_msgs.msg import PointCloud2, PointField


def main():
    rclpy.init()
    node=rclpy.create_node('skymind_warehouse')
    odom=node.create_publisher(Odometry,'/lidar_slam/odom',1)
    goal=node.create_publisher(PoseStamped,'/goal_pose',1)
    cloud=node.create_publisher(PointCloud2,'/cloud_registered',1)
    count=0
    def reference(msg):
        nonlocal count
        count+=1
        p,v=msg.position,msg.velocity
        print(json.dumps([time.monotonic(),count,[p.x,p.y,p.z],[v.x,v.y,v.z]]),flush=True)
    sub=node.create_subscription(PositionCommand,'/planning/pos_cmd',reference,1)
    # Non-empty XYZI heartbeat outside the flight envelope, not a sensed map.
    pc=PointCloud2(height=1,width=4,point_step=16,row_step=64,is_dense=True)
    pc.fields=[PointField(name=n,offset=i*4,datatype=PointField.FLOAT32,count=1)
               for i,n in enumerate(('x','y','z','intensity'))]
    pc.data=b''.join(struct.pack('<ffff',x,y,1.,1.) for x in (-12,12) for y in (-12,12))
    last=0
    for line in sys.stdin:
        now=time.monotonic()
        stamp,pose,vel,target=json.loads(line)
        if now-stamp>.22: continue
        x,y,z,yaw=pose
        msg=Odometry()
        msg.header.frame_id='world'
        msg.child_frame_id='skymind_sim'
        msg.header.stamp=node.get_clock().now().to_msg()
        p,q=msg.pose.pose.position,msg.pose.pose.orientation
        p.x,p.y,p.z=x,y,z
        q.z,q.w=math.sin(yaw/2),math.cos(yaw/2)
        v=msg.twist.twist.linear
        v.x,v.y,v.z=vel
        odom.publish(msg)
        if now-last>=.1:
            last=now
            pc.header=msg.header
            cloud.publish(pc)
            ready=bool(odom.get_subscription_count() and cloud.get_subscription_count()
                       and goal.get_subscription_count() and node.count_publishers('/planning/pos_cmd'))
            print(json.dumps([now,ready]),flush=True)
        if target:
            g=PoseStamped()
            g.header=msg.header
            g.pose.orientation.w=1.
            g.pose.position.x,g.pose.position.y,g.pose.position.z=map(float,target)
            goal.publish(g)
        rclpy.spin_once(node,timeout_sec=0)


if __name__=='__main__':
    main()
