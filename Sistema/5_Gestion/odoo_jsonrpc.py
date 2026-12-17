# Autor: Henry Maldonado - Maestria en Ciencias de la Ingenieria Electrica, Universidad de Cuenca
"""odoo_jsonrpc.py - Cliente minimo de la API externa /jsonrpc de Odoo (solo biblioteca estandar).
Es exactamente la llamada que hace Node-RED con el nodo http request (Paso 31 de la guia):
POST /jsonrpc con cuerpo JSON-RPC 2.0, servicio common/login y object/execute_kw."""
import json
import os
import urllib.request

URL = os.environ.get("ODOO_URL", "http://localhost:8069")
DB = os.environ.get("ODOO_DB", "banco")
USUARIO = os.environ.get("ODOO_USER", "admin")
CLAVE = os.environ.get("ODOO_PASS", "")
TIMEOUT = int(os.environ.get("ODOO_TIMEOUT", "900"))   # segundos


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


def login():
    uid = llamar("common", "login", DB, USUARIO, CLAVE)
    if not uid:
        raise RuntimeError("login rechazado: revise base, usuario y clave")
    return uid


def ejecutar(uid, modelo, metodo, *args, **kw):
    return llamar("object", "execute_kw", DB, uid, CLAVE, modelo, metodo, list(args), kw)
