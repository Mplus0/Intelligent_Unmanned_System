"""Read-only OpenCV view for MCP plans and measured simulator positions."""
import asyncio
import cv2
import numpy as np
from snake_app import render as snake_render

WINDOW = 'SkyMind MCP | simulator feedback'


def render(context, mission):
    if context.get('game'):
        base=np.full((480,560,3),28,np.uint8)
        cv2.putText(base,'MCP / SIMULATION',(20,34),cv2.FONT_HERSHEY_SIMPLEX,.75,(105,222,135),2)
        cv2.putText(base,'Independent game | /turn w/a/s/d',(20,66),cv2.FONT_HERSHEY_SIMPLEX,.54,(240,240,240),1)
        return snake_render(base,context['state'],context['position'],context['game'],context['backend'],None)
    img=np.full((600,1080,3),25,np.uint8)
    mint,amber,cyan,white=(105,222,135),(45,170,255),(245,202,70),(235,235,235)
    def put(value,x,y,c=white,s=.52):
        cv2.putText(img,str(value),(x,y),cv2.FONT_HERSHEY_SIMPLEX,s,c,1,cv2.LINE_AA)
    put('SKYMIND / MCP  |  '+context['backend'].upper()+' SIMULATION',20,32,mint,.76)
    put('Original drawing',20,79,white,.63)
    put('Frozen plan + measured path',390,79,white,.63)
    put('Orange = planned | cyan = measured',390,106)
    put('State: '+context['state'],810,38,mint,.49)
    steps=mission.get('plan_steps',[]) if mission else []
    originals=[s['original_path'] for s in steps if 'original_path' in s]
    def line(points,convert,color,width=2):
        for a,b in zip(points,points[1:]):
            cv2.line(img,convert(a),convert(b),color,width,cv2.LINE_AA)
    if originals:
        path=originals[0]
        xs,ys=zip(*path)
        cx,cy=(max(xs)+min(xs))/2,(max(ys)+min(ys))/2
        scale=235/max(max(xs)-min(xs),max(ys)-min(ys),.1)
        line(path,lambda p:(int(190+(p[0]-cx)*scale),int(248-(p[1]-cy)*scale)),white,3)
    else: put('No drawing in this plan',20,245)
    position=context['position']
    paths=[s['path'] for s in steps if 'path' in s]
    actual=mission.get('actual_path',[]) if mission else []
    # Stable global axes: prevents rescaling while the path is executed.
    px=lambda p:(int(655+p[0]*18),int(302-p[1]*18))
    for i in range(-10,11,2):
        cv2.line(img,px((i,-10)),px((i,10)),(55,55,55),1)
        cv2.line(img,px((-10,i)),px((10,i)),(55,55,55),1)
    for path in paths: line(path,px,amber,2)
    line(actual,px,cyan,3)
    cv2.circle(img,px(position),7,mint,-1,cv2.LINE_AA)
    put('X %.2f | Y %.2f | Z %.2f m'%tuple(position),390,510)
    if mission:
        put(mission['mission_id'],20,411,mint,.53)
        put(mission['status'],20,437,mint,.57)
        put('Step %d/%d'%(min(mission['step_index']+1,len(steps)),len(steps)),20,464)
        put(' > '.join(s['action'] for s in steps)[:55],20,490,white,.48)
        if mission.get('error'): put('Error: '+str(mission['error'])[:40],20,519,amber,.48)
    else: put('Waiting for a mission preview / submission.',20,441,mint,.60)
    put('Actual MCP tools and operator confirmation are in the terminal.  |  Q closes panel only.',20,575,white,.53)
    return img


async def monitor(session,call):
    """Polling read-only; terminal keeps independent confirmation and control."""
    try:
        while True:
            ctx=await call(session,'get_context',{})
            mid=ctx.get('active_mission') or ctx.get('last_mission')
            m=await call(session,'get_mission',{'mission_id':mid}) if mid else None
            cv2.imshow(WINDOW,render(ctx,m))
            if cv2.waitKey(1)&255 in (ord('q'),27) or cv2.getWindowProperty(WINDOW,cv2.WND_PROP_VISIBLE)<1:
                return
            await asyncio.sleep(.15)
    finally:
        try: cv2.destroyWindow(WINDOW)
        except cv2.error: pass
