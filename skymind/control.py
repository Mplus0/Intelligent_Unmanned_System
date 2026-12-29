"""One world-frame step per deliberate gesture, simulation only."""
import math

MOVES = {'Thumb_Up': (0, 1), 'Thumb_Down': (0, -1),
         'Pointing_Up': (-1, 0), 'Victory': (1, 0)}


class Controller:
    def __init__(self):
        self.goal = self.last = self.settled = self.failed = None
        self.reset()

    def reset(self):
        self.ready = False
        self.label = None

    def update(self, now, label, pos, speed, valid=True):
        if self.failed:
            return self.failed, None
        gap = self.last is not None and now - self.last > .45
        self.last = now
        if gap or not valid or not all(map(math.isfinite, (*pos, speed))):
            self.reset()
            self.settled = None
            return 'WAIT FOR LINK', None
        if self.goal:
            if now - self.sent > 30:
                self.failed = 'TIMEOUT - CHECK SIM'
                return self.failed, None
            if math.dist(pos, self.goal) <= .35 and speed <= .15:
                if self.settled is None:
                    self.settled = now
                if now - self.settled >= 1:
                    self.goal = self.settled = None
                    return 'ARRIVED', None
            else:
                self.settled = None
            return 'MOVING', None
        if speed > .15 or abs(pos[2] - 1.5) > .35:
            self.reset()
            return 'WAIT FOR HOVER', None
        if self.ready and label in ('Transition', 'None', 'Closed_Fist', 'ILoveYou'):
            self.label = None
            if now - self.palm <= .8:
                return 'READY', None
        if label not in MOVES and label != 'Open_Palm':
            self.reset()
            return 'SHOW PALM', None
        if self.label != label:
            self.label, self.since = label, now
        if label == 'Open_Palm' and now - self.since >= .35:
            self.ready = True
            self.palm = now
        if not self.ready:
            return 'SHOW PALM', None
        if label == 'Open_Palm' or now - self.since < .45:
            return 'READY', None
        dx, dy = MOVES[label]
        target = (pos[0] + 2*dx, pos[1] + 2*dy, 1.5)
        self.reset()
        if max(map(abs, target[:2])) > 10:
            return 'OUT OF BOUNDS', None
        self.goal, self.sent = target, now
        return 'SENT', target


class Mock:
    def __init__(self):
        self.pos = (0., 0., 1.5)
        self.target = self.pos
        self.last = None

    def read(self, now):
        dt = 0 if self.last is None else min(.2, now - self.last)
        self.last = now
        d = math.dist(self.pos, self.target)
        if d:
            ratio = min(1., 2*dt/d)
            self.pos = tuple(a + ratio*(b-a) for a,b in zip(self.pos, self.target))
        return self.pos, 2. if d else 0., True

    def send(self, goal):
        self.target = goal


def pointing(landmarks, width, height):
    """Unit world XY from the mirrored image. Reject bent or foreshortened fingers."""
    p = [(a.x*width, a.y*height, a.z*width) for a in landmarks]

    def straightness(i):
        length = sum(math.dist(p[j], p[j+1]) for j in range(i, i+3))
        return math.dist(p[i], p[i+3]) / max(length, 1e-6)

    if straightness(5) < .94 or any(straightness(i) > .84 for i in (9,13,17)):
        return None
    dx, dy = p[8][0]-p[5][0], p[5][1]-p[8][1]
    size = math.hypot(dx, dy)
    if size < max(20., .45*math.dist(p[0], p[9]), .6*math.dist(p[5], p[8])):
        return None
    return [dx/size, dy/size]


def unit(value):
    if (isinstance(value, (list,tuple)) and len(value) == 2 and
            all(type(x) in (float,int) and -1 <= x <= 1 for x in value)):
        size = math.hypot(*value)
        if .8 <= size <= 1.2:
            return tuple(x/size for x in value)
    return None


class Continuous:
    """Track a short moving goal. No arrival wait between updates."""
    def __init__(self):
        self.goal = self.last = self.active = self.palm = self.candidate = None
        self.ready = False
        self.sent = -math.inf

    def halt(self, state):
        moving = self.active is not None
        self.goal = self.active = self.palm = self.candidate = None
        self.ready = False
        return state, 'STOP' if moving else None

    def update(self, now, label, pos, speed, valid=True):
        dt = 0 if self.last is None else now-self.last
        self.last = now
        if not valid or dt > .35 or not all(map(math.isfinite, (*pos,speed))):
            return self.halt('WAIT FOR LINK')
        if abs(pos[2]-1.5) > .35 or max(map(abs,pos[:2])) > 10.01:
            return self.halt('CHECK POSITION')
        if label == 'Open_Palm':
            if self.active:
                return self.halt('BRAKING')
            self.candidate = None
            if self.palm is None:
                self.palm = now
            if now-self.palm >= .3 and speed <= .15:
                self.ready = True
                self.enabled = now
            return ('READY' if self.ready else 'SHOW PALM'), None
        self.palm = None
        direction = unit(label)
        if not direction:
            if self.ready and not self.active and label in ('Transition','None') and now-self.enabled < .8:
                self.candidate = None
                return 'READY', None
            return self.halt('BRAKING' if self.active else 'SHOW PALM')
        if not self.ready:
            return 'SHOW PALM', None
        if not self.active:
            if speed > .15:
                return self.halt('WAIT FOR HOVER')
            if not self.candidate or math.dist(direction,self.candidate) > .45:
                self.candidate, self.since = direction, now
            if now-self.since < .18:
                return 'AIMING', None
            self.active = direction
            self.sent = -math.inf
        else:
            # Smooth normal turns, but never normalize a near-zero reversal.
            if math.dist(direction,self.active) > 1.85:
                self.active = direction
            else:
                a = 1-math.exp(-dt/.12)
                v = [x+a*(y-x) for x,y in zip(self.active,direction)]
                self.active = tuple(x/math.hypot(*v) for x in v)
        target = tuple(max(-10.,min(10.,p+1.2*d)) for p,d in zip(pos,self.active)) + (1.5,)
        if math.dist(pos[:2],target[:2]) < .18:
            return self.halt('LIMIT')
        if now-self.sent >= .15 and (not self.goal or math.dist(target,self.goal) >= .10):
            self.sent, self.goal = now, target
            return 'STEERING', target
        return 'STEERING', None


class SmoothMock(Mock):
    def __init__(self):
        super().__init__()
        self.velocity = (0.,0.)
        self.target = None

    def stop(self):
        self.target = None

    def read(self, now):
        dt = 0 if self.last is None else min(.2,now-self.last)
        self.last = now
        while dt > 1e-8:
            step = min(dt,.01)
            dt -= step
            delta = [g-p for g,p in zip(self.target or self.pos,self.pos[:2])]
            scale = min(3., 1.6/max(1e-6,math.hypot(*delta)))
            change = [d*scale-v for d,v in zip(delta,self.velocity)]
            gain = min(1., 5*step/max(1e-6, math.hypot(*change)))
            self.velocity = tuple(v+gain*c for v,c in zip(self.velocity,change))
            self.pos = tuple(max(-10.,min(10.,p+step*v)) for p,v in zip(self.pos,self.velocity))+(1.5,)
        return self.pos, math.hypot(*self.velocity), True
