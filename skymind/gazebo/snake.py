"""Grid game driven by Gazebo or local kinematic feedback. Simulation only."""
import math
import random
from .flight import Flight, STOP

DIRECTIONS = {(1,0), (-1,0), (0,1), (0,-1)}


def cardinal(value):
    if not isinstance(value, (tuple,list)) or len(value) != 2:
        return None
    if any(type(v) not in (int,float) or not math.isfinite(v) for v in value):
        return None
    x,y = value
    if math.hypot(x,y) < .5 or min(abs(x),abs(y)) > .8*max(abs(x),abs(y)):
        return None
    return ((1 if x>0 else -1),0) if abs(x)>abs(y) else (0,(1 if y>0 else -1))


class Snake:
    radius = 4
    cell = .85

    def __init__(self, origin, seed=42, trail=None):
        # Fit a 9x9 board around the measured start, shifting by whole cells
        # near a world edge so every cell remains within the simulation bounds.
        room = 9.5-self.radius*self.cell
        head = tuple((math.ceil((p-room)/self.cell) if p>room else
                      -math.ceil((-p-room)/self.cell) if p < -room else 0)
                     for p in origin)
        if max(map(abs,head)) > self.radius:
            raise ValueError('start outside board')
        self.origin = tuple(p-h*self.cell for p,h in zip(origin,head))
        self.rng = random.Random(seed)
        self.direction = (1,0) if head[0]>=-self.radius+2 else (-1,0)
        self.body = [tuple(h-i*d for h,d in zip(head,self.direction))
                     for i in range(3)]
        self.body_source = 'default'
        if trail is not None:
            self.import_trail(origin,trail)
        self.queued = None
        self.target = None
        self.score = 0
        self.status = 'READY'
        self.food = self.spawn()

    def import_trail(self, position, trail):
        # Import an independently completed simulation trace only when it fits
        # a grid and ends at the measured vehicle location. Never move the
        # vehicle just to make a prior trace fit.
        if (not isinstance(trail,(tuple,list)) or not 3<=len(trail)<=5000
                or any(not isinstance(p,(tuple,list)) or len(p)!=2 or
                       not all(type(v) in (int,float) and math.isfinite(v) for v in p)
                       for p in trail) or math.dist(position,trail[-1])>.4):
            return False
        axes=list(zip(*trail))
        candidates=[]
        for v,values in zip(position,axes):
            options=[]
            for h in range(-self.radius,self.radius+1):
                center=v-h*self.cell
                if abs(center)+self.radius*self.cell>9.5+1e-8:
                    continue
                if min(round((x-center)/self.cell) for x in values)<-self.radius or max(
                        round((x-center)/self.cell) for x in values)>self.radius:
                    continue
                options.append((abs(center-(min(values)+max(values))/2),center))
            if not options: return False
            candidates.append(min(options)[1])
        grid=[tuple(round((v-c)/self.cell) for v,c in zip(point,candidates)) for point in trail]
        cells=[grid[0]]
        for target in grid[1:]:
            # Connect quantized samples with cardinal steps.
            while cells[-1]!=target:
                x,y=cells[-1]
                dx,dy=target[0]-x,target[1]-y
                cell=(x+(1 if dx>0 else -1),y) if abs(dx)>=abs(dy) and dx else (x,y+(1 if dy>0 else -1))
                if cell in cells: return False
                cells.append(cell)
        if not 3<=len(cells)<(2*self.radius+1)**2:
            return False
        head=tuple(round((v-c)/self.cell) for v,c in zip(position,candidates))
        if cells[-1]!=head:
            return False
        self.origin=tuple(candidates)
        self.body=list(reversed(cells))
        self.direction=tuple(a-b for a,b in zip(self.body[0],self.body[1]))
        self.body_source='trace'
        return True

    def spawn(self):
        cells = [(x,y) for y in range(-self.radius,self.radius+1)
                 for x in range(-self.radius,self.radius+1) if (x,y) not in self.body]
        return self.rng.choice(cells) if cells else None

    def world(self, cell):
        return tuple(o+self.cell*c for o,c in zip(self.origin,cell))

    def turn(self, direction):
        if direction not in DIRECTIONS or self.status not in ('READY','PLAYING'):
            return False
        if direction == tuple(-v for v in self.direction):
            return False
        self.queued = direction
        return True

    def next_cell(self):
        if self.status not in ('READY','PLAYING') or self.target is not None:
            return self.target
        if self.status == 'READY' and self.queued is None:
            return None
        if self.queued is not None:
            self.direction,self.queued = self.queued,None
        head = tuple(a+b for a,b in zip(self.body[0],self.direction))
        if max(map(abs,head)) > self.radius:
            self.status = 'WALL'
            return None
        # The last tail cell is vacated unless the snake grows.
        blocked = self.body if head == self.food else self.body[:-1]
        if head in blocked:
            self.status = 'SELF'
            return None
        self.target = head
        self.status = 'PLAYING'
        return head

    def arrive(self):
        if self.status != 'PLAYING' or self.target is None:
            return False
        head,self.target = self.target,None
        self.body.insert(0,head)
        if head == self.food:
            self.score += 1
            self.food = self.spawn()
            if self.food is None:
                self.status = 'WIN'
        else:
            self.body.pop()
        return True

    def snapshot(self):
        return dict(origin=self.origin, cell=self.cell, radius=self.radius,
                    body=self.body, food=self.food, target=self.target,
                    direction=self.direction, score=self.score, status=self.status, body_source=self.body_source)


