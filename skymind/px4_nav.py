"""One independently confirmed Urban SITL sortie per mission."""
import copy
import json
import math
import os
from pathlib import Path
import queue
import subprocess
import threading
import time

from jsonschema import Draft202012Validator
from mission import MissionManager, ROOT, TOOLS

NAV = Path(os.environ.get('SKYMIND_NAV_ROOT',ROOT.parent.parent/'px4-ros2-drone-nav')).resolve()
PAD = [.749319792,21.246976852,7.74]
HOME = [*PAD[:2],9.74]
B = [63.009487152,23.856639862,12.592997551]
VOLUME = [-32,0,0,20,46,16]
XYZ = dict(type='array',items={'type':'number'},minItems=3,maxItems=3)
NUM = {'type':'number'}
ACTIONS = dict(fly_to=dict(position=XYZ),move_relative=dict(dx=NUM,dy=NUM,dz=NUM),
               patrol=dict(points=dict(type='array',items=XYZ,minItems=2,maxItems=16)),
               survey={},return_home={})
PROMPT = """你是 SkyMind 的 PX4 Urban 仿真任务规划员。先 get_context，再调用 preview_mission，start_gate=operator。
飞到B点用 {"action":"fly_to","position":[63.009487152,23.856639862,12.592997551]}。
相对移动用 move_relative 的 dx,dy,dz，巡逻用 patrol 的 points 三维数组，区域探索用 survey，航线末尾返航用 return_home。
起飞和落地由原生任务自动完成，无需单列。明确要求提交时调用 submit_mission。中止当前任务用 cancel_mission。
不能确认、解锁或直接控飞。简短中文回答。"""
NAV_TOOLS = copy.deepcopy(TOOLS)
preview = next(t for t in NAV_TOOLS if t['name']=='preview_mission')
preview['description']='预览 Urban 自主导航，自动起飞和降落。survey 单独使用。'
preview['inputSchema']['properties']['steps'] = dict(type='array',minItems=1,maxItems=12,
    items={'oneOf':[dict(type='object',properties=dict(action={'const':a},**fields),
                         required=['action',*fields],additionalProperties=False) for a,fields in ACTIONS.items()]})
validator=Draft202012Validator(preview['inputSchema'])

def route(steps):
    points=[]
    for i,s in enumerate(steps):
        a=s['action']
        if a=='survey':
            if len(steps)!=1: raise ValueError('区域探索单独运行，自动返航')
            return [dict(action=a,volume=VOLUME,target=HOME)]
        if a=='return_home':
            if not points or i!=len(steps)-1: raise ValueError('返航应在航线末尾。飞行中可点返航。')
            path=[HOME]
        elif a=='patrol':
            path=s['points']
        elif a=='move_relative':
            start=points[-1]['target'] if points else HOME
            path=[[x+s[k] for x,k in zip(start,('dx','dy','dz'))]]
        else:
            path=[s['position']]
        if not all(math.isfinite(v) for p in path for v in p): raise ValueError('坐标无效')
        points.append(dict(s,path=path,target=path[-1]))
    return points

def launch_spec(steps,run):
    survey=steps[0]['action']=='survey'
    env=dict(os.environ,DRONE_GAZEBO_RUN_ID=run,REAL_TIME_FACTOR='0.6',ENABLE_RVIZ='true')
    env.pop('MISSION_GOALS_XYZ_M',None)
    if not survey:
        env['MISSION_GOALS_XYZ_M']=';'.join(','.join(map(str,p)) for s in steps for p in s['path'])
    name='survey' if survey else 'point_to_point'
    return [f'./scripts/sim_urban_{name}_lidar_gui.sh'],env

