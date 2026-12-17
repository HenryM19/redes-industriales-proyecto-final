#!/usr/bin/env python3
# Logger permanente del broker MQTT de ChirpStack.
# Se suscribe a TODO ("#") y guarda cada mensaje, sin excepcion, en un JSONL diario
# (texto si es UTF-8, en base64 si no), para no perder nunca un evento aunque cambie
# el formato o el parseo de abajo falle. Ademas separa en CSV los eventos de
# aplicacion (subidas, joins, acks, confirmaciones de bajada) para analisis rapido
# por dispositivo. Pensado para 1 o varios nodos a la vez (columna devEui/deviceName).
import base64
import csv
import datetime
import json
import os
import time

import paho.mqtt.client as mqtt

LOG_DIR = "/logs"
RAW_DIR = os.path.join(LOG_DIR, "raw")
os.makedirs(RAW_DIR, exist_ok=True)

HOST = os.environ.get("MQTT_HOST", "mosquitto")
PORT = int(os.environ.get("MQTT_PORT", "1883"))

UP_COLS = ["recv_utc", "event_time", "devEui", "deviceName", "devAddr", "fPort", "fCnt",
           "confirmed", "adr", "dr", "gatewayId", "rssi", "snr", "channel", "freq_hz",
           "sf", "bw", "codeRate", "data_b64", "objeto_json"]
JOIN_COLS = ["recv_utc", "event_time", "devEui", "deviceName", "devAddr"]
ACK_COLS = ["recv_utc", "event_time", "devEui", "deviceName", "acknowledged", "fCntDown"]
TXACK_COLS = ["recv_utc", "event_time", "devEui", "deviceName", "fCntDown", "gatewayId"]

_files = {}  # (nombre, ruta_del_dia) -> (file, csv.writer)


def hoy():
    return datetime.datetime.utcnow().strftime("%Y%m%d")


def ruta_cruda():
    return os.path.join(RAW_DIR, f"eventos_{hoy()}.jsonl")


def ruta_csv(nombre):
    return os.path.join(LOG_DIR, f"{nombre}_{hoy()}.csv")


def escritor(nombre, columnas):
    ruta = ruta_csv(nombre)
    clave = (nombre, ruta)
    if clave not in _files:
        for k in [k for k in _files if k[0] == nombre and k[1] != ruta]:
            _files.pop(k)[0].close()
        es_nuevo = not os.path.exists(ruta)
        f = open(ruta, "a", newline="", encoding="utf8")
        w = csv.writer(f)
        if es_nuevo:
            w.writerow(columnas)
            f.flush()
        _files[clave] = (f, w)
    return _files[clave]


def guardar_crudo(topic, payload):
    registro = {"recv_utc": datetime.datetime.utcnow().isoformat() + "Z", "topic": topic}
    try:
        registro["payload"] = payload.decode("utf8")
        registro["encoding"] = "utf8"
    except UnicodeDecodeError:
        registro["payload"] = base64.b64encode(payload).decode("ascii")
        registro["encoding"] = "base64"
    with open(ruta_cruda(), "a", encoding="utf8") as f:
        f.write(json.dumps(registro, ensure_ascii=False) + "\n")
    return registro


def on_connect(client, userdata, flags, rc, props=None):
    print(f"[logger] conectado a {HOST}:{PORT}, rc={rc}", flush=True)
    client.subscribe("#")


def on_message(client, userdata, msg):
    registro = guardar_crudo(msg.topic, msg.payload)
    if registro["encoding"] != "utf8" or "/event/" not in msg.topic:
        return
    try:
        data = json.loads(registro["payload"])
    except (json.JSONDecodeError, ValueError):
        return

    devinfo = data.get("deviceInfo", {})
    dev_eui = devinfo.get("devEui", "")
    dev_name = devinfo.get("deviceName", "")
    recv = registro["recv_utc"]
    tiempo_evt = data.get("time", "")

    if msg.topic.endswith("/event/up"):
        rxinfos = data.get("rxInfo") or [{}]
        tx = data.get("txInfo", {})
        mod = tx.get("modulation", {}).get("lora", {})
        f, w = escritor("subidas", UP_COLS)
        for rx in rxinfos:
            w.writerow([recv, tiempo_evt, dev_eui, dev_name, data.get("devAddr", ""),
                        data.get("fPort", ""), data.get("fCnt", ""), data.get("confirmed", ""),
                        data.get("adr", ""), data.get("dr", ""), rx.get("gatewayId", ""),
                        rx.get("rssi", ""), rx.get("snr", ""), rx.get("channel", ""),
                        tx.get("frequency", ""), mod.get("spreadingFactor", ""),
                        mod.get("bandwidth", ""), mod.get("codeRate", ""),
                        data.get("data", ""), json.dumps(data.get("object", {}), ensure_ascii=False)])
        f.flush()
    elif msg.topic.endswith("/event/join"):
        f, w = escritor("joins", JOIN_COLS)
        w.writerow([recv, tiempo_evt, dev_eui, dev_name, data.get("devAddr", "")])
        f.flush()
    elif msg.topic.endswith("/event/ack"):
        f, w = escritor("acks", ACK_COLS)
        w.writerow([recv, tiempo_evt, dev_eui, dev_name, data.get("acknowledged", ""), data.get("fCntDown", "")])
        f.flush()
    elif msg.topic.endswith("/event/txack"):
        f, w = escritor("txacks", TXACK_COLS)
        w.writerow([recv, tiempo_evt, dev_eui, dev_name, data.get("fCntDown", ""), data.get("gatewayId", "")])
        f.flush()


def main():
    client = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2, client_id="lorawan-logger")
    client.on_connect = on_connect
    client.on_message = on_message
    while True:
        try:
            client.connect(HOST, PORT, keepalive=60)
            client.loop_forever()
        except Exception as e:
            print(f"[logger] error de conexion, reintentando en 3 s: {e}", flush=True)
            time.sleep(3)


if __name__ == "__main__":
    main()
