"""nodo_tanque_sim.py - Nodo del tanque TR-01 simulado (hasta que llegue el nodo LoRaWAN real).

Publica en el broker MQTT de ChirpStack un ascendente del tanque cada PERIODO segundos, con el MISMO
formato que ChirpStack v4 (application/<app>/device/<deveui>/event/up, ya decodificado). Node-RED no
distingue este nodo del real: recibe el mismo JSON por el mismo topico.

Variables de entorno:  BROKER (host.docker.internal)  PUERTO (1884)  PERIODO (5 s)  NOMBRE (tanque-simulado)

Control en vivo (sin reiniciar): publicar en el topico  planta/sim/tanque  un JSON, por ejemplo
    {"nivel": 12}                 -> nivel fijo 12 % (fuera de [20,90]: alarma de nivel, regla R2)
    {"temp": 34}                  -> temperatura fija 34 C (fuera de [5,30]: alarma de temperatura)
    {"nivel": null, "temp": null} -> vuelve a la senoide normal
    {"silencio": true}            -> deja de enviar (prueba del aviso «sin datos»); false = reanuda
"""
import datetime
import json
import math
import os
import time

import paho.mqtt.client as mqtt

BROKER = os.environ.get("BROKER", "host.docker.internal")
PUERTO = int(os.environ.get("PUERTO", "1884"))
PERIODO = float(os.environ.get("PERIODO", "5"))
NOMBRE = os.environ.get("NOMBRE", "tanque-simulado")
APP_ID = "00000000-0000-0000-0000-00000000bank"     # etiqueta de prueba
DEVEUI = "0102030405060708"
TOPICO_UP = f"application/{APP_ID}/device/{DEVEUI}/event/up"
TOPICO_CTL = "planta/sim/tanque"

ctl = {"nivel": None, "temp": None, "silencio": False}


def al_conectar(c, _u, _f, _rc, _p=None):
    c.subscribe(TOPICO_CTL)


def al_mensaje(_c, _u, m):
    try:
        ctl.update(json.loads(m.payload))
        print("control:", ctl, flush=True)
    except ValueError:
        print("control no valido:", m.payload, flush=True)


def construir(nivel, temp, fcnt):
    ahora = datetime.datetime.now(datetime.timezone.utc)
    ts = int(ahora.timestamp())
    objeto = {"temperatura": temp, "nivel": nivel,
              "alarma_temp": not (5.0 <= temp <= 30.0), "alarma_nivel": not (20.0 <= nivel <= 90.0),
              "ts_nodo": ts, "ts_iso": ahora.replace(microsecond=0).isoformat().replace("+00:00", "Z")}
    return {"deduplicationId": f"sim-{fcnt}", "time": ahora.isoformat(),
            "deviceInfo": {"applicationId": APP_ID, "applicationName": "simulacion",
                           "deviceName": NOMBRE, "devEui": DEVEUI},
            "devAddr": "00abcdef", "adr": True, "dr": 3, "fCnt": fcnt, "fPort": 10, "confirmed": False,
            "object": objeto, "rxInfo": [{"gatewayId": "d88039fffe34e63a", "rssi": -85, "snr": 8.5}]}


if __name__ == "__main__":
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    c.on_connect, c.on_message = al_conectar, al_mensaje
    while True:                                   # el broker puede tardar en estar listo
        try:
            c.connect(BROKER, PUERTO)
            break
        except OSError as e:
            print("esperando al broker", BROKER, PUERTO, e, flush=True)
            time.sleep(3)
    c.loop_start()
    fcnt, t0 = 0, time.time()
    print(f"Nodo {NOMBRE}: publicando en {TOPICO_UP} cada {PERIODO:g} s", flush=True)
    while True:
        if not ctl["silencio"]:
            t = time.time() - t0
            nivel = ctl["nivel"] if ctl["nivel"] is not None else round(55 + 15 * math.sin(2 * math.pi * t / 120), 1)
            temp = ctl["temp"] if ctl["temp"] is not None else round(22 + 2 * math.cos(2 * math.pi * t / 180), 1)
            fcnt += 1
            c.publish(TOPICO_UP, json.dumps(construir(float(nivel), float(temp), fcnt)))
            print(f"[{fcnt}] nivel={nivel} temp={temp}", flush=True)
        time.sleep(PERIODO)
