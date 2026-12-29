"""Simulation-only XY velocity reference, metres and monotonic seconds."""
from math import cos, sin, hypot, isfinite, sqrt

ZERO = (0., 0.)


class Velocity:
    # Initial simulation tuning. A fresh palm is required after sustained input loss.
    speed = 1.6
    acceleration = 2.5
    braking = 4.
    limit = 10.
    freshness = .30

    def __init__(self):
        self.ref = ZERO
        self.palm = self.armed = self.last = self.aim = None
        self.direction = ZERO
        self.moving = False
        self.lost = None

    def reset(self):
        self.palm = self.armed = self.aim = None
        self.direction = ZERO
        self.moving = False
        self.lost = None

    def keyboard(self, now, direction):
        # Explicit keyboard input needs no gesture dwell. Keep tick's limits and watchdog.
        self.reset()
        self.last = now
        if direction in ([1,0],[-1,0],[0,1],[0,-1]):
            self.direction = tuple(direction)
            self.moving = True

    def observe(self, now, signal):
        """Called once per camera frame, never from repeated timer ticks."""
        if self.last is None or not 0 < now-self.last <= self.freshness:
            self.reset()
        self.last = now
        if signal == 'Open_Palm':
            if self.palm is None:
                self.reset()
                self.palm = now
            if now-self.palm >= .3:
                self.armed = now
            return
        self.palm = None
        if self.armed is None:
            self.reset()
            return
        if signal in ('Missing', 'Transition', 'None', None) and (self.moving or signal=='Missing'):
            if self.lost is None:
                self.lost = now
            if now-self.lost > .15:
                self.reset()
            return
        if self.lost is not None and now-self.lost > .15:
            self.reset()
            return
        self.lost = None
        if not self.moving and now-self.armed > 1.2:
            self.reset()
            return
        if not self.moving and signal in ('Transition','None'):
            self.aim = None
            return
        if not (isinstance(signal,(tuple,list)) and len(signal)==2
                and all(type(v) in (int,float) and -1 <= v <= 1 for v in signal)
                and .8 <= hypot(*signal) <= 1.2):
            self.reset()
            return
        length = hypot(*signal)
        direction = tuple(v/length for v in signal)
        if not self.moving:
            if self.aim is None or sum(a*b for a,b in zip(direction,self.aim[1])) < .9:
                self.aim = now,direction
            self.moving = now-self.aim[0] >= .18
        elif sum(a*b for a,b in zip(self.direction,direction)) > -.9:
            blend = tuple(.55*a+.45*b for a,b in zip(self.direction,direction))
            direction = tuple(v/hypot(*blend) for v in blend)
        self.direction = direction

    def tick(self, now, dt, pose, received):
        """Return state and body-frame (forward, left) for a level simulated vehicle.
        Pose is (world x, world y, yaw radians). No vertical or yaw commands.
        """
        if (pose is None or not 0 <= now-received <= self.freshness or
                not 0 < dt <= .15 or not all(map(isfinite,pose))):
            self.reset()
            self.ref = ZERO
            return 'WAIT ODOM', ZERO
        x,y,yaw = pose
        if self.last is None or not 0 <= now-self.last <= self.freshness:
            self.reset()
        if max(abs(x),abs(y)) >= self.limit:
            self.reset()
            self.ref = ZERO
            return 'LIMIT', ZERO
        target = ZERO
        if self.lost is not None and now-self.lost > .15:
            self.reset()
        steering = self.moving and self.lost is None
        if steering:
            # Slow before the world-frame bound using remaining distance on each axis.
            def component(p,d):
                distance = self.limit - .2 - (p if d>0 else -p)
                cap = sqrt(2*self.braking*max(0.,distance))
                return max(-cap,min(cap,self.speed*d))
            target = component(x,self.direction[0]),component(y,self.direction[1])
        delta = tuple(a-b for a,b in zip(target,self.ref))
        rate = self.braking if not steering else self.acceleration
        gain = min(1.,rate*dt/max(1e-9,hypot(*delta)))
        vx,vy = self.ref = tuple(v+gain*d for v,d in zip(self.ref,delta))
        state = 'STEERING' if steering else ('READY' if self.armed is not None else 'SHOW PALM')
        if not steering and hypot(vx,vy)>.01:
            state = 'BRAKING'
        return state,(cos(yaw)*vx+sin(yaw)*vy,-sin(yaw)*vx+cos(yaw)*vy)
