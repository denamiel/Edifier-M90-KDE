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

    async def test_successful_cleanup_releases_lease(self):
        async def disconnect():
            self.connected = False
        self.session.device.call_disconnect.side_effect = disconnect
        await self.session.__aexit__(None, None, None)
        self.session.device.call_disconnect.assert_awaited_once()
        await self.assert_released()


if __name__ == "__main__":
    unittest.main()
