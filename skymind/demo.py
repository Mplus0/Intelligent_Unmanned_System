"""Offline synthetic gesture replay. No ROS, camera, model or network."""
from control import Controller, Mock


def replay():
    sim, ctrl = Mock(), Controller()
    prev = None
    tick = 0
    for move in ['Thumb_Up','Victory','Thumb_Down','Pointing_Up']:
        for label in ['Open_Palm']*7 + [move]*36:
            tick += 1
            now = tick / 10
            p, speed, good = sim.read(now)
            state, goal = ctrl.update(now, label, p, speed, good)
            if goal:
                sim.send(goal)
            if state != prev:
                print(f'{now:4.1f}s  {label:12} {state:11}  {p[0]:4.1f} {p[1]:4.1f} {p[2]:4.1f}')
            prev = state
            yield state, p


if __name__ == '__main__':
    print('LOCAL MOCK  /  synthetic labels     X    Y    Z')
    arrivals = [p for state,p in replay() if state == 'ARRIVED']
    if arrivals != [(0,2,1.5),(2,2,1.5),(2,0,1.5),(0,0,1.5)]:
        raise SystemExit('Unexpected route')
    print('4/4 arrived')
