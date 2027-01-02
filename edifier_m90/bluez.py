"""Local session through BlueZ D-Bus; no pairing, no audio transport."""
import asyncio
import fcntl
import logging
import os
import threading
import stat
from contextlib import asynccontextmanager
from pathlib import Path
from .protocol import READS, decode, frame, parse, setter, matches, ProtocolError

SERVICE = "48094503-1a48-11e9-ab14-d663bd873d93"
SEARCH = "00004503-0000-1000-8000-00805f9b34fb"
RX = "48090001-1a48-11e9-ab14-d663bd873d93"
TX = "48090002-1a48-11e9-ab14-d663bd873d93"
DEVICE = "org.bluez.Device1"
ADAPTER = "org.bluez.Adapter1"
PROP = "org.freedesktop.DBus.Properties"
CHAR = "org.bluez.GattCharacteristic1"
KNOWN_FIRMWARE = "2.5.1"
LINK_LOCK = "edifier-m90-kde.lock"  # compatible with previous releases
OPERATION_LOCK = "edifier-m90-kde-operation.lock"
LOCK_TIMEOUT = 30
IDLE_CONTENTION_INTERVAL = .15
LOG = logging.getLogger(__name__)
CLEANUP_LINK_NOTICE = "Liaison BLE : libération non confirmée ; aucune déconnexion supplémentaire automatique."
CONNECT_NOTICE = "Liaison BLE : résultat de connexion inconnu ; aucune déconnexion sans propriété confirmée."

class CoordinationTimeout(RuntimeError):
    """A cooperating client has not released its lock before the deadline."""

class LocalLease:
    """Same-user Linux flock, never unlinked and never blocking the event loop.

    Separate opens are intentional: two pools in a single process also contend.
    Kernel release on exit (including SIGKILL) needs no unsafe stale-PID deletion.
    Only the regular, private lock file in the user's runtime directory is used.
    """
    def __init__(self, name):
        self.name = name
        self.fd = None

    def _open(self):
        path = Path(os.environ["XDG_RUNTIME_DIR"]) / self.name
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_nlink != 1:
                raise RuntimeError("Fichier de coordination Bluetooth non sûr.")
            return fd
        except BaseException:
            os.close(fd)
            raise

    async def acquire(self, timeout=LOCK_TIMEOUT):
        if self.fd is not None:
            raise RuntimeError("Verrou déjà acquis.")
        fd = self._open()
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        try:
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    remaining = deadline - loop.time()
                    if remaining <= 0:
                        raise CoordinationTimeout("Une autre opération Bluetooth est toujours en cours ; réessaie.")
                    await asyncio.sleep(min(.05, remaining))
                else:
                    self.fd = fd
                    return
        except BaseException:
            os.close(fd)
            raise

    def held_by_other(self):
        fd = self._open()
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            return False
        finally:
            os.close(fd)

    def release(self):
        fd, self.fd = self.fd, None
        if fd is not None:
            os.close(fd)

    async def __aenter__(self):
        await self.acquire()
        return self

    async def __aexit__(self, *_):
        self.release()


class TransientBLEError(RuntimeError):
    """Retry a read or a connection, never an uncertain mutation."""

class NoAdvertisementError(TransientBLEError):
    """Discovery found no fresh candidate within its polling budget."""

class VolumeConfirmationRequired(RuntimeError):
    """The actual volume differs from the level the user approved."""
    def __init__(self,current,target):
        self.current=current
        self.target=target
        super().__init__(f"Volume actuel {current}/50 ; hausse à {target}/50 non envoyée. "
                         "Choisis à nouveau ce niveau pour confirmer si tu le souhaites.")

def transient(error):
    return isinstance(error, (TransientBLEError, TimeoutError, OSError)) or type(error).__name__ == "DBusError"

def get(obj,key,default=None):
    return obj[key].value if key in obj else default

