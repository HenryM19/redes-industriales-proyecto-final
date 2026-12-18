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
# Nota de contexto: en el sistema final el nodo del tanque es la Heltec V3 real (nodo-tanque-heltec.ino);
# este simulador es un plan B para probar Node-RED y Odoo sin radio. No forma parte del arranque normal
# (levantar_todo.ps1 no lo levanta).
import datetime
import json
import math
import os
import time

import paho.mqtt.client as mqtt

# Configuracion (variables de entorno). El broker es el Mosquitto de ChirpStack, publicado en el puerto 1884 del PC.
BROKER = os.environ.get("BROKER", "host.docker.internal")
PUERTO = int(os.environ.get("PUERTO", "1884"))
PERIODO = float(os.environ.get("PERIODO", "5"))
NOMBRE = os.environ.get("NOMBRE", "tanque-simulado")
APP_ID = "00000000-0000-0000-0000-00000000bank"     # etiqueta de prueba
DEVEUI = "0102030405060708"                         # identificador ficticio del nodo simulado
TOPICO_UP = f"application/{APP_ID}/device/{DEVEUI}/event/up"   # mismo formato de topico que publica ChirpStack
TOPICO_CTL = "planta/sim/tanque"                    # topico donde se le dan ordenes en vivo (ver arriba)

# Orden vigente: None = usar la senoide normal; "silencio" = no publicar nada.
ctl = {"nivel": None, "temp": None, "silencio": False}


# Al conectar con el broker se suscribe al topico de control.
def al_conectar(c, _u, _f, _rc, _p=None):
    c.subscribe(TOPICO_CTL)


# Al llegar un mensaje de control, actualiza "ctl" con el JSON recibido (si es valido).
def al_mensaje(_c, _u, m):
    try:
        ctl.update(json.loads(m.payload))
        print("control:", ctl, flush=True)
    except ValueError:
        print("control no valido:", m.payload, flush=True)


# Arma el mensaje igual que ChirpStack v4: datos de la trama (fCnt, fPort 10, dr...), el "object"
# ya decodificado (temperatura, nivel, alarmas y marca de tiempo) y un bloque rxInfo de la pasarela.
# Las alarmas siguen los limites de la guia: temperatura fuera de [5, 30] C y nivel fuera de [20, 90] %.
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
    c.loop_start()                                # atiende los mensajes de control en un hilo aparte
    fcnt, t0 = 0, time.time()                     # fcnt: contador de tramas; t0: instante de arranque
    print(f"Nodo {NOMBRE}: publicando en {TOPICO_UP} cada {PERIODO:g} s", flush=True)
    # Cada PERIODO segundos publica un ascendente. Sin orden de control, el nivel es una senoide de
    # 55 +/- 15 % con periodo de 120 s y la temperatura una cosenoide de 22 +/- 2 C con periodo de 180 s.
    while True:
        if not ctl["silencio"]:
            t = time.time() - t0
            nivel = ctl["nivel"] if ctl["nivel"] is not None else round(55 + 15 * math.sin(2 * math.pi * t / 120), 1)
            temp = ctl["temp"] if ctl["temp"] is not None else round(22 + 2 * math.cos(2 * math.pi * t / 180), 1)
            fcnt += 1
            c.publish(TOPICO_UP, json.dumps(construir(float(nivel), float(temp), fcnt)))
            print(f"[{fcnt}] nivel={nivel} temp={temp}", flush=True)
        time.sleep(PERIODO)
