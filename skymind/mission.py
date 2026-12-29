"""Simulation-only mission queue. Operator control is deliberately outside MCP tools."""
import copy
import json
import math
import pathlib
import subprocess
import sys
import threading
import time
import uuid

from jsonschema import Draft202012Validator
from gazebo.flight import stroke

ROOT = pathlib.Path(__file__).resolve().parent
TOOLS = json.loads((ROOT/'spec/MCP工具定义.json').read_text())['tools']
SCHEMAS = {t['name']: t['inputSchema'] for t in TOOLS}
VALIDATORS = {name: Draft202012Validator(schema) for name,schema in SCHEMAS.items()}
WAYPOINTS = {'center': (0, 0), 'north': (0, 3), 'east': (3, 0),
             'south': (0, -3), 'west': (-3, 0)}
ACTIONS = ('takeoff', 'hover', 'move_to', 'move_relative', 'fly_pattern', 'trace', 'land')
ACTIVE = {'WAITING_CONFIRMATION', 'EXECUTING', 'CANCELLING'}


def ident(prefix):
    return prefix + '_' + uuid.uuid4().hex[:10]


def pattern_path(origin, pattern, radius, altitude_delta=0, turns=1):
    """Anchor the first sample at the current vehicle position."""
    x,y,z=origin
    path=[]
    count=48*turns
    for i in range(count+1):
        t=math.tau*i/48
        if pattern=='square':
            # Circumscribed radius. Start at the lower left corner.
            side=math.sqrt(2)*radius
            u=(i%48)/12
            dx=side*min(u,1,4-u)
            dy=side*max(0,min(u-1,1,3-u))
        elif pattern=='figure8':
            dx,dy=radius*math.sin(t),radius*.5*math.sin(2*t)
        else:
            # A spiral with altitude change is a helix, otherwise an expanding spiral.
            expanding=pattern=='spiral' and not altitude_delta
            r=radius*i/count if expanding else radius
            dx,dy=r*math.cos(t)-(0 if expanding else radius),r*math.sin(t)
        path.append([x+dx,y+dy,z+altitude_delta*i/count])
    return path


class FreshThumb:
    """Requires a fresh observed release then 350ms continuous thumb-up."""
    def __init__(self, now):
        self.armed_at=now
        self.last=None
        self.neutral_since=None
        self.thumb_since=None
        self.released=False
        self.done=False
        self.transition=None

    def observe(self,now,label,score):
        if self.done or now<self.armed_at or now-self.armed_at>30:
            return False
        if self.last is not None and (now<=self.last or now-self.last>.20):
            self.neutral_since=self.thumb_since=None
            self.released=False
        self.last=now
        if self.transition is not None and now-self.transition > .600001:
            self.released=False
        if self.released and label in (None,'None','Transition'):
            if self.transition is None: self.transition=now
            self.neutral_since=self.thumb_since=None
            return False
        self.transition=None
        if label in ('Open_Palm','Closed_Fist') and score>=.65:
            self.thumb_since=None
            if self.neutral_since is None: self.neutral_since=now
            if now-self.neutral_since>=.15: self.released=True
        elif label=='Thumb_Up' and score>=.65 and self.released:
            self.neutral_since=None
            if self.thumb_since is None: self.thumb_since=now
            if now-self.thumb_since>=.35:
                self.done=True
                return True
        else:
            self.neutral_since=self.thumb_since=None
            self.released=False
        return False