def readback_fields(key):
    """Only newly affected values are queried after a setting change."""
    return {"source":("source","volume","profile","eq"),
            "profile":("profile","source","eq")}.get(key,(key,"source"))

def matching_devices(data,adapter_path):
    return [(path,props) for path,obj in data.items()
            if path.startswith(adapter_path+"/") and (props:=obj.get(DEVICE,{}))
            and get(props,"Name","").upper()=="EDIFIER BLE"
            and SEARCH in get(props,"UUIDs",[])]

async def detect_candidate(objects,adapter_path,*,pause=asyncio.sleep,max_polls=80):
    """Never use a cached device without a present advertising RSSI.
    Wait for a busy link to be released, without disconnecting another client."""
    busy_count=0
    for _ in range(max_polls):
        candidates=matching_devices(await objects(),adapter_path)
        active=[(path,props) for path,props in candidates
                if get(props,"RSSI") is not None or get(props,"Connected",False)]
        if len(active)>1:
            raise RuntimeError("Plusieurs appareils Edifier détectés ; aucun réglage envoyé.")
        if active:
            path,props=active[0]
            if not get(props,"Connected",False) and get(props,"RSSI") is not None:
                return path,props
            busy_count+=1
            if busy_count>=24:
                raise RuntimeError("Liaison BLE occupée ou pas encore libérée. Ferme les autres interfaces Edifier, attends puis actualise. Si le blocage persiste, vérifie la connexion EDIFIER BLE dans Bluetooth.")
        else:
            busy_count=0
        await pause(.25)
    raise NoAdvertisementError("Aucune annonce BLE des M90 reçue. Vérifie que les enceintes sont accessibles.")

async def wait_for_gatt(objects,path,*,pause=asyncio.sleep,disconnected=lambda:None):
    """Poll every 250 ms, preserving the original 28 s maximum deadline."""
    for attempt in range(112):
        if disconnected():
            raise TransientBLEError(disconnected())
        data=await objects()
        props=data.get(path,{}).get(DEVICE,{})
        service=[p for p,v in data.items() if p.startswith(path+"/") and get(v.get("org.bluez.GattService1",{}),"UUID")==SERVICE]
        if service and get(props,"Connected",False) and get(props,"ServicesResolved",False):
            chars={get(v[CHAR],"UUID"):(p,v[CHAR]) for p,v in data.items() if p.startswith(service[0]+"/") and CHAR in v}
            if RX in chars and TX in chars:return chars
        if attempt>=12 and not get(props,"Connected",False):
            raise TransientBLEError("Connexion BLE interrompue.")
        await pause(.25)
    raise TransientBLEError("Service de commande M90 non accessible dans l’état actuel.")

