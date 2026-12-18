# Autor: Henry Maldonado - Maestria en Ciencias de la Ingenieria Electrica, Universidad de Cuenca
# =====================================================================
#  Planta 2 TR-01 (nivel 0, CAMPO): tanque con temperatura, simulada en el PC.
#  Proyecto final - Redes de Comunicación Industrial
#
#  Qué hace este programa:
#    - SIMULA el proceso: el nivel del tanque sube si la válvula XV-01 está abierta y baja por el consumo;
#      la temperatura tiende a la deseada y baja si el ventilador FAN-01 está encendido.
#    - Habla por USB (puerto serie, 115200 8N1) con la Heltec V3, que es el CONTROL de esta planta:
#        planta -> Heltec : S,<nivel en décimas de %>,<temperatura en décimas de °C>,<epoch UTC>   (1 vez por s)
#        Heltec -> planta : A,<XV-01 0|1>,<FAN-01 0|1>                                             (los actuadores)
#    - Sirve un PANEL WEB en http://localhost:8092 (panel.html) para ver el estado y manipular el proceso
#      (poner el nivel, el consumo, la temperatura deseada, pasar a modo manual, elegir el puerto COM).
#
#  Dónde encaja:  este programa  --serie-->  Heltec (nodo-tanque-heltec.ino)  --LoRaWAN-->  gateway
#                 -> ChirpStack -> Node-RED -> Odoo.  La planta NO decide: solo simula y obedece a la Heltec.
#
#  Seguridad: si pasan T_SIN_HELTEC (8 s) sin recibir un mando A válido, o si se cae el puerto serie,
#  la planta pone XV-01 y FAN-01 en estado seguro (cerrada y apagada).
#
#  Cómo está organizado (cuatro hilos que comparten ESTADO protegido por CERROJO):
#    proceso()    - hilo "física": integra el nivel y la temperatura cada 50 ms y vigila los 8 s sin mando.
#    explorar()   - hilo que lista los puertos COM cada 2 s y elige la Heltec sola si es la única.
#    hilo_serie() - hilo dueño del puerto serie: abre, envía las líneas S, lee las A y reintenta si falla.
#    (principal)  - servidor HTTP del panel (clase Panel), con un hilo por petición.
#  Orden del archivo: constantes y estado -> puerto serie -> simulación -> comunicación serie -> API web -> main().
# =====================================================================
"""Planta 2 TR-01. Windows 11, Python 3.13 + pyserial.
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

# --- Configuración (se puede cambiar con variables de entorno) ---
PUERTO_WEB = int(os.getenv("PUERTO_WEB", "8092"))     # puerto del panel web
HOST = os.getenv("HOST_WEB", "127.0.0.1")             # solo accesible desde este PC (127.0.0.1)
PANEL = Path(__file__).with_name("panel.html")        # la página del panel, junto a este archivo
T_SIN_HELTEC = 8.0                                    # s sin mando A válido -> estado seguro
LIMITES = {"nivel": (0, 100), "consumo": (0, 100), "temperatura": (-5, 45)}   # rangos aceptados desde el panel (%, %, °C)
MODOS = ("automatico", "manual")
# --- Parámetros de la simulación ---
TAU_TEMP = 5.0      # constante de tiempo de la temperatura (s): tarda ~5 s en recorrer el 63 % hacia su meta
EFECTO_FAN = 5.0    # °C que baja la meta de temperatura con el ventilador encendido
LLENADO = 2.5       # puntos porcentuales por segundo
SALIDA_MAX = 1.5    # puntos porcentuales por segundo con consumo al 100 %
# --- Sincronización entre hilos ---
CERROJO = threading.RLock()          # protege ESTADO y las demás variables compartidas
FIN = threading.Event()              # se activa al cerrar el programa: todos los hilos terminan
CAMBIO = threading.Event()           # avisa al hilo serie que cambió el puerto elegido (hay que reabrir)
EXPLORAR = threading.Event()         # pide al hilo explorador que actualice la lista de puertos ya
LISTA_LEIDA = threading.Condition(CERROJO)   # el panel espera aquí a que la lista de puertos esté actualizada
CONSOLA = deque(maxlen=40)           # últimas 40 líneas de la consola del panel
# Estado compartido de la planta. nivel y consumo en %, temp y temp_deseada en °C; xv01 y fan01 son los
# actuadores que manda la Heltec (0/1); heltec_ok = llegó un mando A válido hace menos de 8 s.
ESTADO = dict(nivel=55., temp=25., temp_deseada=25., consumo=40., xv01=0, fan01=0,
              modo_nivel="automatico", modo_temp="automatico",
              heltec_ok=False, puerto=None, serie_ok=False, error_serie="")
ULT_A = None          # instante (monotonic) del último mando A válido; None = no ha llegado ninguno
GENERACION = 0        # contador que sube cada vez que se cambia el puerto: invalida lecturas de una apertura anterior
INVENTARIO = {}       # puertos COM presentes: {"COM9": (info para el panel, identidad USB)}
ERROR_LISTA = "Buscando puertos"
IDENTIDAD = None      # identidad USB (vid, pid, serie) del puerto elegido: permite reencontrarlo si Windows cambia su número COM


# Escribe una línea con hora en la consola del panel (máximo 512 caracteres por línea).
def log(texto):
    with CERROJO:
        CONSOLA.append(time.strftime("%H:%M:%S ") + texto[:512])


# Estado seguro: válvula cerrada, ventilador apagado y Heltec marcada como "sin respuesta".
# Bajo CERROJO. Ninguna operación de Windows, de red o de disco usa este bloqueo.
def seguro():
    global ULT_A
    ESTADO.update(xv01=0, fan01=0, heltec_ok=False)
    ULT_A = None


# Elige el puerto COM (o "" / None para desconectar). Sube GENERACION para invalidar lo que llegue de la
# apertura anterior, deja la planta en estado seguro y avisa al hilo serie (CAMBIO) para que reabra.
def seleccionar(puerto, identidad=None):
    global GENERACION, IDENTIDAD
    GENERACION += 1
    IDENTIDAD = identidad
    seguro()
    ESTADO.update(puerto=puerto, serie_ok=False, error_serie="")
    log("[PLANTA] " + (f"Puerto elegido {puerto}" if puerto else "Serie desconectada"))
    CAMBIO.set()


# ---------------------------------------------------------------------  Puertos serie
# Pregunta a Windows qué puertos COM hay. Devuelve {"COMx": (datos para el panel, identidad USB)}.
# "heltec" es True si el puerto usa el puente USB-serie CP210x, el chip de la Heltec V3 (pista, no garantía).
def listar_puertos():
    resultado = {}
    for p in sorted(list_ports.comports()):
        desc = p.description or ""
        puente = "CP210" in desc.upper() or (p.vid == 0x10C4 and p.pid in (0xEA60, 0xEA70, 0xEA71))
        # La identidad USB solo se usa internamente. El chip no garantiza que sea una Heltec.
        identidad = (p.vid, p.pid, p.serial_number) if p.serial_number else None
        resultado[p.device] = (dict(puerto=p.device, descripcion=desc, heltec=puente), identidad)
    return resultado


# Hilo explorador: cada 2 s (o cuando el panel lo pide con EXPLORAR) actualiza INVENTARIO.
#  - Al inicio, si hay exactamente UNA placa con chip CP210x y no se eligió puerto, la elige sola.
#  - Si el puerto elegido cambió de número COM (la misma placa reconectada), lo sigue por su identidad USB.
#  - Si el puerto desapareció con la conexión abierta, lo reselecciona para que el hilo serie lo cierre.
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


# ---------------------------------------------------------------------  Simulación del proceso
# Avanza el proceso "dt" segundos (e = ESTADO). Es la física de la planta:
#   nivel:        sube LLENADO (2,5 %/s) con XV-01 abierta y baja hasta SALIDA_MAX (1,5 %/s) según el consumo;
#                 se mantiene entre 0 y 100 %.
#   temperatura:  tiende a una meta (la deseada, menos EFECTO_FAN si el ventilador está encendido) con una
#                 exponencial de constante TAU_TEMP; es la respuesta típica de primer orden.
# En modo manual la magnitud NO se integra: el operador la fija desde el panel.
def integrar(e, dt):
    # El modo manual fija la lectura sin anular los mandos recibidos de la Heltec.
    if e["modo_nivel"] == "automatico":
        caudal = LLENADO * e["xv01"] - SALIDA_MAX * e["consumo"] / 100
        e["nivel"] = min(100., max(0., e["nivel"] + caudal * dt))
    if e["modo_temp"] == "automatico":
        meta = e["temp_deseada"] - EFECTO_FAN * e["fan01"]
        e["temp"] = meta + (e["temp"] - meta) * math.exp(-dt / TAU_TEMP)


# Hilo de la física: cada 50 ms integra el proceso con el tiempo realmente transcurrido, y si pasaron 8 s
# sin mando A válido deja los actuadores en estado seguro (la válvula se cierra y el ventilador se apaga).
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


# ---------------------------------------------------------------------  Comunicación serie con la Heltec
class Lineas:
    """Una instancia por apertura. Descarta la línea completa si excede el límite."""
    # Arma líneas completas a partir de los bytes sueltos que llegan por USB (terminan en \n, 10 en ASCII).
    # Se descarta la línea si pasa de 512 bytes o si hay más de 1 s entre dos bytes (línea cortada).
    def __init__(self):
        self.ultimo = 0.      # instante del último byte recibido
        self.buf = bytearray()   # línea en construcción
        self.descartar = False   # True = la línea actual está mala; se ignora hasta el siguiente \n

    # Recibe un bloque de bytes y entrega (yield) cada línea completa y válida, sin el \r final.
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


# Procesa una línea recibida de la Heltec:
#   "A,1,0"     mando de actuadores: aplica XV-01 y FAN-01, marca la Heltec como viva y guarda la hora.
#   "[...]"     mensaje informativo de la Heltec ([INICIO], [TX], [JOIN]...): va a la consola del panel.
#               "[INICIO]" significa que la Heltec se reinició: se pasa a estado seguro.
#   "A,..." mal formada: se descarta y se avisa en la consola.
# "generacion" evita aplicar líneas de una apertura anterior del puerto.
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


# Lecturas de los sensores en décimas (nivel en décimas de %, temperatura en décimas de °C), listas para la línea S.
def sensores():
    with CERROJO:
        return round(ESTADO["nivel"] * 10), round(ESTADO["temp"] * 10)


# Bucle de una conexión abierta: cada 1 s envía la línea "S,<nivel>,<temp>,<epoch>" a la Heltec y,
# mientras tanto, lee lo que ella conteste. Termina al cerrar el programa o al cambiar de puerto.
# Si la escritura queda incompleta lanza una excepción para que hilo_serie cierre y reabra.
def intercambiar(ser, generacion):
    lineas = Lineas()
    proximo = time.monotonic()      # instante del próximo envío de la línea S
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


# Hilo dueño del puerto serie. En un bucle sin fin:
#   1. Mira qué puerto está elegido y si realmente está presente (comprueba también su identidad USB).
#   2. Si no hay puerto o no está, espera. Si está, lo abre a 115200 con tiempos de espera cortos.
#   3. Llama a intercambiar() hasta que algo falle o cambie el puerto.
#   4. Al terminar, SIEMPRE: deja la planta en estado seguro, cierra el puerto y, si hubo error,
#      lo registra en la consola con un mensaje comprensible y reintenta a los 2 s.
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
            ser.timeout, ser.write_timeout = .05, .5       # lectura y escritura con espera corta: el hilo no se queda colgado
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


# ---------------------------------------------------------------------  API web del panel
# Foto del estado actual para el panel (GET /api/estado): el ESTADO con los sensores redondeados a 0,1,
# la edad del último mando A de la Heltec (heltec_edad, en s), la consola y la hora.
def estado():
    with CERROJO:
        n, t = sensores()
        edad = None if ULT_A is None else round(time.monotonic() - ULT_A, 2)
        return dict(ESTADO, nivel=n / 10, temp=t / 10, heltec_edad=edad,
                    consola=list(CONSOLA), hora=time.strftime("%H:%M:%S"))


# Aplica una orden recibida del panel por POST. "campo" es el final de la ruta (/api/<campo>) y "datos" el JSON.
#   puerto                  {"puerto": "COM9"} elige el puerto serie ("" lo desconecta).
#   modo_temp / modo_nivel  {"modo": "automatico"|"manual"} cambia entre simular o fijar a mano.
#   nivel / consumo / temperatura   {"valor": n} ajusta la magnitud dentro de LIMITES.
# Devuelve (código HTTP, respuesta). Un valor inválido lanza ValueError y el servidor contesta 400.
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


# Se pasa a json.loads para rechazar NaN, Infinity y -Infinity (que Python acepta por defecto y no son JSON válido).
def constante_invalida(_):
    raise ValueError


# Servidor HTTP del panel. Rutas:
#   GET  /, /index.html   la página del panel (panel.html)
#   GET  /api/estado      el estado actual en JSON
#   GET  /api/puertos     la lista de puertos COM (con ?actualizar=1 fuerza una nueva búsqueda)
#   POST /api/<campo>     puerto, nivel, consumo, temperatura, modo_temp, modo_nivel (ver aplicar())
# Es un servidor local y mínimo, pero valida cada petición (origen, tipo, longitud, rango) para que
# una página ajena abierta en el navegador no pueda mover la planta.
class Panel(BaseHTTPRequestHandler):
    timeout = 4       # una conexión lenta se corta a los 4 s

    # Envía la respuesta con cabeceras de seguridad (sin caché, sin sniffing de tipo, sin marcos).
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

    # Acepta solo peticiones dirigidas a localhost y que vengan de la propia página del panel
    # (cabeceras Host y Origin). Evita que otro sitio web, abierto en el mismo navegador, use la API.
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

    # Las órdenes (POST) pasan por una serie de comprobaciones antes de tocar la planta: ruta conocida,
    # origen válido, contenido JSON, longitud única y clara (máximo 1024 bytes), cuerpo completo y
    # número finito dentro de rango. Cada fallo responde con su código HTTP (400, 403, 404, 408, 411, 413, 415).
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

    # Ignora los cortes de conexión del navegador (cierra la pestaña, recarga) sin llenar la consola de errores.
    def handle(self):
        with suppress(ConnectionError, TimeoutError):
            super().handle()

    # Silencia el registro de cada petición HTTP por la consola.
    def log_message(self, *_):
        pass


# ---------------------------------------------------------------------  Arranque
# Uso:  py -3.13 app.py [COM9]   El puerto es opcional: si no se da, se elige solo si hay una única Heltec.
# Arranca los tres hilos (física, explorador de puertos y puerto serie) y el servidor web en el hilo principal.
# Con Ctrl+C se detiene: avisa a los hilos (FIN), espera a que terminen y deja la planta en estado seguro.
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
