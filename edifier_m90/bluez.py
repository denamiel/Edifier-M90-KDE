"""Local session through BlueZ D-Bus; no pairing, no audio transport."""
import asyncio
import fcntl
import os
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

class TransientBLEError(RuntimeError):
    """Retry a read or a connection, never an uncertain mutation."""

def transient(error):
    return isinstance(error, (TransientBLEError, TimeoutError, OSError)) or type(error).__name__ == "DBusError"

def get(obj,key,default=None):
    return obj[key].value if key in obj else default

def readback_fields(key):
    """Only newly affected values are queried after a setting change."""
    return {"source":("source","volume","profile","eq"),
            "profile":("profile","eq")}.get(key,(key,))

def matching_devices(data,adapter_path):
    return [(path,props) for path,obj in data.items()
            if path.startswith(adapter_path+"/") and (props:=obj.get(DEVICE,{}))
            and get(props,"Name","").upper()=="EDIFIER BLE"
            and SEARCH in get(props,"UUIDs",[])]

async def detect_candidate(objects,adapter_path,*,pause=asyncio.sleep):
    """Never use a cached device without a present advertising RSSI.
    Wait for a busy link to be released, without disconnecting another client."""
    busy_count=0
    for _ in range(20):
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
            if busy_count>=6:
                raise RuntimeError("Liaison BLE occupée ou pas encore libérée. Réessaie après quelques secondes.")
        else:
            busy_count=0
        await pause(1)
    raise TransientBLEError("Aucune annonce BLE des M90 reçue. Vérifie que les enceintes sont accessibles.")

