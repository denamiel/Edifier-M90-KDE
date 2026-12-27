"""M90-specific documented BLE messages. No raw-command UI."""
from dataclasses import dataclass

SOURCES = {1: "Bluetooth", 2: "USB", 3: "HDMI", 4: "Optique", 5: "AUX"}
PROFILES = {0: "Classic", 1: "Monitor", 2: "Dynamic", 3: "Custom"}
SUB = {0: "Faible", 1: "Moyen", 2: "Élevé"}
FREQUENCIES = (62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)
READS = {"name": (0xEC, 0xC9), "firmware": (0xEC, 0xC6),
         "source": (0xEC, 0x61), "volume": (0xEC, 0x66),
         "profile": (0xEC, 0xD5), "eq": (0xEC, 0x43),
         "sub": (0xED, 0x13), "multipoint": (0xEC, 0x7C),
         "power_save": (0xEC, 0xB1), "timer": (0xEC, 0xD3),
         "tone": (0xEC, 0x86)}

class ProtocolError(ValueError):
    pass

def frame(op, data=b"", *, group=0xEC):
    if group not in (0xEC, 0xED) or len(data)>255:
        raise ProtocolError("Trame invalide")
    head = bytes((0xAA, group, op)) + len(data).to_bytes(2, "big") + data
    return head + bytes((sum(head) & 255,))

def decode(packet):
    if len(packet)<6 or packet[0] not in (0xBB,0xCC):
        raise ProtocolError("Réponse invalide")
    if len(packet)!=6+int.from_bytes(packet[3:5],"big") or sum(packet[:-1])&255!=packet[-1]:
        raise ProtocolError("Longueur ou somme de contrôle invalide")
    return packet[0],packet[1],packet[2],packet[5:-1]

def parse(key, data):
    if key=="name":
        return data.decode("utf-8", errors="strict")
    if key=="firmware" and len(data)==3:
        return ".".join(map(str,data))
    if key=="source" and len(data)==2 and data[0]==0x1D and data[1] in SOURCES:
        return data[1]
    if key=="volume" and len(data)==2 and data[0]==50 and data[1]<=50:
        return data[1]
    if key=="profile" and len(data)==1 and data[0] in PROFILES:
        return data[0]
    if key=="eq" and len(data)>=38 and data[:2]==b"\x10\x09":
        records = [tuple(data[i:i+4]) for i in range(2,38,4)]
        if any(r[0]!=n or not 0<=r[3]<=12 for n,r in enumerate(records)):
            raise ProtocolError("Bandes EQ hors limites")
        return records
    if key=="sub" and len(data)==2 and data[0]==0 and data[1] in SUB:
        return data[1]
    if key=="multipoint" and len(data)==2 and data[0]==0 and data[1] in (0,1):
        return bool(data[1])
    if key=="power_save" and len(data)==1 and data[0] in (0,1):
        return bool(data[0])
    if key=="tone" and len(data)==2 and data[0]==2 and data[1] in (0,1):
        return bool(data[1])
    if key=="timer" and len(data)==2:
        return int.from_bytes(data,"big")
    raise ProtocolError("Format de réponse inattendu : "+key)

def setter(key, value):
    if key=="volume" and type(value) is int and 0<=value<=50:
        return frame(0x67,bytes((value,)))
    if key=="source" and type(value) is int and value in SOURCES:
        return frame(0x62,bytes((0x1D,value)))
    if key=="profile" and type(value) is int and value in PROFILES:
        return frame(0xC4,bytes((value,)))
    if key=="sub" and type(value) is int and value in SUB:
        return frame(0x14,bytes((0,value)),group=0xED)
    if key=="multipoint" and type(value) is bool:
        return frame(0x7D,bytes((0,value)))
    if key=="power_save" and type(value) is bool:
        return frame(0xB2,bytes((value,)))
    if key=="tone" and type(value) is bool:
        return frame(0x87,bytes((2,1,value)))
    if key=="timer" and type(value) is int and value in (0,15):
        return frame(0xD2) if value==0 else frame(0xD1,b"\x00\x0f")
    if key=="eq" and isinstance(value,(list,tuple)) and len(value)==4:
        i, hi, lo, gain=value
        if all(type(x) is int for x in value) and 0<=i<9 and 0<=hi<=255 and 0<=lo<=255 and 0<=gain<=12 and 20<=hi*256+lo<=20000:
            return frame(0x44,bytes(value))
    raise ProtocolError("Réglage interdit ou hors limites")

def matches(key, got, wanted):
    if key=="eq":
        return tuple(got[wanted[0]])==tuple(wanted)
    return got==wanted
