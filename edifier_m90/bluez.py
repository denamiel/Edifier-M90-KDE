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

def get(obj,key,default=None):
    return obj[key].value if key in obj else default

class Session:
    def __init__(self):
        self.bus = self.adapter = self.device = self.rx = None
        self.scanning = self.owned = False
        self.queue = asyncio.Queue()
        self.lock = None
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
            self.adapter = await self.proxy(adapters[0][0],ADAPTER)
            await self.adapter.call_set_discovery_filter({"Transport":Variant("s","le"),"UUIDs":Variant("as",[SEARCH])})
            await self.adapter.call_start_discovery(); self.scanning=True
            for _ in range(20):
                candidates=[(p,props) for p,v in (await self.objects()).items() if (props:=v.get(DEVICE,{})) and get(props,"Name","").upper()=="EDIFIER BLE" and SEARCH in get(props,"UUIDs",[])]
                if candidates: break
                await asyncio.sleep(1)
            await self.adapter.call_stop_discovery(); self.scanning=False
            if len(candidates)!=1: raise RuntimeError("Aucune enceinte M90 unique détectée ; vérifie qu'elle est allumée.")
            path, info = candidates[0]
            self.device = await self.proxy(path,DEVICE)
            if get(info,"Connected",False): raise RuntimeError("Liaison BLE déjà utilisée par une autre application.")
            await asyncio.wait_for(self.device.call_connect(),timeout=25); self.owned=True
            for _ in range(28):
                data=await self.objects()
                service=[p for p,v in data.items() if p.startswith(path+"/") and get(v.get("org.bluez.GattService1",{}),"UUID")==SERVICE]
                if service:
                    chars={get(v[CHAR],"UUID"):(p,v[CHAR]) for p,v in data.items() if p.startswith(service[0]+"/") and CHAR in v}
                    if RX in chars and TX in chars:break
                if not get(data.get(path,{}).get(DEVICE,{}),"Connected",False): raise RuntimeError("Connexion BLE interrompue.")
                await asyncio.sleep(1)
            else: raise RuntimeError("Service de commande M90 non accessible dans l'état actuel.")
            self.rx=await self.proxy(chars[RX][0],CHAR)
            self.tx=await self.proxy(chars[TX][0],CHAR)
            self.props=await self.proxy(chars[RX][0],PROP)
            self.kind="command" if "write-without-response" in get(chars[TX][1],"Flags",[]) else "request"
            self.props.on_properties_changed(self.changed)
            await self.rx.call_start_notify()
            name=await self.read("name")
            if name!="EDIFIER M90": raise RuntimeError("Le nom retourné ne correspond pas au M90 attendu.")
            self.firmware=await self.read("firmware")
            return self
        except BaseException:
            await self.__aexit__(None,None,None)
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
                try: await asyncio.wait_for(self.device.call_disconnect(),5)
                except Exception: pass
            if self.scanning and self.adapter:
                try: await asyncio.wait_for(self.adapter.call_stop_discovery(),3)
                except Exception: pass
        finally:
            if self.bus:self.bus.disconnect()
            if self.lock:self.lock.close();self.lock=None
    async def send(self,data):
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
    async def snapshot(self):
        result={"name":"EDIFIER M90","firmware":self.firmware}
        for key in READS:
            if key in result:continue
            try:result[key]=await self.read(key)
            except (TimeoutError,ProtocolError):result[key]=None
        return result
    async def change(self,key,value):
        if self.firmware!=KNOWN_FIRMWARE:raise RuntimeError("Micrologiciel non validé ; lecture seule.")
        if key=="eq":
            if await self.read("profile")!=3:raise RuntimeError("Sélectionne le profil Custom avant d'ajuster l'égaliseur.")
            old=await self.read("eq")
            if not isinstance(value,(tuple,list)) or not 0<=value[0]<9:raise ValueError("Bande invalide")
            if tuple(old[value[0]][:3])!=tuple(value[:3]):raise RuntimeError("Les fréquences ont changé : actualise les paramètres.")
        # The read-back, not an ACK, is authoritative. Never retry a write.
        await self.send(setter(key,value))
        await asyncio.sleep(3 if key=="source" else .4)
        actual=await self.read(key)
        if not matches(key,actual,value):raise RuntimeError("Réglage non confirmé. Actualise avant tout nouvel essai.")
        return await self.snapshot()

async def execute(key=None,value=None):
    async with Session() as session:
        return await (session.snapshot() if key is None else session.change(key,value))
