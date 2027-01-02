"""Real cross-process Linux flock, simulated M90 only. No D-Bus or audio."""
import asyncio
import json
import importlib.util
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import patch

from edifier_m90.bluez import (
    CoordinationTimeout, LINK_LOCK, LocalLease, OPERATION_LOCK, ReuseBackend,
    Session, SessionPool, TransientBLEError, execute,
)
from edifier_m90.protocol import setter


def log(runtime, actor, action, **fields):
    record = json.dumps(dict(actor=actor, action=action, **fields)) + "\n"
    # An append is a single write from a process; a reader may observe a
    # partially read file only while that append is still in progress.
    fd = os.open(Path(runtime) / "events.jsonl", os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, record.encode())
    finally:
        os.close(fd)


class FakeLink(Session):
    """The actual lock acquisition/release and volume guard, simulated GATT."""

    def __init__(self, runtime, actor, behavior):
        super().__init__()
        self.runtime = Path(runtime)
        self.actor = actor
        self.behavior = behavior
        self.firmware = "2.5.1"
        self.release_complete = False

    async def __aenter__(self):
        self.lock = LocalLease(LINK_LOCK)
        await self.lock.acquire(timeout=5)
        log(self.runtime, self.actor, "open")
        return self

    async def __aexit__(self, *_):
        try:
            # Model the asynchronous disconnect before releasing the lease.
            await asyncio.sleep(.025)
            self.release_complete = True
            log(self.runtime, self.actor, "close")
        finally:
            self.lock.release()

    async def reusable(self):
        return not self.release_complete

    def state(self):
        return json.loads((self.runtime / "state.json").read_text())

    async def read(self, key):
        if self.behavior == "pre-read-error" and key == "volume":
            raise RuntimeError("Lecture préalable du volume impossible")
        return self.state()[key]

    async def send(self, payload):
        # Use the exact setter identity, not an optimistic GUI value.
        value = payload[-2]
        if value <= 2 and payload == setter("sub", value):
            key = "sub"
        elif payload == setter("volume", value):
            key = "volume"
        else:
            raise AssertionError("Trame inattendue dans la simulation.")
        state = self.state()
        state[key] = value
        (self.runtime / "state.json").write_text(json.dumps(state))
        log(self.runtime, self.actor, "write", key=key, value=value)
        if self.behavior in ("att-error", "att-error-volume"):
            # Simulate an ATT error after delivery; any reconnect must only read.
            self.behavior = "normal"
            raise TransientBLEError("ATT 0x0e après livraison simulée")
        if self.behavior == "hang-after-write":
            await asyncio.Event().wait()

    async def snapshot(self, keys=None):
        state = self.state()
        result = {"name": "EDIFIER M90", "firmware": self.firmware, **state}
        log(self.runtime, self.actor, "read", sub=state["sub"], volume=state["volume"])
        return result


def child(runtime, actor, mode):
    os.environ["XDG_RUNTIME_DIR"] = runtime
    # Every write event is logged; an unintended repeat after reconnect is
    # a test failure even if it appears to produce the desired state.
    def factory():
        return FakeLink(runtime, actor, mode)

    if actor == "app":
        # The same long-lived asyncio/thread bridge as the desktop application.
        backend = ReuseBackend(factory, idle_seconds=15)
        try:
            if mode in ("att-error", "hang-after-write"):
                state = asyncio.run(backend.execute("sub", 2))
            else:
                state = asyncio.run(backend.execute())
            print(json.dumps(state), flush=True)
            if mode == "app-idle":
                sys.stdin.read()
        finally:
            backend.close()
        return

    # Exercise the real widget helper's stdin/stdout JSON-lines interface and
    # cancellation/cleanup path. Only replace the physical link factory.
    helper_path = Path(__file__).resolve().parents[1] / "widget/backend/helper.py"
    spec = importlib.util.spec_from_file_location("edifier_widget_helper", helper_path)
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    helper.SessionPool = lambda idle_seconds=6: SessionPool(factory, idle_seconds)
    asyncio.run(helper.serve())


class CrossProcessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="edifier-e1-")
        self.runtime = Path(self.tmp.name)
        (self.runtime / "state.json").write_text(json.dumps({"sub": 0, "source": 4, "volume": 5}))
        self.children = []

    def tearDown(self):
        for proc in self.children:
            if proc.poll() is None:
                proc.kill()
            proc.communicate(timeout=5)
        self.tmp.cleanup()

    def start_child(self, actor, mode):
        p = subprocess.Popen([sys.executable, "-u", __file__, "--child",
                              str(self.runtime), actor, mode],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True, env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
                                              "PYTHONDONTWRITEBYTECODE": "1"})
        self.children.append(p)
        if actor == "widget":
            request = {
                "write-low": {"key": "sub", "value": 1},
                "att-error-volume": {"key": "volume", "value": 8},
                "pre-read-error": {"key": "volume", "value": 8},
                "raise-volume": {"key": "volume", "value": 35, "approved_floor": 10},
                "hang-after-write": {"key": "sub", "value": 2},
            }.get(mode, {})
            p.stdin.write(json.dumps(request) + "\n")
            p.stdin.flush()
            p.stdin.close()
            p.stdin = None
        return p

    def events(self):
        path = self.runtime / "events.jsonl"
        if not path.exists():
            return []
        data = path.read_text()
        # The final append may be in progress when we read the log.
        if not data.endswith("\n"):
            data = data.rsplit("\n", 1)[0] if "\n" in data else ""
        return [json.loads(line) for line in data.splitlines() if line]

    def wait_event(self, actor, action, timeout=5):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if any(x["actor"] == actor and x["action"] == action for x in self.events()):
                return
            time.sleep(.01)
        self.fail(f"Événement absent : {actor} {action} ; {self.events()}")

    def result(self, proc, timeout=8, keep_open=False):
        if keep_open:
            ready, _, _ = select.select([proc.stdout], [], [], timeout)
            if not ready:
                self.fail("Le processus n’a pas donné son état initial.")
            return json.loads(proc.stdout.readline())
        out, err = proc.communicate(timeout=timeout)
        self.assertEqual(proc.returncode, 0, err)
        result = json.loads(out)
        if "ok" in result:
            self.assertTrue(result["ok"], result.get("message"))
            result = result["state"]
        return result

    def test_app_idle_yields_to_widget_without_waiting_15_seconds(self):
        app = self.start_child("app", "app-idle")
        self.assertEqual(self.result(app, keep_open=True)["sub"], 0)
        # A live app has retained its identified link.
        self.assertEqual([e["action"] for e in self.events()], ["open", "read"])
        started = time.monotonic()
        widget = self.start_child("widget", "refresh")
        self.assertEqual(self.result(widget)["sub"], 0)
        self.assertLess(time.monotonic() - started, 5)
        order = [(e["actor"], e["action"]) for e in self.events()]
        self.assertEqual(order, [("app","open"),("app","read"),("app","close"),
                                 ("widget","open"),("widget","read"),("widget","close")])
        self.assertIsNone(app.poll())  # app remained available, not killed

    def test_reconnection_readback_is_exclusive_and_writes_are_not_repeated(self):
        app = self.start_child("app", "att-error")
        self.wait_event("app", "write")
        widget = self.start_child("widget", "write-low")
        first = self.result(app)
        second = self.result(widget)
        self.assertEqual(first["sub"], 2)
        self.assertIn("confirmé après", first["_notice"])
        self.assertEqual(second["sub"], 1)
        events = self.events()
        writes = [(e["actor"], e["value"]) for e in events if e["action"] == "write"]
        self.assertEqual(writes, [("app", 2), ("widget", 1)])
        app_read_index = next(i for i,e in enumerate(events) if e["actor"]=="app" and e["action"]=="read")
        widget_write_index = next(i for i,e in enumerate(events) if e["actor"]=="widget" and e["action"]=="write")
        self.assertLess(app_read_index, widget_write_index)

    def test_kernel_releases_both_locks_after_abrupt_exit_no_replayed_write(self):
        app = self.start_child("app", "hang-after-write")
        self.wait_event("app", "write")
        app.kill()
        app.communicate(timeout=5)
        self.assertLess(app.returncode, 0)
        # A residual file is not a stale ownership token: flock is kernel-owned.
        self.assertTrue((self.runtime / LINK_LOCK).exists())
        self.assertTrue((self.runtime / OPERATION_LOCK).exists())
        widget = self.start_child("widget", "refresh")
        self.assertEqual(self.result(widget)["sub"], 2)
        self.assertEqual([(e["actor"],e["value"]) for e in self.events() if e["action"]=="write"],
                         [("app", 2)])

    def test_widget_crash_releases_both_locks_before_app_read(self):
        widget = self.start_child("widget", "hang-after-write")
        self.wait_event("widget", "write")
        widget.kill()
        widget.communicate(timeout=5)
        app = self.start_child("app", "refresh")
        self.assertEqual(self.result(app)["sub"], 2)
        self.assertEqual([(e["actor"],e["value"]) for e in self.events() if e["action"]=="write"],
                         [("widget", 2)])

    def test_widget_volume_error_after_delivery_is_not_replayed(self):
        widget = self.start_child("widget", "att-error-volume")
        self.wait_event("widget","write")
        app = self.start_child("app","refresh")
        self.assertEqual(self.result(widget)["volume"], 8)
        self.assertEqual(self.result(app)["volume"], 8)
        writes = [(e["actor"],e["key"],e["value"]) for e in self.events() if e["action"]=="write"]
        self.assertEqual(writes, [("widget","volume",8)])

    def test_widget_volume_pre_read_failure_does_not_issue_write(self):
        widget = self.start_child("widget","pre-read-error")
        out, err = widget.communicate(timeout=8)
        self.assertEqual(widget.returncode, 0, err)
        result = json.loads(out)
        self.assertFalse(result["ok"])
        self.assertIn("Lecture préalable",result["message"])
        app = self.start_child("app","refresh")
        self.assertEqual(self.result(app)["volume"], 5)
        self.assertFalse(any(e["action"]=="write" for e in self.events()))

    def test_guard_remains_fresh_after_handoff(self):
        app = self.start_child("app", "app-idle")
        self.result(app, keep_open=True)
        widget = self.start_child("widget", "raise-volume")
        result = self.result(widget)
        self.assertEqual(result["volume"], 5)
        self.assertIn("non envoyée", result["_notice"])
        self.assertFalse(any(e["action"] == "write" for e in self.events()))


class LeaseTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"XDG_RUNTIME_DIR": self.tmp.name})
        self.env.start()

    async def asyncTearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    async def test_wait_timeout_does_not_open_link_or_send(self):
        lease = LocalLease(OPERATION_LOCK)
        await lease.acquire()
        def never():
            self.fail("Une requête bloquée ne doit pas ouvrir de liaison.")
        pool = SessionPool(never, operation_timeout=.06)
        try:
            with self.assertRaises(CoordinationTimeout):
                await pool.execute("sub", 2)
        finally:
            await pool.close()
            lease.release()

    async def test_cancelled_waiter_does_not_retain_fd_or_lock(self):
        first, second = LocalLease(OPERATION_LOCK), LocalLease(OPERATION_LOCK)
        await first.acquire()
        task = asyncio.create_task(second.acquire())
        await asyncio.sleep(.06)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertIsNone(second.fd)
        first.release()
        try:
            await second.acquire(.1)
            self.assertIsNotNone(second.fd)
        finally:
            second.release()

    async def test_private_lock_rejects_symlink(self):
        target = Path(self.tmp.name) / "target"
        target.write_text("keep")
        Path(self.tmp.name, LINK_LOCK).symlink_to(target)
        with self.assertRaises(OSError):
            await LocalLease(LINK_LOCK).acquire()
        self.assertEqual(target.read_text(), "keep")

    async def test_real_session_waits_for_previous_link_before_dbus(self):
        previous = LocalLease(LINK_LOCK)
        await previous.acquire()
        reached = asyncio.Event()
        fake = types.ModuleType("dbus_next")
        fake.BusType = types.SimpleNamespace(SYSTEM=None)
        fake.Variant = object
        aio = types.ModuleType("dbus_next.aio")

        class SimulatedBus:
            def __init__(self, **kwargs):
                reached.set()
                raise RuntimeError("Arrêt simulé avant D-Bus")

        aio.MessageBus = SimulatedBus
        try:
            with patch.dict(sys.modules, {"dbus_next": fake, "dbus_next.aio": aio}):
                task = asyncio.create_task(Session().__aenter__())
                await asyncio.sleep(.1)
                self.assertFalse(reached.is_set())
                previous.release()
                with self.assertRaisesRegex(RuntimeError, "Arrêt simulé"):
                    await asyncio.wait_for(task, 1)
                self.assertTrue(reached.is_set())
        finally:
            previous.release()
        # Failed entry also released the new process's link lease.
        next_lease = LocalLease(LINK_LOCK)
        await next_lease.acquire(.1)
        next_lease.release()

    async def test_cleanup_exception_releases_actual_session_lease(self):
        session = Session()
        session.lock = LocalLease(LINK_LOCK)
        await session.lock.acquire()
        def failed_disconnect():
            raise RuntimeError("Erreur de fermeture simulée")
        session.bus = types.SimpleNamespace(disconnect=failed_disconnect)
        with self.assertRaisesRegex(RuntimeError, "fermeture"):
            await session.__aexit__(None, None, None)
        self.assertIsNone(session.lock)
        following = LocalLease(LINK_LOCK)
        await following.acquire(.1)
        following.release()

    async def test_same_pool_serializes_concurrent_requests(self):
        runtime = Path(self.tmp.name)
        (runtime/"state.json").write_text(json.dumps({"sub": 0, "source": 4, "volume": 5}))
        pool = SessionPool(lambda: FakeLink(runtime, "one", "normal"))
        async def no_wait(_):
            pass
        try:
            results = await asyncio.gather(pool.execute("sub", 1, pause=no_wait),
                                           pool.execute("sub", 2, pause=no_wait))
            self.assertEqual([r["sub"] for r in results], [1,2])
        finally:
            await pool.close()
        events = [json.loads(line) for line in (runtime/"events.jsonl").read_text().splitlines()]
        self.assertEqual([e["action"] for e in events], ["open","write","read","write","read","close"])

    async def test_previous_widget_helper_entry_point_arbitrates(self):
        pool = SessionPool()
        # It has the production Session factory; patch only the actual BLE
        # entry, and hold the operation lock to prove compatibility routing.
        lease = LocalLease(OPERATION_LOCK)
        await lease.acquire()
        pool.operation_timeout = .06
        try:
            with patch.object(Session, "__aenter__", side_effect=AssertionError("Bluetooth interdit")):
                with self.assertRaises(CoordinationTimeout):
                    await execute(session_factory=pool.acquire)
        finally:
            lease.release()
            await pool.close()


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--child":
        child(*sys.argv[2:])
    else:
        unittest.main()
