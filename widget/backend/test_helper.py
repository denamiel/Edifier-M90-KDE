import asyncio
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch
from edifier_m90.demo import Demo
from helper import respond


class BridgeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.demo = Demo()
        self.calls = []

    async def backend(self, key, value, approved_floor=None):
        self.calls.append((key,value,approved_floor))
        return await self.demo.execute(key,value)

    async def test_invalid_is_never_forwarded(self):
        for req in ({'key':'raw','value':1},{'key':'volume','value':51}, {'key':'tone','value':1}, {'key':'source','value':9}, {'key':'timer','value':3}, {'key':'volume','value':True}, {'key':'profile','value':1,'approved_floor':2}, {'key':'volume','value':10,'approved_floor':True}, {'extra':True}, [], {'value':1}):
            self.assertFalse((await respond(req,self.backend))['ok'], req)
        self.assertEqual(self.calls, [])

    async def test_read_and_all_settings(self):
        self.assertEqual((await respond({},self.backend))['state']['name'],'EDIFIER M90')
        for key,value in [('volume',15),('source',4),('profile',3),('sub',2),('multipoint',True),('power_save',False),('tone',True),('timer',15),('eq',[0,0,62,8])]:
            r=await respond({'key':key,'value':value},self.backend)
            self.assertTrue(r['ok'],r)
            self.assertEqual(list(r['state'][key][0]) if key=='eq' else r['state'][key],value)
        self.assertEqual(len(self.calls),10)

    async def test_failure_not_retried(self):
        async def fail(key,value,approved_floor=None):
            self.calls.append(key)
            raise RuntimeError('interrompu')
        self.assertFalse((await respond({'key':'profile','value':1},fail))['ok'])
        self.assertEqual(self.calls,['profile'])

    async def test_timeout_waits_for_cleanup_and_never_repeats_volume(self):
        cleaned = asyncio.Event()
        async def stalled(key, value, approved_floor=None):
            self.calls.append((key,value))
            try:
                await asyncio.Event().wait()
            finally:
                await asyncio.sleep(.01)
                cleaned.set()
        with patch("helper.REQUEST_TIMEOUT", .01):
            result = await respond({"key":"volume","value":8}, stalled)
        self.assertFalse(result["ok"])
        self.assertIn("aucune répétition automatique", result["message"])
        self.assertTrue(cleaned.is_set())
        self.assertEqual(self.calls, [("volume",8)])

    async def test_confirmation_forwarded(self):
        self.assertTrue((await respond({'key':'volume','value':39,'approved_floor':12},self.backend))['ok'])
        self.assertEqual(self.calls,[('volume',39,12)])

class ProcessTest(unittest.TestCase):
    def test_pipe_and_state(self):
        script=Path(__file__).with_name('helper.py')
        result=subprocess.run([sys.executable,str(script),'--demo'],input='{}\n{"key":"profile","value":3}\n{"key":"eq","value":[0,0,62,9]}\n{}\n',text=True,capture_output=True,timeout=10,check=True)
        lines=[json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual(len(lines),4)
        self.assertTrue(all(x['ok'] for x in lines),lines)
        self.assertEqual(lines[-1]['state']['eq'][0][3],9)
        self.assertEqual(lines[-1]['state']['profile'],3)
