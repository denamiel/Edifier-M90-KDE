import asyncio
import unittest
from edifier_m90.bluez import Session,wait_for_gatt,DEVICE,CHAR,SERVICE,RX,TX,TransientBLEError
class V:
    def __init__(self,value):self.value=value
path="/org/bluez/hci0/dev_TEST"
service=path+"/service0001"
def state(connected=True,ready=True):
    return {path:{DEVICE:{"Connected":V(connected),"ServicesResolved":V(ready)}},
            service:{"org.bluez.GattService1":{"UUID":V(SERVICE)}},
            service+"/char0002":{CHAR:{"UUID":V(RX)}},
            service+"/char0003":{CHAR:{"UUID":V(TX)}}}
class FastGattTests(unittest.IsolatedAsyncioTestCase):
    async def test_poll_uses_subsecond_interval(self):
        st=iter([state(ready=False),state()])
        delays=[]
        async def objects():return next(st)
        async def pause(n):delays.append(n)
        chars=await wait_for_gatt(objects,path,pause=pause)
        self.assertEqual(delays,[.25]);self.assertEqual(set(chars),{RX,TX})
    async def test_cached_gatt_not_used_for_disconnected_device(self):
        async def objects():return state(connected=False)
        async def pause(_):pass
        with self.assertRaisesRegex(TransientBLEError,"interrompue"):
            await wait_for_gatt(objects,path,pause=pause)
    async def test_disconnect_signal_avoids_poll_wait(self):
        async def objects():raise AssertionError("deja deconnecte")
        with self.assertRaisesRegex(TransientBLEError,"expiré"):
            await wait_for_gatt(objects,path,disconnected=lambda:"Délai expiré")
    async def test_disconnect_blocks_command(self):
        s=Session()
        s.disconnected("org.bluez.Reason.Timeout","Connection timeout")
        with self.assertRaisesRegex(TransientBLEError,"expiré"):
            await s.send(b"test")
        self.assertIsNone(s.tx if hasattr(s,"tx") else None)
    async def test_first_request_has_no_fixed_delay(self):
        s=Session();s.Variant=lambda *a:a;s.kind="command"
        calls=[]
        class Tx:
            async def call_write_value(self,data,options):calls.append(data)
        s.tx=Tx()
        await s.send(b"first")
        self.assertEqual(calls,[b"first"]);self.assertIsNotNone(s.last_send)
    async def test_disconnect_during_read_releases_wait(self):
        s=Session()
        async def send(_):s.disconnected("org.bluez.Reason.Remote","")
        s.send=send
        with self.assertRaisesRegex(TransientBLEError,"enceinte"):
            await s.read("name")
if __name__=="__main__":unittest.main()
