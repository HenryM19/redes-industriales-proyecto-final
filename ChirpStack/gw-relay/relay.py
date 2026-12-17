#!/usr/bin/env python3
# Relay UDP + panel de gestion de gateways Microchip LoRa (firmware 1.0.4).
#
# UDP 1700: pasa los paquetes entre los gateways y chirpstack-gateway-bridge. Solo reescribe stat.time, que el
#   firmware envia en ISO 8601 (reloj en 2011) y el bridge no acepta ("2006-01-02 15:04:05 GMT").
# TCP 1700: panel web (http://IP_DEL_PC:1700) con varios gateways: lista lateral, alta/baja/edicion, configuracion
#   para aplicar a cada equipo, y lo que cada uno va enviando (tramas de radio, mensajes del protocolo, contadores).
#   UDP y TCP son espacios de puertos distintos: el mismo numero sirve para ambos.
# Las cargas LoRaWAN llegan cifradas: solo se leen los campos en claro (tipo de trama, DevAddr, FCnt y, en
# JoinRequest, DevEUI/JoinEUI). No se usa ninguna clave.
# Las operaciones de escritura (alta, edicion, baja) exigen el PIN de la variable PANEL_PIN.
import base64
import json
import os
import re
import socket
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import pg8000.native

BRIDGE = (os.environ.get("BRIDGE_HOST", "chirpstack-gateway-bridge"), int(os.environ.get("BRIDGE_PORT", "1700")))
PIN = os.environ.get("PANEL_PIN", "")
DB = dict(host=os.environ.get("PG_HOST", "postgres"), user="chirpstack", password=os.environ.get("PG_PASSWORD", ""), database="chirpstack")
REGISTRO = "/app/data/registro.json"
PUSH_DATA, PUSH_ACK, PULL_DATA, PULL_RESP, PULL_ACK, TX_ACK = 0, 1, 2, 3, 4, 5
NOMBRE_ID = {0: "PUSH_DATA", 1: "PUSH_ACK", 2: "PULL_DATA", 3: "PULL_RESP", 4: "PULL_ACK", 5: "TX_ACK"}
MTYPE = ["JoinRequest", "JoinAccept", "Subida sin conf.", "Bajada sin conf.", "Subida confirmada",
         "Bajada confirmada", "RFU", "Propietario"]
FABRICA = {"gwid": "1234567887654321", "ifmode": "dhcp", "svip": "13.56.119.10", "svup": 1700, "svdn": 1700,
           "heart": 10, "stat": 60, "sync": "0x34"}

srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
srv.bind(("0.0.0.0", 1700))
upstream = {}
addr_a_gw = {}
lock = threading.Lock()
gws = {}          # eui -> estado en vivo
registro = {}     # eui -> configuracion guardada
inicio = time.time()


# ------------------------------------------------------------------ estado por gateway
def nuevo_gw():
    return {"ultimo": 0.0, "primero": time.time(), "stat": None, "rssi": None, "snr": None,
            "cont": {"push_data": 0, "stat": 0, "pull_data": 0, "pull_resp": 0, "rx": 0, "join": 0, "datos": 0, "bajadas": 0, "tx_ack": 0},
            "canales": {}, "sfs": {}, "radio": deque(maxlen=200), "eventos": deque(maxlen=400), "minutos": {}}


def gw_de(eui):
    with lock:
        if eui not in gws:
            gws[eui] = nuevo_gw()
        return gws[eui]