class Session:
    def __init__(self):
        self.bus = self.adapter = self.device = self.rx = None
        self.path = None
        self.scanning = self.owned = False
        self.queue = asyncio.Queue()
        self.lock = None
        self.stage = "Initialisation"
    async def proxy(self,path,iface):
        return self.bus.get_proxy_object("org.bluez",path,await self.bus.introspect("org.bluez",path)).get_interface(iface)
    async def objects(self):
        return await self.om.call_get_managed_objects()
    async def __aenter__(self):
        from dbus_next import BusType, Variant
        from dbus_next.aio import MessageBus
        self.Variant = Variant
        try:
            run = Path(os.environ["XDG_RUNTIME_DIR"])
            fd=os.open(run/"edifier-m90-kde.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
            self.lock=os.fdopen(fd,"w")
            try: fcntl.flock(self.lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError: raise RuntimeError("Une autre opération est en cours.")
            self.bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
            self.om = await self.proxy("/","org.freedesktop.DBus.ObjectManager")
            adapters = [(p,v[ADAPTER]) for p,v in (await self.objects()).items() if ADAPTER in v and get(v[ADAPTER],"Powered",False)]
            if len(adapters)!=1: raise RuntimeError("Un seul adaptateur Bluetooth actif est nécessaire.")
            adapter_path=adapters[0][0]
            self.adapter = await self.proxy(adapter_path,ADAPTER)
            await self.adapter.call_set_discovery_filter({"Transport":Variant("s","le"),
                "UUIDs":Variant("as",[SEARCH]),"DuplicateData":Variant("b",True)})
            self.stage = "Détection BLE"
            await self.adapter.call_start_discovery(); self.scanning=True
            # Allow the adapter to receive an advertisement, avoiding a stale cache.
            await asyncio.sleep(.5)
            path,info=await detect_candidate(self.objects,adapter_path)
            await self.adapter.call_stop_discovery(); self.scanning=False
            self.path=path
            self.device = await self.proxy(path,DEVICE)
            # Recheck ownership after stopping discovery; never steal another client.
            if get((await self.objects()).get(path,{}).get(DEVICE,{}),"Connected",False):
                raise TransientBLEError("Liaison BLE devenue occupée ; nouvelle tentative après attente.")
            self.stage = "Connexion BLE"
            await asyncio.wait_for(self.device.call_connect(),timeout=25); self.owned=True
            self.stage = "Découverte des services BLE"
            for attempt in range(28):
                data=await self.objects()
                service=[p for p,v in data.items() if p.startswith(path+"/") and get(v.get("org.bluez.GattService1",{}),"UUID")==SERVICE]
                props = data.get(path,{}).get(DEVICE,{})
                if service and get(props,"Connected",False) and get(props,"ServicesResolved",False):
                    chars={get(v[CHAR],"UUID"):(p,v[CHAR]) for p,v in data.items() if p.startswith(service[0]+"/") and CHAR in v}
                    if RX in chars and TX in chars:break
                if attempt >= 3 and not get(props,"Connected",False): raise TransientBLEError("Connexion BLE interrompue.")
                await asyncio.sleep(1)
            else: raise TransientBLEError("Service de commande M90 non accessible dans l’état actuel.")
            self.rx=await self.proxy(chars[RX][0],CHAR)
            self.tx=await self.proxy(chars[TX][0],CHAR)
            self.props=await self.proxy(chars[RX][0],PROP)
            self.kind="command" if "write-without-response" in get(chars[TX][1],"Flags",[]) else "request"
            self.props.on_properties_changed(self.changed)
            self.stage = "Abonnement aux notifications"
            await asyncio.sleep(.8)
            await asyncio.wait_for(self.rx.call_start_notify(),8)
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
    def changed(self,iface,changes,invalidated):
        if iface==CHAR and "Value" in changes:
            self.queue.put_nowait(bytes(changes["Value"].value))
    async def __aexit__(self,*_):
        try:
            if self.rx:
                try: await asyncio.wait_for(self.rx.call_stop_notify(),3)
                except Exception: pass
            if self.owned and self.device:
                try:
                    await asyncio.wait_for(self.device.call_disconnect(),5)
                    # BlueZ can report the old Connected flag briefly after disconnect.
                    # Hold the operation lock until the link is released (bounded).
                    if self.path:
                        for _ in range(8):
                            props=(await self.objects()).get(self.path,{}).get(DEVICE,{})
                            if not get(props,"Connected",False):break
                            await asyncio.sleep(.35)
                except Exception: pass
            if self.scanning and self.adapter:
                try: await asyncio.wait_for(self.adapter.call_stop_discovery(),3)
                except Exception: pass
        finally:
            if self.bus:self.bus.disconnect()
            if self.lock:self.lock.close();self.lock=None
    async def send(self,data):
        await asyncio.sleep(.12)
        while not self.queue.empty(): self.queue.get_nowait()
        await asyncio.wait_for(self.tx.call_write_value(data,{"type":self.Variant("s",self.kind)}),5)
    async def read(self,key):
        group,op=READS[key]
        await self.send(frame(op,group=group))
        end=asyncio.get_running_loop().time()+3
        while True:
            left=end-asyncio.get_running_loop().time()
            if left<=0:raise TimeoutError("Pas de réponse : "+key)
            try: packet=await asyncio.wait_for(self.queue.get(),left)
            except asyncio.TimeoutError: raise TimeoutError("Pas de réponse : "+key) from None
            try: prefix,g,o,payload=decode(packet)
            except ProtocolError:continue
            if prefix==0xBB and (g,o)==(group,op):return parse(key,payload)
    async def snapshot(self,keys=None):
        result={"name":"EDIFIER M90","firmware":self.firmware}
        for key in READS if keys is None else keys:
            if key in result:continue
            try:result[key]=await self.read(key)
            except (TimeoutError,ProtocolError):result[key]=None
        return result
    async def prepare_change(self,key,value):
        if self.firmware!=KNOWN_FIRMWARE:raise RuntimeError("Micrologiciel non validé ; lecture seule.")
        if key=="eq":
            if await self.read("profile")!=3:raise RuntimeError("Sélectionne le profil Custom avant d'ajuster l'égaliseur.")
            old=await self.read("eq")
            if not isinstance(value,(tuple,list)) or not 0<=value[0]<9:raise ValueError("Bande invalide")
            if tuple(old[value[0]][:3])!=tuple(value[:3]):raise RuntimeError("Les fréquences ont changé : actualise les paramètres.")
        return setter(key,value)

async def execute(key=None,value=None,*,session_factory=Session,pause=asyncio.sleep):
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
                    payload=await session.prepare_change(key,value)
                    # Mark before the send: an ATT error may arrive after delivery.
                    attempted=True
                    try:
                        await session.send(payload)
                        await pause(3 if key=="source" else .75)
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
                    if not confirmed:
                        result["_notice"]="Réglage non confirmé ; état réel relu, aucune répétition automatique."
                    elif errors:
                        result["_notice"]="Réglage confirmé après reconnexion et lecture de contrôle."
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
