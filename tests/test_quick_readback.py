import unittest
from edifier_m90.bluez import Session,execute,TransientBLEError,readback_fields
from edifier_m90.protocol import setter

class Fake(Session):
    def __init__(self,states,fail=()):
        super().__init__();self.firmware="2.5.1";self.states=list(states);self.fail=list(fail)
        self.reads=[];self.writes=[]
    async def __aenter__(self):return self
    async def __aexit__(self,*_):pass
    async def read(self,key):
        self.reads.append(key)
        if key in self.fail:raise TransientBLEError("Link lost")
        if key=="profile":return self.states.pop(0)
        if key=="source":return 1
        if key=="eq":return [(0,0,62,6)]
        raise AssertionError(key)
    async def send(self,data):self.writes.append(data)
async def no_wait(_):pass
class QuickReadbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_source_refreshed_and_preset_skips_eq(self):
        d=Fake([1]);delays=[]
        async def pause(n):delays.append(n)
        result=await execute("profile",1,session_factory=lambda:d,pause=pause)
        self.assertEqual(delays,[.25]);self.assertEqual(d.reads,["profile","source"])
        self.assertEqual(d.writes,[setter("profile",1)])
        self.assertEqual(result["source"],1);self.assertIsNone(result["eq"])
    async def test_optional_source_failure_keeps_confirmed_setting(self):
        d=Fake([1],fail=["source"])
        result=await execute("profile",1,session_factory=lambda:d,pause=no_wait)
        self.assertEqual(result["profile"],1);self.assertIsNone(result["source"])
        self.assertIn("Source non relue",result["_notice"])
        self.assertEqual(d.writes,[setter("profile",1)])
    async def test_custom_reads_eq_when_available(self):
        d=Fake([3])
        result=await execute("profile",3,session_factory=lambda:d,pause=no_wait)
        self.assertEqual(d.reads,["profile","source","eq"])
        self.assertEqual(result["eq"],[(0,0,62,6)])
    async def test_old_value_after_quick_check_rechecked_without_repeat(self):
        d=Fake([0,2]);delays=[]
        async def pause(n):delays.append(n)
        result=await execute("profile",2,session_factory=lambda:d,pause=pause)
        self.assertEqual(result["profile"],2);self.assertEqual(delays,[.25,.35])
        self.assertEqual(d.writes,[setter("profile",2)])
    async def test_requested_field_failure_not_treated_as_confirmation(self):
        d=Fake([],fail=["profile"])
        with self.assertRaisesRegex(TransientBLEError,"aucune répétition"):
            await execute("profile",2,session_factory=lambda:d,pause=no_wait)
        self.assertEqual(d.writes,[setter("profile",2)])
