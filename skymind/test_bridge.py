import json
from pathlib import Path
import subprocess
import sys
import time
import unittest


class TestBridge(unittest.TestCase):
    def test_live_mock(self):
        with subprocess.Popen([sys.executable, str(Path(__file__).with_name('bridge.py')), '--mock','--step'],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
            states = []
            try:
                for label in ['Open_Palm']*6 + ['Thumb_Up']*33:
                    token, state, pos, goal = json.loads(proc.stdout.readline())
                    states.append(state)
                    time.sleep(.1)
                    print(json.dumps([token, label]), file=proc.stdin, flush=True)
            finally:
                proc.stdin.close()
                proc.stdout.read()
                self.assertEqual(proc.wait(timeout=3), 0)
            self.assertEqual(states.count('SENT'),1)
            self.assertIn('ARRIVED', states)
            self.assertEqual(pos,[0.,2.,1.5])

    def test_continuous_watchdog(self):
        with subprocess.Popen([sys.executable, str(Path(__file__).with_name('bridge.py')), '--mock'],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
            try:
                for signal in ['Open_Palm']*9 + [[1,0]]*18:
                    token,state,pos,goal = json.loads(proc.stdout.readline())
                    time.sleep(.05)
                    print(json.dumps([token,signal]),file=proc.stdin,flush=True)
                self.assertEqual(state,'STEERING')
                token,*_ = json.loads(proc.stdout.readline())
                time.sleep(.5)
                print(json.dumps([token,[1,0]]),file=proc.stdin,flush=True)
                _,state,_,goal = json.loads(proc.stdout.readline())
                self.assertEqual(state,'WAIT FOR LINK')
                self.assertIsNone(goal)
            finally:
                proc.stdin.close()
                proc.stdout.read()
                self.assertEqual(proc.wait(timeout=3),0)