def attach(run,q):
    # Match both the checkout and this unique run. Never publish to an arbitrary simulator.
    ids=subprocess.check_output(['docker','ps','-q','--filter','ancestor=drone-gazebo-dev-rust:latest'],text=True).split()
    for cid in ids:
        meta=json.loads(subprocess.check_output(['docker','inspect',cid]))[0]
        if 'DRONE_GAZEBO_RUN_ID='+run not in meta['Config']['Env']: continue
        if not any(m['Source']==str(NAV) and m['Destination']=='/workspace' for m in meta['Mounts']): continue
        setup='source /opt/ros/jazzy/setup.bash && source /opt/px4_msgs_ws/install/setup.bash && source /workspace/install/setup.bash && exec python3 -u -c "$1"'
        proc=subprocess.Popen(['docker','exec','-i',cid,'bash','-c',setup,'nav',(ROOT/'px4_ros.py').read_text()],
                              stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
        def read():
            for line in proc.stdout:
                if line.startswith('{'): q.put(json.loads(line))
        threading.Thread(target=read,daemon=True).start()
        return proc

class Flight:
    def __init__(self,m):
        self.run='sky-'+m['mission_id']
        self.folder=NAV/'log/runs'/self.run
        self.metrics=m['metrics']=dict(run=self.run,distance_m=0,mean_mps=0,planner='启动中',collision_free=None)
        self.process=self.bridge=None
        self.q=queue.SimpleQueue()
        self.files={}
        self.last=self.first=None
        self.success=self.landed=self.disarmed=self.detector=self.contact=self.crash=False
        self.sent=None
        self.waypoints=0
        self.retry=0

    def lines(self,name):
        path=self.folder/name
        if not path.exists(): return
        f=self.files.setdefault(name,None)
        if f is None: self.files[name]=f=path.open(errors='replace')
        while True:
            pos=f.tell()
            line=f.readline()
            if not line.endswith('\n'):
                f.seek(pos)
                return
            yield line

    def logs(self):
        for line in self.lines('ros_drone_nav.log'):
            if 'MISSION_WAYPOINT_REACHED' in line: self.waypoints+=1
            if 'Physical collision detector ready' in line: self.detector=True
            if 'VEHICLE_DESTROYED' in line: self.crash=True
            if 'VEHICLE_LANDED' in line: self.contact=True
            if 'MISSION_RESULT success=true' in line: self.success=True
            if 'MISSION_LANDED disarmed=true' in line: self.landed=True
            if 'EXECUTION_HORIZON mode=' in line: self.metrics['planner']=line.split('mode=')[-1].split()[0]
            if 'backend_failure' in line: self.metrics['planner']='GPU 异常'
        for line in self.lines('pilot.csv'):
            if ',armed,' in line: self.metrics['armed']=True
            if ',disarmed,' in line and self.metrics.get('armed'):
                self.disarmed=True
                self.metrics['armed']=False
        for line in self.lines('mppi/mppi_track.jsonl'):
            item=json.loads(line)
            p,t=item['p'],item['stamp_ns']/1e9
            if self.first is None: self.first=t
            if self.last is not None:
                self.metrics['distance_m']+=math.dist(p,self.last)
                self.metrics['mean_mps']=self.metrics['distance_m']/max(.001,t-self.first)
            self.last=p
        if self.crash: self.metrics['collision_free']=False
        elif self.detector and self.disarmed and self.contact: self.metrics['collision_free']=True

    def close(self):
        if self.bridge:
            try: self.bridge.stdin.close()
            except BrokenPipeError: pass
        for f in self.files.values(): f.close()
        if self.process and self.process.poll() is None:
            subprocess.run(['./scripts/stop_sim.sh'],cwd=NAV,stdout=subprocess.DEVNULL,timeout=35)

    def poll(self,m,steps,telemetry):
        cancel=m['status']=='CANCELLING'
        if self.process is None:
            if cancel: return 'CANCELLED'
            cmd,env=launch_spec(steps,self.run)
            (NAV/'log').mkdir(exist_ok=True)
            with (NAV/'log'/(self.run+'.log')).open('w') as log:
                self.process=subprocess.Popen(cmd,cwd=NAV,env=env,stdout=log,stderr=log,stdin=subprocess.DEVNULL)
            telemetry.update(phase='启动中',odom_valid=False)
        self.logs()
        if self.disarmed: telemetry['armed']=False
        count=0
        for idx,step in enumerate(steps):
            count+=len(step.get('path',[None]))
            m['step_index']=idx
            if self.waypoints<count: break
        if self.process.poll() is not None and not self.disarmed:
            raise RuntimeError(f'仿真退出，查看 log/{self.run}.log')
        if self.disarmed or self.crash:
            if self.crash: raise RuntimeError('Gazebo 检测到碰撞')
            if cancel or m.get('returning'): return 'CANCELLED'
            if self.success and self.landed and self.metrics['collision_free']: return 'SUCCEEDED'
            if self.success:
                if not hasattr(self,'disarm_time'): self.disarm_time=time.monotonic()
                if time.monotonic()-self.disarm_time>8:
                    raise RuntimeError('缺少着陆或碰撞检测记录')
            if not self.success: raise RuntimeError('已解除武装，未达到目标')
        if self.bridge and self.bridge.poll() is not None: self.bridge=None
        if not self.bridge and self.folder.exists() and time.monotonic()>self.retry:
            self.retry=time.monotonic()+2
            self.bridge=attach(self.run,self.q)
        while not self.q.empty():
            s=self.q.get()
            if 'sim_s' not in s: continue
            p=s['pos']
            telemetry.update(s,odom_valid=True,received=time.monotonic(),speed=math.hypot(*s['velocity']),
                             phase='降落' if s['landing'] or self.success else '返航' if m.get('returning') else '飞行' if s['airborne'] else '准备')
            path=m['actual_path']
            if not path or math.dist(path[-1],p)>.18: path.append(p)
        command='land' if cancel else 'home' if m.get('returning') else None
        if self.bridge and command and self.sent!=command:
            if not self.metrics.get('armed'):
                if cancel: return 'CANCELLED'
                return
            self.bridge.stdin.write(command+'\n')
            self.bridge.stdin.flush()
            self.sent=command
        if cancel and not self.metrics.get('armed'): return 'CANCELLED'

class NavManager(MissionManager):
    def valid(self):
        # Prior to launch the scenario's fixed spawn is the planning reference.
        return self.telemetry['phase']=='GROUND' or super().valid()

    def context(self):
        t=self.telemetry
        return dict(super().context(),available_actions=list(ACTIONS),waypoints=dict(B=B,home=HOME),
                    coordinates='Urban map XYZ m, Z up. Relative origin is airborne home. Automatic takeoff and landing.',
                    velocity=t.get('velocity'),cells=t.get('cells'),drawing_ids=[],drawing_note='',
                    telemetry_fresh=super().valid())

    def call(self,name,args):
        if name!='preview_mission': return super().call(name,args)
        with self.lock:
            validator.validate(args)
            return self.preview(**args)

    def run(self):
        flight=None
        try:
            while not self.closed.wait(.05):
                with self.lock:
                    if not flight:
                        self.telemetry.update(phase='GROUND',state='Urban 起点',pos=PAD,speed=0,odom_valid=False,
                                              velocity=None,cells=None)
                    self.operator()
                    m=self.missions.get(self.active)
                    if not m or m['status']=='WAITING_CONFIRMATION': continue
                    if not flight: flight=Flight(m)
                    try:
                        status=flight.poll(m,self.plans[m['plan_id']]['steps'],self.telemetry)
                    except Exception as exc:
                        status='FAILED'
                        m['error']=str(exc)
                    if not status: continue
                    self.telemetry['phase']='清理仿真'
                try: flight.close()
                except Exception as exc: m['error']=str(exc)
                flight=None
                with self.lock:
                    self.finish(m,status,m['error'])
        finally:
            if flight: flight.close()
