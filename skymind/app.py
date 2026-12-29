"""Local Ubuntu camera client. Only gesture names or directions leave this process."""
import argparse
import json
from pathlib import Path
import select
import subprocess
import sys
import time
from contextlib import nullcontext
import numpy as np
from gazebo.flight import stroke
from control import MOVES, pointing
import cv2
import mediapipe as mp

ROOT = Path(__file__).resolve().parent
def recognizer(video=False):
    vision = mp.tasks.vision
    options = vision.GestureRecognizerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(ROOT/'.models/gesture.task')),
        num_hands=2,running_mode=vision.RunningMode.VIDEO if video else vision.RunningMode.IMAGE)
    return vision.GestureRecognizer.create_from_options(options)


def detect(model, frame, steer=False, pen=None, video=False):
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    image=mp.Image(image_format=mp.ImageFormat.SRGB,data=rgb)
    result=model.recognize_for_video(image,time.monotonic_ns()//1_000_000) if video else model.recognize(image)
    if len(result.hand_landmarks) != 1:
        return 'Missing', 0.
    if steer:
        direction = pointing(result.hand_landmarks[0], frame.shape[1],frame.shape[0])
        if direction:
            if pen is not None and len(pen)<1500:
                finger = result.hand_landmarks[0][8]
                pen.append((round(finger.x*frame.shape[1]),round(finger.y*frame.shape[0])))
            return direction, 1.
    if not result.gestures or not result.gestures[0]:
        return 'Missing',0.
    top = result.gestures[0][0]
    return top.category_name if top.score >= .65 else 'Transition', top.score


def display(frame, mode, label, score, state, pos, goal, style="point", keyboard=False):
    h,w = frame.shape[:2]
    panel = cv2.copyMakeBorder(frame, 0,0,0,340,cv2.BORDER_CONSTANT,value=(32,26,20))
    def line(text,y,color=(245,239,231),size=.55):
        cv2.putText(panel,text,(w+18,y),cv2.FONT_HERSHEY_SIMPLEX,size,color,1,cv2.LINE_AA)
    mint = (179,226,88)
    line('SKYMIND   /   '+mode,32,mint)
    if isinstance(label,list):
        x,y = label
        line('POINTING',65)
        cv2.arrowedLine(panel,(w+260,64),(w+260+int(25*x),64-int(25*y)),mint,3,tipLength=.4)
    else:
        line(f'{label}   {score:.0%}',65)
    line('READY' if keyboard and state=='SHOW PALM' else state,94,mint)
    if keyboard:
        line('W / A / S / E or arrow keys',130)
        line('X brake   |   Q exit',156)
        line('T resume' if state == 'HOLD' else 'Tap to move, X to stop',182)
    else:
        line('Palm to enable   |   Q to exit',130)
    if not keyboard and style == 'point':
        line('Point to fly   /   turn freely',156)
        line('Release to brake',182)
    elif not keyboard:
        line('Thumb up / down     +Y / -Y',156)
        line('Index / V           -X / +X',182)
    line(f'X {pos[0]:5.2f}    Y {pos[1]:5.2f} m',211)
    def xy(p):
        return w+170+int(p[0]*10), 340-int(p[1]*10)
    for i in range(-10,11,2):
        for a,b in [((i,-10),(i,10)),((-10,i),(10,i))]:
            cv2.line(panel,xy(a),xy(b),(80,72,59),1)
    if goal:
        cv2.circle(panel,xy(goal),9,(55,170,255),2)
    cv2.circle(panel,xy(pos),6,mint,-1)
    if mode in ('GAZEBO SIM','KINEMATIC SIM'):
        line(f'Z {pos[2]:.2f} m    T lift   L land',235,size=.48)
        line('D draw | P save | Enter fly',465,mint,.48)
    return panel


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--backend', choices=['mock','kinematic','gazebo','super'], default='mock')
    parser.add_argument('--backend-python', default='/usr/bin/python3',
                        help='Local Python with Gazebo or ROS bindings')
    parser.add_argument('--camera', type=int, default=0)
    parser.add_argument('--keyboard',action='store_true',
                        help='No camera: W/A/S/E or arrows move, drag mouse to draw (kinematic/Gazebo)')
    parser.add_argument('--style', choices=['point','fixed','step'], default='point')
    args = parser.parse_args()
    if args.backend in ('kinematic','gazebo'):
        if args.style == 'step':
            parser.error('Gazebo supports continuous point and fixed modes only')
        cmd = [sys.executable if args.backend=='kinematic' else args.backend_python,
               '-m','gazebo.adapter']
        if args.backend=='kinematic':
            cmd.append('--mock')
    else:
        python = sys.executable if args.backend == 'mock' else args.backend_python
        cmd = [python, str(ROOT/'bridge.py'), '--'+args.backend]
        if args.style == 'step':
            cmd.append('--step')
    mode = {'mock':'LOCAL MOCK','kinematic':'KINEMATIC SIM','gazebo':'GAZEBO SIM','super':'SUPER SIM'}[args.backend]
    fullsim = args.backend in ('kinematic','gazebo')
    if args.keyboard and not fullsim:
        parser.error('--keyboard requires kinematic or Gazebo')
    pen = None
    trail = []
    planned = []
    pen_frozen = False
    last_pen = None
    cam = None
    model_ctx = nullcontext(None)
    if not args.keyboard:
        cam = cv2.VideoCapture(args.camera)
        if not cam.isOpened():
            sys.exit('Camera unavailable. Check permissions/index or use --keyboard.')
        model_ctx = recognizer(video=True)
    key_dir = None
    directions = {ord('w'):[0,1], ord('a'):[-1,0], ord('s'):[0,-1], ord('e'):[1,0],
                  65361:[-1,0], 65362:[0,1], 65363:[1,0], 65364:[0,-1]}
    manual_states = ('FLY','READY','SHOW PALM','TRACE DONE','INVALID PATH','STEERING','BRAKING')
    mouse_down = False
    def mouse(event,x,y,flags,param):
        nonlocal mouse_down,pen_frozen,last_pen
        if pen is None or pen_frozen or x>=640 or y>=480:
            return
        if event == cv2.EVENT_LBUTTONDOWN:
            mouse_down=True
        elif event == cv2.EVENT_LBUTTONUP:
            mouse_down=False
            pen_frozen=True
        if mouse_down and len(pen)<1500:
            pen.append((x,y))
            last_pen=time.monotonic()
    def save_drawing(points):
        directory=ROOT/'drawings'
        directory.mkdir(exist_ok=True)
        record={'drawing_id':f'drawing_{time.time_ns()}', 'points':points}
        temporary=directory/'latest.tmp'
        temporary.write_text(json.dumps(record),encoding='utf-8')
        temporary.replace(directory/'latest.json')
    if args.keyboard:
        cv2.namedWindow('SkyMind')
        cv2.setMouseCallback('SkyMind',mouse)
    try:
        with model_ctx as model, subprocess.Popen(cmd, cwd=ROOT, stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, text=True, bufsize=1) as proc:
            try:
                while True:
                    if not select.select([proc.stdout], [], [], 8)[0]:
                        raise TimeoutError('No reply from simulation')
                    reply = proc.stdout.readline()
                    if not reply:
                        sys.exit('Simulation bridge disconnected')
                    token,state,pos,goal = json.loads(reply)
                    if args.keyboard:
                        frame=np.full((480,640,3),32,dtype=np.uint8)
                        cv2.putText(frame,'KEYBOARD / MOUSE SIM',(20,35),cv2.FONT_HERSHEY_SIMPLEX,.7,(130,231,180),1)
                        cv2.putText(frame,'T take off | WASE steer | X brake',(20,65),cv2.FONT_HERSHEY_SIMPLEX,.55,(220,220,220),1)
                        cv2.putText(frame,'D draw | drag | P save | Enter fly',(20,88),cv2.FONT_HERSHEY_SIMPLEX,.55,(220,220,220),1)
                        if state not in manual_states:
                            key_dir=None
                        label=key_dir or 'IDLE'
                        score=1.
                    else:
                        ok, frame = cam.read()
                        if not ok:
                            sys.exit('Camera disconnected')
                        h,w = frame.shape[:2]
                        frame = cv2.resize(cv2.flip(frame,1),(round(w*480/h),480))
                        before=len(pen) if pen is not None else 0
                        label,score = detect(model,frame,args.style=='point' or pen is not None,
                                             pen if not pen_frozen else None,video=True)
                        if pen is not None and not pen_frozen:
                            if len(pen)>before:
                                last_pen=time.monotonic()
                            elif last_pen and time.monotonic()-last_pen>.25:
                                pen_frozen=True
                    if args.style == 'fixed' and isinstance(label,str):
                        signal = MOVES.get(label,label)
                    elif args.style == 'point' and isinstance(label,str) and label in MOVES:
                        signal = 'Transition'
                    else:
                        signal = label
                    if pen is not None:
                        signal = 'Missing'
                        for a,b in zip(pen,pen[1:]):
                            cv2.line(frame,a,b,(100,255,215),3,cv2.LINE_AA)
                        cv2.putText(frame,('STROKE READY' if pen_frozen else 'DRAW')+' / P save | Enter follow | Space cancel',(15,120 if args.keyboard else 40),
                                    cv2.FONT_HERSHEY_SIMPLEX,.62,(100,255,215),2)
                    panel = display(frame,mode,label,score,state,pos,goal,args.style,args.keyboard)
                    if fullsim:
                        w = frame.shape[1]
                        dot = (w+170+round(pos[0]*10),340-round(pos[1]*10))
                        if not trail or dot!=trail[-1]:
                            trail.append(dot)
                            trail=trail[-700:]
                        def draw_point(p):
                            return w+170+round(p[0]*10),340-round(p[1]*10)
                        preview=planned
                        if pen is not None:
                            try:
                                preview=[(pos[0]+x,pos[1]+y) for x,y in stroke(pen)]
                            except (ValueError,TypeError):
                                preview=[]
                        for a,b in zip(preview,preview[1:]):
                            cv2.line(panel,draw_point(a),draw_point(b),(55,170,255),2,cv2.LINE_AA)
                        for a,b in zip(trail,trail[1:]):
                            cv2.line(panel,a,b,(235,198,69),1,cv2.LINE_AA)
                    cv2.imshow('SkyMind',panel)
                    key = cv2.waitKeyEx(1) if args.keyboard else cv2.waitKey(1) & 255
                    if key in (27,65307,ord('q')) or cv2.getWindowProperty('SkyMind',cv2.WND_PROP_VISIBLE)<1:
                        break
                    if args.keyboard:
                        if key in directions and state in manual_states and pen is None:
                            key_dir=directions[key]
                        elif key==ord('x'):
                            key_dir=None
                        signal={'keyboard':key_dir} if key_dir else 'Missing'
                    if fullsim:
                        if key==32 and pen is not None:
                            pen=None
                            signal='Missing'
                        elif key in (32,ord('l'),ord('t')):
                            pen = None
                            key_dir = None
                            signal = {32:'STOP',ord('l'):'LAND',ord('t'):'TAKEOFF'}[key]
                        elif key==ord('d') and state in manual_states:
                            pen = []
                            pen_frozen=False
                            mouse_down=False
                            last_pen=None
                            key_dir=None
                            signal = 'Missing'
                        elif key in (10,13,65293,65421,ord('p')) and pen is not None:
                            try:
                                preview=[(pos[0]+x,pos[1]+y) for x,y in stroke(pen)]
                                if any(max(map(abs,p))>9.5 for p in preview):
                                    raise ValueError('out of bounds')
                                save_drawing(pen)
                                if key != ord('p'):
                                    planned=preview
                                    signal={'stroke':pen}
                                    trail.clear()
                                pen=None
                                pen_frozen=False
                            except (ValueError,TypeError,OSError):
                                # Keep drawing visible so the operator can reset it.
                                pen_frozen=True
                                signal='Missing'
                    print(json.dumps([token,signal]),file=proc.stdin,flush=True)
            finally:
                proc.stdin.close()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.terminate()
    finally:
        if cam is not None:
            cam.release()
        cv2.destroyAllWindows()


if __name__ == '__main__':
    main()
