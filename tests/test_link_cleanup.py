"""Regression tests for the actual Session cleanup with simulated BlueZ."""
import asyncio
import os
import tempfile
import types
import unittest
from unittest.mock import AsyncMock, Mock, patch

from edifier_m90.bluez import DEVICE, LINK_LOCK, LocalLease, Session


class CleanupTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"XDG_RUNTIME_DIR": self.tmp.name})
        self.env.start()
        self.session = Session()
        self.session.path = "/org/bluez/hci0/dev_TEST"
        self.session.lock = LocalLease(LINK_LOCK)
        await self.session.lock.acquire()
        self.session.owned = True
        self.session.bus = types.SimpleNamespace(disconnect=Mock())
        self.session.device = types.SimpleNamespace(call_disconnect=AsyncMock())
        self.connected = True

        async def objects():
            return {self.session.path: {DEVICE: {"Connected": types.SimpleNamespace(value=self.connected)}}}

        self.session.objects = objects

    async def asyncTearDown(self):
        if self.session.lock:
            self.session.lock.release()
        self.env.stop()
        self.tmp.cleanup()

    async def assert_released(self):
        self.assertIsNone(self.session.lock)
        next_lease = LocalLease(LINK_LOCK)
        await next_lease.acquire(.1)
        next_lease.release()
        self.session.bus.disconnect.assert_called_once()

    async def test_disconnect_refused_while_link_still_connected(self):
        self.session.device.call_disconnect.side_effect = RuntimeError("Simulated refusal")
        with self.assertLogs("edifier_m90.bluez", level="WARNING") as logs:
            await self.session.__aexit__(None, None, None)
        self.assertIn("liaison", " ".join(logs.output).lower())
        self.assertNotIn("dev_TEST", " ".join(logs.output))
        self.session.device.call_disconnect.assert_awaited_once()
        await self.assert_released()

    async def test_disconnect_acknowledged_but_connected_flag_persists(self):
        with self.assertLogs("edifier_m90.bluez", level="WARNING") as logs:
            await self.session.__aexit__(None, None, None)
        self.assertIn("liaison", " ".join(logs.output).lower())
        self.assertNotIn("dev_TEST", " ".join(logs.output))
        self.session.device.call_disconnect.assert_awaited_once()
        await self.assert_released()

    async def test_already_disconnected_owned_link(self):
        self.connected = False
        self.session.disconnect_reason = "Liaison interrompue"
        await self.session.__aexit__(None, None, None)
        self.session.device.call_disconnect.assert_not_awaited()
        await self.assert_released()

    async def test_never_disconnects_unowned_link(self):
        self.session.owned = False
        await self.session.__aexit__(None, None, None)
        self.session.device.call_disconnect.assert_not_awaited()
        await self.assert_released()

    async def test_cancelled_close_waits_for_confirmed_release(self):
        disconnecting = asyncio.Event()
        finish = asyncio.Event()
        async def disconnect():
            disconnecting.set()
            await finish.wait()
            self.connected = False
        self.session.device.call_disconnect.side_effect = disconnect
        task = asyncio.create_task(self.session.__aexit__(None, None, None))
        await asyncio.wait_for(disconnecting.wait(), 1)
        task.cancel()
        await asyncio.sleep(.01)
        self.assertTrue(LocalLease(LINK_LOCK).held_by_other())
        finish.set()
        with self.assertRaises(asyncio.CancelledError):
            await asyncio.wait_for(task, 1)
        await self.assert_released()

    async def test_late_connect_acknowledgement_is_owned_and_cleaned(self):
        self.session.owned = False
        started = asyncio.Event()
        reply = asyncio.Event()
        async def connect():
            started.set()
            await reply.wait()
        self.session.device.call_connect = connect
        async def disconnect():
            self.connected = False
        self.session.device.call_disconnect.side_effect = disconnect
        task = asyncio.create_task(self.session.connect_owned(grace=.2))
        await started.wait()
        task.cancel()
        reply.set()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(self.session.owned)
        await self.session.__aexit__(None, None, None)
        self.session.device.call_disconnect.assert_awaited_once()
        await self.assert_released()

    async def test_unanswered_connect_does_not_claim_link(self):
        self.session.owned = False
        async def connect():
            await asyncio.Event().wait()
        self.session.device.call_connect = connect
        with self.assertLogs("edifier_m90.bluez", level="WARNING"):
            with self.assertRaises(TimeoutError):
                await self.session.connect_owned(timeout=.01, grace=.01)
        self.assertFalse(self.session.owned)
        await self.session.__aexit__(None, None, None)
        self.session.device.call_disconnect.assert_not_awaited()
        await self.assert_released()

    async def test_refused_connect_does_not_claim_link(self):
        self.session.owned = False
        self.session.device.call_connect = AsyncMock(side_effect=RuntimeError("InProgress"))
        with self.assertRaises(RuntimeError):
            await self.session.connect_owned()
        self.assertFalse(self.session.owned)
        await self.session.__aexit__(None, None, None)
        self.session.device.call_disconnect.assert_not_awaited()
        await self.assert_released()

    async def test_failed_disconnect_reply_with_observed_release(self):
        async def disconnect():
            self.connected = False
            raise RuntimeError("Simulated late error")
        self.session.device.call_disconnect.side_effect = disconnect
        with self.assertNoLogs("edifier_m90.bluez", level="WARNING"):
            await self.session.__aexit__(None, None, None)
        self.session.device.call_disconnect.assert_awaited_once()
        await self.assert_released()

    async def test_successful_cleanup_releases_lease(self):
        async def disconnect():
            self.connected = False
        self.session.device.call_disconnect.side_effect = disconnect
        await self.session.__aexit__(None, None, None)
        self.session.device.call_disconnect.assert_awaited_once()
        await self.assert_released()


if __name__ == "__main__":
    unittest.main()
