# Autor: Henry Maldonado - Maestria en Ciencias de la Ingenieria Electrica, Universidad de Cuenca
"""Planta 2 TR-01 · DEET, Universidad de Cuenca. Windows 11, Python 3.13 + pyserial.
py -3.13 app.py [COM9]  →  http://localhost:8092
USB 115200 8N1: S,nivel_dc,temp_dc,epoch (1 Hz) y A,xv01,fan01.
"""
import argparse
import json
import math
import os
import re
import threading
import time
from collections import deque
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import serial
from serial.tools import list_ports

PUERTO_WEB = int(os.getenv("PUERTO_WEB", "8092"))
HOST = os.getenv("HOST_WEB", "127.0.0.1")
PANEL = Path(__file__).with_name("panel.html")
T_SIN_HELTEC = 8.0
LIMITES = {"nivel": (0, 100), "consumo": (0, 100), "temperatura": (-5, 45)}
MODOS = ("automatico", "manual")
TAU_TEMP = 5.0
EFECTO_FAN = 5.0
LLENADO = 2.5       # puntos porcentuales por segundo
SALIDA_MAX = 1.5
CERROJO = threading.RLock()
FIN = threading.Event()
CAMBIO = threading.Event()
EXPLORAR = threading.Event()
LISTA_LEIDA = threading.Condition(CERROJO)
CONSOLA = deque(maxlen=40)
ESTADO = dict(nivel=55., temp=25., temp_deseada=25., consumo=40., xv01=0, fan01=0,
              modo_nivel="automatico", modo_temp="automatico",
              heltec_ok=False, puerto=None, serie_ok=False, error_serie="")
ULT_A = None
GENERACION = 0
INVENTARIO = {}
ERROR_LISTA = "Buscando puertos"
IDENTIDAD = None


def log(texto):
    with CERROJO:
        CONSOLA.append(time.strftime("%H:%M:%S ") + texto[:512])


# Bajo CERROJO. Ninguna operación de Windows, de red o de disco usa este bloqueo.
def seguro():
    global ULT_A
    ESTADO.update(xv01=0, fan01=0, heltec_ok=False)
    ULT_A = None


def seleccionar(puerto, identidad=None):
    global GENERACION, IDENTIDAD
    GENERACION += 1
    IDENTIDAD = identidad
    seguro()
    ESTADO.update(puerto=puerto, serie_ok=False, error_serie="")
    log("[PLANTA] " + (f"Puerto elegido {puerto}" if puerto else "Serie desconectada"))
    CAMBIO.set()


def listar_puertos():
    resultado = {}
    for p in sorted(list_ports.comports()):
        desc = p.description or ""
        puente = "CP210" in desc.upper() or (p.vid == 0x10C4 and p.pid in (0xEA60, 0xEA70, 0xEA71))
        # La identidad USB solo se usa internamente. El chip no garantiza que sea una Heltec.
        identidad = (p.vid, p.pid, p.serial_number) if p.serial_number else None
        resultado[p.device] = (dict(puerto=p.device, descripcion=desc, heltec=puente), identidad)
    return resultado


def explorar():
    global INVENTARIO, ERROR_LISTA, IDENTIDAD
    while not FIN.is_set():
        EXPLORAR.clear()
        try:
            nuevos = listar_puertos()
        except (OSError, ValueError, serial.SerialException):
            with CERROJO:
                ERROR_LISTA = "Windows no pudo enumerar los puertos"
        else:
            with CERROJO:
                INVENTARIO, ERROR_LISTA = nuevos, ""
                actual = ESTADO["puerto"]
                if actual is None:  # Solo al inicio. "" significa desconexión explícita.
                    candidatos = [k for k, (p, _) in nuevos.items() if p["heltec"]]
                    if len(candidatos) == 1:
                        k = candidatos[0]
                        seleccionar(k, nuevos[k][1])
                elif actual:
                    if IDENTIDAD is None and actual in nuevos:
                        IDENTIDAD = nuevos[actual][1]
                    if IDENTIDAD and nuevos.get(actual, (None, None))[1] != IDENTIDAD:
                        iguales = [k for k, (_, ident) in nuevos.items() if ident == IDENTIDAD]
                        if len(iguales) == 1:
                            seleccionar(iguales[0], IDENTIDAD)
                        elif ESTADO["serie_ok"]:
                            seleccionar(actual, IDENTIDAD)
                    elif actual not in nuevos and ESTADO["serie_ok"]:
                        seleccionar(actual, IDENTIDAD)
        with LISTA_LEIDA:
            LISTA_LEIDA.notify_all()
        EXPLORAR.wait(2)


