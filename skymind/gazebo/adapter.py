"""Gazebo Harmonic Transport adapter for a level velocity-controlled test model.
Run from skymind as python3 -m gazebo.adapter. No PX4 or hardware output.
A separate camera client speaks the same line protocol as bridge.py.
"""
import json
import math
import secrets
import sys
import threading
import time
from .flight import Flight

MODEL = '/model/skymind_sim'


def main(mock=False, mission=False, use_super=False):
    if not mock:
        # One velocity publisher per local Gazebo partition, including legacy clients.
        if sys.platform.startswith('linux'):
            import os, socket
            owner = socket.socket(socket.AF_UNIX)
            try:
                owner.bind('\0skymind-'+str(os.getuid())+'-'+os.getenv('GZ_PARTITION','default')[:70])
            except OSError:
                sys.exit('SkyMind: Gazebo 已有控制端，请先退出旧窗口。')
        from gz.transport13 import Node
        from gz.msgs10.odometry_pb2 import Odometry
        from gz.msgs10.twist_pb2 import Twist

        node = Node()
        pub = node.advertise(MODEL+'/cmd_vel',Twist)
    lock = threading.Lock()
    sample = None,0.,0.
    previous_stamp = None
    if mock:
        sample = (0.,0.,.12,0.),time.monotonic(),0.

    velocity=(0.,0.,0.)
    def receive(msg):
        nonlocal sample,previous_stamp,velocity
        p,q = msg.pose.position,msg.pose.orientation
        stamp = (msg.header.stamp.sec,msg.header.stamp.nsec)
        with lock:
            if previous_stamp == stamp:
                return
            previous_stamp = stamp
            norm = math.hypot(q.x,q.y,q.z,q.w)
            if not .99 < norm < 1.01 or not math.isfinite(p.z):
                sample = None,0.,0.
                return
            yaw = math.atan2(2*(q.w*q.z+q.x*q.y),1-2*(q.y*q.y+q.z*q.z))
            v = msg.twist.linear
            c,s=math.cos(yaw),math.sin(yaw)
            velocity=(c*v.x-s*v.y,s*v.x+c*v.y,v.z)
            sample = (p.x,p.y,p.z,yaw),time.monotonic(),math.hypot(v.x,v.y,v.z)

    if not mock and not node.subscribe(Odometry,MODEL+'/odometry',receive):
        raise RuntimeError('Cannot subscribe to simulator odometry')
    bridge=None
    if not mock and use_super:
        from .super_bridge import Bridge, SuperFlight
        bridge=Bridge()
        ctrl=SuperFlight(bridge)
    else:
        ctrl=Flight()
    state,pos = 'WAIT ODOM',[0.,0.,0.]
    pending = None
    done = threading.Event()
    # The local simulator clock pauses during host scheduling gaps. Gazebo's real
    # odometry and input watchdogs continue using wall time unchanged.
    sim_now = time.monotonic()

    def client():
        nonlocal pending
        try:
            while True:
                key = secrets.token_hex(8)
                started = time.monotonic()
                with lock:
                    reply = [key,state,pos,ctrl.goal]
                    if mission:
                        pose,received,speed = sample
                        reply.append(dict(phase=ctrl.phase,speed=speed,planner=bridge.status(time.monotonic()) if bridge else None,
                                          odom_valid=(pose is not None and
                                                      (mock or 0<=time.monotonic()-received<=.30))))
                print(json.dumps(reply),flush=True)
                line = sys.stdin.readline()
                if not line:
                    break
                token,signal = json.loads(line)
                now = time.monotonic()
                with lock:
                    if key != token or now-started >= (1. if mock else .30):
                        signal = 'STOP'
                    # Never overwrite a one-shot key command with the next camera frame.
                    priority = lambda s: 3 if s=='STOP' else 2 if s=='LAND' else 1 if isinstance(s,dict) or s=='TAKEOFF' else 0
                    if pending is None or priority(signal)>=priority(pending[1]):
                        pending = (sim_now if mock else now,signal)
        finally:
            done.set()

    threading.Thread(target=client,daemon=True).start()
    last_wall = time.monotonic()
    previous = (0.,0.,0.)
    try:
        while not done.wait(.02):
            with lock:
                wall = time.monotonic()
                dt = wall-last_wall
                last_wall = wall
                if mock:
                    dt = min(.05,max(1e-6,dt))
                    sim_now += dt
                    now = sim_now
                    old,_,_ = sample
                    xyz = tuple(a+b*dt for a,b in zip(old[:3],previous))
                    sample = (*xyz,0.),now,math.hypot(*previous)
                else:
                    now = wall
                pose,received,speed = sample
                if pending is not None:
                    ctrl.observe(*pending,pose)
                    pending = None
                if bridge: ctrl.velocity=velocity
                state,(forward,left,vertical) = ctrl.tick(now,dt,pose,received,speed)
                if pose and all(map(math.isfinite,pose)):
                    pos = list(pose[:3])
            previous = forward,left,vertical
            if not mock:
                cmd = Twist()
                cmd.linear.x,cmd.linear.y,cmd.linear.z = previous
                pub.publish(cmd)
    finally:
        if not mock:
            for _ in range(3):
                pub.publish(Twist())
                time.sleep(.02)
        if bridge: bridge.close()


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--mission',action='store_true',help='Include phase, speed and odometry status')
    parser.add_argument('--super',dest='use_super',action='store_true',help='Route waypoints and steering through SUPER planner container')
    parser.add_argument('--mock',action='store_true',help='Local kinematic simulation, no Gazebo connection')
    args = parser.parse_args()
    main(args.mock,args.mission,args.use_super)
