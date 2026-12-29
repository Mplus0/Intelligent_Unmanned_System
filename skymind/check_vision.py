"""Optional inference check against public MediaPipe test fixtures."""
from urllib.request import urlretrieve
import cv2
import math
from control import Controller, Mock
from app import ROOT, detect, recognizer, display

def sample(name):
    target = ROOT/'.models'/(name+'.jpg')
    if not target.exists():
        urlretrieve('https://storage.googleapis.com/mediapipe-assets/'+name+'.jpg', target)
    image = cv2.imread(str(target))
    if image is None:
        raise ValueError(str(target))
    return image


def main():
    hands = sample('left_hands')
    thumb = sample('thumb_up')
    cases = [('Open_Palm',hands[:,:hands.shape[1]//2]),
             ('Pointing_Up',sample('pointing_up')), ('Victory',sample('victory')),
             ('Thumb_Up',thumb), ('Thumb_Down',cv2.rotate(thumb,cv2.ROTATE_180)),
             ('Missing',hands)]
    errors = []
    labels = {}
    with recognizer() as model:
        for expected, image in cases:
            label, score = detect(model,image)
            display(image,'CHECK',label,score,'TEST',(0,0),None)
            print(f'{expected:12} {label:12} {score:.2f}')
            labels[expected] = label
            if expected != label:
                errors.append(expected)
        image = sample('pointing_up')
        h,w = image.shape[:2]
        for angle in range(0,360,45):
            matrix = cv2.getRotationMatrix2D((w/2,h/2),-angle,1)
            frame = cv2.warpAffine(image,matrix,(w,h))
            direction,_ = detect(model,frame,True)
            rad = math.radians(angle)
            if not isinstance(direction,list) or math.dist(direction,(math.sin(rad),math.cos(rad))) > .12:
                errors.append(str(angle))
        print('Checked 8 rotations of the pointing sample')
    if errors:
        raise SystemExit('Unexpected classifications: '+str(errors))


    ctrl, sim = Controller(), Mock()
    sent, arrived = [], []
    tick = 0
    for direction in ['Thumb_Up','Victory','Thumb_Down','Pointing_Up']:
        for label in [labels['Open_Palm']]*7 + [labels[direction]]*35:
            tick += 1
            now = tick / 10
            state, goal = ctrl.update(now, label, *sim.read(now))
            if goal:
                sent.append(goal)
                sim.send(goal)
            if state == 'ARRIVED':
                arrived.append(sim.pos)
    if sent != [(0,2,1.5),(2,2,1.5),(2,0,1.5),(0,0,1.5)] or arrived != sent:
        raise SystemExit('Unexpected replay result')
    print('Model labels to mock: 4/4 arrivals')


if __name__ == '__main__':
    main()