def minuto(g, clave):
    m = int(time.time() // 60)
    d = g["minutos"].setdefault(m, {"rx": 0, "tx": 0})
    d[clave] += 1
    for k in [k for k in g["minutos"] if k < m - 60]:
        del g["minutos"][k]


def lw(data_b64):
    try:
        b = base64.b64decode(data_b64)
    except Exception:
        return {"tipo": "?", "id": "", "fcnt": "", "bytes": 0}
    if not b:
        return {"tipo": "?", "id": "", "fcnt": "", "bytes": 0}
    mt = b[0] >> 5
    r = {"tipo": MTYPE[mt], "id": "", "fcnt": "", "bytes": len(b), "hex": b.hex()}
    if mt == 0 and len(b) >= 23:
        r["id"] = "DevEUI " + b[9:17][::-1].hex() + " (JoinEUI " + b[1:9][::-1].hex() + ")"
    elif mt in (2, 3, 4, 5) and len(b) >= 8:
        r["id"] = "DevAddr " + b[1:5][::-1].hex()
        r["fcnt"] = int.from_bytes(b[6:8], "little")
    return r


def registrar_payload(tipo, addr, data):
    ahora = time.time()
    if len(data) >= 12 and tipo in ("PUSH_DATA", "PULL_DATA", "TX_ACK"):
        addr_a_gw[addr] = data[4:12].hex()
    eui = addr_a_gw.get(addr)
    if not eui:
        return
    g = gw_de(eui)
    c = g["cont"]
    ev = {"t": ahora, "tipo": tipo, "bytes": len(data), "detalle": ""}
    if tipo == "PUSH_DATA":
        c["push_data"] += 1
        try:
            obj = json.loads(data[12:].decode("utf8"))
        except ValueError:
            obj = {}
        if "stat" in obj:
            c["stat"] += 1
            g["stat"] = obj["stat"]
            g["ultimo"] = ahora
            ev["detalle"] = "estadisticas: rxnb=%s rxok=%s rxfw=%s ackr=%s dwnb=%s txnb=%s" % tuple(
                obj["stat"].get(k, "-") for k in ("rxnb", "rxok", "rxfw", "ackr", "dwnb", "txnb"))
        for p in obj.get("rxpk", []):
            c["rx"] += 1
            info = lw(p.get("data", ""))
            if info["tipo"] == "JoinRequest":
                c["join"] += 1
            elif info["tipo"].startswith("Subida"):
                c["datos"] += 1
            ch = p.get("chan", "?")
            g["canales"][ch] = g["canales"].get(ch, 0) + 1
            sf = p.get("datr", "?")
            g["sfs"][sf] = g["sfs"].get(sf, 0) + 1
            g["rssi"], g["snr"] = p.get("rssi"), p.get("lsnr")
            g["radio"].append({"t": ahora, "dir": "subida", "chan": ch, "freq": p.get("freq"), "datr": sf,
                               "rssi": p.get("rssi"), "snr": p.get("lsnr"), **info})
            minuto(g, "rx")
            ev["detalle"] = "rxpk: %s, %s MHz, %s, RSSI %s, SNR %s" % (info["tipo"], p.get("freq"), sf, p.get("rssi"), p.get("lsnr"))
    elif tipo == "PULL_DATA":
        c["pull_data"] += 1
        g["ultimo"] = ahora
        ev["detalle"] = "latido (abre el camino de bajada)"
    elif tipo == "PULL_RESP":
        c["pull_resp"] += 1
        try:
            p = json.loads(data[4:].decode("utf8")).get("txpk", {})
            info = lw(p.get("data", ""))
            c["bajadas"] += 1
            g["radio"].append({"t": ahora, "dir": "bajada", "chan": "-", "freq": p.get("freq"), "datr": p.get("datr"),
                               "rssi": None, "snr": None, **info})
            minuto(g, "tx")
            ev["detalle"] = "txpk: %s, %s MHz, %s, potencia %s dBm" % (info["tipo"], p.get("freq"), p.get("datr"), p.get("powe"))
        except ValueError:
            pass
    elif tipo == "TX_ACK":
        c["tx_ack"] += 1
    if tipo not in ("PUSH_ACK", "PULL_ACK"):
        g["eventos"].append(ev)


# ------------------------------------------------------------------ reenvio UDP
def bajada(addr, sock):
    while True:
        data, _ = sock.recvfrom(4096)
        if len(data) >= 4:
            registrar_payload(NOMBRE_ID.get(data[3], "?%d" % data[3]), addr, data)
        srv.sendto(data, addr)


def corregir(data):
    if len(data) > 12 and data[3] == PUSH_DATA:
        try:
            obj = json.loads(data[12:].decode("utf8"))
            if "stat" in obj and "time" in obj["stat"]:
                obj["stat"]["time"] = time.strftime("%Y-%m-%d %H:%M:%S GMT", time.gmtime())
                return data[:12] + json.dumps(obj, separators=(",", ":")).encode("utf8")
        except (ValueError, UnicodeDecodeError):
            pass
    return data


def reenviar():
    while True:
        data, addr = srv.recvfrom(4096)
        with lock:
            if addr not in upstream:
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                upstream[addr] = s
                threading.Thread(target=bajada, args=(addr, s), daemon=True).start()
            sock = upstream[addr]
        if len(data) >= 4:
            registrar_payload(NOMBRE_ID.get(data[3], "?%d" % data[3]), addr, data)
        sock.sendto(corregir(data), BRIDGE)


# ------------------------------------------------------------------ registro propio y ChirpStack
def cargar_registro():
    global registro
    try:
        registro = json.load(open(REGISTRO, encoding="utf8"))
    except (OSError, ValueError):
        registro = {}


def guardar_registro():
    os.makedirs(os.path.dirname(REGISTRO), exist_ok=True)
    json.dump(registro, open(REGISTRO, "w", encoding="utf8"), indent=2, ensure_ascii=False)


def con():
    return pg8000.native.Connection(**DB, timeout=5)


def cs_listar():
    try:
        c = con()
        filas = c.run("SELECT encode(gateway_id,'hex'), name, last_seen_at, tenant_id::text FROM gateway")
        c.close()
        return {f[0]: {"nombre": f[1], "visto": f[2].timestamp() if f[2] else None, "tenant": f[3]} for f in filas}
    except Exception:
        return None


def cs_registrar(eui, nombre, desc, lat, lon, stat):
    c = con()
    t = c.run("SELECT id FROM tenant ORDER BY created_at LIMIT 1")
    if not t:
        c.close()
        raise ValueError("ChirpStack no tiene ningun tenant")
    c.run("INSERT INTO gateway (gateway_id, tenant_id, created_at, updated_at, name, description, latitude, longitude, altitude,"
          " stats_interval_secs, tags, properties, downlink_priority) VALUES (decode(:id,'hex'), :t, now(), now(), :n, :d, :la, :lo, 0,"
          " :s, '{}'::jsonb, '{}'::jsonb, 0)", id=eui, t=t[0][0], n=nombre, d=desc, la=lat, lo=lon, s=stat)
    c.close()


def cs_actualizar(eui, nombre, desc):
    c = con()
    c.run("UPDATE gateway SET name=:n, description=:d, updated_at=now() WHERE gateway_id=decode(:id,'hex')", n=nombre, d=desc, id=eui)
    c.close()


def cs_eliminar(eui):
    c = con()
    c.run("DELETE FROM gateway WHERE gateway_id=decode(:id,'hex')", id=eui)
    c.close()


EUI_RE = re.compile(r"^[0-9a-f]{16}$")
IP_RE = re.compile(r"^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$")


def ip_ok(s):
    m = IP_RE.match(s or "")
    return bool(m) and all(0 <= int(x) <= 255 for x in m.groups())


def validar(d, nuevo=True):
    e = []
    eui = (d.get("id") or "").lower().replace("0x", "").strip()
    if nuevo and not EUI_RE.match(eui):
        e.append("El Gateway ID debe tener 16 caracteres hexadecimales")
    if nuevo and eui in registro:
        e.append("Ya existe un gateway con ese ID")
    if nuevo and eui == "1234567887654321":
        e.append("Ese es el ID de fabrica, compartido por todos los equipos: use uno unico")
    if not (d.get("nombre") or "").strip():
        e.append("Falta el nombre")
    if d.get("modo", "static") == "static":
        for k, et in (("ip", "IP del gateway"), ("router", "IP del router"), ("mascara", "Mascara")):
            if not ip_ok(d.get(k)):
                e.append("%s no es una IP valida" % et)
    if not ip_ok(d.get("servidor")):
        e.append("La IP del servidor no es valida")
    for k in ("puerto_up", "puerto_down"):
        try:
            if not 1 <= int(d.get(k, 1700)) <= 65535:
                raise ValueError
        except (TypeError, ValueError):
            e.append("Puerto invalido (%s)" % k)
    if d.get("sync", "0x34") not in ("0x34", "0x12"):
        e.append("Sync word: 0x34 (LoRaWAN publico) o 0x12 (privado)")
    return eui, e


def comandos(r):
    eui = r["id"].upper()
    cmds = ["sys set gwid " + eui]
    if r.get("modo", "static") == "static":
        cmds += ["sys set ifip " + r["ip"], "sys set ifgw " + r["router"], "sys set ifmsk " + r["mascara"], "sys set ifmode static"]
    else:
        cmds.append("sys set ifmode dhcp")
    cmds += ["sys set svip %s" % r["servidor"], "sys set svup %s" % r["puerto_up"], "sys set svdn %s" % r["puerto_down"],
             "sys set heart %s" % r.get("keepalive", 10), "sys set stat %s" % r.get("stat", 60), "sys set sync %s" % r.get("sync", "0x34"),
             "sys save"]
    return cmds


def texto_config(r):
    cmds = comandos(r)
    linea = "python configurar_gateway.py --puerto COMx --gwid %s" % r["id"].upper()
    if r.get("modo", "static") == "static":
        linea += " --ip %s --router %s --mascara %s" % (r["ip"], r["router"], r["mascara"])
    linea += " --servidor %s --puerto-servidor %s --guardar" % (r["servidor"], r["puerto_up"])
    return ("Gateway: %s (%s)\n\n1) Por USB (57600 baudios) o con el script:\n   %s\n\n2) Comandos equivalentes:\n   %s\n\n"
            "3) Pulsar S1 (reset de la placa Core). Con microSD, 'sys save' deja la configuracion guardada.\n"
            "4) Comprobar: sys get svip / sys get gwid, y que aparezca EN LINEA en este panel.\n"
            % (r["nombre"], r["id"].upper(), linea, "\n   ".join(cmds)))


def texto_fabrica(eui):
    c = ["sys set gwid %s" % FABRICA["gwid"], "sys set ifmode dhcp", "sys set svip %s" % FABRICA["svip"], "sys set svup 1700",
         "sys set svdn 1700", "sys set heart 10", "sys set stat 60", "sys set sync 0x34", "sys save"]
    return ("Valores de fabrica observados del gateway Microchip (ID de fabrica compartido por todos los equipos: no usar en red con varios).\n"
            "Para restablecer %s por USB:\n   %s\nLuego pulsar S1. Si hay microSD, 'sys save' sobrescribe el archivo de configuracion.\n"
            "Para anular del todo la configuracion guardada: apagar, sacar la microSD y borrar su unico archivo .json.\n" % (eui.upper(), "\n   ".join(c)))


# ------------------------------------------------------------------ API
def resumen(eui, cs):
    g = gws.get(eui)
    r = registro.get(eui, {})
    ahora = time.time()
    ult = g["ultimo"] if g else 0
    c = (cs or {}).get(eui)
    stat = (g or {}).get("stat") or {}
    return {"id": eui, "nombre": r.get("nombre") or (c or {}).get("nombre") or "(sin registrar)",
            "en_linea": bool(g) and ahora - ult < 25, "ultimo": ult, "en_registro": eui in registro,
            "en_chirpstack": None if cs is None else bool(c), "tenant": (c or {}).get("tenant"),
            "ackr": stat.get("ackr"), "rx": (g or {}).get("cont", {}).get("rx", 0),
            "ip": r.get("ip") if r.get("modo", "static") == "static" else "DHCP"}


def estado(sel):
    cs = cs_listar()
    ids = sorted(set(gws) | set(registro) | set(cs or {}))
    lista = [resumen(e, cs) for e in ids]
    out = {"ahora": time.time(), "inicio": inicio, "gateways": lista, "sel": sel, "cs": cs is not None}
    objetivos = [e for e in ids if e in gws] if sel in ("todos", "") else ([sel] if sel in gws else [])
    cont, canales, sfs, radio, eventos, minutos = {}, {}, {}, [], [], {}
    for e in objetivos:
        g = gws[e]
        for k, v in g["cont"].items():
            cont[k] = cont.get(k, 0) + v
        for k, v in g["canales"].items():
            canales[k] = canales.get(k, 0) + v
        for k, v in g["sfs"].items():
            sfs[k] = sfs.get(k, 0) + v
        radio += [dict(x, gw=e) for x in g["radio"]]
        eventos += [dict(x, gw=e) for x in g["eventos"]]
        for m, d in g["minutos"].items():
            t = minutos.setdefault(m, {"rx": 0, "tx": 0})
            t["rx"] += d["rx"]
            t["tx"] += d["tx"]
    radio.sort(key=lambda x: x["t"])
    eventos.sort(key=lambda x: x["t"])
    last = gws[objetivos[0]] if len(objetivos) == 1 else None
    out.update({"cont": cont, "canales": canales, "sfs": sfs, "radio": radio[-200:], "eventos": eventos[-300:],
                "minutos": minutos, "stat": last["stat"] if last else None,
                "rssi": last["rssi"] if last else None, "snr": last["snr"] if last else None})
    return out


class Panel(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def responder(self, codigo, cuerpo, tipo="application/json"):
        if not isinstance(cuerpo, bytes):
            cuerpo = (cuerpo if isinstance(cuerpo, str) else json.dumps(cuerpo)).encode("utf8")
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def autorizado(self):
        if PIN and self.headers.get("X-Pin", "") != PIN:
            self.responder(401, {"error": "PIN incorrecto"})
            return False
        return True

    def cuerpo(self):
        n = int(self.headers.get("Content-Length", 0))
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return {}

    def do_GET(self):
        u = urlparse(self.path)
        m = re.match(r"^/api/gateways/([0-9a-f]{16})/(config|fabrica)$", u.path)
        if u.path == "/api/estado":
            for _ in range(5):
                try:
                    return self.responder(200, estado(parse_qs(u.query).get("gw", ["todos"])[0]))
                except RuntimeError:        # una coleccion cambio mientras se leia: reintentar
                    time.sleep(0.05)
            self.responder(503, {"error": "ocupado"})
        elif m and m.group(2) == "config":
            r = registro.get(m.group(1))
            self.responder(200, texto_config(r) if r else "Este gateway no esta en el registro del panel: use Editar para completar su configuracion.", "text/plain; charset=utf-8")
        elif m:
            self.responder(200, texto_fabrica(m.group(1)), "text/plain; charset=utf-8")
        elif u.path == "/api/registro":
            self.responder(200, registro)
        elif u.path == "/api/info":
            self.responder(200, {"pin": bool(PIN), "host": self.headers.get("Host", "")})
        else:
            self.responder(200, PAGINA, "text/html; charset=utf-8")

    def do_POST(self):
        if not self.autorizado():
            return
        u = urlparse(self.path)
        d = self.cuerpo()
        if u.path == "/api/gateways":
            eui, err = validar(d)
            if err:
                return self.responder(400, {"error": "; ".join(err)})
            d["id"] = eui
            try:
                cs_registrar(eui, d["nombre"].strip(), d.get("descripcion", ""), float(d.get("lat") or 0), float(d.get("lon") or 0), int(d.get("stat", 60)))
            except Exception as ex:
                return self.responder(500, {"error": "No se pudo registrar en ChirpStack: %s" % ex})
            registro[eui] = {k: d.get(k) for k in ("id", "nombre", "descripcion", "modo", "ip", "router", "mascara", "servidor",
                                                    "puerto_up", "puerto_down", "sync", "keepalive", "stat", "lat", "lon")}
            guardar_registro()
            return self.responder(200, {"ok": True, "config": texto_config(registro[eui])})
        m = re.match(r"^/api/gateways/([0-9a-f]{16})/reiniciar$", u.path)
        if m:
            if m.group(1) in gws:
                gws[m.group(1)] = nuevo_gw()
            return self.responder(200, {"ok": True})
        self.responder(404, {"error": "no existe"})

    def do_PUT(self):
        if not self.autorizado():
            return
        m = re.match(r"^/api/gateways/([0-9a-f]{16})$", urlparse(self.path).path)
        if not m:
            return self.responder(404, {"error": "no existe"})
        eui, d = m.group(1), self.cuerpo()
        d["id"] = eui
        _, err = validar(d, nuevo=False)
        if err:
            return self.responder(400, {"error": "; ".join(err)})
        try:
            cs_actualizar(eui, d["nombre"].strip(), d.get("descripcion", ""))
        except Exception as ex:
            return self.responder(500, {"error": "No se pudo actualizar en ChirpStack: %s" % ex})
        registro[eui] = {**registro.get(eui, {}), **{k: d.get(k) for k in ("id", "nombre", "descripcion", "modo", "ip", "router", "mascara", "servidor",
                                                                       "puerto_up", "puerto_down", "sync", "keepalive", "stat", "lat", "lon")}}
        guardar_registro()
        self.responder(200, {"ok": True, "config": texto_config(registro[eui])})

    def do_DELETE(self):
        if not self.autorizado():
            return
        u = urlparse(self.path)
        m = re.match(r"^/api/gateways/([0-9a-f]{16})$", u.path)
        if not m:
            return self.responder(404, {"error": "no existe"})
        eui = m.group(1)
        try:
            if parse_qs(u.query).get("chirpstack", ["1"])[0] == "1":
                cs_eliminar(eui)
        except Exception as ex:
            return self.responder(500, {"error": "No se pudo eliminar en ChirpStack: %s" % ex})
        registro.pop(eui, None)
        gws.pop(eui, None)
        guardar_registro()
        self.responder(200, {"ok": True})


PAGINA = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "panel.html"), encoding="utf8").read()

if __name__ == "__main__":
    cargar_registro()
    threading.Thread(target=lambda: ThreadingHTTPServer(("0.0.0.0", 1700), Panel).serve_forever(), daemon=True).start()
    reenviar()