class Session:
    def __init__(self):
        self.bus = self.adapter = self.device = self.rx = None
        self.path = None
        self.scanning = self.owned = False
        self.queue = asyncio.Queue()
        self.lock = None
        self.stage = "Initialisation"
        self.disconnect_reason = None
        self.last_send = None
        self.notifying = False
    async def proxy(self,path,iface):
        return self.bus.get_proxy_object("org.bluez",path,await self.bus.introspect("org.bluez",path)).get_interface(iface)
    async def objects(self):
        return await self.om.call_get_managed_objects()
    async def __aenter__(self):
        from dbus_next import BusType, Variant
        from dbus_next.aio import MessageBus
        self.Variant = Variant
        try:
            self.stage = "Attente de la liaison locale"
            self.lock = LocalLease(LINK_LOCK)
            await self.lock.acquire()
            self.bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
            self.om = await self.proxy("/","org.freedesktop.DBus.ObjectManager")
            adapters = [(p,v[ADAPTER]) for p,v in (await self.objects()).items() if ADAPTER in v and get(v[ADAPTER],"Powered",False)]
            if len(adapters)!=1: raise RuntimeError("Un seul adaptateur Bluetooth actif est nécessaire.")
            adapter_path=adapters[0][0]
            self.adapter = await self.proxy(adapter_path,ADAPTER)
            self.stage = "Détection BLE"
            path,info=await self.discover(adapter_path)
            self.path=path
            self.device = await self.proxy(path,DEVICE)
            if hasattr(self.device,"on_disconnected"):
                self.device.on_disconnected(self.disconnected)
            # Recheck ownership after stopping discovery; never steal another client.
            if get((await self.objects()).get(path,{}).get(DEVICE,{}),"Connected",False):
                raise TransientBLEError("Liaison BLE devenue occupée ; nouvelle tentative après attente.")
            self.stage = "Connexion BLE"
            await self.connect_owned()
            self.stage = "Découverte des services BLE"
            chars=await wait_for_gatt(self.objects,path,disconnected=lambda:self.disconnect_reason)
            # Build the RX and TX proxies concurrently; RX properties use the same
            # introspection as the characteristic when available.
            rx_path,tx_path=chars[RX][0],chars[TX][0]
            async def char_object(p):
                return self.bus.get_proxy_object("org.bluez",p,await self.bus.introspect("org.bluez",p))
            rx_obj,tx_obj=await asyncio.gather(char_object(rx_path),char_object(tx_path))
            self.rx=rx_obj.get_interface(CHAR)
            self.tx=tx_obj.get_interface(CHAR)
            self.props=rx_obj.get_interface(PROP)
            self.kind="command" if "write-without-response" in get(chars[TX][1],"Flags",[]) else "request"
            self.props.on_properties_changed(self.changed)
            self.stage = "Abonnement aux notifications"
            if self.disconnect_reason:raise TransientBLEError(self.disconnect_reason)
            # No fixed wait after ServicesResolved: the link may expire in <1 s.
            await asyncio.wait_for(self.rx.call_start_notify(),8)
            self.notifying=True
            self.stage = "Identification du M90"
            name=await self.read("name")
            if name!="EDIFIER M90": raise RuntimeError("Le nom retourné ne correspond pas au M90 attendu.")
            self.firmware=await self.read("firmware")
            return self
        except BaseException as error:
            await self.__aexit__(None,None,None)
            if transient(error):
                raise TransientBLEError(f"{self.stage} : {error}") from error
            raise
    async def discover(self,adapter_path,*,pause=asyncio.sleep,detect=detect_candidate):
        """Try a filtered scan, then general LE discovery if no advert arrived.
        Identity and fresh RSSI are still required by detect_candidate in both scans.
        No other discovered device is connected or queried.
        """
        for filtered,polls in ((True,32),(False,48)):
            args={"Transport":self.Variant("s","le"),"DuplicateData":self.Variant("b",True)}
            if filtered:args["UUIDs"]=self.Variant("as",[SEARCH])
            await self.adapter.call_set_discovery_filter(args)
            await self.adapter.call_start_discovery()
            self.scanning=True
            try:
                await pause(.15)
                return await detect(self.objects,adapter_path,pause=pause,max_polls=polls)
            except NoAdvertisementError:
                if not filtered:raise
            finally:
                await self.adapter.call_stop_discovery()
                self.scanning=False
    def disconnected(self,reason,message):
        legal={"org.bluez.Reason.Timeout":"Délai de connexion Bluetooth expiré",
               "org.bluez.Reason.Remote":"Déconnexion par l’enceinte",
               "org.bluez.Reason.Local":"Déconnexion locale"}
        self.disconnect_reason=legal.get(reason,"Liaison Bluetooth interrompue")
        self.queue.put_nowait(None)
    def changed(self,iface,changes,invalidated):
        if iface==CHAR and "Value" in changes:
            self.queue.put_nowait(bytes(changes["Value"].value))
    async def connect_owned(self, *, timeout=25, grace=2):
        """Keep a pending D-Bus reply briefly if the caller is interrupted.

        Only a successful reply permits cleanup of the connection. InProgress,
        AlreadyConnected and an unanswered request never confer ownership.
        """
        pending = asyncio.create_task(self.device.call_connect())
        try:
            await asyncio.wait_for(asyncio.shield(pending), timeout)
        except (asyncio.CancelledError, TimeoutError):
            try:
                await asyncio.wait_for(asyncio.shield(pending), grace)
            except (asyncio.CancelledError, TimeoutError):
                LOG.warning(CONNECT_NOTICE)
                pending.cancel()
                await asyncio.gather(pending, return_exceptions=True)
            except Exception:
                # A rejected connection is not ours to disconnect.
                pass
            else:
                self.owned = True
            raise
        else:
            self.owned = True

    async def __aexit__(self,*_):
        # Don't release the local lease mid-cleanup just because the caller
        # cancels (e.g. SIGTERM while the widget is exiting).
        cleanup = asyncio.create_task(self._close())
        cancelled = False
        while not cleanup.done():
            try:
                await asyncio.shield(cleanup)
            except asyncio.CancelledError:
                cancelled = True
        cleanup.result()
        if cancelled:
            raise asyncio.CancelledError

    async def _close(self):
        try:
            if self.rx and self.notifying and not self.disconnect_reason:
                try: await asyncio.wait_for(self.rx.call_stop_notify(),3)
                except Exception: pass
            if self.owned and self.device:
                if not self.disconnect_reason:
                    try:
                        await asyncio.wait_for(self.device.call_disconnect(),5)
                    except Exception:
                        # Even a failed reply can follow an actual disconnect.
                        # Query the state; never repeat a global Disconnect
                        # when another client may have taken over.
                        pass
                released = False
                deadline = asyncio.get_running_loop().time() + 3.2
                if self.path:
                    for _ in range(8):
                        remaining = deadline - asyncio.get_running_loop().time()
                        if remaining <= 0:
                            break
                        try:
                            data = await asyncio.wait_for(self.objects(), min(remaining, 1))
                            if self.path not in data:
                                released = True
                                break
                            props = data[self.path].get(DEVICE, {})
                            if get(props, "Connected") is False:
                                released = True
                                break
                        except Exception:
                            pass
                        await asyncio.sleep(min(.35, max(0, deadline - asyncio.get_running_loop().time())))
                if not released:
                    LOG.warning(CLEANUP_LINK_NOTICE)
            if self.scanning and self.adapter:
                try: await asyncio.wait_for(self.adapter.call_stop_discovery(),3)
                except Exception: pass
        finally:
            # Even a D-Bus teardown failure must never leak the kernel lease.
            try:
                if self.bus:self.bus.disconnect()
            finally:
                if self.lock:self.lock.release();self.lock=None
    async def reusable(self):
        if not self.owned or not self.path or self.disconnect_reason:return False
        props=(await self.objects()).get(self.path,{}).get(DEVICE,{})
        return (not self.disconnect_reason and get(props,"Connected",False)
                and get(props,"ServicesResolved",False))
    async def send(self,data):
        if self.disconnect_reason:raise TransientBLEError(self.disconnect_reason)
        # Preserve the minimum spacing between writes, but start the first
        # identification request immediately after subscription.
        if self.last_send is not None:
            delay=.12-(asyncio.get_running_loop().time()-self.last_send)
            if delay>0:await asyncio.sleep(delay)
        if self.disconnect_reason:raise TransientBLEError(self.disconnect_reason)
        while not self.queue.empty():self.queue.get_nowait()
        await asyncio.wait_for(self.tx.call_write_value(data,{"type":self.Variant("s",self.kind)}),5)
        self.last_send=asyncio.get_running_loop().time()
    async def read(self,key):
        group,op=READS[key]
        await self.send(frame(op,group=group))
        end=asyncio.get_running_loop().time()+3
        while True:
            left=end-asyncio.get_running_loop().time()
            if left<=0:raise TimeoutError("Pas de réponse : "+key)
            try: packet=await asyncio.wait_for(self.queue.get(),left)
            except asyncio.TimeoutError: raise TimeoutError("Pas de réponse : "+key) from None
            if packet is None:raise TransientBLEError(self.disconnect_reason or "Liaison BLE interrompue.")
            try: prefix,g,o,payload=decode(packet)
            except ProtocolError:continue
            if prefix==0xBB and (g,o)==(group,op):return parse(key,payload)
    async def snapshot(self,keys=None):
        result={"name":"EDIFIER M90","firmware":self.firmware}
        fields=tuple(READS if keys is None else keys)
        for index,key in enumerate(fields):
            if key in result:continue
            # The EQ is only editable in Custom. Avoid another query when a
            # confirmed preset is selected, and never retain an old curve.
            if key=="eq" and result.get("profile") in (0,1,2):
                result[key]=None
                continue
            try:result[key]=await self.read(key)
            except Exception as error:
                if isinstance(error,(TimeoutError,ProtocolError)):
                    result[key]=None
                elif keys is not None and index>0 and result.get(fields[0]) is not None and transient(error):
                    # The requested setting was actually read. A subsequent
                    # optional source/EQ query must not invalidate that evidence.
                    for remaining in fields[index:]:result[remaining]=None
                    break
                else:raise
        return result
    async def prepare_change(self,key,value,*,approved_floor=None):
        if self.firmware!=KNOWN_FIRMWARE:raise RuntimeError("Micrologiciel non validé ; lecture seule.")
        if key=="volume":
            current=await self.read("volume")
            # Refuse a large increase based only on a stale GUI value.
            if value-current>=12 and (type(approved_floor) is not int or
                    not 0<=approved_floor<=50 or current<approved_floor):
                raise VolumeConfirmationRequired(current,value)
        if key=="eq":
            if await self.read("profile")!=3:raise RuntimeError("Sélectionne le profil Custom avant d'ajuster l'égaliseur.")
            old=await self.read("eq")
            if not isinstance(value,(tuple,list)) or not 0<=value[0]<9:raise ValueError("Bande invalide")
            if tuple(old[value[0]][:3])!=tuple(value[:3]):raise RuntimeError("Les fréquences ont changé : actualise les paramètres.")
        return setter(key,value)

