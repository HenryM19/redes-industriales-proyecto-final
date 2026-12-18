# Autor: Henry Maldonado - Maestria en Ciencias de la Ingenieria Electrica, Universidad de Cuenca
"""odoo_jsonrpc.py - Cliente minimo de la API externa /jsonrpc de Odoo (solo biblioteca estandar).
Es exactamente la llamada que hace Node-RED con el nodo http request (Paso 31 de la guia):
POST /jsonrpc con cuerpo JSON-RPC 2.0, servicio common/login y object/execute_kw."""
import json
import os
import urllib.request

# Configuracion: se puede cambiar con variables de entorno, sin tocar el codigo.
URL = os.environ.get("ODOO_URL", "http://localhost:8069")   # dirección de Odoo (desde el PC; los contenedores usan http://odoo:8069)
DB = os.environ.get("ODOO_DB", "banco")                     # base de datos del proyecto
USUARIO = os.environ.get("ODOO_USER", "admin")
CLAVE = os.environ.get("ODOO_PASS", "")                # credenciales de laboratorio: no se publican ni se usan fuera de la red local
TIMEOUT = int(os.environ.get("ODOO_TIMEOUT", "900"))   # segundos


# Llamada generica a Odoo: envia una peticion JSON-RPC 2.0 y devuelve el "result".
#   servicio  "common" (login), "object" (modelos) o "db" (bases de datos)
#   metodo    funcion del servicio (login, execute_kw, list, create_database...)
#   args      argumentos del metodo, en orden
# Si Odoo contesta con error, lo convierte en una excepcion con el mensaje de Odoo.
def llamar(servicio, metodo, *args):
    cuerpo = {"jsonrpc": "2.0", "method": "call", "id": 1,
              "params": {"service": servicio, "method": metodo, "args": list(args)}}
    req = urllib.request.Request(URL + "/jsonrpc", json.dumps(cuerpo).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:   # crear la base o instalar un modulo tarda minutos
        resp = json.load(r)
    if "error" in resp:
        raise RuntimeError(resp["error"]["data"]["message"])
    return resp["result"]


# Inicia sesion y devuelve el uid (numero de usuario) que se usa en las llamadas siguientes.
def login():
    uid = llamar("common", "login", DB, USUARIO, CLAVE)
    if not uid:
        raise RuntimeError("login rechazado: revise base, usuario y clave")
    return uid


# Ejecuta un metodo de un modelo de Odoo (execute_kw), por ejemplo:
#   ejecutar(uid, "maintenance.request", "search_count", [["equipment_id", "=", 1]])
#   modelo    nombre del modelo ("maintenance.equipment", "maintenance.request"...)
#   metodo    search, search_count, search_read, read, create, write...
#   args      argumentos posicionales del metodo (el filtro, los valores...)
#   kw        argumentos con nombre (por ejemplo fields=[...])
def ejecutar(uid, modelo, metodo, *args, **kw):
    return llamar("object", "execute_kw", DB, uid, CLAVE, modelo, metodo, list(args), kw)