class SnakeFlight(Flight):
    """Separate game mode; regular takeoff/land/hold still belong to Flight."""
    def __init__(self):
        super().__init__()
        self.game = None
        self.candidate = None
        self.target_since = None
        self.speed = 0.

    def observe(self, now, signal, pose):
        self.last_frame = now
        if signal == 'START_SNAKE' or (isinstance(signal,dict) and 'start_snake' in signal):
            seed = signal.get('start_snake',42) if isinstance(signal,dict) else 42
            if type(seed) is not int or not 0<=seed<2**32:
                return
            if (pose is not None and self.phase in ('FLY','HOLD','SNAKE')
                    and abs(pose[2]-self.height) < .08 and self.speed < .15
                    and max(map(abs,pose[:2])) < 9.5):
                self.enter('SNAKE',now)
                self.game = Snake(pose[:2],seed,signal.get('trail') if isinstance(signal,dict) else None)
                self.candidate = self.target_since = None
            return
        if signal in ('STOP','LAND','TAKEOFF'):
            if self.phase == 'SNAKE':
                self.game.status = 'STOPPED'
                self.enter('HOLD',now)
            return super().observe(now,signal,pose)
        if self.phase != 'SNAKE':
            return super().observe(now,signal,pose)
        if isinstance(signal,dict) and 'turn' in signal:
            direction = cardinal(signal['turn'])
            if direction:
                self.game.turn(direction)
            self.candidate = None
            return
        direction = cardinal(signal)
        if direction is None:
            self.candidate = None
        elif not self.candidate or self.candidate[0] != direction:
            self.candidate = direction,now
        elif now-self.candidate[1] >= .15:
            self.game.turn(direction)

    def end_game(self, now, status):
        self.game.status = status
        self.enter('HOLD',now)
        return 'SNAKE '+status,STOP

    def tick(self, now, dt, pose, received, speed):
        self.speed = speed
        if self.phase != 'SNAKE':
            return super().tick(now,dt,pose,received,speed)
        if (pose is None or not 0<=now-received<=.30 or not 0<dt<=.15
                or not all(map(math.isfinite,(*pose,speed)))):
            return self.end_game(now,'ODOM LOST')
        if self.last_frame is None or not 0<=now-self.last_frame<=.30:
            return self.end_game(now,'INPUT LOST')
        x,y,z,yaw = pose
        if max(abs(x),abs(y)) >= 10 or abs(z-self.height) > .35:
            return self.end_game(now,'LIMIT')
        g = self.game
        if g.target is None:
            if g.next_cell() is None:
                if g.status != 'READY':
                    return self.end_game(now,g.status)
                return 'SNAKE READY',STOP
            self.target_since = now
        self.goal = g.world(g.target)
        dx,dy = self.goal[0]-x,self.goal[1]-y
        distance = math.hypot(dx,dy)
        if now-self.target_since > 6:
            return self.end_game(now,'TARGET TIMEOUT')
        if distance < .075 and speed < .18:
            g.arrive()
            self.goal = None
            if g.status == 'WIN':
                return self.end_game(now,'WIN')
            return 'SNAKE PLAYING',STOP
        gain = min(3.,1.5/max(distance,1e-6))
        c,s = math.cos(yaw),math.sin(yaw)
        return 'SNAKE PLAYING',((dx*c+dy*s)*gain,(dy*c-dx*s)*gain,
                                max(-.5,min(.5,2*(self.height-z))))

    def game_snapshot(self):
        return self.game.snapshot() if self.game else None