async def execute(key=None,value=None,*,approved_floor=None,session_factory=Session,pause=asyncio.sleep):
    """Public request entry point; retain compatibility with older widget helpers."""
    # The previously distributed widget called execute(..., pool.acquire).
    # Route that real pool through the same request-level coordination, even
    # if only the main application package has been upgraded.
    pool=getattr(session_factory,"__self__",None)
    if isinstance(pool,SessionPool) and pool.factory is Session and session_factory==pool.acquire:
        return await pool.execute(key,value,approved_floor=approved_floor,pause=pause)
    if session_factory is Session:
        pool=SessionPool(idle_seconds=0)
        try:
            return await pool.execute(key,value,approved_floor=approved_floor,pause=pause)
        finally:
            await pool.close()
    # Injected session factories are used by the isolated protocol tests.
    return await _execute_request(key,value,approved_floor=approved_floor,
                                  session_factory=session_factory,pause=pause)

async def _execute_request(key=None,value=None,*,approved_floor=None,session_factory=Session,pause=asyncio.sleep):
    """Bounded reconnection. Once a setter is attempted, only query thereafter."""
    # Validate before opening a link. The session additionally checks firmware/EQ.
    if key is not None:
        setter(key,value)
    attempted=False
    errors=[]
    for attempt in range(3):
        try:
            async with session_factory() as session:
                if key is not None and not attempted:
                    try:
                        if key=="volume":
                            payload=await session.prepare_change(key,value,approved_floor=approved_floor)
                        else:
                            payload=await session.prepare_change(key,value)
                    except VolumeConfirmationRequired as error:
                        # No setter was attempted. Give the UI the freshly read level
                        # so the next deliberate gesture can be confirmed accurately.
                        return {"name":"EDIFIER M90","firmware":session.firmware,
                                "volume":error.current,"_partial":True,"_notice":str(error)}
                    # Mark before the send: an ATT error may arrive after delivery.
                    attempted=True
                    try:
                        await session.send(payload)
                        await pause(3 if key=="source" else .25)
                    except Exception as error:
                        if not transient(error):
                            raise
                        errors.append("Écriture : "+str(error))
                        # Leave this session and reconnect only to read state.
                        raise TransientBLEError(errors[-1]) from error
                result=await session.snapshot(readback_fields(key) if attempted else None)
                if attempted:result["_partial"]=True
                if not any(result.get(field) is not None for field in ("source","volume","profile","sub","eq","tone","power_save","timer","multipoint")):
                    raise TransientBLEError("Aucun réglage relu.")
                if attempted:
                    actual=result.get(key)
                    if actual is None:
                        raise TransientBLEError("Lecture de contrôle indisponible : "+key)
                    confirmed=matches(key,actual,value)
                    if not confirmed and key!="source" and not errors:
                        await pause(.35)
                        # Re-read the same requested property only once, without
                        # writing a second time. Re-read related values too.
                        result=await session.snapshot(readback_fields(key))
                        result["_partial"]=True
                        actual=result.get(key)
                        if actual is None:raise TransientBLEError("Lecture de contrôle indisponible : "+key)
                        confirmed=matches(key,actual,value)
                    if not confirmed:
                        result["_notice"]="Réglage non confirmé ; état réel relu, aucune répétition automatique."
                    elif errors:
                        result["_notice"]="Réglage confirmé après reconnexion et lecture de contrôle."
                    if result.get("source") is None:
                        result["_notice"]=(result.get("_notice","")+" · Source non relue.").strip(" ·")
                elif errors:
                    result["_notice"]="Lecture confirmée après reconnexion."
                return result
        except Exception as error:
            if not transient(error):
                if attempted:
                    raise RuntimeError("Commande non confirmée (aucune répétition automatique) : "+str(error)) from error
                raise
            errors.append(str(error))
            if attempt < 2:
                await pause(2 + attempt)
    prefix="Commande non confirmée (aucune répétition automatique)" if attempted else "Lecture BLE impossible"
    raise TransientBLEError(prefix+" : "+errors[-1])

