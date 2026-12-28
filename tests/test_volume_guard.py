import unittest
from edifier_m90.bluez import Session, VolumeConfirmationRequired, execute
from edifier_m90.protocol import setter

class VolumeDevice(Session):
    def __init__(self,actual):
        super().__init__()
        self.firmware="2.5.1"
        self.actual=actual
        self.writes=[]
        self.reads=[]
    async def __aenter__(self):return self
    async def __aexit__(self,*_):pass
    async def read(self,key):
        self.reads.append(key)
        if key=="source":return 4
        if key!="volume":raise AssertionError(key)
        return self.actual
    async def send(self,data):
        self.writes.append(data)
        self.actual=data[-2]

async def no_wait(_):pass
class VolumeGuardTests(unittest.IsolatedAsyncioTestCase):
    async def test_stale_display_large_increase_not_sent(self):
        # UI was at 34 but the remote has changed it to 10.
        d=VolumeDevice(10)
        state=await execute("volume",35,session_factory=lambda:d,pause=no_wait)
        self.assertEqual(d.writes,[])
        self.assertEqual(state["volume"],10)
        self.assertIn("non envoyée",state["_notice"])
        self.assertEqual(d.reads,["volume"])
    async def test_explicit_approval_matching_fresh_volume(self):
        d=VolumeDevice(10)
        state=await execute("volume",35,approved_floor=10,session_factory=lambda:d,pause=no_wait)
        self.assertEqual(d.writes,[setter("volume",35)])
        self.assertEqual(state["volume"],35)
        self.assertEqual(d.reads,["volume","volume","source"])
    async def test_approval_invalid_after_external_decrease(self):
        d=VolumeDevice(5)
        state=await execute("volume",35,approved_floor=10,session_factory=lambda:d,pause=no_wait)
        self.assertEqual(d.writes,[])
        self.assertEqual(state["volume"],5)
    async def test_approval_safe_with_smaller_increase(self):
        d=VolumeDevice(15)
        state=await execute("volume",35,approved_floor=10,session_factory=lambda:d,pause=no_wait)
        self.assertEqual(d.writes,[setter("volume",35)])
        self.assertEqual(state["volume"],35)
    async def test_small_increase_and_decrease_need_no_approval(self):
        for old,new in ((34,35),(35,10),(10,21)):
            d=VolumeDevice(old)
            result=await execute("volume",new,session_factory=lambda:d,pause=no_wait)
            self.assertEqual(d.writes,[setter("volume",new)])
            self.assertEqual(result["volume"],new)
    async def test_exact_threshold_blocked(self):
        d=VolumeDevice(10)
        result=await execute("volume",22,session_factory=lambda:d,pause=no_wait)
        self.assertEqual(d.writes,[])
        self.assertEqual(result["volume"],10)
if __name__=="__main__":unittest.main()
