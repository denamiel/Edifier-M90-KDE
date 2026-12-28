import unittest
from edifier_m90.bluez import execute, TransientBLEError, detect_candidate, readback_fields, matching_devices, DEVICE, SEARCH
from edifier_m90.protocol import setter

class Device:
    def __init__(self, failures=(), sends=(), state=0, apply=True):
        self.failures=list(failures);self.sends=list(sends);self.state=state;self.apply=apply
        self.opens=0;self.closes=0;self.writes=[];self.reads=[]
    def __call__(self):
        return Link(self)
class Link:
    def __init__(self,device):self.d=device
    async def __aenter__(self):
        self.d.opens+=1
        if self.d.failures and self.d.failures.pop(0):
            raise TransientBLEError("Connexion interrompue")
        return self
    async def __aexit__(self,*_):self.d.closes+=1
    async def prepare_change(self,key,value):return setter(key,value)
    async def send(self,data):
        self.d.writes.append(data)
        if self.d.apply:self.d.state=data[-2]
        if self.d.sends and self.d.sends.pop(0):
            raise TransientBLEError("ATT error: 0x0e")
    async def snapshot(self,keys=None):
        self.d.reads.append(keys)
        return {"name":"EDIFIER M90","firmware":"2.5.1","sub":self.d.state,"source":4}
async def no_wait(_):pass
class ReconnectTests(unittest.IsolatedAsyncioTestCase):
    async def test_read_retry(self):
        d=Device(failures=[True,False])
        r=await execute(session_factory=d,pause=no_wait)
        self.assertEqual(d.opens,2);self.assertEqual(d.writes,[])
        self.assertIn("reconnexion",r["_notice"])
    async def test_write_only_once_even_when_att_error(self):
        d=Device(sends=[True])
        r=await execute("sub",2,session_factory=d,pause=no_wait)
        self.assertEqual(d.opens,2);self.assertEqual(d.writes,[setter("sub",2)])
        self.assertEqual(r["sub"],2);self.assertIn("confirmé après",r["_notice"])
    async def test_rejected_write_readback_is_real(self):
        d=Device(sends=[True],apply=False)
        r=await execute("sub",2,session_factory=d,pause=no_wait)
        self.assertEqual(d.writes,[setter("sub",2)])
        self.assertEqual(r["sub"],0);self.assertIn("non confirmé",r["_notice"])
    async def test_connect_retry_before_mutation(self):
        d=Device(failures=[True,False])
        r=await execute("sub",1,session_factory=d,pause=no_wait)
        self.assertEqual(d.writes,[setter("sub",1)]);self.assertEqual(r["sub"],1)
    async def test_read_exhaustion_after_write_never_repeats(self):
        d=Device(failures=[False,True,True],sends=[True])
        with self.assertRaisesRegex(TransientBLEError,"aucune répétition"):
            await execute("sub",2,session_factory=d,pause=no_wait)
        self.assertEqual(d.writes,[setter("sub",2)])
    async def test_readback_only_changed_field(self):
        d=Device()
        r=await execute("sub",2,session_factory=d,pause=no_wait)
        self.assertEqual(d.reads,[("sub","source")])
        self.assertTrue(r["_partial"])
        self.assertEqual(r["sub"],2)
    async def test_refresh_is_full_read(self):
        d=Device()
        r=await execute(session_factory=d,pause=no_wait)
        self.assertEqual(d.reads,[None])
        self.assertNotIn("_partial",r)
    def test_source_and_profile_related_fields(self):
        self.assertEqual(readback_fields("source"),("source","volume","profile","eq"))
        self.assertEqual(readback_fields("profile"),("profile","source","eq"))
    async def test_no_write_when_read_only(self):
        d=Device()
        async def reject(*_):raise RuntimeError("Micrologiciel non validé")
        class ReadonlyLink(Link):
            prepare_change=reject
        with self.assertRaisesRegex(RuntimeError,"Micrologiciel non validé"):
            await execute("sub",2,session_factory=lambda:ReadonlyLink(d),pause=no_wait)
        self.assertEqual(d.writes,[]);self.assertEqual(d.opens,1)
class V:
    def __init__(self,value):self.value=value
def device(rssi=None,connected=False,path="/org/bluez/hci0/dev_TEST"):
    props={"Name":V("EDIFIER BLE"),"UUIDs":V([SEARCH]),"Connected":V(connected)}
    if rssi is not None:props["RSSI"]=V(rssi)
    return {path:{DEVICE:props}}
class DetectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_cache_is_not_advertisement(self):
        async def objects():return device()
        with self.assertRaisesRegex(TransientBLEError,"Aucune annonce BLE"):
            await detect_candidate(objects,"/org/bluez/hci0",pause=no_wait)
    async def test_wait_for_fresh_signal(self):
        values=iter([device(),device(-65)])
        async def objects():return next(values)
        path,props=await detect_candidate(objects,"/org/bluez/hci0",pause=no_wait)
        self.assertEqual(props["RSSI"].value,-65)
    async def test_wait_for_previous_link_to_release(self):
        values=iter([device(connected=True),device(-64)])
        async def objects():return next(values)
        path,props=await detect_candidate(objects,"/org/bluez/hci0",pause=no_wait)
        self.assertFalse(props["Connected"].value)
    async def test_busy_link_never_adopted(self):
        async def objects():return device(-50,True)
        with self.assertRaisesRegex(RuntimeError,"occupée"):
            await detect_candidate(objects,"/org/bluez/hci0",pause=no_wait)
    async def test_multiple_candidates_rejected(self):
        async def objects():return device(-50)|device(-60,path="/org/bluez/hci0/dev_TEST2")
        with self.assertRaisesRegex(RuntimeError,"Plusieurs"):
            await detect_candidate(objects,"/org/bluez/hci0",pause=no_wait)
if __name__=="__main__":unittest.main()