def integrar(e, dt):
    # El modo manual fija la lectura sin anular los mandos recibidos de la Heltec.
    if e["modo_nivel"] == "automatico":
        caudal = LLENADO * e["xv01"] - SALIDA_MAX * e["consumo"] / 100
        e["nivel"] = min(100., max(0., e["nivel"] + caudal * dt))
    if e["modo_temp"] == "automatico":
        meta = e["temp_deseada"] - EFECTO_FAN * e["fan01"]
        e["temp"] = meta + (e["temp"] - meta) * math.exp(-dt / TAU_TEMP)


def proceso():
    anterior = time.monotonic()
    while not FIN.wait(.05):
        with CERROJO:
            ahora = time.monotonic()
            if ULT_A is not None and ahora - ULT_A >= T_SIN_HELTEC:
                seguro()
                log("[PLANTA] 8 s sin mando válido. Actuadores en estado seguro.")
            integrar(ESTADO, ahora - anterior)
            anterior = ahora


class Lineas:
    """Una instancia por apertura. Descarta la línea completa si excede el límite."""
    def __init__(self):
        self.ultimo = 0.
        self.buf = bytearray()
        self.descartar = False

    def leer(self, bloque):
        ahora = time.monotonic()
        if self.buf and ahora - self.ultimo > 1:
            self.descartar = True
        if bloque:
            self.ultimo = ahora
        for c in bloque:
            if c == 10:
                if self.buf and not self.descartar:
                    yield bytes(self.buf).removesuffix(b"\r")
                self.buf.clear()
                self.descartar = False
            elif len(self.buf) < 512:
                self.buf.append(c)
            else:
                self.descartar = True


def recibir(linea, generacion):
    global ULT_A
    with CERROJO:
        if generacion != GENERACION or FIN.is_set():
            return
        if re.fullmatch(rb"A,[01],[01]", linea):
            ULT_A = time.monotonic()
            ESTADO.update(xv01=int(linea[2:3]), fan01=int(linea[4:5]), heltec_ok=True)
        elif linea.startswith(b"["):
            texto = linea.decode("utf-8", "replace")
            if texto.startswith("[INICIO]"):
                seguro()
            log("".join(c for c in texto if c.isprintable()))
        elif linea.startswith(b"A,"):
            log("[PLANTA] Mando A inválido, descartado")


def sensores():
    with CERROJO:
        return round(ESTADO["nivel"] * 10), round(ESTADO["temp"] * 10)


def intercambiar(ser, generacion):
    lineas = Lineas()
    proximo = time.monotonic()
    while not FIN.is_set() and not CAMBIO.is_set():
        ahora = time.monotonic()
        if ahora >= proximo:
            n, t = sensores()
            dato = f"S,{n},{t},{int(time.time())}\n".encode("ascii")
            if ser.write(dato) != len(dato):
                raise serial.SerialTimeoutException("escritura incompleta")
            proximo += 1 + int(ahora - proximo)  # sin deriva ni ráfagas de recuperación
        for linea in lineas.leer(ser.read(256)):
            recibir(linea, generacion)


