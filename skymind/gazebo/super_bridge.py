"""Host-side Gazebo tracking. Only the container imports ROS."""
import json
import math
import os
from pathlib import Path
import subprocess
import threading
import time
from .flight import Flight, STOP, Z_MIN, Z_MAX


def sparse(path, spacing=1.):
    """Retain bends and endpoints, split long straight runs into metre legs."""
    out=[path[0]]
    for i,p in enumerate(path[1:],1):
        a=out[-1]
        d=math.dist(a,p)
        if d<1e-6: continue
        if i<len(path)-1 and d<spacing:
            b=path[i+1]
            n=math.dist(b,p)
            if n==0 or sum((y-x)*(z-y) for x,y,z in zip(a,p,b))>d*n*.87:
                continue
        if i==len(path)-1 and d<.22 and len(out)>1 and math.dist(out[-2],p)<1.25:
            out.pop()
            a=out[-1]
            d=math.dist(a,p)
        count=max(1,round(d/spacing))
        out.extend(tuple(x+(y-x)*k/count for x,y in zip(a,p)) for k in range(1,count+1))
    return out


def track(pose,ref,velocity):
    vx,vy,vz=[v+2.6*(r-p) for p,r,v in zip(pose,ref,velocity)]
    scale=min(1.,1.65/max(.001,math.hypot(vx,vy)))
    c,s=math.cos(pose[3]),math.sin(pose[3])
    return (scale*(c*vx+s*vy),scale*(c*vy-s*vx),max(-1.,min(1.,vz)))


class Bridge:
    def __init__(self):
        self.code=Path(__file__).with_name('super_ros.py').read_text()
        self.proc=None
        self.ready=0
        self.ref=(0,0,STOP,STOP)
        self.sent=0
        self.retry=0
        self.closed=False
        self.connect()

    def connect(self):
        if self.closed or (self.proc and self.proc.poll() is None): return
        self.retry=time.monotonic()+2
        try:
            proc=subprocess.Popen(['docker','exec','-i','super','bash','-c',
                'source /opt/ros/humble/setup.bash && source /workspace/SUPER/install/setup.bash && exec python3 -u -c "$1"',
                'bridge',self.code],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        except OSError:
            return
        os.set_blocking(proc.stdin.fileno(),False)
        self.proc=proc
        threading.Thread(target=self.read,args=(proc,),daemon=True).start()

    def read(self,proc):
        for line in proc.stdout:
            if not line.startswith(b'['): continue
            try: row=json.loads(line)
            except ValueError: continue
            if len(row)==2: self.ready=row[0] if row[1] else 0
            elif len(row)==4 and all(map(math.isfinite,row[2]+row[3])): self.ref=row
        if self.proc is proc: self.ready=0

    def send(self,now,pose,velocity,target):
        if not self.proc or self.proc.poll() is not None:
            if now>=self.retry: self.connect()
            return False
        data=json.dumps([now,pose,velocity,target]).encode()+b'\n'
        try:
            os.write(self.proc.stdin.fileno(),data)
            if target: self.sent+=1
            return True
        except (BlockingIOError,BrokenPipeError,OSError):
            return False

    def status(self,now):
        return dict(online=now-self.ready<.55,streaming=now-self.ref[0]<.18,
                    commands=self.ref[1],goals=self.sent)

    def close(self):
        self.closed=True
        if not self.proc: return
        try: self.proc.stdin.close()
        except OSError: pass
        try: self.proc.wait(timeout=1)
        except subprocess.TimeoutExpired: self.proc.terminate()


class SuperFlight(Flight):
    velocity=STOP
    def __init__(self,bridge):
        super().__init__()
        self.bridge=bridge
        self.clear()

    def clear(self):
        self.target=None
        self.since=self.issued=0
        self.steering=False

    def enter(self,phase,now):
        super().enter(phase,now)
        self.clear()

    def observe(self,now,signal,pose):
        before=self.phase
        super().observe(now,signal,pose)
        if self.phase=='TRACE' and before!='TRACE':
            self.path=sparse(self.path)

    def tick(self,now,dt,pose,received,speed):
        state,local=super().tick(now,dt,pose,received,speed)
        if self.phase=='WAIT ODOM': return state,STOP
        online=self.bridge.status(now)['online']
        target=None
        if self.phase=='TRACE':
            if self.target!=self.goal: target=self.goal
        elif self.phase=='FLY':
            if state=='STEERING':
                dx,dy=self.xy.direction
                if not self.steering or now-self.issued>.31:
                    target=(*(max(-9.5,min(9.5,p+d*1.05)) for p,d in zip(pose,(dx,dy))),self.height)
                self.steering=True
            elif self.steering:
                self.steering=False
                target=(*(p+.22*v for p,v in zip(pose[:2],self.velocity)),self.height)
                if math.dist(target,pose[:3])<.12:
                    self.clear()
                    target=None
        if not online:
            if self.phase=='TRACE':
                self.enter('HOLD',now)
                state,local='SUPER OFFLINE',STOP
            self.clear()
            target=None
        if target is not None and math.dist(target,pose[:3])<.1:
            # SUPER ignores sub-10cm goals. Only trim the terminal residual.
            self.target=target
            self.since=now
            target=None
        if self.bridge.send(now,pose,self.velocity,target) and target:
            if self.target is None: self.since=now
            self.target=target
            self.issued=now
        if self.phase in ('CLIMB','LANDING','GROUND','HOLD'): return state,local
        hold=(0.,0.,local[2]) if self.phase=='FLY' else STOP
        if not self.target: return state,hold
        stamp,_,pos,vel=self.bridge.ref
        # SUPER snaps endpoints to 10 cm voxel centres and stops publishing
        # in WAIT_GOAL. Remove the final quantisation bias at low speed.
        if math.dist(self.target,pose[:3])<.105 and speed<.3:
            if self.phase=='FLY' and not self.steering and speed<.04:
                self.clear()
                return state,hold
            return state,track(pose,self.target,STOP)
        if stamp<self.since or now-stamp>.20:
            if math.dist(self.target,pose[:3])<.105:
                if self.phase=='FLY': self.clear()
                return state,hold
            if now-max(self.since,self.issued,stamp)>2.:
                self.enter('HOLD',now)
                return 'SUPER TIMEOUT',STOP
            return state,hold
        return state,track(pose,pos,vel)
