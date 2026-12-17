# Autor: Henry Maldonado - Maestria en Ciencias de la Ingenieria Electrica, Universidad de Cuenca
"""Planta simulada (capa 1 - Proceso). DEET - Universidad de Cuenca.

Un solo programa con dos caras sobre la MISMA memoria de registros:
  - Servidor Modbus TCP (puerto 5020): lo que ve el PLC. El PLC lee pulsadores y presion
    y escribe reles y bomba. Las entradas discretas son de solo lectura por Modbus.
  - Panel web (puerto 8090): lo que ve el operador. Desde aqui se "pulsa" marcha, paro y
    rearme y se ajusta la presion, al instante y sin reiniciar nada.

La memoria inicial se lee del mismo server.json de la imagen oitc/modbus-server
(plan B), con el mismo formato: clave JSON = direccion Modbus (0-based) + 1.
"""

import asyncio
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from pymodbus.datastore import ModbusDeviceContext, ModbusSequentialDataBlock, ModbusServerContext
from pymodbus.server import StartAsyncTcpServer

CONFIG = os.environ.get("CONFIG", "/server_config.json")
PUERTO_MODBUS = int(os.environ.get("PUERTO_MODBUS", "5020"))
PUERTO_WEB = int(os.environ.get("PUERTO_WEB", "8090"))
PANEL = Path(__file__).with_name("panel.html")

# Codigos de funcion Modbus que usa el almacen de datos de pymodbus
FC_COIL, FC_DI, FC_HR, FC_IR = 1, 2, 3, 4

# Fisica opcional de la presion (modo "auto"): sube con la bomba en marcha y baja al apagarla
PRESION_MIN, PRESION_MAX = 300, 1000
SUBE_POR_S, BAJA_POR_S = 60, 40


def cargar_tabla(registros: dict, nombre: str, minimo: int) -> list:
    """Convierte {"1": v, "2": v} (clave = direccion + 1) en una lista indexada por direccion."""
    tabla = registros.get(nombre, {})
    n = max([int(k) for k in tabla] + [0])
    n = max(n, minimo)
    return [tabla.get(str(i + 1), 0) for i in range(n)]


class BloqueCoils(ModbusSequentialDataBlock):
    """Coils con latido: cada ESCRITURA POR MODBUS (la hace el PLC en cada ciclo) anota la hora.
    El vigilante usa esa hora para saber si el PLC sigue comunicando. Las escrituras internas
    de la planta usan poner(), que no cuenta como latido."""

    def __init__(self, direccion, valores):
        super().__init__(direccion, valores)
        self.ultimo_latido = 0.0   # 0 = el PLC aun no ha escrito nunca

    def setValues(self, address, values):   # noqa: N802 (nombre fijo de pymodbus)
        self.ultimo_latido = time.time()
        super().setValues(address, values)

    def poner(self, address, values):
        super().setValues(address, values)


def crear_contexto():
    cfg = json.loads(Path(CONFIG).read_text(encoding="utf-8"))
    reg = cfg["registers"]
    di = [int(bool(v)) for v in cargar_tabla(reg, "discreteInput", 3)]
    co = [int(bool(v)) for v in cargar_tabla(reg, "coils", 2)]
    ir = [int(v) for v in cargar_tabla(reg, "inputRegister", 1)]
    hr = [int(v) for v in cargar_tabla(reg, "holdingRegister", 6)]
    # Particularidad de pymodbus: el contexto suma 1 a la direccion antes de buscar en el
    # bloque, asi que los bloques empiezan en 1 para que la direccion Modbus 0 caiga en la
    # primera casilla.
    bloque_co = BloqueCoils(1, co)
    dispositivo = ModbusDeviceContext(
        di=ModbusSequentialDataBlock(1, di),
        co=bloque_co,
        ir=ModbusSequentialDataBlock(1, ir),
        hr=ModbusSequentialDataBlock(1, hr),
    )
    return (dispositivo, ModbusServerContext(devices=dispositivo, single=True),
            (len(di), len(co), len(ir), len(hr)), bloque_co)


DISPOSITIVO, CONTEXTO, TAMANOS, BLOQUE_COILS = crear_contexto()
ESTADO = {"modo": "manual", "plc_ok": False}  # manual: la presion la fija el operador; auto: depende de la bomba
CERROJO = threading.Lock()

# Vigilante del PLC (prueba F6): si el PLC deja de escribir por Modbus durante este tiempo,
# se considera sin comunicacion y la planta deja la bomba en estado seguro (apagada).
TIEMPO_SIN_PLC_S = float(os.environ.get("TIEMPO_SIN_PLC_S", "3"))


