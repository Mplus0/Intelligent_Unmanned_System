"""SkyMind snake game. Keyboard or existing local gesture recognizer.
The game board is a projection of simulator odometry; never connects to hardware.
"""
import argparse
from contextlib import nullcontext
import json
import select
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
from control import MOVES

ROOT = Path(__file__).resolve().parent
TURN = {ord('w'):(0,1),ord('s'):(0,-1),ord('a'):(-1,0),ord('d'):(1,0),
        2490368:(0,1),2621440:(0,-1),2424832:(-1,0),2555904:(1,0)}
COMMAND = {ord('t'):'TAKEOFF',ord('g'):'START_SNAKE',ord('l'):'LAND',32:'STOP'}


def render(frame, state, position, game, backend, label):
    h,w=frame.shape[:2]
    panel=cv2.copyMakeBorder(frame,0,0,0,440,cv2.BORDER_CONSTANT,value=(28,27,25))
    def text(s,x,y,col=(232,235,239),sz=.54):
        cv2.putText(panel,s,(x,y),cv2.FONT_HERSHEY_SIMPLEX,sz,col,1,cv2.LINE_AA)
    green=(105,222,135)
    text('SKYMIND / SNAKE',w+20,29,green,.75)
    text(backend.upper()+' SIM   |   '+state,w+20,55)
    text('Z %.2f m   |   SCORE %d'%(position[2],game['score'] if game else 0),w+20,81,green)
    size=34
    cx,cy=w+220,258
    radius=game['radius'] if game else 4
    def pixel(cell):
        return cx+round(cell[0]*size), cy-round(cell[1]*size)
    for y in range(-radius,radius+1):
        for x in range(-radius,radius+1):
            u,v=pixel((x,y))
            cv2.rectangle(panel,(u-size//2+1,v-size//2+1),(u+size//2-1,v+size//2-1),
                          (53,53,49),1)
    if game:
        body=game['body']
        for i,cell in reversed(list(enumerate(body))):
            u,v=pixel(cell)
            cv2.rectangle(panel,(u-14,v-14),(u+14,v+14),
                          green if i==0 else (74,132,79),-1)
        if game['food'] is not None:
            cv2.circle(panel,pixel(game['food']),10,(66,107,255),-1)
        if game['target'] is not None:
            u,v=pixel(game['target'])
            cv2.rectangle(panel,(u-15,v-15),(u+15,v+15),(50,195,255),2)
        # White dot is actual odometry, distinct from the completed grid-cell head.
        real=[(p-o)/game['cell'] for p,o in zip(position[:2],game['origin'])]
        cv2.circle(panel,pixel(real),7,(248,248,248),-1)
        text('GAME: '+game['status']+' | '+game.get('body_source','default').upper(),w+20,431,green)
    else:
        text('T: take off, then G: start',w+20,431,green)
    text('WASD / point: turn  |  G: restart',w+20,454,sz=.50)
    text('Space: stop   L: land   Q: quit',w+20,474,sz=.50)
    if label is not None:
        text(str(label) if not isinstance(label,list) else 'POINTING',12,26,green)
    return panel


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--backend',choices=['mock','gazebo'],default='mock')
    parser.add_argument('--backend-python',default='/usr/bin/python3')
    parser.add_argument('--camera',type=int,default=0)
    parser.add_argument('--seed',type=int,default=42)
    parser.add_argument('--keyboard',action='store_true',help='Run with no camera')
    parser.add_argument('--style',choices=['point','fixed'],default='point')
    args=parser.parse_args()
    cmd=[sys.executable if args.backend=='mock' else args.backend_python,
         '-m','gazebo.adapter','--snake']
    if args.backend=='mock':
        cmd.append('--mock')
    cam=None
    model_ctx=nullcontext(None)
    if not args.keyboard:
        from app import recognizer, detect
        cam=cv2.VideoCapture(args.camera)
        if not cam.isOpened():
            raise SystemExit('Camera unavailable. Use --keyboard for the same simulation game.')
        model_ctx=recognizer(video=True)
    try:
        with model_ctx as model, subprocess.Popen(cmd,cwd=ROOT,stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,text=True,bufsize=1) as proc:
            try:
                while True:
                    if not select.select([proc.stdout],[],[],8)[0]:
                        raise TimeoutError('No reply from simulation')
                    line=proc.stdout.readline()
                    if not line:
                        raise RuntimeError('Simulation bridge disconnected')
                    token,state,pos,goal,game=json.loads(line)
                    if cam is not None:
                        ok,frame=cam.read()
                        if not ok:
                            raise RuntimeError('Camera disconnected; simulation stopped')
                        h,w=frame.shape[:2]
                        frame=cv2.resize(cv2.flip(frame,1),(round(w*480/h),480))
                        label,_=detect(model,frame,args.style=='point',video=True)
                        signal=list(MOVES[label]) if args.style=='fixed' and isinstance(label,str) and label in MOVES else label
                    else:
                        label='KEYBOARD MODE'
                        signal='Missing'
                        frame=np.full((480,440,3),35,dtype=np.uint8)
                        for i,line in enumerate(('1. T: take off','2. Wait until hovering','3. G: start / restart','4. WASD: turn',
                                                  'White dot = actual position','Green = completed cells','Orange = next cell, red = food')):
                            cv2.putText(frame,line,(20,80+45*i),cv2.FONT_HERSHEY_SIMPLEX,.56,(220,220,220),1,cv2.LINE_AA)
                    panel=render(frame,state,pos,game,args.backend,label)
                    cv2.imshow('SkyMind Snake',panel)
                    key=cv2.waitKeyEx(20)
                    if key in (27,ord('q')) or cv2.getWindowProperty('SkyMind Snake',cv2.WND_PROP_VISIBLE)<1:
                        break
                    if key in COMMAND:
                        signal={'start_snake':args.seed} if key==ord('g') else COMMAND[key]
                    elif key in TURN:
                        signal={'turn':TURN[key]}
                    print(json.dumps([token,signal]),file=proc.stdin,flush=True)
            finally:
                proc.stdin.close()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    proc.wait(timeout=2)
    finally:
        if cam is not None:
            cam.release()
        cv2.destroyAllWindows()


if __name__=='__main__':
    main()
