import asyncio, unittest
from edifier_m90.protocol import *
from edifier_m90.demo import Demo
class Tests(unittest.TestCase):
    def test_reads(self):
        self.assertEqual(frame(0x61).hex(),"aaec610000f7")
        self.assertEqual(frame(0x66).hex(),"aaec660000fc")
        self.assertEqual(frame(0x43).hex(),"aaec430000d9")
    def test_volume(self):
        self.assertEqual(setter("volume",0).hex(),"aaec67000100fe")
        self.assertEqual(parse("volume",b"\x32\x08"),8)
        for v in [-1,51,True,3.2]:
            with self.assertRaises(ProtocolError):setter("volume",v)
    def test_source(self):
        self.assertEqual(setter("source",4).hex(),"aaec6200021d041b")
        self.assertEqual(parse("source",b"\x1d\x04"),4)
        with self.assertRaises(ProtocolError):parse("source",b"\x0f\x04")
    def test_checksum(self):
        self.assertEqual(decode(bytes.fromhex("bbec660002320849"))[-1],b"\x32\x08")
        with self.assertRaises(ProtocolError): decode(bytes.fromhex("bbec660002320848"))
        with self.assertRaises(ProtocolError): decode(b"")
    def test_profiles(self):
        self.assertEqual(setter("profile",3).hex(),"aaecc40001035e")
        self.assertEqual(setter("sub",2).hex(),"aaed1400020002af")
    def test_timer(self):
        self.assertEqual(setter("timer",15).hex(),"aaecd10002000f78")
        self.assertEqual(setter("timer",0).hex(),"aaecd2000068")
    def test_eq(self):
        data=b"\x10\x09"+b"".join(bytes((i,f//256,f%256,6)) for i,f in enumerate(FREQUENCIES))
        r=parse("eq",data)
        self.assertEqual(setter("eq",(0,0,62,7)).hex(),"aaec44000400003e0723")
        self.assertTrue(matches("eq",r,(0,0,62,6)))
        with self.assertRaises(ProtocolError):setter("eq",(0,0,62,13))
    def test_disallowed(self):
        for key in ("play","reset","shutdown","firmware","codec"):
            with self.assertRaises(ProtocolError):setter(key,1)
    def test_demo(self):
        d=Demo();self.assertEqual(asyncio.run(d.execute())["volume"],12)
        self.assertEqual(asyncio.run(d.execute("volume",20))["volume"],20)
        with self.assertRaises(RuntimeError):asyncio.run(d.execute("eq",(0,0,62,7)))
        asyncio.run(d.execute("profile",3))
        self.assertEqual(asyncio.run(d.execute("eq",(0,0,62,7)))["eq"][0][-1],7)
if __name__=="__main__":unittest.main()
