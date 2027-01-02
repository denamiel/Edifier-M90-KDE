#!/usr/bin/python3
"""Private JSON-lines bridge; one sequential operation, no pairing or playback."""
import argparse
import asyncio
import json
import signal
import sys

from edifier_m90.bluez import SessionPool
from edifier_m90.demo import Demo
from edifier_m90.protocol import setter

# Leave time for the backend's bounded cancellation and cleanup before Qt's
# independent 240-second deadline. Never send a replacement request.
REQUEST_TIMEOUT = 210


async def respond(request, backend):
    try:
        if not isinstance(request, dict) or set(request) - {"key", "value", "approved_floor"}:
            raise ValueError("Requête invalide")
        key = request.get("key")
        value = request.get("value")
        floor = request.get("approved_floor")
        if key is not None:
            if not isinstance(key, str):
                raise ValueError("Réglage invalide")
            setter(key, value)
        elif value is not None:
            raise ValueError("Lecture invalide")
        if floor is not None and (key != "volume" or type(floor) is not int or not 0 <= floor <= 50):
            raise ValueError("Confirmation invalide")
        try:
            result = await asyncio.wait_for(backend(key, value, approved_floor=floor), REQUEST_TIMEOUT)
        except TimeoutError:
            message = ("Commande non confirmée (aucune répétition automatique)"
                       if key is not None else "Lecture non confirmée")
            return {"ok": False, "message": message + " : délai expiré ; actualise."}
        return {"ok": True, "state": result}
    except Exception as error:
        return {"ok": False, "message": str(error) or type(error).__name__}


async def serve(demo=False):
    pool = None if demo else SessionPool(idle_seconds=6)
    simulation = Demo() if demo else None

    async def backend(key, value, approved_floor=None):
        if simulation is not None:
            return await simulation.execute(key, value)
        return await pool.execute(key, value, approved_floor=approved_floor)

    loop = asyncio.get_running_loop()
    reader = asyncio.StreamReader(limit=4096)
    transport, _ = await loop.connect_read_pipe(lambda: asyncio.StreamReaderProtocol(reader), sys.stdin)
    task = asyncio.current_task()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, task.cancel)
    try:
        while line := await reader.readline():
            try:
                request = json.loads(line)
                result = await respond(request, backend)
            except (ValueError, TypeError):
                result = {"ok": False, "message": "Requête JSON invalide"}
            print(json.dumps(result, ensure_ascii=False), flush=True)
    except asyncio.CancelledError:
        pass
    finally:
        transport.close()
        if pool is not None:
            await pool.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true", help="Simulation sans Bluetooth")
    args = parser.parse_args()
    asyncio.run(serve(args.demo))