class SessionPool:
    """Reuse only an identified link owned by this process, for a short idle period.
    No periodic commands, no reconnection in the background, no external link adoption.
    All methods run in one asyncio loop; a gate serializes operations and idle cleanup.
    """
    def __init__(self,session_factory=Session,idle_seconds=15,*,operation_timeout=LOCK_TIMEOUT):
        self.factory=session_factory
        self.idle_seconds=idle_seconds
        self.session=None
        self.gate=asyncio.Lock()
        self.idle_handle=None
        self.closed=False
        self.operation_gate=asyncio.Lock()
        self.operation_active=False
        self.coordination_enabled=False
        self.operation_timeout=operation_timeout
    def _cancel_idle(self):
        if self.idle_handle is not None:
            self.idle_handle.cancel()
            self.idle_handle=None
    async def _release(self):
        old,self.session=self.session,None
        if old is not None:
            await old.__aexit__(None,None,None)
    def _arm_idle(self):
        # A new operation changes the generation before using a link, so any
        # previously queued idle callback cannot close the reused session.
        loop=asyncio.get_running_loop()
        self.idle_generation=object()
        self.idle_deadline=loop.time()+self.idle_seconds
        self._schedule_idle(self.idle_generation)

    def _schedule_idle(self,marker):
        loop=asyncio.get_running_loop()
        remaining=max(0,self.idle_deadline-loop.time())
        delay=min(remaining,IDLE_CONTENTION_INTERVAL) if self.coordination_enabled else remaining
        self.idle_handle=loop.call_later(delay,lambda:loop.create_task(self._expire(marker)))

    async def _expire(self,marker):
        async with self.gate:
            if self.idle_generation is not marker:
                return
            self._cancel_idle()
            if self.session is None:
                return
            # Only inspect the local flock while idle. Never query, reconnect,
            # or disconnect a link mid-operation. A process waiting for our
            # link holds the operation lock, so yield it cooperatively.
            expired=asyncio.get_running_loop().time()>=self.idle_deadline
            requested=False
            if self.coordination_enabled and not self.operation_active:
                try:
                    requested=LocalLease(OPERATION_LOCK).held_by_other()
                except (OSError,RuntimeError,KeyError):
                    # Fail safely by releasing our idle link if arbitration
                    # cannot be checked, rather than blocking another client.
                    requested=True
            if expired or requested:
                self.idle_generation=None
                await self._release()
            else:
                self._schedule_idle(marker)

    async def execute(self,key=None,value=None,*,approved_floor=None,pause=asyncio.sleep):
        """Protect the entire request, including retries/readback, across processes.

        A pool keeps the session lock until actual cleanup; the operation lock
        is released between requests so another client can ask for an idle
        connection to be yielded. No arbitration can repeat an uncertain write.
        """
        # Reject malformed writes before entering the arbitration queue.
        if key is not None:
            setter(key,value)
        async with self.operation_gate:
            if self.closed:
                raise RuntimeError("Connexion fermée.")
            self.coordination_enabled=True
            lease=LocalLease(OPERATION_LOCK)
            await lease.acquire(self.operation_timeout)
            self.operation_active=True
            try:
                return await _execute_request(key,value,approved_floor=approved_floor,
                                              session_factory=self.acquire,pause=pause)
            finally:
                self.operation_active=False
                lease.release()
    @asynccontextmanager
    async def acquire(self):
        async with self.gate:
            if self.closed:raise RuntimeError("Connexion fermée.")
            self._cancel_idle()
            self.idle_generation=None
            try:
                if self.session is not None:
                    try:
                        reusable=await asyncio.wait_for(self.session.reusable(),3)
                    except Exception:
                        reusable=False
                    if not reusable:await self._release()
                if self.session is None:
                    candidate=self.factory()
                    self.session=await candidate.__aenter__()
                yield self.session
            except BaseException:
                await self._release()
                raise
            else:
                if getattr(self.session,"disconnect_reason",None):
                    await self._release()
                else:self._arm_idle()
    async def close(self):
        async with self.gate:
            self.closed=True
            self._cancel_idle()
            self.idle_generation=None
            await self._release()