class MissionManager:
    def __init__(self, backend='mock', backend_python=None, operator_dir=None, drawing=None, autostart=True, gesture_enabled=False):
        if backend not in ('mock', 'gazebo','px4_nav'):
            raise ValueError('simulation backend only')
        self.backend = backend
        self.gesture_enabled=gesture_enabled
        self.gates={}
        self.direct=None
        self.python = backend_python or (sys.executable if backend=='mock' else '/usr/bin/python3')
        self.operator_dir = pathlib.Path(operator_dir) if operator_dir else None
        self.drawing_file = pathlib.Path(drawing) if drawing else ROOT/'drawings/latest.json'
        self.drawings = {'demo_L': [(0,0),(0,100),(100,100)], 'demo_arrow': [(0,50),(120,50),(80,10),(120,50),(80,90)]}
        self.refresh_drawing()
        self.lock = threading.RLock()
        self.plans, self.missions, self.requests = {}, {}, {}
        self.active = None
        self.telemetry = {'phase':'WAIT ODOM','state':'STARTING','pos':[0,0,0],
                          'speed':0, 'odom_valid':False,'received':0}
        self.closed = threading.Event()
        self.thread = None
        if autostart:
            self.thread = threading.Thread(target=self.run,daemon=True)
            self.thread.start()

    def refresh_drawing(self):
        try:
            data=json.loads(self.drawing_file.read_text())
            points=data['points'] if isinstance(data,dict) else data
            stroke(points)
            did=data.get('drawing_id','imported') if isinstance(data,dict) else 'imported'
            self.drawings[did]=points
            self.drawings['imported']=points
        except (OSError,ValueError,TypeError,KeyError):
            pass

    def valid(self):
        return self.telemetry['odom_valid'] and self.telemetry['phase']!='WAIT ODOM' and time.monotonic()-self.telemetry['received']<.8

    def context(self):
        self.refresh_drawing()
        t = self.telemetry
        return {'backend':self.backend,'phase':t['phase'],'state':t['state'],
                'position':t['pos'],'speed':t['speed'],'telemetry_fresh':self.valid(),
                'active_mission':self.active,'last_mission':next(reversed(self.missions), None),'available_actions':list(ACTIONS),
                'drawing_ids':list(self.drawings),'drawing_note':'demo_arrow and demo_L are predefined; imported is local file',
                'waypoints':WAYPOINTS,'start_gates':['operator','fresh_thumb_up'] if self.gesture_enabled else ['operator'],
                'coordinates':'world XYZ metres, +X right, +Y forward, +Z up; simulator only'}

    def preview(self, steps, start_gate, replace_plan_id=None):
        self.refresh_drawing()
        if not self.valid(): raise ValueError('STALE_STATE')
        if start_gate=='fresh_thumb_up' and not self.gesture_enabled: raise ValueError('fresh_thumb_up requires local host --camera')
        if self.active and self.missions[self.active]['status'] in ACTIVE:
            old = self.missions[self.active]
            if old['status'] != 'WAITING_CONFIRMATION' or old['plan_id'] != replace_plan_id:
                raise ValueError('BUSY: cancel active mission first')
        if replace_plan_id and replace_plan_id not in self.plans:
            raise ValueError('unknown replace_plan_id')
        start = list(self.telemetry['pos'])
        phase = self.telemetry['phase']
        if phase not in ('GROUND','FLY','HOLD') or self.telemetry['speed']>.15:
            raise ValueError('need a stationary vehicle')
        airborne = start[2]>.17
        current = list(start)
        compiled=[]
        if self.backend=='px4_nav':
            from px4_nav import route
            compiled=route(steps)
            steps=[]
        for raw in steps:
            s=copy.deepcopy(raw)
            a=s['action']
            if a not in ACTIONS:
                raise ValueError('unsupported action')
            if a=='takeoff':
                if phase=='GROUND' and airborne: raise ValueError('inconsistent simulator state')
                if airborne and phase=='FLY': raise ValueError('already airborne')
                current[2]=1.5
                airborne=True
                phase='FLY'
            elif a=='land':
                if not airborne: raise ValueError('land requires airborne vehicle')
                current[2]=.12
                airborne=False; phase='GROUND'
            else:
                if not airborne: raise ValueError(a+' requires airborne vehicle')
                if phase!='FLY': raise ValueError('use takeoff to resume FLY from HOLD')
            if a=='move_to':
                if s['waypoint_id'] not in WAYPOINTS: raise ValueError('unknown waypoint')
                s['path']=[list(current),[*WAYPOINTS[s['waypoint_id']],current[2]]]
            if a=='move_relative':
                s['path']=[list(current),[v+s[k] for v,k in zip(current,('dx','dy','dz'))]]
            if a=='fly_pattern':
                s['path']=pattern_path(current,s['pattern'],s['radius'],s.get('altitude_delta',0),s.get('turns',1))
            if a=='trace':
                if s['drawing_id'] not in self.drawings: raise ValueError('MISSING_DRAWING')
                points=stroke(self.drawings[s['drawing_id']], span=4.)
                s['original_path']=[list(v) for v in points]
                # Rotate about the shape centre, then translate the first vertex to current XY.
                xs,ys=zip(*points); cx,cy=(min(xs)+max(xs))/2,(min(ys)+max(ys))/2
                theta=math.radians(s['rotation_deg']); c,b=math.cos(theta),math.sin(theta)
                v=[(s['scale']*((x-cx)*c-(y-cy)*b),s['scale']*((x-cx)*b+(y-cy)*c)) for x,y in points]
                s['path']=[[current[0]+x-v[0][0],current[1]+y-v[0][1],current[2]] for x,y in v]
            if 'path' in s:
                if any(max(map(abs,p))>9.5 for p in s['path']): raise ValueError('OUT_OF_BOUNDS')
                current=list(s['path'][-1])
            s['target']=list(current)
            compiled.append(s)
        pid=ident('plan')
        plan={'plan_id':pid,'steps':compiled,'start_gate':start_gate,'start':start,
              'phase':self.telemetry['phase'],'created':time.monotonic(),'valid':True}
        if replace_plan_id:
            self.plans[replace_plan_id]['valid']=False
            if self.active:
                self.missions[self.active]['status']='SUPERSEDED'; self.gates.pop(self.active,None); self.active=None
        self.plans[pid]=plan
        return copy.deepcopy(plan)

    def submit(self, plan_id, request_id):
        if request_id in self.requests:
            mid=self.requests[request_id]
            if self.missions[mid]['plan_id']!=plan_id: raise ValueError('request_id conflict')
            return self.read(mid)
        p=self.plans.get(plan_id)
        if not p or not p['valid'] or time.monotonic()-p['created']>300:
            raise ValueError('STALE_PLAN')
        if self.active: raise ValueError('BUSY')
        if any(m['plan_id']==plan_id for m in self.missions.values()): raise ValueError('plan already submitted')
        mid=ident('mission')
        self.missions[mid]={'mission_id':mid,'plan_id':plan_id,'status':'WAITING_CONFIRMATION',
                            'step_index':0,'created':time.monotonic(),'error':None,'actual_path':[],
                            'start_gate':p['start_gate'],'gesture_armed':False}
        self.requests[request_id]=mid; self.active=mid
        return self.read(mid)

    def read(self, mission_id):
        m=copy.deepcopy(self.missions[mission_id])
        m['telemetry']=self.context()
        m['plan_start']=list(self.plans[m['plan_id']]['start'])
        m['plan_steps']=copy.deepcopy(self.plans[m['plan_id']]['steps'])
        return m

    def cancel(self, mission_id):
        m=self.missions[mission_id]
        if m['status']=='WAITING_CONFIRMATION':
            self.finish(m,'CANCELLED')
        elif m['status']=='EXECUTING':
            m['status']='CANCELLING'; m['cancel_sent']=False
        return self.read(mission_id)

    def confirm(self, mission_id, gesture_verified=False):
        if self.active!=mission_id: return False
        m=self.missions[mission_id]; p=self.plans[m['plan_id']]
        if m['status']!='WAITING_CONFIRMATION': return False
        if (not self.valid() or not p['valid'] or time.monotonic()-p['created']>300
                or self.telemetry['phase']!=p['phase']
                or math.dist(self.telemetry['pos'],p['start'])>.2 or self.telemetry['speed']>.15):
            self.finish(m,'FAILED','STALE_PLAN')
            return False
        if (p['start_gate']=='fresh_thumb_up' or mission_id in self.gates) and not gesture_verified:
            self.gates[mission_id]=FreshThumb(time.monotonic())
            m['gesture_armed']=True
            return True
        self.gates.pop(mission_id,None)
        m.update(status='EXECUTING',started=None,issued=False,gesture_armed=False)
        return True

    def gesture(self,mission_id,label,score,now=None):
        if self.active!=mission_id or mission_id not in self.gates:
            return False
        g=self.gates[mission_id]
        now=time.monotonic() if now is None else now
        if g.observe(now,label,score):
            return self.confirm(mission_id,gesture_verified=True)
        return False

    def call(self,name,args):
        with self.lock:
            VALIDATORS[name].validate(args)
            return {'get_context':self.context,'preview_mission':self.preview,
                    'submit_mission':self.submit,'get_mission':self.read,
                    'cancel_mission':self.cancel}[name](**args)

    def finish(self,m,status,error=None):
        m.update(status=status,error=error,gesture_armed=False)
        self.gates.pop(m['mission_id'],None)
        self.active=None

    def tick(self,now):
        """Compute next local command from current telemetry. No model command bypass."""
        if not self.active: return 'Missing'
        m=self.missions[self.active]; p=self.plans[m['plan_id']]
        if m['status']=='WAITING_CONFIRMATION':
            if now-p['created']>300: self.finish(m,'FAILED','CONFIRM_EXPIRED')
            elif m['mission_id'] in self.gates and now-self.gates[m['mission_id']].armed_at>30:
                self.gates.pop(m['mission_id'],None); m['gesture_armed']=False
            return 'Missing'
        if m['status']=='CANCELLING':
            if m.get('cancel_sent') and self.valid() and self.telemetry['phase'] in ('GROUND','HOLD') and self.telemetry['speed']<.15:
                self.finish(m,'CANCELLED'); return 'Missing'
            if now-m.setdefault('cancel_at',now)>3:
                self.finish(m,'UNKNOWN','cancel not confirmed')
            m['cancel_sent']=True; return 'STOP'
        if not self.valid():
            self.finish(m,'UNKNOWN','STALE_STATE'); return 'STOP'
        t=self.telemetry
        if m['actual_path']==[] or math.dist(t['pos'],m['actual_path'][-1])>.03:
            m['actual_path'].append(list(t['pos']))
        if m['step_index']>=len(p['steps']):
            self.finish(m,'SUCCEEDED'); return 'Missing'
        s=p['steps'][m['step_index']]; a=s['action']
        if not m['issued']:
            m.update(issued=True,started=now,stable_at=None,seen_trace=False)
            if 'path' in s: return {'path':s['path']}
            return {'takeoff':'TAKEOFF','land':'LAND','hover':'Missing'}[a]
        if now-m['started'] > (125 if 'path' in s else 20):
            self.finish(m,'FAILED','STEP_TIMEOUT'); return 'STOP'
        if t['state'] in ('ALTITUDE ERROR','LIMIT','INPUT LOST','VERTICAL TIMEOUT','TRACE TIMEOUT','INVALID PATH'):
            self.finish(m,'FAILED',t['state']); return 'STOP'
        done=False
        if a=='takeoff': done=t['phase']=='FLY' and abs(t['pos'][2]-s['target'][2])<.08 and t['speed']<.15
        if a=='land': done=t['phase']=='GROUND' and t['pos'][2]<.2 and t['speed']<.15
        if 'path' in s:
            if t['phase']=='TRACE': m['seen_trace']=True
            done=m['seen_trace'] and t['state']=='TRACE DONE' and math.dist(t['pos'],s['path'][-1])<.12 and t['speed']<.15
        if a=='hover':
            if t['phase']=='FLY' and abs(t['pos'][2]-s['target'][2])<.08 and t['speed']<.10:
                if m['stable_at'] is None: m['stable_at']=now
                done=now-m['stable_at']>=s['duration_s']
            else: m['stable_at']=None
        if done: m.update(step_index=m['step_index']+1,issued=False,started=None)
        return 'Missing'

    def operator(self):
        if not self.operator_dir: return None
        path=self.operator_dir/'command.json'
        # Frames are replaceable. They must never overwrite a discrete operator action.
        if not path.exists(): path=self.operator_dir/'frame.json'
        try:
            pending=self.operator_dir/'reading.json'
            path.replace(pending)
            args=json.loads(pending.read_text())
        except FileNotFoundError:
            # The camera and adapter run at different rates. Bridge only short gaps.
            if not self.active and self.direct and time.monotonic()-self.direct['stamp']<.10:
                return self.direct['direct']
            return None
        self.direct=None
        if args.get('home') and args['home']==self.active and self.backend=='px4_nav':
            m=self.missions[self.active]
            if m['status']=='EXECUTING': m['returning']=True
        if args.get('cancel') and args['cancel']==self.active:
            self.cancel(self.active)
        if args.get('arm') and args['arm']==self.active and self.gesture_enabled:
            mid=self.active
            if self.missions[mid]['status']=='WAITING_CONFIRMATION':
                self.gates[mid]=FreshThumb(time.monotonic())
                self.missions[mid]['gesture_armed']=True
        if not self.active and args.get('manual') in ('TAKEOFF','LAND'):
            return args['manual']
        if not self.active and 'direct' in args and 0<=time.monotonic()-args['stamp']<.2:
            self.direct=args
            return args['direct']
        if args.get('confirm'): self.confirm(args['confirm'])
        if args.get('gesture'):
            e=args['gesture']
            # Camera timestamps are monotonic on same local computer; reject stale labels.
            stamp=e.get('stamp',0)
            if 0<=time.monotonic()-stamp<.20:
                self.gesture(e['mission_id'],e['label'],e['score'],stamp)
        if args.get('stop'):
            if self.active: self.cancel(self.active)
            return 'STOP'
        return None

    def run(self):
        cmd=[self.python,'-m','gazebo.adapter','--mission']
        if self.backend=='mock': cmd.append('--mock')
        try:
            with subprocess.Popen(cmd,cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,bufsize=1) as p:
                self.proc=p
                while not self.closed.is_set():
                    line=p.stdout.readline()
                    if not line: break
                    token,state,pos,goal,meta=json.loads(line)
                    with self.lock:
                        self.telemetry=dict(meta,state=state,pos=pos,goal=goal,received=time.monotonic())
                        local=self.operator()
                        signal=local if local is not None else self.tick(time.monotonic())
                    print(json.dumps([token,signal]),file=p.stdin,flush=True)
                    time.sleep(.035)
                p.stdin.close()
                try: p.wait(timeout=2)
                except subprocess.TimeoutExpired: p.terminate()
        except Exception as e:
            print('Mission adapter:',e,file=sys.stderr)
        finally:
            with self.lock:
                self.telemetry['odom_valid']=False
                if self.active: self.finish(self.missions[self.active],'UNKNOWN','adapter disconnected')

    def close(self):
        self.closed.set()
        if self.thread:
            self.thread.join(2)
            if self.thread.is_alive() and hasattr(self,'proc'): self.proc.terminate()
