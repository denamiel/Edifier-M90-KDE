import asyncio
import unittest
import os
import tempfile
from unittest.mock import patch
from edifier_m90.bluez import SessionPool, ReuseBackend, execute, TransientBLEError
from test_reconnect import Device, Link, no_wait
from edifier_m90.protocol import setter

class PoolDevice(Device):
    def __init__(self,**kwargs):
        super().__init__(**kwargs);self.links=[]
    def __call__(self):
        link=PoolLink(self);self.links.append(link);return link
class PoolLink(Link):
    def __init__(self,d):
        super().__init__(d);self.alive=True
    async def reusable(self):return self.alive

class PoolTests(unittest.IsolatedAsyncioTestCase):
    async def test_reuse_identified_link(self):
        d=PoolDevice();p=SessionPool(d)
        try:
            a=await execute(session_factory=p.acquire,pause=no_wait)
            b=await execute("sub",2,session_factory=p.acquire,pause=no_wait)
            self.assertEqual((a["sub"],b["sub"]),(0,2))
            self.assertEqual(d.opens,1);self.assertEqual(d.writes,[setter("sub",2)])
        finally:await p.close()
        self.assertEqual(d.closes,1)
    async def test_idle_releases_no_background_reads(self):
        d=PoolDevice();p=SessionPool(d,idle_seconds=.02)
        try:
            await execute(session_factory=p.acquire,pause=no_wait)
            await asyncio.sleep(.06)
            self.assertEqual(d.closes,1);self.assertEqual(d.reads,[None])
            await execute(session_factory=p.acquire,pause=no_wait)
            self.assertEqual(d.opens,2)
        finally:await p.close()
    async def test_disconnect_before_next_operation(self):
        d=PoolDevice();p=SessionPool(d)
        try:
            await execute(session_factory=p.acquire,pause=no_wait)
            d.links[0].alive=False
            await execute("sub",1,session_factory=p.acquire,pause=no_wait)
            self.assertEqual(d.opens,2);self.assertEqual(d.closes,1)
            self.assertEqual(d.writes,[setter("sub",1)])
        finally:await p.close()
    async def test_write_error_reconnects_without_repeating(self):
        d=PoolDevice(sends=[True]);p=SessionPool(d)
        try:
            await execute(session_factory=p.acquire,pause=no_wait)
            state=await execute("sub",2,session_factory=p.acquire,pause=no_wait)
            self.assertEqual(d.opens,2);self.assertEqual(d.closes,1)
            self.assertEqual(d.writes,[setter("sub",2)]);self.assertEqual(state["sub"],2)
        finally:await p.close()
    async def test_stale_idle_callback_cannot_close_reused_link(self):
        d=PoolDevice();p=SessionPool(d,idle_seconds=.03)
        try:
            async with p.acquire():pass
            marker=p.idle_generation
            async with p.acquire():
                t=asyncio.create_task(p._expire(marker))
                await asyncio.sleep(.05)
                self.assertEqual(d.closes,0)
            await t
            self.assertEqual(d.closes,0)
        finally:await p.close()
    async def test_error_releases_link_and_close_is_idempotent(self):
        d=PoolDevice();p=SessionPool(d)
        with self.assertRaises(RuntimeError):
            async with p.acquire():raise RuntimeError("failure")
        self.assertEqual(d.closes,1)
        await p.close();await p.close()
        self.assertEqual(d.closes,1)
        with self.assertRaisesRegex(RuntimeError,"fermée"):
            async with p.acquire():pass

class BridgeTests(unittest.TestCase):
    def test_separate_qt_event_loops_share_connection_and_shutdown(self):
        d=PoolDevice()
        with tempfile.TemporaryDirectory() as runtime, patch.dict(os.environ,{"XDG_RUNTIME_DIR":runtime}):
            backend=ReuseBackend(d)
            try:
                asyncio.run(backend.execute())
                asyncio.run(backend.execute())
                self.assertEqual(d.opens,1);self.assertEqual(d.reads,[None,None])
            finally:backend.close()
        self.assertEqual(d.closes,1)
        self.assertFalse(backend.thread.is_alive())

from edifier_m90.bluez import Session, NoAdvertisementError
class ScanAdapter:
    def __init__(self):self.filters=[];self.starts=0;self.stops=0
    async def call_set_discovery_filter(self,args):self.filters.append(args)
    async def call_start_discovery(self):self.starts+=1
    async def call_stop_discovery(self):self.stops+=1
class DiscoveryFallbackTests(unittest.IsolatedAsyncioTestCase):
    def make_session(self):
        s=Session();s.adapter=ScanAdapter();s.Variant=lambda _,value:value;return s
    async def test_unfiltered_fallback_only_for_no_advertisement(self):
        s=self.make_session();polls=[]
        async def detect(*_,max_polls,**kwargs):
            polls.append(max_polls)
            if len(polls)==1:raise NoAdvertisementError("not found")
            return "identified",{}
        self.assertEqual(await s.discover("adapter",pause=no_wait,detect=detect),("identified",{}))
        self.assertEqual(polls,[32,48]);self.assertIn("UUIDs",s.adapter.filters[0])
        self.assertNotIn("UUIDs",s.adapter.filters[1]);self.assertEqual(s.adapter.starts,s.adapter.stops)
        self.assertFalse(s.scanning)
    async def test_ambiguous_or_busy_never_falls_back(self):
        s=self.make_session()
        async def detect(*_,**kwargs):raise RuntimeError("Plusieurs appareils")
        with self.assertRaisesRegex(RuntimeError,"Plusieurs"):
            await s.discover("adapter",pause=no_wait,detect=detect)
        self.assertEqual(s.adapter.starts,1);self.assertEqual(s.adapter.stops,1)
    async def test_both_scans_stop_on_failure(self):
        s=self.make_session()
        async def detect(*_,**kwargs):raise NoAdvertisementError("not found")
        with self.assertRaises(NoAdvertisementError):
            await s.discover("adapter",pause=no_wait,detect=detect)
        self.assertEqual(s.adapter.starts,2);self.assertEqual(s.adapter.stops,2)
