"""Deterministic in-memory simulator; never accesses Bluetooth."""
from .protocol import setter, FREQUENCIES
from .bluez import readback_fields
class Demo:
    def __init__(self):
        self.state={"name":"EDIFIER M90","firmware":"2.5.1","source":2,"volume":12,
                    "profile":0,"eq":[(i,f//256,f%256,6) for i,f in enumerate(FREQUENCIES)],
                    "sub":1,"power_save":True,"multipoint":False,"timer":0,"tone":False}
    async def execute(self,key=None,value=None):
        if key is not None:
            setter(key,value)
            if key=="eq":
                if self.state["profile"]!=3:raise RuntimeError("Sélectionne Custom")
                self.state["eq"][value[0]]=tuple(value)
            else:self.state[key]=value
        if key is not None:
            return {k:self.state[k] for k in ("name","firmware",*readback_fields(key))} | {"_partial":True}
        return dict(self.state)
