"""Read-only physical button identification, Linux/webOS Python 3.8+. No output device is opened."""
import argparse
import json
import os
from pathlib import Path
import select
import struct
import sys
import time

LABELS = {'cuadrado': 'PLAYPAUSE', 'triangulo': 'GUIDE', 'l1': 'VOLDOWN', 'r1': 'VOLUP',
          'l2': 'CHDOWN', 'r2': 'CHUP', 'options': 'SETTINGS', 'create': 'INPUT',
          'ps': 'HOME', 'r3': 'MUTE', 'l3': 'GUIDE', 'mute': 'MUTE', 'touchpad': 'PLAYPAUSE'}

def candidates():
    for p in Path('/sys/class/input').glob('event*'):
        dev = p / 'device'
        try:
            ids = tuple((dev/'id'/k).read_text().strip() for k in ('bustype','vendor','product'))
            if ids == ('0005','054c','0ce6') and (dev/'name').read_text().strip()=='DualSense Wireless Controller':
                yield p.name
        except OSError:
            continue

class Edges:
    def __init__(self): self.held = set()
    def push(self, t, k, v):
        if t != 1 or not 304 <= k <= 317: return None
        if v == 1: self.held.add(k)
        if v == 0 and k in self.held:
            self.held.remove(k)
            return k
        return None

def main():
    p=argparse.ArgumentParser(description='Identificar un botón. No se guarda ni se activa ninguna asignación.')
    p.add_argument('button',choices=sorted(LABELS));a=p.parse_args(); nodes=list(candidates())
    if len(nodes)!=1:sys.exit('Se requiere exactamente un DualSense Bluetooth compatible conectado.')
    fd=os.open('/dev/input/'+nodes[0],os.O_RDONLY|os.O_NONBLOCK);record=struct.Struct('@llHHi');edges=Edges(); until=time.monotonic()+35
    try:
        print('Pulsa y suelta SOLO '+a.button+' en los próximos 35 s. Si es PS, usa un toque corto.',flush=True)
        while time.monotonic()<until:
            if not select.select([fd],[],[],max(0,until-time.monotonic()))[0]:break
            data=os.read(fd,64*record.size)
            if not data:break
            for sec,us,t,k,v in record.iter_unpack(data):
                code=edges.push(t,k,v)
                if code is not None:
                    if code in (305,306):sys.exit('Se detectó ✕/○; no reasignar navegación por error. Repite.')
                    print(json.dumps({'boton_declarado':a.button,'codigo_observado':code,'accion_sugerida':LABELS[a.button]}));return 0
        sys.exit('Sin pulsación digital completa en este nodo. No se ha asignado nada.')
    finally:os.close(fd)

if __name__=='__main__':sys.exit(main())