def leer(fc: int, n: int) -> list:
    return [int(v) for v in DISPOSITIVO.getValues(fc, 0, n)]


def estado() -> dict:
    n_di, n_co, n_ir, n_hr = TAMANOS
    edad = time.time() - BLOQUE_COILS.ultimo_latido if BLOQUE_COILS.ultimo_latido else None
    return {"di": leer(FC_DI, n_di), "co": leer(FC_COIL, n_co), "hr": leer(FC_HR, n_hr), "modo": ESTADO["modo"],
            "plc_ok": ESTADO["plc_ok"], "plc_edad_s": None if edad is None else round(edad, 1)}


def vigilante_plc() -> None:
    """Hilo: si el PLC no escribe en la planta, la bomba pasa a estado seguro y el panel avisa."""
    while True:
        time.sleep(0.25)
        ultimo = BLOQUE_COILS.ultimo_latido
        vivo = bool(ultimo) and (time.time() - ultimo) < TIEMPO_SIN_PLC_S
        if vivo == ESTADO["plc_ok"]:
            continue
        ESTADO["plc_ok"] = vivo
        if vivo:
            print("PLC con comunicacion", flush=True)
        else:
            with CERROJO:
                BLOQUE_COILS.poner(1, [0])          # coil 0 (R0): bomba apagada
                DISPOSITIVO.setValues(FC_HR, 1, [0])  # HR1: bomba en marcha = 0
            print(f"PLC SIN COMUNICACION (> {TIEMPO_SIN_PLC_S:g} s): bomba apagada", flush=True)


def fisica_presion() -> None:
    """Hilo: en modo auto, la presion sube con la bomba (coil 0) y baja sin ella."""
    anterior = time.time()
    while True:
        time.sleep(0.2)
        ahora = time.time()
        dt, anterior = ahora - anterior, ahora
        if ESTADO["modo"] != "auto":
            continue
        with CERROJO:
            presion = int(DISPOSITIVO.getValues(FC_HR, 0, 1)[0])
            bomba = int(DISPOSITIVO.getValues(FC_COIL, 0, 1)[0])
            presion += (SUBE_POR_S if bomba else -BAJA_POR_S) * dt
            presion = int(max(PRESION_MIN, min(PRESION_MAX, presion)))
            DISPOSITIVO.setValues(FC_HR, 0, [presion])


class Panel(BaseHTTPRequestHandler):
    def _json(self, datos, codigo=200):
        cuerpo = json.dumps(datos).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def do_GET(self):
        if self.path == "/api/estado":
            return self._json(estado())
        if self.path in ("/", "/index.html"):
            cuerpo = PANEL.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            return self.wfile.write(cuerpo)
        self._json({"error": "no existe"}, 404)

    def do_POST(self):
        largo = int(self.headers.get("Content-Length", 0))
        try:
            datos = json.loads(self.rfile.read(largo) or b"{}")
            with CERROJO:
                if self.path == "/api/pulsador":      # {"indice": 0..2, "valor": 0|1}
                    i, v = int(datos["indice"]), int(bool(datos["valor"]))
                    if not 0 <= i < TAMANOS[0]:
                        raise ValueError("indice fuera de rango")
                    DISPOSITIVO.setValues(FC_DI, i, [v])
                elif self.path == "/api/presion":     # {"valor": 0..1023}
                    DISPOSITIVO.setValues(FC_HR, 0, [max(0, min(1023, int(datos["valor"])))])
                elif self.path == "/api/modo":        # {"modo": "manual"|"auto"}
                    if datos["modo"] not in ("manual", "auto"):
                        raise ValueError("modo invalido")
                    ESTADO["modo"] = datos["modo"]
                else:
                    return self._json({"error": "no existe"}, 404)
            self._json(estado())
        except (KeyError, ValueError, TypeError) as error:
            self._json({"error": str(error)}, 400)

    def log_message(self, *_):  # sin ruido en la consola
        pass


async def main():
    threading.Thread(target=fisica_presion, daemon=True).start()
    threading.Thread(target=vigilante_plc, daemon=True).start()
    web = ThreadingHTTPServer(("0.0.0.0", PUERTO_WEB), Panel)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    print(f"Panel web en el puerto {PUERTO_WEB}; servidor Modbus TCP en el puerto {PUERTO_MODBUS}", flush=True)
    await StartAsyncTcpServer(context=CONTEXTO, address=("0.0.0.0", PUERTO_MODBUS))


if __name__ == "__main__":
    asyncio.run(main())