class ReuseBackend:
    """Bridge the per-operation Qt workers to one long-lived asyncio loop."""
    def __init__(self,session_factory=Session,idle_seconds=15):
        self.loop=asyncio.new_event_loop()
        self.pool=SessionPool(session_factory,idle_seconds)
        self.thread=threading.Thread(target=self._serve,daemon=True,name="M90-BLE")
        self.thread.start()
        self.closed=False
    def _serve(self):
        asyncio.set_event_loop(self.loop)
        try:self.loop.run_forever()
        finally:
            pending=asyncio.all_tasks(self.loop)
            for task in pending:task.cancel()
            if pending:self.loop.run_until_complete(asyncio.gather(*pending,return_exceptions=True))
            self.loop.close()
    async def execute(self,key=None,value=None,*,approved_floor=None):
        if self.closed:raise RuntimeError("Connexion fermée.")
        future=asyncio.run_coroutine_threadsafe(self.pool.execute(key,value,
            approved_floor=approved_floor),self.loop)
        return await asyncio.wrap_future(future)
    def close(self):
        if self.closed:return
        self.closed=True
        future=asyncio.run_coroutine_threadsafe(self.pool.close(),self.loop)
        try:future.result(timeout=12)
        finally:
            self.loop.call_soon_threadsafe(self.loop.stop)
            self.thread.join(timeout=3)