def hilo_serie():
    """Único dueño del descriptor. El selector invalida incluso un cambio A → B → A."""
    while not FIN.is_set():
        with CERROJO:
            CAMBIO.clear()
            puerto, generacion = ESTADO["puerto"], GENERACION
            presente = puerto in INVENTARIO and (not IDENTIDAD or INVENTARIO[puerto][1] == IDENTIDAD)
            if puerto and not presente:
                ESTADO["error_serie"] = "Puerto ausente. Esperando reconexión USB."
        if not puerto or not presente:
            CAMBIO.wait(.5)
            continue
        ser = serial.Serial()
        error = ""
        try:
            ser.port, ser.baudrate = puerto, 115200
            ser.timeout, ser.write_timeout = .05, .5
            # Reduce reinicios, pero el controlador puede generar un pulso al abrir.
            ser.dtr = ser.rts = False
            ser.open()
            with CERROJO:
                if generacion != GENERACION or FIN.is_set():
                    continue
                ESTADO.update(serie_ok=True, error_serie="")
                log(f"[PLANTA] {puerto} abierto")
            intercambiar(ser, generacion)
        except (OSError, ValueError) as exc:  # incluye SerialException y SerialTimeoutException
            if isinstance(exc, serial.SerialTimeoutException):
                error = "Tiempo de escritura agotado"
            elif any(x in str(exc).lower() for x in ("permissionerror", "denied", "denegado")):
                error = "Puerto ocupado o acceso denegado. Cierra el monitor serie"
            else:
                error = "Error de conexión USB"
        finally:
            with CERROJO:
                if generacion == GENERACION:
                    seguro()
                    ESTADO["serie_ok"] = False
                    if error and ESTADO["error_serie"] != error:
                        ESTADO["error_serie"] = error
                        log(f"[PLANTA] {puerto} · {error}. Reintentando.")
            with suppress(OSError):
                ser.close()
        if error:
            CAMBIO.wait(2)


def estado():
    with CERROJO:
        n, t = sensores()
        edad = None if ULT_A is None else round(time.monotonic() - ULT_A, 2)
        return dict(ESTADO, nivel=n / 10, temp=t / 10, heltec_edad=edad,
                    consola=list(CONSOLA), hora=time.strftime("%H:%M:%S"))


def aplicar(campo, datos):
    if not isinstance(datos, dict):
        raise ValueError
    if campo == "puerto":
        nombre = datos.get("puerto")
        if not isinstance(nombre, str):
            raise ValueError
        nombre = nombre.strip().upper()
        with CERROJO:
            if nombre and nombre not in INVENTARIO:
                return 409, {"error": "Puerto no disponible. Actualiza la lista."}
            if nombre != ESTADO["puerto"] or not ESTADO["serie_ok"]:
                seleccionar(nombre, INVENTARIO[nombre][1] if nombre else None)
    elif campo in ("modo_temp", "modo_nivel"):
        modo = datos.get("modo")
        if modo not in MODOS:
            raise ValueError
        with CERROJO:
            if modo != ESTADO[campo]:
                if campo == "modo_temp":
                    # Manual arranca en la lectura visible. Al volver, esa lectura es la meta.
                    valor = max(LIMITES["temperatura"][0], round(ESTADO["temp"] * 10) / 10)
                    ESTADO.update(temp=valor, temp_deseada=valor)
                else:
                    ESTADO["nivel"] = round(ESTADO["nivel"] * 10) / 10
                ESTADO[campo] = modo
    else:
        valor = datos.get("valor")
        if isinstance(valor, bool) or not isinstance(valor, (int, float, str)):
            raise ValueError
        valor = float(valor)
        bajo, alto = LIMITES[campo]
        if not math.isfinite(valor) or not bajo <= valor <= alto:
            raise ValueError
        with CERROJO:
            if campo == "temperatura":
                ESTADO["temp_deseada"] = valor
                if ESTADO["modo_temp"] == "manual":
                    ESTADO["temp"] = valor
            else:
                # En automático /nivel conserva su función de condición inicial.
                ESTADO[campo] = valor
    return 200, estado()


def constante_invalida(_):
    raise ValueError


