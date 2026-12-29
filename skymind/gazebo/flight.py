"""Local Gazebo kinematic demonstration only. Pose and path are world metres."""
import math
from .velocity import Velocity, ZERO

Z_MIN, Z_MAX = .3, 4.2
STOP = (0., 0., 0.)


def stroke(points, span=4.):
    """Convert screen pixels to an anchored, bounded, evenly sampled single stroke."""
    if not 0.5 <= span <= 6 or len(points)>1500:
        raise ValueError('invalid scale or sample count')
    clean = []
    for x,y in points:
        if not all(map(math.isfinite,(x,y))):
            raise ValueError('bad point')
        if not clean or math.dist(clean[-1],(x,y)) >= 4:
            clean.append((x,y))
    if len(clean)<2:
        raise ValueError('draw a longer stroke')
    xs,ys = zip(*clean)
    extent = max(max(xs)-min(xs),max(ys)-min(ys))
    if extent < 40:
        raise ValueError('draw a longer stroke')
    path = [(0.,0.)]
    for x,y in clean[1:]:
        b = ((x-xs[0])*span/extent,(ys[0]-y)*span/extent)
        a = path[-1]
        length = math.dist(a,b)
        if length < .075:
            continue
        count = math.ceil(length/.14)
        for i in range(1,count+1):
            path.append(tuple(u+(v-u)*i/count for u,v in zip(a,b)))
    if len(path)>500:
        raise ValueError('stroke too complex')
    return path


class Flight:
    height = 1.5
    floor = .12

    def __init__(self):
        self.xy = Velocity()
        self.phase = 'WAIT ODOM'
        self.last_frame = self.started = self.stable = None
        self.path = []
        self.index = 0
        self.goal = None
        self.message = ''

    def enter(self, phase, now):
        self.phase, self.started, self.stable = phase,now,None
        self.xy.reset()
        self.xy.ref = ZERO
        self.goal = None
        self.message = ''
        self.path = []
        self.index = 0

    def observe(self, now, signal, pose):
        self.last_frame = now
        if pose is None or self.phase == 'WAIT ODOM':
            return
        if signal == 'STOP':
            self.enter('HOLD' if pose[2]>self.floor+.05 else 'GROUND',now)
        elif signal == 'TAKEOFF' and self.phase in ('GROUND','HOLD'):
            self.height = 1.5
            self.enter('CLIMB',now)
        elif signal == 'LAND' and self.phase not in ('GROUND','LANDING'):
            self.enter('LANDING',now)
        elif self.phase == 'FLY':
            if isinstance(signal,dict) and 'keyboard' in signal:
                self.message = ''
                self.xy.keyboard(now,signal['keyboard'])
            elif isinstance(signal,dict) and ('stroke' in signal or 'path' in signal):
                self.xy.reset()
                self.xy.ref = ZERO
                try:
                    if 'path' in signal:
                        route = [tuple(p) for p in signal['path']]
                        if (not 1<=len(route)<=500 or any(len(p) not in (2,3) or not
                                all(type(v) in (int,float) and math.isfinite(v) for v in p)
                                for p in route)):
                            raise ValueError('invalid preview path')
                        if math.dist(pose[:len(route[0])],route[0])>.35:
                            raise ValueError('preview start no longer matches position')
                    else:
                        route = [(pose[0]+x,pose[1]+y) for x,y in stroke(signal['stroke'])]
                    if any(max(map(abs,p[:2]))>9.5 or (len(p)==3 and not Z_MIN<=p[2]<=Z_MAX) for p in route):
                        raise ValueError('out of bounds')
                except (ValueError, TypeError, OverflowError):
                    self.message = 'INVALID PATH'
                    return
                self.enter('TRACE',now)
                altitude = self.height
                for point in route:
                    if len(point)==3:
                        altitude = point[2]
                    self.path.append((*point[:2],altitude))
            else:
                if signal == 'Open_Palm':
                    self.message = ''
                self.xy.observe(now,signal)

    def tick(self, now, dt, pose, received, speed):
        if (pose is None or not 0<=now-received<=.30 or not 0<dt<=.15
                or not all(map(math.isfinite,(*pose,speed)))):
            self.enter('WAIT ODOM',now)
            return 'WAIT ODOM',STOP
        x,y,z,yaw = pose
        if self.phase == 'WAIT ODOM':
            self.enter('GROUND' if z<=self.floor+.05 else 'HOLD',now)
        if self.phase in ('GROUND','HOLD'):
            return self.phase,STOP
        if self.last_frame is None or not 0<=now-self.last_frame<=.30:
            self.enter('HOLD',now)
            return 'INPUT LOST',STOP
        if max(abs(x),abs(y))>=10 or (z>Z_MAX+.1 and self.phase!='LANDING'):
            self.enter('HOLD',now)
            return 'LIMIT',STOP
        target = self.floor if self.phase=='LANDING' else self.height
        err = target-z
        vz = max(-.55,min(.7,2*err))
        if self.phase in ('CLIMB','LANDING'):
            if now-self.started>12:
                self.enter('HOLD',now)
                return 'VERTICAL TIMEOUT',STOP
            if abs(err)<.035 and speed<.10:
                if self.stable is None:
                    self.stable=now
                if now-self.stable>=.4:
                    self.enter('GROUND' if self.phase=='LANDING' else 'FLY',now)
                    return self.phase,STOP
            else:
                self.stable=None
            return self.phase,(0.,0.,vz)
        if self.phase!='TRACE' and abs(err)>.35:
            self.enter('HOLD',now)
            return 'ALTITUDE ERROR',STOP
        if self.phase=='TRACE':
            if now-self.started>120:
                self.enter('HOLD',now)
                return 'TRACE TIMEOUT',STOP
            # Advance in order, even when the final point equals the first.
            while self.index<len(self.path)-1 and math.dist((x,y,z),self.path[self.index])<.23:
                self.index+=1
            self.goal = self.path[self.index]
            dx,dy=self.goal[0]-x,self.goal[1]-y
            dz=self.goal[2]-z
            d=math.hypot(dx,dy,dz)
            if self.index==len(self.path)-1 and d<.08 and speed<.12:
                if self.stable is None:
                    self.stable=now
                if now-self.stable>=.4:
                    self.height=self.goal[2]
                    self.enter('FLY',now)
                    self.message='TRACE DONE'
                    return self.message,STOP
            else:
                self.stable=None
            factor=min(3.,.9/max(d,1e-6),(.7 if dz>0 else .55)/max(abs(dz),1e-6))
            vz=dz*factor
            c,s=math.cos(yaw),math.sin(yaw)
            return f'TRACE {self.index+1}/{len(self.path)}',((dx*c+dy*s)*factor,(dy*c-dx*s)*factor,vz)
        status,xy=self.xy.tick(now,dt,(x,y,yaw),received)
        return self.message or status,(*xy,vz)
