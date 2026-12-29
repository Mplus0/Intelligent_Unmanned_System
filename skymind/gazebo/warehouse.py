"""Offline industrial hall. All positions and dimensions are in metres."""
from math import pi,cos,sin
from pathlib import Path
from xml.sax.saxutils import escape

ASSETS=Path(__file__).with_name('warehouse')

def hall():
    parts=[]
    def add(x,y,z,w,d,h,color,yaw=0):
        rgb=color+' 1'
        parts.append(f'<visual name="v{len(parts)}"><pose>{x} {y} {z} 0 0 {yaw}</pose>'
                     f'<geometry><box><size>{w} {d} {h}</size></box></geometry>'
                     f'<material><ambient>{rgb}</ambient><diffuse>{rgb}</diffuse></material></visual>')
    def model(kind,x,y,yaw=0):
        uri=escape((ASSETS/'meshes'/f'aws_robomaker_warehouse_{kind}_01_visual.DAE').as_uri())
        parts.append(f'<visual name="rack{len(parts)}"><pose>{x} {y} 0 0 0 {yaw}</pose>'
                     f'<geometry><mesh><uri>{uri}</uri></mesh></geometry></visual>')
    steel,white,gold,teal='.065 .13 .2','.88 .93 .94','1 .58 .045','.015 .42 .47'
    add(0,0,-.055,28,28,.1,'.38 .43 .47')
    add(0,0,7.6,28,28,.15,'.62 .69 .73')
    for i in range(4):
        a=pi*i/2
        def beam(x,y,z,w,d,h,col):
            add(x*cos(a)-y*sin(a),x*sin(a)+y*cos(a),z,w,d,h,col,a)
        beam(0,14,3.75,28,.18,7.5,'.68 .74 .78')
        beam(0,13.88,1.1,28,.09,2.2,teal)
        beam(0,13.8,2.25,28,.09,.14,gold)
        beam(0,10,.002,20,.12,.003,gold)
        for x in range(-12,13,4):
            beam(x,13.61,3.75,.26,.35,7.5,steel)
            if x==0: continue
            model('ShelfD' if x>0 else 'ShelfE',x*cos(a)-12*sin(a),x*sin(a)+12*cos(a),a)
        for x in range(-10,11,4):
            beam(x,13.76,5.5,3.65,.14,1.9,'.48 .76 .88')
            beam(x,13.6,5.5,.065,.07,1.9,steel)
            beam(x,13.6,5.5,3.65,.07,.065,steel)
        for x in (-1.8,1.8):
            beam(x,13.3,1.65,.18,.25,3.3,gold)
        for j in range(11):
            beam(0,13.45,.15+.3*j,3.5,.14,.28,'.22 .31 .39')
        for x in range(-9,10,2):
            beam(x,9.65,.002,.92,.075,.003,white)
        for x in (-1,1):
            for j in range(5):
                beam(x,11.5+j*.18,.16,1.35,.16,.06,'.72 .47 .23')
            for k in [-.55,0,.55]:
                beam(x+k,11.86,.07,.13,.87,.13,'.47 .29 .12')
            beam(x,11.86,.57,1.17,.82,.76,'.72 .51 .31')
            beam(x,11.86,.96,.1,.82,.023,'.9 .72 .5')
    for i in range(-12,13,4):
        add(i,0,7.18,.22,28,.42,steel)
        for y in (-9,-3,3,9):
            add(i,y,6.9,.45,2.8,.12,white)
    for x in (-8,-4,4,8):
        for k in (0,1):
            add(x*k,x*(1-k),.001,19,.018,.002,'.29 .34 .37',k*pi/2)
    model('PalletJackB',11,0,pi/2)
    model('PalletJackB',-11,0,-pi/2)
    for i in range(48):
        a=i*pi/24
        add(1.55*cos(a),1.55*sin(a),.009,.105,.21,.006,gold,a)
    for x in (-.46,.46): add(x,0,.01,.18,1.65,.008,white)
    add(0,0,.01,.92,.18,.008,white)
    return ''.join(parts)