class Panel(BaseHTTPRequestHandler):
    timeout = 4

    def responder(self, codigo, contenido, tipo="application/json"):
        if tipo == "application/json":
            contenido = json.dumps(contenido, allow_nan=False).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", tipo + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Length", str(len(contenido)))
        self.end_headers()
        self.wfile.write(contenido)

    def error(self, codigo, texto):
        self.responder(codigo, {"error": texto})

    def origen_valido(self):
        host = self.headers.get("Host", "").lower()
        if HOST in ("localhost", "127.0.0.1"):
            nombre = host.partition(":")[0]
            if nombre not in ("localhost", "127.0.0.1"):
                return False
        origen = self.headers.get("Origin")
        return not origen or origen.lower() == "http://" + host

    def do_GET(self):
        if not self.origen_valido():
            return self.error(403, "Origen no permitido")
        ruta = self.path.partition("?")[0]
        if ruta == "/api/estado":
            return self.responder(200, estado())
        if ruta == "/api/puertos":
            with LISTA_LEIDA:
                if self.path.endswith("?actualizar=1") or ERROR_LISTA:
                    EXPLORAR.set()
                    LISTA_LEIDA.wait(timeout=.8)
                datos = dict(puertos=[p for p, _ in INVENTARIO.values()], actual=ESTADO["puerto"])
                if ERROR_LISTA:
                    datos["error"] = ERROR_LISTA
            return self.responder(200, datos)
        if ruta in ("/", "/index.html"):
            try:
                panel = PANEL.read_bytes()
            except OSError:
                return self.error(500, "No se pudo leer panel.html")
            return self.responder(200, panel, "text/html")
        self.error(404, "Ruta inexistente")

    def do_POST(self):
        ruta = self.path.partition("?")[0]
        if ruta not in ("/api/puerto", "/api/nivel", "/api/consumo", "/api/temperatura",
                        "/api/modo_temp", "/api/modo_nivel"):
            return self.error(404, "Ruta inexistente")
        if not self.origen_valido():
            return self.error(403, "Origen no permitido")
        if self.headers.get_content_type() != "application/json":
            return self.error(415, "Se requiere application/json")
        largos = self.headers.get_all("Content-Length", [])
        if "Transfer-Encoding" in self.headers or len(largos) > 1:
            return self.error(400, "Longitud ambigua")
        if not largos:
            return self.error(411, "Falta Content-Length")
        if not re.fullmatch("[0-9]+", largos[0]):
            return self.error(400, "Longitud inválida")
        if len(largos[0]) > 4 or int(largos[0]) > 1024:
            return self.error(413, "Máximo 1024 bytes")
        try:
            largo = int(largos[0])
            cuerpo = self.rfile.read(largo)
            if len(cuerpo) != largo:
                raise ValueError
            datos = json.loads(cuerpo.decode("utf-8"), parse_constant=constante_invalida)
            codigo, respuesta = aplicar(ruta[5:], datos)
        except TimeoutError:
            return self.error(408, "Tiempo de lectura agotado")
        except (ValueError, OverflowError, RecursionError):
            return self.error(400, "JSON inválido o valor fuera de rango")
        self.responder(codigo, respuesta)

    def handle(self):
        with suppress(ConnectionError, TimeoutError):
            super().handle()

    def log_message(self, *_):
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("puerto", nargs="?", type=str.upper)
    args = parser.parse_args()
    if args.puerto and not re.fullmatch(r"COM[1-9]\d*", args.puerto):
        parser.error("Indica un puerto como COM9")
    if args.puerto:
        with CERROJO:
            seleccionar(args.puerto)
    with ThreadingHTTPServer((HOST, PUERTO_WEB), Panel) as servidor:
        hilos = [threading.Thread(target=f, name=f.__name__) for f in (proceso, explorar, hilo_serie)]
        for hilo in hilos:
            hilo.start()
        print(f"Planta 2 TR-01 en http://{HOST}:{PUERTO_WEB}", flush=True)
        try:
            servidor.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            FIN.set()
            CAMBIO.set()
            EXPLORAR.set()
            for hilo in hilos:
                hilo.join()
            with CERROJO:
                seguro()


if __name__ == "__main__":
    main()
